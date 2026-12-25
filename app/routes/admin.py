from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from app import db
from app.forms.student_forms import CERTIFICATE_TYPE_LABELS
from app.models import Application, AuditLog, Certificate, Student, User
from app.services.audit_service import log_event
from app.utils.decorators import role_required

admin = Blueprint("admin", __name__, url_prefix="/admin")


@admin.get("/dashboard")
@login_required
@role_required("admin")
def dashboard():
    total_students = db.session.scalar(select(func.count(Student.id))) or 0
    status_counts = dict(
        db.session.execute(
            select(Application.status, func.count(Application.id)).group_by(
                Application.status
            )
        ).all()
    )
    total_applications = sum(status_counts.values())
    latest_applications = db.session.execute(
        select(Application, Student)
        .join(Student, Application.student_id == Student.id)
        .order_by(Application.submitted_at.desc(), Application.id.desc())
        .limit(10)
    ).all()
    return render_template(
        "admin/dashboard.html",
        latest_applications=latest_applications,
        certificate_type_labels=CERTIFICATE_TYPE_LABELS,
        totals={
            "students": total_students,
            "applications": total_applications,
            "pending": status_counts.get("Pending", 0),
            "approved": (
                status_counts.get("Approved", 0)
                + status_counts.get("Ready", 0)
                + status_counts.get("Active", 0)
            ),
            "rejected": status_counts.get("Rejected", 0),
        },
    )


@admin.get("/certificates")
@login_required
@role_required("admin")
def certificates():
    search = request.args.get("q", "").strip()
    query = (
        select(Certificate, Application, Student)
        .join(Application, Certificate.application_id == Application.id)
        .join(Student, Application.student_id == Student.id)
        .order_by(Certificate.issue_date.desc(), Certificate.id.desc())
    )
    if search:
        query = query.where(Certificate.certificate_id.ilike(f"%{search}%"))

    issued_certificates = db.session.execute(query).all()
    return render_template(
        "admin/certificates.html",
        issued_certificates=issued_certificates,
        search=search,
    )


@admin.post("/certificates/<int:cert_id>/revoke")
@login_required
@role_required("admin")
def revoke_certificate(cert_id):
    certificate = db.session.get(Certificate, cert_id)
    if certificate is None:
        abort(404)

    reason = request.form.get("reason", "").strip()
    if not reason:
        flash("A revocation reason is required.", "danger")
        return redirect(url_for("admin.certificates"))
    if certificate.status != "Active":
        flash("Only active certificates can be revoked.", "warning")
        return redirect(url_for("admin.certificates"))

    certificate.status = "Revoked"
    log_event(
        user_id=current_user.id,
        action="CERTIFICATE_REVOKED",
        target_type="certificate",
        target_id=certificate.id,
    )
    flash("The certificate has been revoked.", "success")
    return redirect(url_for("admin.certificates"))


@admin.get("/audit-logs")
@login_required
@role_required("admin")
def audit_logs():
    latest_events = db.session.execute(
        select(AuditLog, User)
        .outerjoin(User, AuditLog.user_id == User.id)
        .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        .limit(50)
    ).all()
    return render_template("admin/audit_logs.html", latest_events=latest_events)
