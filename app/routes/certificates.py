import re
from pathlib import Path

from flask import Blueprint, abort, current_app, send_file, request
from flask_login import current_user, login_required

from app import db
from app.models import Application, ApplicationDocument, Certificate
from app.services.audit_service import log_event
from app.services.pdf_service import resolve_generated_pdf_path

certificates = Blueprint("certificates", __name__)


@certificates.get("/applications/<int:app_id>/documents/<int:doc_id>")
@login_required
def protected_application_document(app_id, doc_id):
    application = db.session.get(Application, app_id)
    document = db.session.get(ApplicationDocument, doc_id)
    if application is None or document is None or document.application_id != app_id:
        abort(404)
    allowed = current_user.role in {"faculty", "admin"}
    if current_user.role == "student":
        allowed = current_user.student is not None and application.student_id == current_user.student.id
    if not allowed:
        log_event(
            current_user.id,
            "DOCUMENT_ACCESS_DENIED",
            "application_document",
            document.id,
            outcome="denied",
        )
        abort(403)
    path = Path(current_app.config["APPLICATION_UPLOADS_FOLDER"]) / document.stored_filename
    if not path.is_file():
        abort(404)
    download = request.args.get("download") == "1"
    return send_file(
        path,
        mimetype=document.mime_type,
        as_attachment=download,
        download_name=document.original_filename if download else None,
    )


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
