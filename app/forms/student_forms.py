from flask_wtf import FlaskForm
from wtforms.fields.choices import SelectChoice
from wtforms import (
    BooleanField,
    DateField,
    FileField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Length, Optional


CERTIFICATE_TYPE_CHOICES = [
    SelectChoice(value="BC", label="Bonafide Certificate"),
    SelectChoice(value="TC", label="Transfer / Leaving Certificate"),
    SelectChoice(value="CC", label="Character Certificate"),
    SelectChoice(value="BP", label="PMPML Bus Pass Concession"),
    SelectChoice(value="FP", label="Fees Paid / Tuition Certificate"),
    SelectChoice(value="MI", label="Medium of Instruction"),
    SelectChoice(value="UC", label="Undertaking Certificate"),
]
CERTIFICATE_TYPE_LABELS = {
    choice.value: choice.label for choice in CERTIFICATE_TYPE_CHOICES
}
PROOF_DOCUMENT_LABELS = {
    "proof_primary": "Student Fee Receipt",
    "proof_secondary": "Student Marksheet",
    "proof_tertiary": "Bonafide Certificate",
    "passport_photo": "Passport Photo",
}
REQUIRED_PROOF_TYPES = {
    certificate_type: ("proof_primary",)
    for certificate_type in CERTIFICATE_TYPE_LABELS
}
REQUIRED_PROOF_TYPES["BP"] = (
    "proof_primary",
    "proof_secondary",
    "proof_tertiary",
)


def _strip_optional(value):
    return value.strip() if value else value


class CertificateRequestForm(FlaskForm):
    certificate_type = SelectField(
        "Certificate type",
        choices=CERTIFICATE_TYPE_CHOICES,
        validators=[DataRequired()],
    )
    purpose = StringField(
        "Purpose",
        filters=[_strip_optional],
        validators=[Optional(), Length(max=200)],
    )
    academic_year = StringField(
        "Academic year",
        filters=[_strip_optional],
        validators=[Optional(), Length(max=20)],
    )
    roll_no = StringField("Roll No", filters=[_strip_optional], validators=[Optional(), Length(max=50)])
    class_stream = StringField("Class / Stream", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    division = StringField("Division", filters=[_strip_optional], validators=[Optional(), Length(max=20)])
    date_of_birth = DateField("Date of Birth", validators=[Optional()])
    last_attended_class = StringField("Last Attended Class", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    reason_for_leaving = TextAreaField("Reason for Leaving", filters=[_strip_optional], validators=[Optional(), Length(max=400)])
    academic_years_attended = StringField("Academic Years Attended", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    stream = StringField("Stream", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    address = TextAreaField("Residential Address", filters=[_strip_optional], validators=[Optional(), Length(max=500)])
    boarding_stop = StringField("Boarding Stop", filters=[_strip_optional], validators=[Optional(), Length(max=200)])
    destination = StringField("Destination", default="Fergusson College", filters=[_strip_optional], validators=[Optional(), Length(max=200)])
    age = StringField("Age", filters=[_strip_optional], validators=[Optional(), Length(max=3)])
    receipt_number = StringField("Receipt Number", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    amount_paid = StringField("Amount Paid", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    exam_seat_no = StringField("Exam Seat No", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    proof_primary = FileField("Student Fee Receipt (required)")
    proof_secondary = FileField("Student Marksheet (PMPML Bus Pass only)")
    proof_tertiary = FileField("Bonafide Certificate (PMPML Bus Pass only)")
    passport_photo = FileField("Optional passport photo")
    remarks = TextAreaField(
        "Additional remarks (optional)",
        filters=[_strip_optional],
        validators=[Length(max=400)],
    )
    submit = SubmitField("Submit certificate request")


class StudentProfileForm(FlaskForm):
    full_name = StringField("Full Name", filters=[_strip_optional], validators=[DataRequired(), Length(max=255)])
    roll_no = StringField("Roll No", filters=[_strip_optional], validators=[Optional(), Length(max=50)])
    class_stream = StringField("Class / Stream", filters=[_strip_optional], validators=[Optional(), Length(max=100)])
    division = StringField("Division", filters=[_strip_optional], validators=[Optional(), Length(max=20)])
    date_of_birth = DateField("Date of Birth", validators=[Optional()])
    phone = StringField("Phone", filters=[_strip_optional], validators=[Optional(), Length(max=30)])
    residential_address = TextAreaField("Residential Address", filters=[_strip_optional], validators=[Optional(), Length(max=500)])
    enrollment_no = StringField("Enrollment No.", filters=[_strip_optional], validators=[Optional(), Length(max=50)])
    academic_year = StringField("Academic Year", filters=[_strip_optional], validators=[Optional(), Length(max=20)])
    submit = SubmitField("Save profile")
