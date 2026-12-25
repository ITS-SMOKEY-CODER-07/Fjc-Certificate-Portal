from flask_wtf import FlaskForm
from wtforms import TextAreaField
from wtforms.validators import Length


class ReviewNoteForm(FlaskForm):
    review_note = TextAreaField(
        "Review note",
        filters=[lambda value: value.strip() if value else value],
        validators=[Length(max=1000)],
    )
