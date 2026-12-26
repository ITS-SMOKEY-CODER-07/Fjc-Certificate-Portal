import unittest
from datetime import date

from werkzeug.security import generate_password_hash

from app import create_app, db
from app.models import Application, Certificate, Student, User


class VerificationTestConfig:
    SECRET_KEY = "test-only-secret"
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False


class PublicVerificationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(VerificationTestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.student_user = User(
            email="private.student@example.test",
            password_hash=generate_password_hash("not-for-public-display"),
            role="student",
        )
        db.session.add(self.student_user)
        db.session.flush()

        self.student = Student(
            user_id=self.student_user.id,
            enrollment_no="PRIVATE-ENROLLMENT-42",
            full_name="Public Test Student",
            course_class="12th Science",
            academic_year="2026-27",
        )
        db.session.add(self.student)
        db.session.flush()

        self.certificates = {}
        for index, status in enumerate(
            ("Active", "Revoked", "Superseded", "Reissued", "Pending"),
            start=1,
        ):
            application = Application(
                student_id=self.student.id,
                certificate_type="Transfer Certificate",
                form_data={
                    "purpose": "PRIVATE-PURPOSE-DETAIL",
                    "academic_year": "2026-27",
                    "remarks": "PRIVATE-REMARK-DETAIL",
                },
                status=status,
                review_note="PRIVATE-REVIEW-NOTE",
            )
            db.session.add(application)
            db.session.flush()

            certificate = Certificate(
                application_id=application.id,
                certificate_id=f"FJC/2026/TC/{index:04d}",
                status=status,
                issue_date=date(2026, 12, 1),
                pdf_path="private-certificate.pdf",
                issued_by=self.student_user.id,
            )
            db.session.add(certificate)
            self.certificates[status] = certificate.certificate_id

        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_public_page_and_navigation_links_are_available(self):
        response = self.client.get("/verify")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Sample Format:", response.data)
        self.assertIn(b"FJC/2026/TC/0001", response.data)

        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(b'href="/verify"', home.data)
        self.assertIn(b"Verify a Certificate", home.data)
        self.assertIn(b"<strong>5</strong>", home.data)

    def test_active_result_shows_only_approved_public_fields(self):
        response = self.client.post(
            "/verify",
            data={"certificate_id": "  fjc/2026/tc/0001  "},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"VALID / ACTIVE", response.data)
        self.assertIn(b"FJC/2026/TC/0001", response.data)
        self.assertIn(b"Transfer Certificate", response.data)
        self.assertIn(b"Public Test Student", response.data)
        self.assertIn(b"12th Science", response.data)
        self.assertIn(b"2026-27", response.data)
        self.assertIn(b"01 December 2026", response.data)
        for private_value in (
            b"private.student@example.test",
            b"PRIVATE-ENROLLMENT-42",
            b"PRIVATE-PURPOSE-DETAIL",
            b"PRIVATE-REMARK-DETAIL",
            b"PRIVATE-REVIEW-NOTE",
            b"not-for-public-display",
            b"Download PDF",
        ):
            self.assertNotIn(private_value, response.data)

    def test_revoked_is_explicitly_invalid_and_superseded_states_are_amber(self):
        revoked = self.client.post(
            "/verify",
            data={"certificate_id": self.certificates["Revoked"]},
        )
        self.assertIn(b"REVOKED", revoked.data)
        self.assertIn(b"not valid", revoked.data)
        self.assertNotIn(b"VALID / ACTIVE", revoked.data)
        self.assertIn(b"Public Test Student", revoked.data)

        for status in ("Superseded", "Reissued"):
            with self.subTest(status=status):
                response = self.client.post(
                    "/verify",
                    data={"certificate_id": self.certificates[status]},
                )
                self.assertIn(b"SUPERSEDED / REISSUED", response.data)
                self.assertNotIn(b"VALID / ACTIVE", response.data)

    def test_missing_and_unrecognized_statuses_are_never_marked_valid(self):
        not_found = self.client.post(
            "/verify",
            data={"certificate_id": " fjc/2026/tc/9999 "},
        )
        self.assertIn(b"NOT FOUND", not_found.data)
        self.assertIn(
            b"No certificate found matching this ID.",
            not_found.data,
        )
        self.assertNotIn(b"Public Test Student", not_found.data)

        unavailable = self.client.post(
            "/verify",
            data={"certificate_id": self.certificates["Pending"]},
        )
        self.assertIn(b"STATUS UNAVAILABLE", unavailable.data)
        self.assertNotIn(b"Public Test Student", unavailable.data)

    def test_get_query_parameter_is_normalized(self):
        response = self.client.get(
            "/verify",
            query_string={"certificate_id": " fjc/2026/tc/0001 "},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"VALID / ACTIVE", response.data)


if __name__ == "__main__":
    unittest.main()
