from flask_wtf import FlaskForm
from wtforms.fields.choices import SelectChoice
from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length


CERTIFICATE_TYPE_CHOICES = [
    SelectChoice(value="BC", label="Bonafide Certificate"),
    SelectChoice(value="TC", label="Transfer Certificate"),
    SelectChoice(value="LC", label="Leaving Certificate"),
    SelectChoice(value="CC", label="Character Certificate"),
    SelectChoice(value="SV", label="Scholarship Verification"),
]
CERTIFICATE_TYPE_LABELS = {
    choice.value: choice.label for choice in CERTIFICATE_TYPE_CHOICES
}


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
        validators=[DataRequired(), Length(min=5, max=200)],
    )
    academic_year = StringField(
        "Academic year",
        filters=[_strip_optional],
        validators=[DataRequired(), Length(max=20)],
    )
    remarks = TextAreaField(
        "Additional remarks (optional)",
        filters=[_strip_optional],
        validators=[Length(max=400)],
    )
    submit = SubmitField("Submit certificate request")
