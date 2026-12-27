import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select
from werkzeug.security import generate_password_hash

from app import create_app, db
from app.models import Application, AuditLog, Certificate, Student, User
from app.services.certificate_service import (
    generate_certificate_id,
    issue_certificate,
)


class CertificateTestConfig:
    SECRET_KEY = "test-only-secret"
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False


class CertificateIssuanceTests(unittest.TestCase):
    def setUp(self):
        self.generated_folder = tempfile.TemporaryDirectory()
        config_class = type(
            "IsolatedCertificateTestConfig",
            (CertificateTestConfig,),
            {"GENERATED_CERTIFICATES_FOLDER": self.generated_folder.name},
        )
        self.app = create_app(config_class)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.student_user = User(
            email="student@cert.test",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        self.other_user = User(
            email="other@cert.test",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        self.faculty_user = User(
            email="faculty@cert.test",
            password_hash=generate_password_hash("test-password"),
            role="faculty",
        )
        db.session.add_all([self.student_user, self.other_user, self.faculty_user])
        db.session.flush()

        self.student = Student(
            user_id=self.student_user.id,
            enrollment_no="CERT-001",
            full_name="Certificate Test Student",
            course_class="12th Science",
            academic_year="2026-27",
        )
        self.other_student = Student(
            user_id=self.other_user.id,
            enrollment_no="CERT-002",
            full_name="Other Certificate Student",
            course_class="11th Science",
            academic_year="2026-27",
        )
        db.session.add_all([self.student, self.other_student])
        db.session.flush()

        self.application = Application(
            student_id=self.student.id,
            certificate_type="TC",
            form_data={
                "purpose": "Higher studies",
                "academic_year": "2026-27",
                "remarks": "",
            },
            status="Pending",
        )
        db.session.add(self.application)
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
        self.generated_folder.cleanup()

    @staticmethod
    def login(client, email):
        return client.post(
            "/login",
            data={"email": email, "password": "test-password"},
        )

    def test_approval_issues_pdf_and_enforces_download_ownership(self):
        self.login(self.client, "faculty@cert.test")
        response = self.client.post(
            f"/faculty/applications/{self.application.id}/approve",
            data={"review_note": "Verified.", "documents_verified": "y"},
        )
        self.assertEqual(response.status_code, 302)

        db.session.refresh(self.application)
        certificate = db.session.scalar(
            select(Certificate).where(
                Certificate.application_id == self.application.id
            )
        )
        self.assertEqual(self.application.status, "Active")
        self.assertEqual(self.application.reviewed_by, self.faculty_user.id)
        self.assertRegex(certificate.certificate_id, r"^FJC/\d{4}/TC/0001$")

        pdf_path = Path(self.generated_folder.name, certificate.pdf_path).resolve()
        self.assertEqual(pdf_path.parent, Path(self.generated_folder.name).resolve())
        self.assertTrue(pdf_path.is_file())
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-"))

        review_page = self.client.get(
            f"/faculty/applications/{self.application.id}"
        )
        self.assertIn(certificate.certificate_id.encode(), review_page.data)
        self.assertIn(b"Download PDF", review_page.data)
        staff_download = self.client.get(
            f"/certificates/{certificate.id}/download"
        )
        self.assertEqual(staff_download.status_code, 200)
        staff_download.close()
        self.assertEqual(
            self.client.post(
                f"/faculty/applications/{self.application.id}/reject",
                data={"review_note": "Attempt after issuance.", "documents_verified": "y"},
            ).status_code,
            302,
        )
        db.session.refresh(self.application)
        self.assertEqual(self.application.status, "Active")

        self.client.post("/logout")
        self.login(self.client, "student@cert.test")
        student_dashboard = self.client.get("/student/dashboard")
        self.assertIn(certificate.certificate_id.encode(), student_dashboard.data)
        own_download = self.client.get(
            f"/certificates/{certificate.id}/download"
        )
        self.assertEqual(own_download.status_code, 200)
        self.assertTrue(own_download.data.startswith(b"%PDF-"))
        own_download.close()

        self.client.post("/logout")
        self.login(self.client, "other@cert.test")
        forbidden_download = self.client.get(
            f"/certificates/{certificate.id}/download"
        )
        self.assertEqual(
            forbidden_download.status_code,
            403,
        )
        forbidden_download.close()
        denied_event = db.session.scalar(
            select(AuditLog).where(AuditLog.action == "DOWNLOAD_DENIED")
        )
        self.assertIsNotNone(denied_event)
        self.assertEqual(denied_event.outcome, "denied")

    def test_issuance_is_idempotent_and_serial_increments_by_type_and_year(self):
        self.login(self.client, "faculty@cert.test")
        self.client.post(
            f"/faculty/applications/{self.application.id}/approve",
            data={"review_note": "", "documents_verified": "y"},
        )
        first_certificate = db.session.scalar(
            select(Certificate).where(
                Certificate.application_id == self.application.id
            )
        )
        existing = issue_certificate(self.application, self.faculty_user)
        self.assertEqual(existing.id, first_certificate.id)
        self.assertEqual(
            db.session.scalar(select(db.func.count()).select_from(Certificate)),
            1,
        )

        self.assertEqual(
            generate_certificate_id("Transfer Certificate", 2026),
            "FJC/2026/TC/0002",
        )
        self.assertEqual(
            generate_certificate_id("TC", 2027),
            "FJC/2027/TC/0001",
        )

    def test_pdf_failure_rolls_back_approval_and_certificate_record(self):
        self.login(self.client, "faculty@cert.test")
        with patch(
            "app.services.certificate_service.generate_certificate_pdf",
            side_effect=OSError("simulated PDF write failure"),
        ):
            with self.assertRaises(OSError):
                self.client.post(
                    f"/faculty/applications/{self.application.id}/approve",
                    data={"review_note": "", "documents_verified": "y"},
                )

        db.session.refresh(self.application)
        self.assertEqual(self.application.status, "Pending")
        self.assertIsNone(self.application.reviewed_by)
        self.assertEqual(
            db.session.scalar(select(db.func.count()).select_from(Certificate)),
            0,
        )
        self.assertEqual(list(Path(self.generated_folder.name).iterdir()), [])

    def test_pending_application_cannot_be_issued_directly(self):
        with self.assertRaisesRegex(ValueError, "Only approved applications"):
            issue_certificate(self.application, self.faculty_user)
        self.assertEqual(
            db.session.scalar(select(db.func.count()).select_from(Certificate)),
            0,
        )


if __name__ == "__main__":
    unittest.main()
