from datetime import date
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, send_file, url_for, request
from flask_login import current_user, login_required
from sqlalchemy import func, select

from app import db
from app.forms.student_forms import (
    CERTIFICATE_TYPE_LABELS,
    PROOF_DOCUMENT_LABELS,
    REQUIRED_PROOF_TYPES,
    CertificateRequestForm,
    StudentProfileForm,
)
from app.models import Application, ApplicationDocument, Certificate, User
from app.services.audit_service import log_event
from app.services.upload_service import save_application_upload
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
    form_is_valid = form.validate_on_submit()
    date_of_birth = form.date_of_birth.data
    dob_out_of_range = (
        request.method == "POST"
        and date_of_birth is not None
        and not (
            date(2005, 1, 1) <= date_of_birth <= date(2010, 12, 31)
        )
    )
    if dob_out_of_range:
        form.date_of_birth.errors.append(
            "Date of Birth must be between 2005 and 2010."
        )

    if form_is_valid and not dob_out_of_range:

        duplicate = db.session.scalar(
            select(Application).where(
                Application.student_id == profile.id,
                Application.certificate_type == form.certificate_type.data,
                Application.status.in_(("Pending", "NEEDS_CORRECTION")),
            )
        )
        if duplicate is not None:
            flash(
                "You already have a pending or needs-correction request of this certificate type.",
                "warning",
            )
            return redirect(url_for("student.dashboard"))

        form_data = {
            "purpose": form.purpose.data,
            "academic_year": form.academic_year.data,
            "remarks": form.remarks.data,
            "roll_no": form.roll_no.data,
            "class_stream": form.class_stream.data,
            "division": form.division.data,
            "date_of_birth": form.date_of_birth.data.isoformat() if form.date_of_birth.data else None,
            "last_attended_class": form.last_attended_class.data,
            "reason_for_leaving": form.reason_for_leaving.data,
            "academic_years_attended": form.academic_years_attended.data,
            "stream": form.stream.data,
            "address": form.address.data,
            "boarding_stop": form.boarding_stop.data,
            "destination": form.destination.data or "Fergusson College",
            "age": form.age.data,
            "receipt_number": form.receipt_number.data,
            "amount_paid": form.amount_paid.data,
            "exam_seat_no": form.exam_seat_no.data,
        }
        required_fields = {
            "BC": ("roll_no", "class_stream", "academic_year", "purpose"),
            "TC": ("roll_no", "date_of_birth", "last_attended_class", "reason_for_leaving"),
            "CC": ("roll_no", "academic_years_attended", "stream"),
            "BP": ("address", "boarding_stop", "destination", "age"),
            "FP": ("academic_year", "receipt_number", "amount_paid"),
            "MI": ("roll_no", "academic_year", "exam_seat_no"),
            "UC": ("purpose",),
        }
        missing = [
            field
            for field in required_fields.get(form.certificate_type.data, ())
            if not form_data.get(field)
        ]
        if missing:
            for field in missing:
                getattr(form, field).errors.append("This field is required for the selected certificate type.")
            return render_template("student/request_form.html", form=form)

        proof_fields = REQUIRED_PROOF_TYPES[form.certificate_type.data]
        missing_proofs = [
            field_name
            for field_name in proof_fields
            if not getattr(form, field_name).data
            or not getattr(form, field_name).data.filename
        ]
        if missing_proofs:
            for field_name in missing_proofs:
                field = getattr(form, field_name)
                field.errors.append(f"{PROOF_DOCUMENT_LABELS[field_name]} is required.")
            return render_template("student/request_form.html", form=form)

        application = Application(
            student_id=profile.id,
            certificate_type=form.certificate_type.data,
            form_data=form_data,
            status="Pending",
        )
        db.session.add(application)
        db.session.flush()
        try:
            uploads = [
                ("proof_primary", form.proof_primary.data),
                ("proof_secondary", form.proof_secondary.data),
                ("proof_tertiary", form.proof_tertiary.data),
                ("passport_photo", form.passport_photo.data),
            ]
            for doc_type, storage in uploads:
                if storage and getattr(storage, "filename", ""):
                    original, stored, mime_type = save_application_upload(
                        storage,
                        current_app.config["APPLICATION_UPLOADS_FOLDER"],
                    )
                    db.session.add(ApplicationDocument(
                        application_id=application.id,
                        doc_type=doc_type,
                        original_filename=original,
                        stored_filename=stored,
                        mime_type=mime_type,
                    ))
        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
            return redirect(url_for("student.request_certificate"))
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
        form.roll_no.data = current_user.roll_no or profile.enrollment_no
        form.class_stream.data = current_user.class_stream or profile.course_class
        form.division.data = current_user.division
        form.date_of_birth.data = current_user.date_of_birth
        form.address.data = current_user.residential_address

    return render_template("student/request_form.html", form=form)


@student.route("/profile", methods=["GET", "POST"])
@login_required
@role_required("student")
def profile():
    profile = _current_student()
    form = StudentProfileForm()
    if form.validate_on_submit():
        current_user.full_name = form.full_name.data
        current_user.roll_no = form.roll_no.data
        current_user.class_stream = form.class_stream.data
        current_user.division = form.division.data
        current_user.date_of_birth = form.date_of_birth.data
        current_user.phone = form.phone.data
        current_user.residential_address = form.residential_address.data
        profile.full_name = form.full_name.data
        profile.enrollment_no = form.enrollment_no.data or profile.enrollment_no
        profile.course_class = form.class_stream.data or profile.course_class
        profile.academic_year = form.academic_year.data or profile.academic_year
        db.session.commit()
        flash("Your profile has been saved.", "success")
        return redirect(url_for("student.profile"))
    if not form.is_submitted():
        form.full_name.data = current_user.full_name or profile.full_name
        form.roll_no.data = current_user.roll_no or profile.enrollment_no
        form.class_stream.data = current_user.class_stream or profile.course_class
        form.division.data = current_user.division
        form.date_of_birth.data = current_user.date_of_birth
        form.phone.data = current_user.phone
        form.residential_address.data = current_user.residential_address
        form.enrollment_no.data = profile.enrollment_no
        form.academic_year.data = profile.academic_year
    return render_template("student/profile.html", form=form)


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
    documents = db.session.scalars(
        select(ApplicationDocument)
        .where(ApplicationDocument.application_id == application.id)
        .order_by(ApplicationDocument.uploaded_at)
    ).all()
    return render_template(
        "student/application_detail.html",
        application=application,
        certificate_type_label=CERTIFICATE_TYPE_LABELS.get(
            application.certificate_type,
            application.certificate_type,
        ),
        issued_certificate=issued_certificate,
        documents=documents,
    )


@student.get("/applications/<int:app_id>/documents/<int:doc_id>")
@login_required
def application_document(app_id, doc_id):
    application = db.session.get(Application, app_id)
    document = db.session.get(ApplicationDocument, doc_id)
    if application is None or document is None or document.application_id != app_id:
        abort(404)

    allowed = current_user.role in {"faculty", "admin"}
    if current_user.role == "student":
        profile = current_user.student
        allowed = profile is not None and application.student_id == profile.id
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


@student.post("/applications/<int:app_id>/documents/<int:doc_id>/replace")
@login_required
@role_required("student")
def replace_application_document(app_id, doc_id):
    application = db.session.get(Application, app_id)
    document = db.session.get(ApplicationDocument, doc_id)
    profile = _current_student()
    if (
        application is None
        or document is None
        or document.application_id != app_id
        or application.student_id != profile.id
    ):
        abort(403)
    if application.status != "NEEDS_CORRECTION":
        abort(403)
    storage = request.files.get("proof")
    if not storage:
        flash("Choose a replacement proof file.", "danger")
        return redirect(url_for("student.application_detail", app_id=app_id))
    try:
        original, stored, mime_type = save_application_upload(
            storage,
            current_app.config["APPLICATION_UPLOADS_FOLDER"],
        )
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("student.application_detail", app_id=app_id))

    old_path = Path(current_app.config["APPLICATION_UPLOADS_FOLDER"]) / document.stored_filename
    document.original_filename = original
    document.stored_filename = stored
    document.mime_type = mime_type
    db.session.commit()
    try:
        old_path.unlink()
    except FileNotFoundError:
        pass
    log_event(
        current_user.id,
        "APPLICATION_DOCUMENT_REPLACED",
        "application",
        application.id,
    )
    flash("The flagged proof has been replaced.", "success")
    return redirect(url_for("student.application_detail", app_id=app_id))


@student.post("/applications/<int:app_id>/resubmit")
@login_required
@role_required("student")
def resubmit_application(app_id):
    application = db.session.get(Application, app_id)
    profile = _current_student()
    if application is None or application.student_id != profile.id:
        abort(403)
    if application.status != "NEEDS_CORRECTION":
        abort(403)
    application.status = "Pending"
    application.review_note = None
    db.session.commit()
    log_event(
        current_user.id,
        "APPLICATION_RESUBMITTED",
        "application",
        application.id,
    )
    flash("Your corrected application has been resubmitted.", "success")
    return redirect(url_for("student.dashboard"))
