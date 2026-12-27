import hashlib
import json
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db
from app.forms.student_forms import CERTIFICATE_TYPE_LABELS
from app.models import Application, Certificate, Student
from app.services.audit_service import log_event
from app.services.pdf_service import generate_certificate_pdf, resolve_generated_pdf_path

CERTIFICATE_TYPE_CODES = {
    "Bonafide Certificate": "BC",
    "Transfer Certificate": "TC",
    "Leaving Certificate": "LC",
    "Character Certificate": "CC",
    "Scholarship Verification": "SV",
}
CERTIFICATE_TYPE_CODES.update({code: code for code in CERTIFICATE_TYPE_LABELS})
SERIAL_RETRIES = 5


def _certificate_code(certificate_type):
    try:
        return CERTIFICATE_TYPE_CODES[certificate_type]
    except KeyError as error:
        raise ValueError(f"Unsupported certificate type: {certificate_type}") from error


def generate_certificate_id(certificate_type, year=None):
    code = _certificate_code(certificate_type)
    year_text = str(year if year is not None else date.today().year)
    if not re.fullmatch(r"\d{4}", year_text):
        raise ValueError("Certificate year must be a four-digit year.")

    prefix = f"FJC/{year_text}/{code}/"
    certificate_ids = db.session.scalars(
        select(Certificate.certificate_id).where(
            Certificate.certificate_id.like(f"{prefix}%")
        )
    ).all()
    serial_pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    serials = [
        int(match.group(1))
        for certificate_id in certificate_ids
        if (match := serial_pattern.fullmatch(certificate_id))
    ]
    next_serial = max(serials, default=0) + 1
    if next_serial > 9999:
        raise OverflowError(f"No four-digit serials remain for {year_text}/{code}.")
    return f"{prefix}{next_serial:04d}"


def _parse_form_data(value):
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        raise ValueError("Application form data must be a JSON object.")
    return value


def calculate_certificate_fingerprint(certificate_id, student, application, issue_date):
    form_data = _parse_form_data(application.form_data)
    canonical_fields = {
        "academic_year": form_data.get("academic_year") or student.academic_year,
        "certificate_id": certificate_id,
        "certificate_type": application.certificate_type,
        "issue_date": issue_date.isoformat(),
        "student_full_name": student.full_name,
        "student_enrollment_no": student.enrollment_no,
    }
    canonical_payload = json.dumps(
        canonical_fields,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()


def _is_certificate_unique_conflict(error):
    message = str(error.orig).lower()
    return (
        "unique constraint failed: certificates.certificate_id" in message
        or "unique constraint failed: certificates.application_id" in message
    )


def _remove_generated_pdf(relative_path):
    if relative_path is None:
        return
    path = resolve_generated_pdf_path(relative_path)
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def calculate_valid_until(certificate_type):
    if certificate_type not in {"BC", "BP"}:
        return None
    today = date.today()
    end_year = today.year + 1 if today.month >= 7 else today.year
    return date(end_year, 6, 30)


def calculate_outward_ref(certificate_type, issue_date, serial):
    code = _certificate_code(certificate_type)
    academic_year = f"{issue_date.year}-{str(issue_date.year + 1)[-2:]}"
    return f"FJC/JR/{academic_year}/{code}/{serial:04d}"


def issue_certificate(application, issuer_user):
    pdf_path = None
    committed = False
    application_id = application.id

    try:
        existing = db.session.scalar(
            select(Certificate).where(Certificate.application_id == application_id)
        )
        if existing is not None:
            application.status = "Active"
            db.session.commit()
            committed = True
            return existing

        if application.status != "Approved":
            raise ValueError("Only approved applications can receive certificates.")

        student = db.session.get(Student, application.student_id)
        if student is None:
            raise ValueError("The application has no associated student profile.")
        form_data = _parse_form_data(application.form_data)
        issue_date = date.today()

        for attempt in range(SERIAL_RETRIES):
            application.status = "Approved"
            certificate_id = generate_certificate_id(
                application.certificate_type,
                issue_date.year,
            )
            fingerprint = calculate_certificate_fingerprint(
                certificate_id,
                student,
                application,
                issue_date,
            )
            serial = int(certificate_id.rsplit("/", 1)[-1])
            valid_until = calculate_valid_until(application.certificate_type)
            outward_ref_no = calculate_outward_ref(
                application.certificate_type,
                issue_date,
                serial,
            )
            pdf_path = generate_certificate_pdf(
                application=application,
                student=student,
                certificate_id=certificate_id,
                issue_date=issue_date,
                form_data=form_data,
                valid_until=valid_until,
                outward_ref_no=outward_ref_no,
                issued_by=issuer_user,
            )
            certificate = Certificate(
                application_id=application_id,
                certificate_id=certificate_id,
                status="Active",
                issue_date=issue_date,
                pdf_path=pdf_path,
                fingerprint=fingerprint,
                issued_by=issuer_user.id,
                valid_until=valid_until,
                outward_ref_no=outward_ref_no,
            )
            db.session.add(certificate)
            application.status = "Active"

            try:
                db.session.flush()
            except IntegrityError as error:
                db.session.rollback()
                _remove_generated_pdf(pdf_path)
                pdf_path = None
                application = db.session.get(Application, application_id)
                if application is None:
                    raise RuntimeError("Application disappeared during certificate issuance.")

                existing = db.session.scalar(
                    select(Certificate).where(
                        Certificate.application_id == application_id
                    )
                )
                if existing is not None:
                    application.status = "Active"
                    db.session.commit()
                    committed = True
                    return existing
                if not _is_certificate_unique_conflict(error) or attempt + 1 == SERIAL_RETRIES:
                    raise
                continue

            log_event(
                issuer_user.id,
                "CERTIFICATE_ISSUED",
                "certificate",
                certificate.id,
            )
            committed = True
            return certificate

        raise RuntimeError("Could not allocate a unique certificate ID.")
    finally:
        if not committed:
            db.session.rollback()
            _remove_generated_pdf(pdf_path)
