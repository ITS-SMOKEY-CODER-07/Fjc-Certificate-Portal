from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from app import db
from app.forms.student_forms import CERTIFICATE_TYPE_LABELS, CertificateRequestForm
from app.models import Application, Certificate
from app.services.audit_service import log_event
from app.utils.decorators import role_required

student = Blueprint("student", __name__, url_prefix="/student")


def _current_student():
    profile = current_user.student
    if profile is None:
        abort(403)
    return profile


@student.get("/dashboard")
@login_required
@role_required("student")
def dashboard():
    profile = _current_student()
    status_counts = dict(
        db.session.execute(
            select(Application.status, func.count(Application.id))
            .where(Application.student_id == profile.id)
            .group_by(Application.status)
        ).all()
    )
    applications = db.session.scalars(
        select(Application)
        .where(Application.student_id == profile.id)
        .order_by(Application.submitted_at.desc(), Application.id.desc())
        .limit(10)
    ).all()
    issued_certificates = {}
    if applications:
        certificates = db.session.scalars(
            select(Certificate).where(
                Certificate.application_id.in_(
                    [application.id for application in applications]
                ),
                Certificate.status == "Active",
            )
        ).all()
        issued_certificates = {
            certificate.application_id: certificate for certificate in certificates
        }
    totals = {
        "total": sum(status_counts.values()),
        "pending": status_counts.get("Pending", 0),
        "approved": (
            status_counts.get("Approved", 0)
            + status_counts.get("Ready", 0)
            + status_counts.get("Active", 0)
        ),
        "rejected": status_counts.get("Rejected", 0),
    }
    return render_template(
        "student/dashboard.html",
        applications=applications,
        certificate_type_labels=CERTIFICATE_TYPE_LABELS,
        issued_certificates=issued_certificates,
        totals=totals,
    )


@student.route("/request", methods=["GET", "POST"])
@login_required
@role_required("student")
def request_certificate():
    profile = _current_student()
    form = CertificateRequestForm()
    if form.validate_on_submit():
        application = Application(
            student_id=profile.id,
            certificate_type=form.certificate_type.data,
            form_data={
                "purpose": form.purpose.data,
                "academic_year": form.academic_year.data,
                "remarks": form.remarks.data,
            },
            status="Pending",
        )
        db.session.add(application)
        db.session.flush()
        log_event(
            current_user.id,
            "APPLICATION_SUBMITTED",
            "application",
            application.id,
        )
        flash("Your certificate request has been submitted.", "success")
        return redirect(url_for("student.dashboard"))

    if form.is_submitted() is False:
        form.academic_year.data = profile.academic_year

    return render_template("student/request_form.html", form=form)


@student.get("/applications/<int:app_id>")
@login_required
def application_detail(app_id):
    application = db.session.get(Application, app_id)
    if application is None:
        abort(404)
    profile = current_user.student
    if current_user.role != "student" or profile is None:
        log_event(
            current_user.id,
            "APPLICATION_ACCESS_DENIED",
            "application",
            application.id,
            outcome="denied",
        )
        abort(403)
    if application.student_id != profile.id:
        log_event(
            current_user.id,
            "APPLICATION_ACCESS_DENIED",
            "application",
            application.id,
            outcome="denied",
        )
        abort(403)

    issued_certificate = db.session.scalar(
        select(Certificate).where(
            Certificate.application_id == application.id,
            Certificate.status == "Active",
        )
    )
    return render_template(
        "student/application_detail.html",
        application=application,
        certificate_type_label=CERTIFICATE_TYPE_LABELS.get(
            application.certificate_type,
            application.certificate_type,
        ),
        issued_certificate=issued_certificate,
    )
