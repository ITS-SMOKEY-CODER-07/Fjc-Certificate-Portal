from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, EqualTo, Length, Regexp


EMAIL_VALIDATOR = Regexp(
    r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    message="Enter a valid email address.",
)


class RegisterForm(FlaskForm):
    full_name = StringField(
        "Full name",
        validators=[DataRequired(), Length(max=255)],
    )
    enrollment_no = StringField(
        "Enrollment number",
        validators=[DataRequired(), Length(max=50)],
    )
    course_class = StringField(
        "Course / class",
        validators=[DataRequired(), Length(max=100)],
    )
    academic_year = StringField(
        "Academic year",
        validators=[
            DataRequired(),
            Regexp(r"^\d{4}-\d{2}$", message="Use the format 2026-27."),
            Length(max=20),
        ],
    )
    email = StringField(
        "Email",
        validators=[DataRequired(), Length(max=255), EMAIL_VALIDATOR],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=8, max=128)],
    )
    confirm_password = PasswordField(
        "Confirm password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Create student account")


class LoginForm(FlaskForm):
    email = StringField(
        "Email",
        validators=[DataRequired(), Length(max=255), EMAIL_VALIDATOR],
    )
    password = PasswordField("Password", validators=[DataRequired()])
    remember_me = BooleanField("Remember me")
    submit = SubmitField("Log in")
