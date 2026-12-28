import re
import tempfile
import unittest
from datetime import date

from sqlalchemy import select
from werkzeug.security import generate_password_hash

from app import create_app, db
from app.models import Application, AuditLog, Certificate, Student, User


class TestConfig:
    SECRET_KEY = "test-only-secret"
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False


class StaffReviewTests(unittest.TestCase):
    def setUp(self):
        self.generated_folder = tempfile.TemporaryDirectory()
        config_class = type(
            "StaffTestConfig",
            (TestConfig,),
            {"GENERATED_CERTIFICATES_FOLDER": self.generated_folder.name},
        )
        self.app = create_app(config_class)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.student_user = User(
            email="student@review.test",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        self.faculty_user = User(
            email="faculty@review.test",
            password_hash=generate_password_hash("test-password"),
            role="faculty",
        )
        self.admin_user = User(
            email="admin@review.test",
            password_hash=generate_password_hash("test-password"),
            role="admin",
        )
        db.session.add_all([self.student_user, self.faculty_user, self.admin_user])
        db.session.flush()

        self.student = Student(
            user_id=self.student_user.id,
            enrollment_no="REVIEW-001",
            full_name="Review Test Student",
            course_class="11th Science",
            academic_year="2026-27",
        )
        db.session.add(self.student)
        db.session.flush()
        self.applications = []
        for index, status in enumerate(
            ("Pending", "Under Review", "Approved", "Rejected"), start=1
        ):
            application = Application(
                student_id=self.student.id,
                certificate_type="TC",
                form_data={
                    "purpose": f"Purpose {index}",
                    "academic_year": "2026-27",
                    "remarks": f"Remark {index}",
                },
                status=status,
            )
            db.session.add(application)
            self.applications.append(application)
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()
        self.generated_folder.cleanup()

    def login(self, email):
        return self.client.post(
            "/login",
            data={"email": email, "password": "test-password"},
        )

    def test_faculty_queue_counts_and_status_filters_use_live_applications(self):
        self.login("faculty@review.test")

        pending = self.client.get("/faculty/dashboard")
        self.assertEqual(pending.status_code, 200)
        self.assertIn(b"Pending Requests", pending.data)
        self.assertIn(b"Review Test Student", pending.data)
        self.assertNotIn(b"Purpose 2", pending.data)

        all_requests = self.client.get("/faculty/dashboard?status=All")
        self.assertEqual(
            len(re.findall(rb'<td class="fw-semibold">#\d+</td>', all_requests.data)),
            4,
        )
        self.assertEqual(
            self.client.get("/faculty/dashboard?status=Under%20Review").status_code,
            400,
        )

    def test_review_details_and_approve_update_audit_fields(self):
        application = self.applications[0]
        self.login("faculty@review.test")

        detail = self.client.get(f"/faculty/applications/{application.id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Review Test Student", detail.data)
        self.assertIn(b"Purpose 1", detail.data)

        response = self.client.post(
            f"/faculty/applications/{application.id}/approve",
            data={"review_note": "Documents verified.", "documents_verified": "y"},
        )

        self.assertEqual(response.status_code, 302)
        db.session.refresh(application)
        self.assertEqual(application.status, "Active")
        self.assertEqual(application.reviewed_by, self.faculty_user.id)
        self.assertEqual(application.review_note, "Documents verified.")
        certificate = db.session.scalar(
            select(Certificate).where(Certificate.application_id == application.id)
        )
        self.assertIsNotNone(certificate)
        self.assertRegex(certificate.certificate_id, r"^FJC/\d{4}/TC/\d{4}$")
        self.assertEqual(
            db.session.scalar(
                select(AuditLog.action).where(
                    AuditLog.action == "APPLICATION_APPROVED"
                )
            ),
            "APPLICATION_APPROVED",
        )
        self.assertEqual(
            db.session.scalar(
                select(AuditLog.action).where(
                    AuditLog.action == "CERTIFICATE_ISSUED"
                )
            ),
            "CERTIFICATE_ISSUED",
        )

    def test_rejection_requires_a_reason_and_does_not_change_status_when_blank(self):
        application = self.applications[0]
        self.login("faculty@review.test")
        endpoint = f"/faculty/applications/{application.id}/reject"

        blank_response = self.client.post(endpoint, data={"review_note": "  "})
        self.assertEqual(blank_response.status_code, 302)
        db.session.refresh(application)
        self.assertEqual(application.status, "Pending")
        self.assertIsNone(application.reviewed_by)

        response = self.client.post(
            endpoint,
            data={"review_note": "Enrollment details do not match."},
        )
        self.assertEqual(response.status_code, 302)
        db.session.refresh(application)
        self.assertEqual(application.status, "Rejected")
        self.assertEqual(application.reviewed_by, self.faculty_user.id)
        self.assertEqual(application.review_note, "Enrollment details do not match.")
        rejected_event = db.session.scalar(
            select(AuditLog).where(
                AuditLog.action == "APPLICATION_REJECTED"
            )
        )
        self.assertIsNotNone(rejected_event)
        self.assertEqual(rejected_event.user_id, self.faculty_user.id)

    def test_admin_dashboard_is_admin_only_and_links_to_live_review_queue(self):
        self.login("admin@review.test")
        response = self.client.get("/admin/dashboard")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Total Students", response.data)
        self.assertIn(b"Total Applications", response.data)
        self.assertIn(b"Review Test Student", response.data)
        self.assertIn(b"/faculty/applications/1", response.data)

        self.client.post("/logout")
        self.login("faculty@review.test")
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/certificates").status_code, 403)
        self.assertEqual(self.client.get("/admin/audit-logs").status_code, 403)

    def test_admin_can_review_through_faculty_routes(self):
        application = self.applications[0]
        self.login("admin@review.test")

        response = self.client.post(
            f"/faculty/applications/{application.id}/approve",
            data={"review_note": "", "documents_verified": "y"},
        )

        self.assertEqual(response.status_code, 302)
        db.session.refresh(application)
        self.assertEqual(application.status, "Active")
        self.assertEqual(application.reviewed_by, self.admin_user.id)

    def test_admin_pending_queue_includes_all_students_and_all_actionable_requests(self):
        other_user = User(
            email="other-student@review.test",
            password_hash=generate_password_hash("test-password"),
            role="student",
        )
        db.session.add(other_user)
        db.session.flush()
        other_student = Student(
            user_id=other_user.id,
            enrollment_no="REVIEW-OTHER",
            full_name="Other Review Student",
            course_class="12th Commerce",
            academic_year="2026-27",
        )
        db.session.add(other_student)
        db.session.flush()
        for index in range(12):
            db.session.add(
                Application(
                    student_id=other_student.id if index % 2 else self.student.id,
                    certificate_type="UC",
                    form_data={"purpose": f"Pending purpose {index}"},
                    status="Pending" if index % 2 else "NEEDS_CORRECTION",
                )
            )
        db.session.commit()
        self.login("admin@review.test")

        dashboard = self.client.get("/admin/dashboard")
        queue = self.client.get("/admin/applications/pending")

        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Other Review Student", dashboard.data)
        self.assertIn(b"/admin/applications/pending", dashboard.data)
        self.assertEqual(queue.status_code, 200)
        self.assertIn(b"Other Review Student", queue.data)
        self.assertEqual(
            len(re.findall(rb'<td class="fw-semibold">#\d+</td>', queue.data)),
            13,
        )
        self.assertEqual(queue.data.count(b'href="/faculty/applications/'), 13)

    def test_admin_certificate_registry_revocation_and_audit_logs(self):
        certificate = Certificate(
            application_id=self.applications[0].id,
            certificate_id="FJC/2026/TC/0099",
            status="Active",
            issue_date=date(2026, 12, 1),
            pdf_path=None,
            issued_by=self.admin_user.id,
        )
        db.session.add(certificate)
        db.session.commit()
        self.login("admin@review.test")

        registry = self.client.get("/admin/certificates?q=0099")
        self.assertEqual(registry.status_code, 200)
        self.assertIn(b"FJC/2026/TC/0099", registry.data)
        self.assertIn(b"Review Test Student", registry.data)
        self.assertIn(b"Reason required", registry.data)

        endpoint = f"/admin/certificates/{certificate.id}/revoke"
        blank_reason = self.client.post(endpoint, data={"reason": "  "})
        self.assertEqual(blank_reason.status_code, 302)
        db.session.refresh(certificate)
        self.assertEqual(certificate.status, "Active")

        revoked = self.client.post(
            endpoint,
            data={"reason": "Issued in error."},
        )
        self.assertEqual(revoked.status_code, 302)
        db.session.refresh(certificate)
        self.assertEqual(certificate.status, "Revoked")
        self.assertEqual(
            db.session.scalar(
                select(AuditLog.action).where(
                    AuditLog.action == "CERTIFICATE_REVOKED"
                )
            ),
            "CERTIFICATE_REVOKED",
        )

        verification = self.client.post(
            "/verify",
            data={"certificate_id": certificate.certificate_id},
        )
        self.assertIn(b"REVOKED", verification.data)
        self.assertIn(b"is-revoked", verification.data)

        audit_page = self.client.get("/admin/audit-logs")
        self.assertEqual(audit_page.status_code, 200)
        self.assertIn(b"CERTIFICATE_REVOKED", audit_page.data)
        self.assertIn(b"admin@review.test", audit_page.data)


if __name__ == "__main__":
    unittest.main()
