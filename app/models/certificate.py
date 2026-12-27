from datetime import date

from app import db


class Certificate(db.Model):
    __tablename__ = "certificates"

    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(
        db.Integer,
        db.ForeignKey("applications.id"),
        unique=True,
        nullable=False,
    )
    certificate_id = db.Column(db.String(100), unique=True, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Active")
    issue_date = db.Column(db.Date, nullable=False, default=date.today)
    pdf_path = db.Column(db.String(500), nullable=True)
    fingerprint = db.Column(db.String(64), nullable=True)
    issued_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    valid_until = db.Column(db.Date, nullable=True)
    outward_ref_no = db.Column(db.String(100), nullable=True)
