from datetime import date, datetime

from flask_login import UserMixin
from sqlalchemy import CheckConstraint

from app import db


class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('student', 'faculty', 'admin')",
            name="check_user_role",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    full_name = db.Column(db.String(255), nullable=True)
    roll_no = db.Column(db.String(50), nullable=True)
    class_stream = db.Column(db.String(100), nullable=True)
    division = db.Column(db.String(20), nullable=True)
    date_of_birth = db.Column(db.Date, nullable=True)
    phone = db.Column(db.String(30), nullable=True)
    residential_address = db.Column(db.Text, nullable=True)
    student = db.relationship("Student", back_populates="user", uselist=False)
