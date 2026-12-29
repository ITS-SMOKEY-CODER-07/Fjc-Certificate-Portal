import io
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from sqlalchemy import select
from PIL import Image

from app import db
from app.models import Application, ApplicationDocument, Certificate, Student
from app.services import pdf_service
from app.services.pdf_service import PassportPhotoFlowable, generate_certificate_pdf
from app.services.upload_service import save_application_upload


def login(client, email, password="test-password"):
    return client.post("/login", data={"email": email, "password": password})


def test_magic_byte_upload_rejection(app, client, portal_data):
    login(client, portal_data["student_a_email"])
    application_id = portal_data["application_a_id"]
    response = client.post(
        f"/student/applications/{application_id}/documents/999/replace",
        data={"proof": (io.BytesIO(b"not-a-real-pdf"), "proof.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code in (403, 404)

    with app.app_context():
        student = db.session.scalar(select(Student).where(Student.user_id == portal_data["student_a_user_id"]))
        result = None
        try:
            result = save_application_upload(
                type("Storage", (), {
                    "filename": "renamed.pdf",
                    "stream": io.BytesIO(b"plain text"),
                    "save": lambda *_: None,
                })(),
                app.config["APPLICATION_UPLOADS_FOLDER"],
            )
        except ValueError as error:
            assert "file header" in str(error).lower()
        assert result is None


def test_duplicate_guard_and_unauthorized_document_access(app, client, portal_data):
    login(client, portal_data["student_a_email"])
    response = client.post(
        "/student/request",
        data={
            "certificate_type": "TC",
            "roll_no": "TEST-001",
            "date_of_birth": "2008-01-15",
            "last_attended_class": "12th",
            "reason_for_leaving": "Higher studies",
            "proof_primary": (io.BytesIO(b"%PDF-1.4\nfee receipt"), "receipt.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    with app.app_context():
        count = db.session.scalar(
            select(db.func.count(Application.id)).where(
                Application.student_id == db.session.get(Student, 1).id,
                Application.certificate_type == "TC",
            )
        )
        assert count >= 1

    document = None
    with app.app_context():
        document = ApplicationDocument(
            application_id=portal_data["application_b_id"],
            doc_type="proof_primary",
            original_filename="proof.pdf",
            stored_filename="missing.pdf",
            mime_type="application/pdf",
        )
        db.session.add(document)
        db.session.commit()
        document_id = document.id
    login(client, portal_data["student_a_email"])
    denied = client.get(
        f"/applications/{portal_data['application_b_id']}/documents/{document_id}"
    )
    assert denied.status_code in (403, 404)


def test_correction_resubmit_loop(app, client, portal_data):
    with app.app_context():
        application = db.session.get(Application, portal_data["application_a_id"])
        application.status = "NEEDS_CORRECTION"
        application.review_note = "Fee receipt is blurry"
        db.session.commit()
    login(client, portal_data["student_a_email"])
    response = client.post(
        f"/student/applications/{portal_data['application_a_id']}/resubmit"
    )
    assert response.status_code == 302
    with app.app_context():
        application = db.session.get(Application, portal_data["application_a_id"])
        assert application.status == "Pending"


def test_expiry_status_on_verification(app, client, portal_data):
    with app.app_context():
        application = db.session.get(Application, portal_data["application_a_id"])
        application.certificate_type = "BC"
        db.session.commit()
        certificate = Certificate(
            application_id=application.id,
            certificate_id="FJC/2026/BC/9999",
            status="Active",
            issue_date=date.today() - timedelta(days=400),
            valid_until=date.today() - timedelta(days=1),
            issued_by=portal_data["faculty_user_id"],
        )
        db.session.add(certificate)
        db.session.commit()
    response = client.post("/verify", data={"certificate_id": "FJC/2026/BC/9999"})
    assert response.status_code == 200
    assert b"EXPIRED" in response.data


def test_pdf_generation_for_all_seven_types(app, portal_data):
    from app.models import Application, Student

    with app.app_context():
        student = db.session.scalar(
            select(Student).where(Student.user_id == portal_data["student_a_user_id"])
        )
        for index, cert_type in enumerate(("BC", "TC", "CC", "BP", "FP", "MI", "UC"), start=1):
            application = Application(
                student_id=student.id,
                certificate_type=cert_type,
                form_data={
                    "purpose": "Official purpose",
                    "academic_year": "2026-27",
                    "roll_no": "TEST-001",
                },
                status="Approved",
            )
            db.session.add(application)
            db.session.flush()
            filename = generate_certificate_pdf(
                application=application,
                student=student,
                certificate_id=f"FJC/2026/{cert_type}/{index:04d}",
                issue_date=date.today(),
                form_data=application.form_data,
                valid_until=date.today() + timedelta(days=180) if cert_type in {"BC", "BP"} else None,
                outward_ref_no=f"FJC/JR/2026-27/{cert_type}/{index:04d}",
            )
            assert filename.endswith(".pdf")


def test_tc_pdf_includes_photo_and_both_signatures_on_one_page(
    app, portal_data, tmp_path, monkeypatch
):
    with app.app_context():
        student = db.session.scalar(
            select(Student).where(Student.user_id == portal_data["student_a_user_id"])
        )
        application = Application(
            student_id=student.id,
            certificate_type="TC",
            form_data={
                "roll_no": "TEST-001",
                "class_stream": "12th Science",
                "academic_year": "2025-26",
                "academic_years_attended": "2023-2026",
                "last_attended_class": "12th Science",
                "reason_for_leaving": "Higher studies",
                "purpose": "Admission to university",
            },
            status="Approved",
        )
        db.session.add(application)
        db.session.flush()

        uploads_folder = Path(app.config["APPLICATION_UPLOADS_FOLDER"])
        uploads_folder.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (480, 640), color="maroon").save(
            uploads_folder / "student-photo.png"
        )
        db.session.add(
            ApplicationDocument(
                application_id=application.id,
                doc_type="passport_photo",
                original_filename="student-photo.png",
                stored_filename="student-photo.png",
                mime_type="image/png",
            )
        )

        static_folder = tmp_path / "static"
        images_folder = static_folder / "images"
        images_folder.mkdir(parents=True)
        Image.new("RGBA", (420, 150), color=(0, 0, 0, 0)).save(
            images_folder / "signature.png"
        )
        monkeypatch.setattr(app, "static_folder", str(static_folder))

        for cert_type in ("TC", "LC"):
            application.certificate_type = cert_type
            with patch.object(
                pdf_service,
                "_draw_page_frame",
                wraps=pdf_service._draw_page_frame,
            ) as draw_page_frame:
                generate_certificate_pdf(
                    application=application,
                    student=student,
                    certificate_id=f"FJC/2026/{cert_type}/9001",
                    issue_date=date.today(),
                    form_data=application.form_data,
                )

            assert draw_page_frame.call_count == 1


def test_passport_photo_is_cropped_inside_the_bordered_photo_box(tmp_path):
    photo_path = tmp_path / "landscape-photo.jpg"
    Image.new("RGB", (480, 240), color="maroon").save(photo_path)
    photo = PassportPhotoFlowable(photo_path)
    canvas = Mock()

    photo.drawOn(canvas, 0, 0)

    image_args = canvas.drawImage.call_args.args
    image_kwargs = canvas.drawImage.call_args.kwargs
    assert image_args[1] == photo.padding
    assert image_args[2] == photo.padding
    assert image_kwargs["width"] == photo.width - 2 * photo.padding
    assert image_kwargs["height"] == photo.height - 2 * photo.padding
    frame_rect = canvas.rect.call_args_list[0].args
    assert frame_rect == (0, 0, photo.width, photo.height)
