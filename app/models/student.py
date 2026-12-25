from app import db


class Student(db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False,
    )
    enrollment_no = db.Column(db.String(50), unique=True, nullable=False)
    full_name = db.Column(db.String(255), nullable=False)
    course_class = db.Column(db.String(100), nullable=False)
    academic_year = db.Column(db.String(20), nullable=False)
    user = db.relationship("User", back_populates="student")
