import os
import re
import hashlib
import io
import tempfile
from pathlib import Path
from uuid import uuid4
from xml.sax.saxutils import escape

from flask import current_app
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.utils import ImageReader
from PIL import Image as PillowImage
from PIL import ImageOps
from app import db
from app.models.application_document import ApplicationDocument
from sqlalchemy import select

from app.forms.student_forms import (
    CERTIFICATE_TYPE_LABELS,
    PROOF_DOCUMENT_LABELS,
    REQUIRED_PROOF_TYPES,
)

MAROON = colors.HexColor("#6b1d2f")
NAVY = colors.HexColor("#6b1d2f")
GOLD = colors.HexColor("#c9a227")
INK = colors.HexColor("#1f1a1b")
MUTED = colors.HexColor("#5e6b78")


class PassportPhotoFlowable(Flowable):
    def __init__(self, photo_path, width=28 * mm, height=34 * mm, padding=1 * mm):
        super().__init__()
        self.photo_path = photo_path
        self.width = width
        self.height = height
        self.padding = padding

    def draw(self):
        inner_width = self.width - (2 * self.padding)
        inner_height = self.height - (2 * self.padding)
        dpi = 300
        pixel_size = (
            round(inner_width / 72 * dpi),
            round(inner_height / 72 * dpi),
        )
        with PillowImage.open(self.photo_path) as source:
            fitted = ImageOps.fit(
                ImageOps.exif_transpose(source).convert("RGB"),
                pixel_size,
                method=PillowImage.Resampling.LANCZOS,
            )
            image_buffer = io.BytesIO()
            fitted.save(image_buffer, format="PNG")
        image_buffer.seek(0)
        self.canv.drawImage(
            ImageReader(image_buffer),
            self.padding,
            self.padding,
            width=inner_width,
            height=inner_height,
        )
        self.canv.setStrokeColor(MAROON)
        self.canv.setLineWidth(1)
        self.canv.rect(0, 0, self.width, self.height)
        self.canv.setStrokeColor(GOLD)
        self.canv.setLineWidth(0.5)
        self.canv.rect(
            self.padding / 2,
            self.padding / 2,
            self.width - self.padding,
            self.height - self.padding,
        )


class SignatureBlock(Flowable):
    def __init__(self, signature_path, width, height):
        super().__init__()
        self.signature_path = signature_path
        self.width = width
        self.height = height

    def draw(self):
        if self.signature_path and os.path.isfile(self.signature_path):
            sig_w = 38 * mm
            sig_h = 14 * mm
            self.canv.drawImage(
                self.signature_path,
                (self.width - sig_w) / 2,
                7 * mm,
                width=sig_w,
                height=sig_h,
                preserveAspectRatio=True,
                anchor="c",
                mask="auto",
            )
        self.canv.setStrokeColor(NAVY)
        self.canv.setLineWidth(0.7)
        line_width = 44 * mm
        self.canv.line(
            (self.width - line_width) / 2,
            6 * mm,
            (self.width + line_width) / 2,
            6 * mm,
        )


def resolve_generated_pdf_path(relative_path):
    generated_folder = Path(current_app.config["GENERATED_CERTIFICATES_FOLDER"]).resolve()
    candidate = (generated_folder / relative_path).resolve()
    try:
        candidate.relative_to(generated_folder)
    except ValueError as error:
        raise ValueError("Certificate file path is outside the generated folder.") from error
    return candidate


def _safe_text(value):
    return escape(str(value)) if value not in (None, "") else "—"


def _draw_page_frame(canvas, _document):
    page_width, page_height = A4
    canvas.saveState()
    canvas.setFillColor(colors.Color(0.42, 0.11, 0.18, alpha=0.045))
    canvas.saveState()
    canvas.translate(A4[0] / 2, A4[1] / 2)
    canvas.rotate(38)
    canvas.setFont("Helvetica-Bold", 18)
    canvas.drawCentredString(0, 0, "FERGUSSON JUNIOR COLLEGE • OFFICIAL COPY")
    canvas.restoreState()
    canvas.setStrokeColor(MAROON)
    canvas.setLineWidth(1.8)
    canvas.rect(13 * mm, 13 * mm, page_width - 26 * mm, page_height - 26 * mm)
    canvas.setStrokeColor(GOLD)
    canvas.setLineWidth(0.7)
    canvas.rect(16 * mm, 16 * mm, page_width - 32 * mm, page_height - 32 * mm)
    canvas.restoreState()


def generate_certificate_pdf(
    application,
    student,
    certificate_id,
    issue_date,
    form_data,
    valid_until=None,
    outward_ref_no=None,
    issued_by=None,
):
    generated_folder = Path(current_app.config["GENERATED_CERTIFICATES_FOLDER"]).resolve()
    generated_folder.mkdir(parents=True, exist_ok=True)
    certificate_type = (
        "TC" if application.certificate_type == "LC" else application.certificate_type
    )
    is_leaving_certificate = certificate_type == "TC"

    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", certificate_id).strip("_")
    filename = f"{safe_id}_{uuid4().hex}.pdf"
    output_path = resolve_generated_pdf_path(filename)
    temporary_path = None

    sample_styles = getSampleStyleSheet()
    institution_style = ParagraphStyle(
        "Institution",
        parent=sample_styles["Normal"],
        alignment=TA_CENTER,
        fontName="Times-Bold",
        fontSize=15,
        leading=19,
        textColor=NAVY,
    )
    society_style = ParagraphStyle(
        "Society",
        parent=sample_styles["Normal"],
        alignment=TA_CENTER,
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=13,
        textColor=MAROON,
        spaceAfter=3 * mm,
    )
    title_style = ParagraphStyle(
        "CertificateTitle",
        parent=sample_styles["Heading1"],
        alignment=TA_CENTER,
        fontName="Times-Bold",
        fontSize=17,
        leading=22,
        textColor=MAROON,
        spaceBefore=(4 if is_leaving_certificate else 7) * mm,
        spaceAfter=(3 if is_leaving_certificate else 5) * mm,
    )
    body_style = ParagraphStyle(
        "CertificateBody",
        parent=sample_styles["BodyText"],
        alignment=TA_LEFT,
        fontName="Times-Roman",
        fontSize=11,
        leading=17,
        textColor=INK,
    )
    label_style = ParagraphStyle(
        "FieldLabel",
        parent=body_style,
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=12,
        textColor=MUTED,
    )
    value_style = ParagraphStyle(
        "FieldValue",
        parent=body_style,
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=NAVY,
    )
    certificate_id_style = ParagraphStyle(
        "CertificateId",
        parent=sample_styles["Normal"],
        alignment=TA_CENTER,
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=19,
        textColor=MAROON,
    )
    footer_style = ParagraphStyle(
        "CertificateFooter",
        parent=sample_styles["Normal"],
        alignment=TA_CENTER,
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=MUTED,
    )
    signature_style = ParagraphStyle(
        "SignatureLabel",
        parent=sample_styles["Normal"],
        alignment=TA_CENTER,
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=11,
        textColor=NAVY,
    )

    certificate_title = CERTIFICATE_TYPE_LABELS.get(
        certificate_type,
        certificate_type,
    ).upper()
    student_name = student.full_name
    details = [
        ("Student Full Name", student_name),
        ("Roll / Enrollment No.", form_data.get("roll_no") or student.enrollment_no),
        ("Class / Stream", form_data.get("class_stream") or form_data.get("stream") or student.course_class),
    ]
    wording = {
        "BC": "This is to certify that <b>{}</b> is/was a bonafide student of Fergusson Junior College. The student is recorded in the college register for the stated academic particulars.",
        "TC": "This is to certify that <b>{}</b> is formally issued a Transfer / Leaving Certificate on completion of the college record review. No dues status and other particulars are recorded in this office.",
        "CC": "This is to certify, on the basis of the college records, that <b>{}</b> bears a good moral character and was enrolled in the stated academic stream.",
        "BP": "This is to certify that <b>{}</b> is a bonafide student of Fergusson Junior College and is eligible for PMPML bus pass concession particulars recorded below.",
        "FP": "This is to certify that the college fee payment recorded for <b>{}</b> has been received and entered against the stated receipt particulars.",
        "MI": "This is to certify that <b>{}</b> completed the stated course and that the medium of instruction followed for the academic record was English.",
        "UC": "This is to certify that <b>{}</b> has submitted an undertaking to Fergusson Junior College regarding attendance, observance of college discipline, and/or submission of pending documents as recorded in the student's application and college records. This certificate is issued for the stated purpose and does not waive applicable college requirements.",
    }
    required_proofs = ", ".join(
        PROOF_DOCUMENT_LABELS[doc_type]
        for doc_type in REQUIRED_PROOF_TYPES[certificate_type]
    )
    details.append(("Supporting Proofs", required_proofs))
    for key in (
        "academic_year", "academic_years_attended", "purpose", "last_attended_class",
        "reason_for_leaving", "address", "boarding_stop", "destination", "age",
        "receipt_number", "amount_paid", "exam_seat_no",
    ):
        if form_data.get(key):
            label = key.replace("_", " ").title()
            details.append((label, form_data[key]))
    details.append(("Issue Date", issue_date.strftime("%d %B %Y")))
    table_rows = [
        [Paragraph(_safe_text(label), label_style), Paragraph(_safe_text(value), value_style)]
        for label, value in details
    ]

    page_width, _page_height = A4
    usable_width = page_width - 48 * mm
    photo_flowable = Spacer(28 * mm, 34 * mm)
    if certificate_type in {"BC", "BP", "TC"}:
        photo_doc = db.session.scalar(
            select(ApplicationDocument).where(
                ApplicationDocument.application_id == application.id,
                ApplicationDocument.doc_type == "passport_photo",
            )
        )
        if photo_doc:
            photo_path = Path(current_app.config["APPLICATION_UPLOADS_FOLDER"]) / photo_doc.stored_filename
            if photo_path.is_file():
                photo_flowable = PassportPhotoFlowable(photo_path)

    details_table = Table(
        table_rows,
        colWidths=[48 * mm, usable_width - 30 * mm - 48 * mm],
        hAlign="LEFT",
    )
    details_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f4f5f2")),
                ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#d8dce0")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                (
                    "TOPPADDING",
                    (0, 0),
                    (-1, -1),
                    4 if is_leaving_certificate else 8,
                ),
                (
                    "BOTTOMPADDING",
                    (0, 0),
                    (-1, -1),
                    4 if is_leaving_certificate else 8,
                ),
            ]
        )
    )
    details_with_photo = Table(
        [[details_table, photo_flowable]],
        colWidths=[usable_width - 30 * mm, 30 * mm],
        hAlign="LEFT",
        style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]),
    )

    logo_path = Path(__file__).resolve().parent.parent / "static" / "images" / "des_logo.jpg"
    header_flowables = []
    header_flowables = [
        Paragraph("Deccan Education Society's", society_style),
        Paragraph("Fergusson Junior College, Pune", institution_style),
    ]
    if logo_path.is_file():
        try:
            header_flowables.insert(0, Image(str(logo_path), width=18 * mm, height=18 * mm))
        except Exception:
            pass

    canonical = f"{certificate_id}|{student.full_name}|{student.enrollment_no}|{issue_date.isoformat()}"
    verification_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    approver = "Faculty / Authorized College Officer"
    if issued_by is not None:
        approver = f"{issued_by.full_name or issued_by.email} — "
        approver += "Portal Administrator" if issued_by.role == "admin" else "Faculty Officer"

    signature_path = os.path.join(
        current_app.static_folder,
        "images",
        "signature.png",
    )
    signature_column_width = usable_width / 2

    signature_table = Table(
        [
            [
                SignatureBlock(signature_path, signature_column_width, 32 * mm),
                SignatureBlock(signature_path, signature_column_width, 32 * mm),
            ],
            [
                Paragraph("Faculty / Verifying Official", signature_style),
                Paragraph("Principal", signature_style),
            ],
        ],
        colWidths=[signature_column_width, signature_column_width],
        rowHeights=[32 * mm, 8 * mm],
    )
    signature_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, GOLD),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))

    valid_text = valid_until.strftime("%d %B %Y") if valid_until else "Permanent / Not Applicable"
    story = [
        Spacer(1, 2 * mm),
        *header_flowables,
        Paragraph(f"Outward Ref No: {_safe_text(outward_ref_no or 'FJC/JR/CERTIFICATE')}", footer_style),
        HRFlowable(width="34%", thickness=1.2, color=GOLD, hAlign="CENTER", spaceBefore=3 * mm),
        Paragraph(escape(certificate_title), title_style),
        Paragraph(wording.get(certificate_type, wording["BC"]).format(_safe_text(student_name)), body_style),
        Spacer(1, 2 * mm if is_leaving_certificate else 4 * mm),
        details_with_photo,
        Spacer(1, 3 * mm if is_leaving_certificate else 5 * mm),
        Paragraph(
            "Certificate ID<br/><font size='14' color='#6b1d2f'><b>{}</b></font>".format(_safe_text(certificate_id)),
            certificate_id_style,
        ),
        Spacer(1, 3 * mm if is_leaving_certificate else 5 * mm),
        signature_table,
        Spacer(1, 3 * mm if is_leaving_certificate else 4 * mm),
        Table(
            [[
                Paragraph(
                    f"<b>Official Verification Block</b><br/>Approved by: {_safe_text(approver)}"
                    f"<br/>Valid until: {_safe_text(valid_text)}"
                    f"<br/>SHA-256 Verification Hash: {verification_hash}"
                    f"<br/>Verify authenticity at /verify using Certificate ID.",
                    footer_style,
                )
            ]],
            colWidths=[usable_width],
            style=TableStyle([
                ("BOX", (0, 0), (-1, -1), 0.6, MAROON),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#faf8f5")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]),
        ),
    ]

    try:
        with tempfile.NamedTemporaryFile(
            prefix=".certificate-",
            suffix=".tmp",
            dir=generated_folder,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)

        document = SimpleDocTemplate(
            str(temporary_path),
            pagesize=A4,
            leftMargin=24 * mm,
            rightMargin=24 * mm,
            topMargin=25 * mm,
            bottomMargin=28 * mm,
            title=f"{certificate_title} — {certificate_id}",
            author="Fergusson Junior College Certificate Portal",
        )
        document.build(
            story,
            onFirstPage=_draw_page_frame,
            onLaterPages=_draw_page_frame,
        )
        os.replace(temporary_path, output_path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()

    return filename
