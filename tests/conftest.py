import pytest
from werkzeug.security import generate_password_hash

from app import create_app, db
from app.config import Config
from app.models import Application, Student, User


@pytest.fixture
def app(tmp_path):
    config = type(
        "PytestConfig",
        (Config,),
        {
            "SECRET_KEY": "pytest-only-secret",
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "SQLALCHEMY_TRACK_MODIFICATIONS": False,
            "GENERATED_CERTIFICATES_FOLDER": str(tmp_path / "generated_certificates"),
            "PRIVATE_UPLOADS_FOLDER": str(tmp_path / "private_uploads"),
            "APPLICATION_UPLOADS_FOLDER": str(tmp_path / "uploads"),
        },
    )
    flask_app = create_app(config)
    with flask_app.app_context():
        db.create_all()

    yield flask_app

    with flask_app.app_context():
        db.session.remove()
        db.drop_all()
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def portal_data(app):
    with app.app_context():
        student_a_user = User(
            email="student-a@example.test",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        student_b_user = User(
            email="student-b@private.test",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        faculty_user = User(
            email="faculty@example.test",
            password_hash=generate_password_hash("test-password"),
            role="faculty",
        )
        admin_user = User(
            email="admin@example.test",
            password_hash=generate_password_hash("test-password"),
            role="admin",
        )
        db.session.add_all(
            [student_a_user, student_b_user, faculty_user, admin_user]
        )
        db.session.flush()

        student_a = Student(
            user_id=student_a_user.id,
            enrollment_no="PRIVATE-ENROLLMENT-A",
            full_name="Student A",
            course_class="11th Science",
            academic_year="2026-27",
        )
        student_b = Student(
            user_id=student_b_user.id,
            enrollment_no="PRIVATE-ENROLLMENT-B",
            full_name="Student B",
            course_class="12th Science",
            academic_year="2026-27",
        )
        db.session.add_all([student_a, student_b])
        db.session.flush()

        application_a = Application(
            student_id=student_a.id,
            certificate_type="TC",
            form_data={
                "purpose": "Higher studies",
                "academic_year": "2026-27",
                "remarks": "PRIVATE-FORM-REMARK",
            },
            status="Pending",
        )
        application_b = Application(
            student_id=student_b.id,
            certificate_type="TC",
            form_data={
                "purpose": "Higher studies",
                "academic_year": "2026-27",
                "remarks": "PRIVATE-SECOND-FORM-REMARK",
            },
            status="Pending",
            review_note="PRIVATE-INTERNAL-REVIEW-NOTE",
        )
        db.session.add_all([application_a, application_b])
        db.session.commit()

        return {
            "student_a_user_id": student_a_user.id,
            "student_a_email": student_a_user.email,
            "student_b_user_id": student_b_user.id,
            "student_b_email": student_b_user.email,
            "student_b_id": student_b.id,
            "faculty_user_id": faculty_user.id,
            "faculty_email": faculty_user.email,
            "admin_user_id": admin_user.id,
            "admin_email": admin_user.email,
            "application_a_id": application_a.id,
            "application_b_id": application_b.id,
        }
