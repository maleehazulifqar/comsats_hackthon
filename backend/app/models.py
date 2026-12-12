from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    roll_number = db.Column(db.String(20), unique=True, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # student / admin / teacher
    semester = db.Column(db.Integer, default=1)
    department = db.Column(db.String(80), default="Computer Science")
    is_defaulter = db.Column(db.Boolean, default=False)

    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw):
        return check_password_hash(self.password_hash, raw)


class Course(db.Model):
    __tablename__ = "courses"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    credit_hours = db.Column(db.Integer, nullable=False, default=3)
    semester = db.Column(db.Integer, nullable=False, index=True)
    department = db.Column(db.String(80), default="Computer Science")
    total_seats = db.Column(db.Integer, nullable=False)
    # enrolled_count sirf atomic UPDATE se badalta hai (overbooking rokne ke liye)
    enrolled_count = db.Column(db.Integer, nullable=False, default=0)
    teacher_id = db.Column(db.Integer, db.ForeignKey("users.id"))


class Registration(db.Model):
    __tablename__ = "registrations"
    __table_args__ = (db.UniqueConstraint("student_id", "course_id", name="uq_student_course"),)

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="registered")  # registered / waitlisted / dropped
    created_at = db.Column(db.DateTime, default=datetime.now)

    course = db.relationship("Course")


class Challan(db.Model):
    __tablename__ = "challans"

    id = db.Column(db.Integer, primary_key=True)
    challan_number = db.Column(db.String(30), unique=True, nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="generated")  # generated / paid / rejected
    verification_code = db.Column(db.String(20))  # payment ke baad generate hota hai
    paid_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.now)


class RegistrationWindow(db.Model):
    __tablename__ = "registration_windows"

    id = db.Column(db.Integer, primary_key=True)
    semester = db.Column(db.Integer, nullable=False, unique=True)
    start_time = db.Column(db.DateTime)
    end_time = db.Column(db.DateTime)
    is_open = db.Column(db.Boolean, default=False)


class Exam(db.Model):
    __tablename__ = "exams"

    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey("courses.id"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    type = db.Column(db.String(20), nullable=False)  # midterm / final
    starts_at = db.Column(db.DateTime, nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False, default=60)
    room = db.Column(db.String(40), nullable=False)
    total_marks = db.Column(db.Integer, nullable=False, default=0)
    is_online = db.Column(db.Boolean, default=False)
    opens_at = db.Column(db.DateTime)
    closes_at = db.Column(db.DateTime)
    is_datesheet_published = db.Column(db.Boolean, default=False)
    revised = db.Column(db.Boolean, default=False)  # publish ke baad change hua
    is_result_published = db.Column(db.Boolean, default=False)

    course = db.relationship("Course")
    questions = db.relationship(
        "Question", backref="exam", cascade="all, delete-orphan", order_by="Question.id"
    )


class Question(db.Model):
    __tablename__ = "questions"

    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False, index=True)
    text = db.Column(db.String(500), nullable=False)
    option_a = db.Column(db.String(200), nullable=False)
    option_b = db.Column(db.String(200), nullable=False)
    option_c = db.Column(db.String(200), nullable=False)
    option_d = db.Column(db.String(200), nullable=False)
    correct_option = db.Column(db.String(1), nullable=False)  # kabhi browser ko nahi bheja jata
    marks = db.Column(db.Integer, nullable=False, default=1)


class ExamAttempt(db.Model):
    __tablename__ = "exam_attempts"
    __table_args__ = (db.UniqueConstraint("exam_id", "student_id", name="uq_exam_student"),)

    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    started_at = db.Column(db.DateTime, nullable=False)  # server ka time
    submitted_at = db.Column(db.DateTime)
    answers = db.Column(db.JSON, default=dict)
    score = db.Column(db.Integer)
    status = db.Column(db.String(20), default="in progress")  # in progress / submitted / auto-submitted


class Result(db.Model):
    __tablename__ = "results"
    __table_args__ = (db.UniqueConstraint("exam_id", "student_id", name="uq_result"),)

    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    semester = db.Column(db.Integer, nullable=False)
    marks = db.Column(db.Integer, nullable=False)
    total_marks = db.Column(db.Integer, nullable=False)
    grade = db.Column(db.String(3))
    published_at = db.Column(db.DateTime)
