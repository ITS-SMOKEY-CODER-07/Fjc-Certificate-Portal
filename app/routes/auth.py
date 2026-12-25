from flask import Blueprint, flash, redirect, render_template, url_for
from flask_login import current_user, login_user, logout_user
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app import db
from app.forms.auth_forms import LoginForm, RegisterForm
from app.models import Student, User

auth = Blueprint("auth", __name__)


def dashboard_url(role):
    endpoints = {
        "student": "student.dashboard",
        "faculty": "faculty.dashboard",
        "admin": "admin.dashboard",
    }
    endpoint = endpoints.get(role)
    return url_for(endpoint) if endpoint else url_for("home")


@auth.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(dashboard_url(current_user.role))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        enrollment_no = form.enrollment_no.data.strip()

        existing_email = db.session.scalar(
            select(User.id).where(func.lower(User.email) == email)
        )
        if existing_email is not None:
            form.email.errors.append("An account with this email already exists.")
            return render_template("auth/register.html", form=form)

        existing_enrollment = db.session.scalar(
            select(Student.id).where(Student.enrollment_no == enrollment_no)
        )
        if existing_enrollment is not None:
            form.enrollment_no.errors.append(
                "This enrollment number is already registered."
            )
            return render_template("auth/register.html", form=form)

        user = User(
            email=email,
            password_hash=generate_password_hash(form.password.data),
            role="student",
        )
        try:
            db.session.add(user)
            db.session.flush()
            db.session.add(
                Student(
                    user_id=user.id,
                    enrollment_no=enrollment_no,
                    full_name=form.full_name.data.strip(),
                    course_class=form.course_class.data.strip(),
                    academic_year=form.academic_year.data.strip(),
                )
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash(
                "That email or enrollment number is already registered. Please check the details and try again.",
                "danger",
            )
            return render_template("auth/register.html", form=form)

        flash("Your student account has been created. You can now log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form)


@auth.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(dashboard_url(current_user.role))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = db.session.scalar(
            select(User).where(func.lower(User.email) == email)
        )
        if user is None or not check_password_hash(user.password_hash, form.password.data):
            flash("Invalid email or password.", "danger")
        elif not login_user(user, remember=form.remember_me.data):
            flash("This account is inactive. Please contact an administrator.", "warning")
        else:
            flash("You are now logged in.", "success")
            return redirect(dashboard_url(user.role))

    return render_template("auth/login.html", form=form)


@auth.post("/logout")
def logout():
    if current_user.is_authenticated:
        logout_user()
        flash("You have been logged out.", "info")
    return redirect(url_for("home"))
