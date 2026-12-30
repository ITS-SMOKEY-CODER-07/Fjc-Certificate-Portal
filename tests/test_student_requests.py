import re
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from werkzeug.security import generate_password_hash

from app import create_app, db
from app.models import Application, ApplicationDocument, AuditLog, Student, User


class TestConfig:
    SECRET_KEY = "test-only-secret"
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False


class StudentRequestTests(unittest.TestCase):
    def setUp(self):
        self.upload_folder = tempfile.TemporaryDirectory()
        config_class = type(
            "StudentRequestTestConfig",
            (TestConfig,),
            {"APPLICATION_UPLOADS_FOLDER": self.upload_folder.name},
        )
        self.app = create_app(config_class)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.student_user = User(
            email="student@test.local",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        self.other_user = User(
            email="other@test.local",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        self.faculty_user = User(
            email="faculty@test.local",
            password_hash=generate_password_hash("test-password"),
            role="faculty",
        )
        db.session.add_all(
            [self.student_user, self.other_user, self.faculty_user]
        )
        db.session.flush()
        self.student = Student(
            user_id=self.student_user.id,
            enrollment_no="STUDENT-001",
            full_name="Test Student",
            course_class="11th Science",
            academic_year="2026-27",
        )
        self.other_student = Student(
            user_id=self.other_user.id,
            enrollment_no="STUDENT-002",
            full_name="Other Student",
            course_class="12th Science",
            academic_year="2025-26",
        )
        db.session.add_all([self.student, self.other_student])
        db.session.commit()
        self.client = self.app.test_client()
        self.client.post(
            "/login",
            data={"email": "student@test.local", "password": "test-password"},
        )

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
        self.upload_folder.cleanup()

    def create_application(self, student_id, status="Pending", purpose="Higher Studies"):
        application = Application(
            student_id=student_id,
            certificate_type="TC",
            form_data={
                "purpose": purpose,
                "academic_year": "2026-27",
                "remarks": "",
            },
            status=status,
        )
        db.session.add(application)
        db.session.commit()
        return application

    def test_request_binds_student_status_and_json_data_on_server(self):
        form_page = self.client.get("/student/request")
        self.assertIn(b'value="2026-27"', form_page.data)
        self.assertIn(b"flatpickr@4.6.13", form_page.data)
        self.assertIn(b"Valid range: 2005", form_page.data)

        response = self.client.post(
            "/student/request",
            data={
                "certificate_type": "TC",
                "purpose": "Higher Studies",
                "academic_year": "2026-27",
                "roll_no": "STUDENT-001",
                "date_of_birth": "2008-01-15",
                "last_attended_class": "12th Science",
                "reason_for_leaving": "Higher studies",
                "remarks": "Please process soon.",
                "proof_primary": (BytesIO(b"%PDF-1.4\nfee receipt"), "receipt.pdf"),
                "student_id": self.other_student.id,
                "status": "Approved",
            },
        )

        self.assertEqual(response.status_code, 302)
        application = db.session.scalar(
            select(Application).where(Application.student_id == self.student.id)
        )
        self.assertEqual(application.status, "Pending")
        self.assertEqual(application.student_id, self.student.id)
        self.assertEqual(application.form_data["purpose"], "Higher Studies")
        self.assertEqual(application.form_data["academic_year"], "2026-27")
        self.assertEqual(application.form_data["remarks"], "Please process soon.")
        self.assertEqual(application.form_data["roll_no"], "STUDENT-001")
        event = db.session.scalar(
            select(AuditLog).where(AuditLog.action == "APPLICATION_SUBMITTED")
        )
        self.assertIsNotNone(event)
        self.assertEqual(event.target_id, str(application.id))
        self.assertEqual(event.target_type, "application")

    def test_request_rejects_date_of_birth_outside_allowed_range(self):
        response = self.client.post(
            "/student/request",
            data={
                "certificate_type": "TC",
                "roll_no": "STUDENT-001",
                "date_of_birth": "2004-12-31",
                "last_attended_class": "12th Science",
                "reason_for_leaving": "Higher studies",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Date of Birth must be between 2005 and 2010.",
            response.data,
        )
        self.assertEqual(
            db.session.scalar(select(db.func.count()).select_from(Application)),
            0,
        )

    def test_fee_receipt_is_required_and_bus_pass_requires_both_additional_proofs(self):
        tc_data = {
            "certificate_type": "TC",
            "roll_no": "STUDENT-001",
            "date_of_birth": "2008-01-15",
            "last_attended_class": "12th Science",
            "reason_for_leaving": "Higher studies",
        }
        missing_receipt = self.client.post("/student/request", data=tc_data)
        self.assertEqual(missing_receipt.status_code, 200)
        self.assertIn(b"Student Fee Receipt is required", missing_receipt.data)
        self.assertEqual(
            db.session.scalar(select(db.func.count()).select_from(Application)),
            0,
        )

        bp_data = {
            "certificate_type": "BP",
            "address": "Pune",
            "boarding_stop": "Deccan",
            "destination": "College",
            "age": "17",
            "proof_primary": (BytesIO(b"%PDF-1.4\nfee"), "fee.pdf"),
            "proof_secondary": (BytesIO(b"%PDF-1.4\nmarksheet"), "marksheet.pdf"),
        }
        missing_bus_pass_proof = self.client.post("/student/request", data=bp_data)
        self.assertEqual(missing_bus_pass_proof.status_code, 200)
        self.assertIn(b"Bonafide Certificate is required", missing_bus_pass_proof.data)
        self.assertEqual(
            db.session.scalar(select(db.func.count()).select_from(Application)),
            0,
        )

        complete_bp_data = {
            **{
                key: value
                for key, value in bp_data.items()
                if key not in {"proof_primary", "proof_secondary"}
            },
            "proof_primary": (BytesIO(b"%PDF-1.4\nfee"), "fee.pdf"),
            "proof_secondary": (BytesIO(b"%PDF-1.4\nmarksheet"), "marksheet.pdf"),
            "proof_tertiary": (BytesIO(b"%PDF-1.4\nbonafide"), "bonafide.pdf"),
        }
        submitted = self.client.post("/student/request", data=complete_bp_data)
        self.assertEqual(submitted.status_code, 302)
        application = db.session.scalar(
            select(Application).where(Application.certificate_type == "BP")
        )
        self.assertEqual(
            set(
                db.session.scalars(
                    select(ApplicationDocument.doc_type).where(
                        ApplicationDocument.application_id == application.id
                    )
                ).all()
            ),
            {"proof_primary", "proof_secondary", "proof_tertiary"},
        )

    def test_tc_request_accepts_and_saves_optional_passport_photo(self):
        photo = BytesIO()
        Image.new("RGB", (120, 160), color="maroon").save(photo, format="PNG")
        photo.seek(0)

        response = self.client.post(
            "/student/request",
            data={
                "certificate_type": "TC",
                "roll_no": "STUDENT-001",
                "date_of_birth": "2008-01-15",
                "last_attended_class": "12th Science",
                "reason_for_leaving": "Higher studies",
                "proof_primary": (BytesIO(b"%PDF-1.4\nfee receipt"), "receipt.pdf"),
                "passport_photo": (photo, "student.png"),
            },
        )

        self.assertEqual(response.status_code, 302)
        application = db.session.scalar(
            select(Application).where(
                Application.student_id == self.student.id,
                Application.certificate_type == "TC",
            )
        )
        document = db.session.scalar(
            select(ApplicationDocument).where(
                ApplicationDocument.application_id == application.id,
                ApplicationDocument.doc_type == "passport_photo",
            )
        )
        self.assertIsNotNone(document)
        self.assertTrue(
            Path(self.upload_folder.name, document.stored_filename).is_file()
        )

    def test_dashboard_counts_only_the_logged_in_students_requests(self):
        self.create_application(self.student.id, "Pending", "Account")
        self.create_application(self.student.id, "Approved", "Scholarship")
        self.create_application(self.student.id, "Rejected", "Study")
        self.create_application(self.other_student.id, "Pending", "Private request")

        response = self.client.get("/student/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Private request", response.data)
        self.assertEqual(
            re.findall(rb'class="stat-value">(\d+)</strong>', response.data),
            [b"3", b"1", b"1", b"1"],
        )

    def test_student_cannot_view_another_students_application(self):
        application = self.create_application(
            self.other_student.id,
            purpose="Private request",
        )

        response = self.client.get(f"/student/applications/{application.id}")

        self.assertEqual(response.status_code, 403)
        event = db.session.scalar(
            select(AuditLog).where(
                AuditLog.action == "APPLICATION_ACCESS_DENIED"
            )
        )
        self.assertIsNotNone(event)
        self.assertEqual(event.outcome, "denied")

        self.client.post("/logout")
        self.client.post(
            "/login",
            data={"email": "faculty@test.local", "password": "test-password"},
        )
        staff_response = self.client.get(f"/student/applications/{application.id}")
        self.assertEqual(staff_response.status_code, 403)
        self.assertEqual(
            db.session.scalar(
                select(db.func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "APPLICATION_ACCESS_DENIED")
            ),
            2,
        )

    def test_invalid_certificate_type_is_not_saved(self):
        response = self.client.post(
            "/student/request",
            data={
                "certificate_type": "ADMIN",
                "purpose": "Higher Studies",
                "academic_year": "2026-27",
                "remarks": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Not a valid choice", response.data)
        self.assertEqual(db.session.scalar(select(db.func.count()).select_from(Application)), 0)


if __name__ == "__main__":
    unittest.main()
