import re
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app import db
from app.config import Config
from app.models import Application, Certificate, User


def test_login_sessions_are_independent_per_device(app, portal_data):
    student_device = app.test_client()
    admin_device = app.test_client()

    login(student_device, portal_data["student_a_email"])
    login(admin_device, portal_data["admin_email"])

    assert student_device.get("/student/dashboard").status_code == 200
    assert admin_device.get("/admin/dashboard").status_code == 200
    assert student_device.get("/admin/dashboard").status_code == 403
    assert admin_device.get("/student/dashboard").status_code == 403
    assert Config.SESSION_COOKIE_HTTPONLY is True
    assert Config.SESSION_COOKIE_SAMESITE == "Lax"


def login(client, email):
    return client.post(
        "/login",
        data={"email": email, "password": "test-password"},
    )


def add_certificate(app, portal_data, application_id, certificate_id):
    with app.app_context():
        certificate = Certificate(
            application_id=application_id,
            certificate_id=certificate_id,
            status="Active",
            issue_date=date.today(),
            pdf_path=None,
            issued_by=portal_data["admin_user_id"],
        )
        db.session.add(certificate)
        db.session.commit()
        return certificate.id


def test_student_login_and_role_restrictions(client, portal_data):
    response = login(client, portal_data["student_a_email"])

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/student/dashboard")
    assert client.get("/faculty/dashboard").status_code == 403
    assert client.get("/admin/dashboard").status_code == 403


def test_student_cannot_access_another_students_application_or_certificate(
    app, client, portal_data
):
    certificate_id = add_certificate(
        app,
        portal_data,
        portal_data["application_b_id"],
        "FJC/2026/TC/0099",
    )
    login(client, portal_data["student_a_email"])

    application_response = client.get(
        f"/student/applications/{portal_data['application_b_id']}"
    )
    certificate_response = client.get(
        f"/certificates/{certificate_id}/download"
    )

    assert application_response.status_code == 403
    assert certificate_response.status_code == 403


def test_rejection_requires_a_nonempty_reason(app, client, portal_data):
    login(client, portal_data["faculty_email"])

    response = client.post(
        f"/faculty/applications/{portal_data['application_a_id']}/reject",
        data={"review_note": "  "},
    )

    assert response.status_code == 302
    with app.app_context():
        application = db.session.get(
            Application, portal_data["application_a_id"]
        )
        assert application.status == "Pending"


def test_faculty_approval_issues_a_unique_pdf_certificate(app, client, portal_data):
    login(client, portal_data["faculty_email"])

    response = client.post(
        f"/faculty/applications/{portal_data['application_a_id']}/approve",
        data={"review_note": "Documents checked.", "documents_verified": "y"},
    )

    assert response.status_code == 302
    with app.app_context():
        certificate = db.session.scalar(
            select(Certificate).where(
                Certificate.application_id == portal_data["application_a_id"]
            )
        )
        application = db.session.get(
            Application, portal_data["application_a_id"]
        )
        assert certificate is not None
        assert re.fullmatch(r"FJC/\d{4}/TC/0001", certificate.certificate_id)
        assert certificate.status == "Active"
        assert application.status == "Active"
        assert (
            db.session.scalar(select(db.func.count()).select_from(Certificate))
            == 1
        )

        pdf_path = (
            Path(app.config["GENERATED_CERTIFICATES_FOLDER"])
            / certificate.pdf_path
        )
        assert pdf_path.is_file()
        assert pdf_path.read_bytes().startswith(b"%PDF-")


def test_active_public_verification_does_not_expose_private_data(
    app, client, portal_data
):
    add_certificate(
        app,
        portal_data,
        portal_data["application_b_id"],
        "FJC/2026/TC/0002",
    )

    response = client.post(
        "/verify",
        data={"certificate_id": "FJC/2026/TC/0002"},
    )

    assert response.status_code == 200
    assert b"VALID / ACTIVE" in response.data
    for private_value in (
        portal_data["student_b_email"].encode(),
        b"PRIVATE-ENROLLMENT-B",
        b"PRIVATE-SECOND-FORM-REMARK",
        b"PRIVATE-INTERNAL-REVIEW-NOTE",
    ):
        assert private_value not in response.data


def test_unknown_public_verification_id_is_not_found(client):
    response = client.post(
        "/verify",
        data={"certificate_id": "FJC/2099/TC/9999"},
    )

    assert response.status_code == 200
    assert b"NOT FOUND" in response.data


def test_admin_revocation_is_publicly_shown_as_revoked_and_never_valid(
    app, client, portal_data
):
    certificate_id = add_certificate(
        app,
        portal_data,
        portal_data["application_b_id"],
        "FJC/2026/TC/0003",
    )
    login(client, portal_data["admin_email"])

    revoke_response = client.post(
        f"/admin/certificates/{certificate_id}/revoke",
        data={"reason": "Test revocation."},
    )
    verification_response = client.post(
        "/verify",
        data={"certificate_id": "FJC/2026/TC/0003"},
    )

    assert revoke_response.status_code == 302
    assert verification_response.status_code == 200
    assert b"REVOKED" in verification_response.data
    assert b"VALID / ACTIVE" not in verification_response.data

    with app.app_context():
        certificate = db.session.get(Certificate, certificate_id)
        assert certificate.status == "Revoked"


def test_issued_certificate_fingerprint_passes_and_detects_tampering(
    app, client, portal_data
):
    login(client, portal_data["faculty_email"])
    client.post(
        f"/faculty/applications/{portal_data['application_a_id']}/approve",
        data={"review_note": "", "documents_verified": "y"},
    )

    with app.app_context():
        certificate = db.session.scalar(
            select(Certificate).where(
                Certificate.application_id == portal_data["application_a_id"]
            )
        )
        assert certificate is not None
        assert re.fullmatch(r"[0-9a-f]{64}", certificate.fingerprint)
        certificate_id = certificate.certificate_id
        certificate_pk = certificate.id

    verified = client.post(
        "/verify",
        data={"certificate_id": certificate_id},
    )
    assert b"VALID / ACTIVE" in verified.data
    assert b"Integrity Check: Passed (SHA-256)" in verified.data

    with app.app_context():
        certificate = db.session.get(Certificate, certificate_pk)
        certificate.fingerprint = "0" * 64
        db.session.commit()

    tampered = client.post(
        "/verify",
        data={"certificate_id": certificate_id},
    )
    assert b"INTEGRITY FAILURE" in tampered.data
    assert b"Integrity Failure" in tampered.data
    assert b"VALID / ACTIVE" not in tampered.data
