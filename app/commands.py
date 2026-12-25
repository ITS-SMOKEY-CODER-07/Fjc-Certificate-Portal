import click
from werkzeug.security import generate_password_hash

from app import db
from app.models import Student, User


def register_commands(app):
    @app.cli.command("seed-demo")
    def seed_demo():
        """Create synthetic accounts for local competition testing."""
        demo_accounts = (
            {
                "email": "student@demo.fjc",
                "password": "Student@123",
                "role": "student",
                "student": {
                    "enrollment_no": "DEMO-STUDENT-001",
                    "full_name": "Demo Student",
                    "course_class": "11th Science",
                    "academic_year": "2026-27",
                },
            },
            {
                "email": "faculty@demo.fjc",
                "password": "Faculty@123",
                "role": "faculty",
            },
            {
                "email": "admin@demo.fjc",
                "password": "Admin@123",
                "role": "admin",
            },
        )

        created = 0
        with db.session.begin():
            for account in demo_accounts:
                user = User.query.filter_by(email=account["email"]).one_or_none()
                if user is None:
                    user = User(
                        email=account["email"],
                        password_hash=generate_password_hash(account["password"]),
                        role=account["role"],
                    )
                    db.session.add(user)
                    db.session.flush()
                    created += 1
                elif user.role != account["role"]:
                    raise click.ClickException(
                        f"{account['email']} already exists with a different role."
                    )

                student_data = account.get("student")
                if student_data and Student.query.filter_by(user_id=user.id).first() is None:
                    enrollment = Student.query.filter_by(
                        enrollment_no=student_data["enrollment_no"]
                    ).first()
                    if enrollment is not None:
                        raise click.ClickException(
                            f"Demo enrollment number {student_data['enrollment_no']} is already in use."
                        )
                    db.session.add(Student(user_id=user.id, **student_data))

        click.echo(
            f"Demo accounts are ready. Created {created} account(s); existing accounts were left unchanged."
        )
