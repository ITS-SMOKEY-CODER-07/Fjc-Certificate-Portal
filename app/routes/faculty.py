import json

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from app import db
from app.forms.review_forms import ReviewNoteForm
from app.forms.student_forms import CERTIFICATE_TYPE_LABELS, PROOF_DOCUMENT_LABELS
from app.models import Application, ApplicationDocument, Certificate, Student, User
from app.services.audit_service import log_event
from app.services.certificate_service import issue_certificate
from app.utils.decorators import role_required

faculty = Blueprint("faculty", __name__, url_prefix="/faculty")
APPLICATION_STATUSES = ("Pending", "NEEDS_CORRECTION", "Approved", "Rejected", "All")


def _get_application(app_id):
    application = db.session.get(Application, app_id)
    if application is None:
        abort(404)
    return application


def _get_form_data(application):
    data = application.form_data
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            current_app.logger.error(
                "Application %s contains invalid JSON form data.", application.id
            )
            abort(500)
    if not isinstance(data, dict):
        current_app.logger.error(
            "Application %s form data is not a JSON object.", application.id
        )
        abort(500)
    return data


@faculty.get("/dashboard")
@login_required
@role_required("faculty", "admin")
def dashboard():
    selected_status = request.args.get("status", "Pending")
    if selected_status not in APPLICATION_STATUSES:
        abort(400)

    status_counts = dict(
        db.session.execute(
            select(Application.status, func.count(Application.id)).group_by(
                Application.status
            )
        ).all()
    )
    query = (
        select(Application, Student)
        .join(Student, Application.student_id == Student.id)
        .order_by(Application.submitted_at.desc(), Application.id.desc())
    )
    if selected_status == "Approved":
        query = query.where(Application.status.in_(("Approved", "Ready", "Active")))
    elif selected_status != "All":
        query = query.where(Application.status == selected_status)
    applications = db.session.execute(query).all()

    return render_template(
        "faculty/dashboard.html",
        applications=applications,
        certificate_type_labels=CERTIFICATE_TYPE_LABELS,
        selected_status=selected_status,
        status_counts={
            "Pending": status_counts.get("Pending", 0),
            "Under Review": status_counts.get("Under Review", 0),
            "Approved": (
                status_counts.get("Approved", 0)
                + status_counts.get("Ready", 0)
                + status_counts.get("Active", 0)
            ),
            "Rejected": status_counts.get("Rejected", 0),
        },
        statuses=APPLICATION_STATUSES,
    )


@faculty.get("/applications/<int:app_id>")
@login_required
@role_required("faculty", "admin")
def application_review(app_id):
    application = _get_application(app_id)
    student = db.session.get(Student, application.student_id)
    user = db.session.get(User, student.user_id)
    certificate = db.session.scalar(
        select(Certificate).where(Certificate.application_id == application.id)
    )
    documents = db.session.scalars(
        select(ApplicationDocument)
        .where(ApplicationDocument.application_id == application.id)
        .order_by(ApplicationDocument.uploaded_at)
    ).all()
    return render_template(
        "faculty/review_detail.html",
        application=application,
        certificate=certificate,
        certificate_type_label=CERTIFICATE_TYPE_LABELS.get(
            application.certificate_type,
            application.certificate_type,
        ),
        form_data=_get_form_data(application),
        review_form=ReviewNoteForm(),
        student=student,
        user=user,
        documents=documents,
        proof_document_labels=PROOF_DOCUMENT_LABELS,
    )


@faculty.post("/applications/<int:app_id>/approve")
@login_required
@role_required("faculty", "admin")
def approve_application(app_id):
    application = _get_application(app_id)
    existing_certificate = db.session.scalar(
        select(Certificate.id).where(Certificate.application_id == application.id)
    )
    if existing_certificate is not None:
        flash("A certificate has already been issued for this request.", "warning")
        return redirect(url_for("faculty.application_review", app_id=app_id))

    form = ReviewNoteForm()
    if not form.documents_verified.data:
        flash("Confirm that you have verified the submitted documents and personal details.", "danger")
        return redirect(url_for("faculty.application_review", app_id=app_id))
    if not form.validate_on_submit():
        flash("The review note is invalid or too long.", "danger")
        return redirect(url_for("faculty.application_review", app_id=app_id))

    application.status = "Approved"
    application.reviewed_by = current_user.id
    application.review_note = form.review_note.data or None
    certificate = issue_certificate(application, current_user)
    log_event(
        current_user.id,
        "APPLICATION_APPROVED",
        "application",
        application.id,
    )
    flash(
        f"Request #{application.id} approved. Certificate ID: {certificate.certificate_id}",
        "success",
    )
    return redirect(url_for("faculty.dashboard"))


@faculty.post("/applications/<int:app_id>/request-correction")
@login_required
@role_required("faculty", "admin")
def request_correction(app_id):
    application = _get_application(app_id)
    form = ReviewNoteForm()
    if not form.validate_on_submit():
        flash("The correction note is invalid or too long.", "danger")
        return redirect(url_for("faculty.application_review", app_id=app_id))
    note = (form.review_note.data or "").strip()
    if not note:
        flash("A clear correction note is required.", "danger")
        return redirect(url_for("faculty.application_review", app_id=app_id))
    application.status = "NEEDS_CORRECTION"
    application.reviewed_by = current_user.id
    application.review_note = note
    db.session.commit()
    log_event(
        current_user.id,
        "APPLICATION_CORRECTION_REQUESTED",
        "application",
        application.id,
    )
    flash("Correction request sent to the student.", "success")
    return redirect(url_for("faculty.dashboard"))


@faculty.post("/applications/<int:app_id>/reject")
@login_required
@role_required("faculty", "admin")
def reject_application(app_id):
    application = _get_application(app_id)
    existing_certificate = db.session.scalar(
        select(Certificate.id).where(Certificate.application_id == application.id)
    )
    if existing_certificate is not None:
        flash("An issued certificate cannot be rejected.", "warning")
        return redirect(url_for("faculty.application_review", app_id=app_id))

    form = ReviewNoteForm()
    if not form.validate_on_submit():
        flash("The rejection reason is invalid or too long.", "danger")
        return redirect(url_for("faculty.application_review", app_id=app_id))

    review_note = (form.review_note.data or "").strip()
    if not review_note:
        flash("A rejection reason is required. The request was not rejected.", "danger")
        return redirect(url_for("faculty.application_review", app_id=app_id))

    application.status = "Rejected"
    application.reviewed_by = current_user.id
    application.review_note = review_note
    log_event(
        current_user.id,
        "APPLICATION_REJECTED",
        "application",
        application.id,
    )
    flash(f"Request #{application.id} has been rejected.", "success")
    return redirect(url_for("faculty.dashboard"))
