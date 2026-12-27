from datetime import datetime

from app import db


class Application(db.Model):
    __tablename__ = "applications"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id"),
        nullable=False,
    )
    certificate_type = db.Column(db.String(100), nullable=False)
    form_data = db.Column(db.JSON, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Pending")
    submitted_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    review_note = db.Column(db.Text, nullable=True)
    documents = db.relationship(
        "ApplicationDocument",
        back_populates="application",
        cascade="all, delete-orphan",
    )
