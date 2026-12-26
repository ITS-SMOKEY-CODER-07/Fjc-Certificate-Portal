import os
import re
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
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.forms.student_forms import CERTIFICATE_TYPE_LABELS

MAROON = colors.HexColor("#6b1d2f")
NAVY = colors.HexColor("#6b1d2f")
GOLD = colors.HexColor("#c9a227")
INK = colors.HexColor("#1f1a1b")
MUTED = colors.HexColor("#5e6b78")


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
):
    generated_folder = Path(current_app.config["GENERATED_CERTIFICATES_FOLDER"]).resolve()
    generated_folder.mkdir(parents=True, exist_ok=True)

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
        spaceBefore=7 * mm,
        spaceAfter=5 * mm,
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
        application.certificate_type,
        application.certificate_type,
    ).upper()
    details = (
        ("Student Full Name", student.full_name),
        ("Enrollment No.", student.enrollment_no),
        ("Class / Course", student.course_class),
        ("Academic Year", form_data.get("academic_year")),
        ("Purpose", form_data.get("purpose")),
        ("Issue Date", issue_date.strftime("%d %B %Y")),
    )
    table_rows = [
        [Paragraph(_safe_text(label), label_style), Paragraph(_safe_text(value), value_style)]
        for label, value in details
    ]

    page_width, _page_height = A4
    usable_width = page_width - 48 * mm
    details_table = Table(
        table_rows,
        colWidths=[48 * mm, usable_width - 48 * mm],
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
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )

    signature_table = Table(
        [
            [Spacer(1, 18 * mm), Spacer(1, 18 * mm)],
            [
                Paragraph("Authorized Signatory", signature_style),
                Paragraph("Principal / Office Seal", signature_style),
            ],
        ],
        colWidths=[usable_width / 2 - 4 * mm, usable_width / 2 - 4 * mm],
        rowHeights=[20 * mm, 12 * mm],
        hAlign="CENTER",
    )
    signature_table.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (0, -1), 0.8, GOLD),
                ("BOX", (1, 0), (1, -1), 0.8, GOLD),
                ("LINEABOVE", (0, 1), (-1, 1), 0.6, GOLD),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )

    story = [
        Spacer(1, 2 * mm),
        Paragraph("Deccan Education Society's", society_style),
        Paragraph("Fergusson Junior College, Pune", institution_style),
        HRFlowable(width="34%", thickness=1.2, color=GOLD, hAlign="CENTER", spaceBefore=4 * mm),
        Paragraph(escape(certificate_title), title_style),
        Paragraph(
            "This is to certify that <b>{}</b> is a student of Fergusson Junior College."
            .format(_safe_text(student.full_name)),
            body_style,
        ),
        Spacer(1, 5 * mm),
        details_table,
        Spacer(1, 6 * mm),
        Paragraph(
            "Certificate ID<br/><font size='14' color='#6b1d2f'><b>{}</b></font>".format(
                _safe_text(certificate_id)
            ),
            certificate_id_style,
        ),
        Spacer(1, 4 * mm),
        Paragraph(
            "Verify online at this portal using Certificate ID: <b>{}</b>.".format(
                _safe_text(certificate_id)
            ),
            footer_style,
        ),
        Spacer(1, 9 * mm),
        signature_table,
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
