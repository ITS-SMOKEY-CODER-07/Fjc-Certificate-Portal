import re

from flask import Blueprint, abort, current_app, send_file
from flask_login import current_user, login_required

from app import db
from app.models import Application, Certificate
from app.services.audit_service import log_event
from app.services.pdf_service import resolve_generated_pdf_path

certificates = Blueprint("certificates", __name__)


@certificates.get("/certificates/<int:cert_id>/download")
@login_required
def download_certificate(cert_id):
    certificate = db.session.get(Certificate, cert_id)
    if certificate is None or certificate.status != "Active":
        abort(404)

    application = db.session.get(Application, certificate.application_id)
    if application is None:
        abort(404)

    if current_user.role == "student":
        student = current_user.student
        if student is None or application.student_id != student.id:
            log_event(
                current_user.id,
                "DOWNLOAD_DENIED",
                "certificate",
                certificate.id,
                outcome="denied",
            )
            abort(403)
    elif current_user.role not in {"faculty", "admin"}:
        log_event(
            current_user.id,
            "DOWNLOAD_DENIED",
            "certificate",
            certificate.id,
            outcome="denied",
        )
        abort(403)

    if not certificate.pdf_path:
        abort(404)
    try:
        pdf_path = resolve_generated_pdf_path(certificate.pdf_path)
    except ValueError:
        current_app.logger.error(
            "Certificate %s has a path outside the generated certificate folder.",
            certificate.id,
        )
        abort(404)
    if not pdf_path.is_file():
        abort(404)

    filename = re.sub(r"[^A-Za-z0-9_-]", "_", certificate.certificate_id)
    return send_file(
        pdf_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{filename}.pdf",
    )
