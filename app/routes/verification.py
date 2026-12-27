from flask import Blueprint, render_template, request
from datetime import date
from sqlalchemy import select

from app import db
from app.models import Application, Certificate, Student
from app.services.certificate_service import calculate_certificate_fingerprint

verification = Blueprint("verification", __name__)


@verification.route("/verify", methods=["GET", "POST"])
def verify():
    submitted = request.method == "POST" or "certificate_id" in request.args
    raw_certificate_id = (
        request.form.get("certificate_id", "")
        if request.method == "POST"
        else request.args.get("certificate_id", "")
    )
    certificate_id = raw_certificate_id.strip().upper()
    result = None

    if submitted:
        if not certificate_id:
            result = {
                "state": "not-found",
                "heading": "CERTIFICATE ID REQUIRED",
                "message": "Enter a certificate ID to verify.",
            }
        else:
            row = db.session.execute(
                select(Certificate, Application, Student)
                .join(Application, Certificate.application_id == Application.id)
                .join(Student, Application.student_id == Student.id)
                .where(Certificate.certificate_id == certificate_id)
            ).one_or_none()

            if row is None:
                result = {
                    "state": "not-found",
                    "heading": "NOT FOUND",
                    "message": "No certificate found matching this ID.",
                }
            else:
                certificate, application, student = row
                status = certificate.status
                fingerprint_matches = None
                if certificate.fingerprint is not None:
                    try:
                        fingerprint_matches = (
                            calculate_certificate_fingerprint(
                                certificate.certificate_id,
                                student,
                                application,
                                certificate.issue_date,
                            )
                            == certificate.fingerprint
                        )
                    except (TypeError, ValueError):
                        fingerprint_matches = False

                integrity_status = None
                if fingerprint_matches is False:
                    integrity_status = "failure"

                if status == "Revoked":
                    state = "revoked"
                    heading = "REVOKED"
                    status_message = "This certificate has been revoked and is not valid."
                elif status == "Active" and certificate.valid_until and date.today() > certificate.valid_until:
                    state = "expired"
                    heading = "EXPIRED"
                    status_message = "This certificate has passed its valid-until date."
                elif status == "Active" and fingerprint_matches is False:
                    state = "integrity-failure"
                    heading = "INTEGRITY FAILURE"
                    status_message = (
                        "The certificate record does not match its SHA-256 fingerprint."
                    )
                elif status == "Active":
                    state = "active"
                    heading = "VALID / ACTIVE"
                    status_message = "This certificate is active and matches our records."
                    if fingerprint_matches is True:
                        integrity_status = "passed"
                elif status in {"Superseded", "Reissued"}:
                    state = "superseded"
                    heading = "SUPERSEDED / REISSUED"
                    status_message = "This certificate is no longer current."
                else:
                    state = "unavailable"
                    heading = "STATUS UNAVAILABLE"
                    status_message = "The certificate record exists, but its status cannot be verified."

                result = {
                    "state": state,
                    "heading": heading,
                    "message": status_message,
                }
                if integrity_status:
                    result["integrity"] = integrity_status
                if state != "unavailable":
                    form_data = application.form_data
                    academic_year = (
                        form_data.get("academic_year")
                        if isinstance(form_data, dict)
                        else None
                    )
                    result["details"] = {
                        "certificate_id": certificate.certificate_id,
                        "certificate_type": application.certificate_type,
                        "student_name": student.full_name,
                        "course_class": student.course_class,
                        "academic_year": academic_year or student.academic_year,
                        "issue_date": certificate.issue_date.strftime("%d %B %Y"),
                        "valid_until": certificate.valid_until.strftime("%d %B %Y") if certificate.valid_until else "Permanent / Not Applicable",
                    }

    return render_template(
        "verification/verify.html",
        certificate_id=certificate_id,
        result=result,
    )
