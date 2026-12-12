import secrets
from datetime import date, datetime, timedelta

from app import create_app
from app.extensions import db
from app.models import (Challan, Course, Exam, Question, Registration,
                        RegistrationWindow, User)

app = create_app()
STUDENT_PW = "student123"
ADMIN_PW = "admin123"

MCQS = [
    ("Which keyword defines a function in Python?", "func", "def", "function", "fun", "b"),
    ("What is the output of print(2 ** 3)?", "6", "5", "8", "9", "c"),
    ("Which data type is immutable?", "list", "dict", "set", "tuple", "d"),
    ("What does len('abc') return?", "2", "3", "4", "abc", "b"),
    ("Which symbol starts a comment in Python?", "//", "#", "--", "/*", "b"),
    ("What is the type of 3.14?", "int", "str", "float", "bool", "c"),
    ("Which loop is used to iterate over a list?", "for", "repeat", "loop", "do", "a"),
    ("What does 'break' do inside a loop?", "Skips one iteration", "Exits the loop",
     "Restarts the loop", "Pauses the program", "b"),
    ("Which function converts a string to int?", "str()", "float()", "int()", "chr()", "c"),
    ("What is the result of 7 // 2?", "3.5", "3", "4", "2", "b"),
]


def make_user(name, roll, email, role, pw, defaulter=False):
    u = User(name=name, roll_number=roll, email=email, role=role, semester=3,
             is_defaulter=defaulter)
    u.set_password(pw)
    return u


def seed():
    db.drop_all()
    db.create_all()
    now = datetime.now()

    teacher = make_user("Dr. Ahmed Khan", None, "teacher@uni.edu", "teacher", STUDENT_PW)
    admin = make_user("Admin Office", None, "admin@uni.edu", "admin", ADMIN_PW)
    db.session.add_all([admin, teacher])
    db.session.flush()

    names = ["Ali Raza", "Hina Shah", "Usman Tariq", "Sana Malik", "Bilal Ahmed",
             "Ayesha Noor", "Hamza Yousaf", "Zainab Fatima", "Omar Farooq", "Maryam Iqbal"]
    students = [make_user(n, f"ABB-2026-{i:03d}", f"student{i:02d}@uni.edu", "student",
                          STUDENT_PW, defaulter=(i == 3))
                for i, n in enumerate(names, 1)]
    db.session.add_all(students)
    db.session.flush()

    course_rows = [
        ("CS101", "Introduction to Programming", 3, 60),
        ("CS102", "Data Structures", 3, 40),
        ("CS201", "Database Systems", 3, 3),       # very few seats
        ("CS202", "Web Engineering", 3, 4),        # very few seats
        ("MT101", "Calculus", 3, 50),
        ("MT102", "Linear Algebra", 3, 45),
        ("EN101", "English Composition", 2, 80),
        ("CS301", "Operating Systems", 3, 45),
    ]
    courses = {}
    for code, title, cr, seats in course_rows:
        c = Course(code=code, title=title, credit_hours=cr, semester=3, total_seats=seats,
                   enrolled_count=0, teacher_id=teacher.id)
        db.session.add(c)
        courses[code] = c
    db.session.flush()

    # Challans: students 1,2,3 unpaid (3 = defaulter); baaki paid
    for i, s in enumerate(students, 1):
        paid = i not in (1, 2, 3)
        db.session.add(Challan(
            challan_number=f"CH-2026-{i:04d}", student_id=s.id, amount=45000,
            due_date=date(2026, 12, 31),
            status="paid" if paid else "generated",
            verification_code=secrets.token_hex(4).upper() if paid else None,
            paid_at=datetime(2026, 12, 1, 10, 0) if paid else None,
        ))

    # Demo registrations (students 4..10 paid hain)
    plan = {
        "CS101": range(4, 11), "CS102": range(4, 11),
        "MT101": range(4, 11), "EN101": range(4, 11),
        "CS201": [4, 5, 6],   # CS201 (3 seats) full
        "CS202": [7, 8],
    }
    for code, nums in plan.items():
        for n in nums:
            db.session.add(Registration(student_id=students[n - 1].id,
                                        course_id=courses[code].id, status="registered",
                                        created_at=now - timedelta(minutes=30)))
            courses[code].enrolled_count += 1

    # Registration window OPEN. Slots: 1-4 abhi, 5-8 ~4 min baad, 9-10 ~9 min baad
    db.session.add(RegistrationWindow(semester=3, is_open=True,
                                      start_time=now - timedelta(minutes=1),
                                      end_time=now + timedelta(days=7)))

    # Date sheet: deliberate clash (CS101 aur CS102 same room, same time)
    d1 = datetime(2026, 12, 20, 9, 0)
    sheet = [
        ("CS101", "Midterm - Intro Programming", "midterm", d1, 90, "Hall-A"),
        ("CS102", "Midterm - Data Structures", "midterm", d1, 90, "Hall-A"),
        ("MT101", "Midterm - Calculus", "midterm", datetime(2026, 12, 20, 11, 0), 90, "Hall-B"),
        ("CS201", "Midterm - Database", "midterm", datetime(2026, 12, 21, 9, 0), 90, "Lab-1"),
        ("CS202", "Midterm - Web Engineering", "midterm", datetime(2026, 12, 21, 11, 0), 90, "Lab-2"),
        ("EN101", "Final - English", "final", datetime(2026, 12, 22, 9, 0), 120, "Hall-C"),
    ]
    for code, title, typ, starts, dur, room in sheet:
        db.session.add(Exam(course_id=courses[code].id, title=title, type=typ, starts_at=starts,
                            duration_minutes=dur, room=room, total_marks=100,
                            is_online=False, is_datesheet_published=False))

    # Ready-made online MCQ exam (10 questions, short window)
    quiz = Exam(course_id=courses["CS101"].id, title="Online Quiz 1 - Programming Basics",
                type="midterm", starts_at=now, duration_minutes=15, room="Online",
                total_marks=10, is_online=True, opens_at=now - timedelta(minutes=5),
                closes_at=now + timedelta(days=3), is_datesheet_published=True)
    db.session.add(quiz)
    db.session.flush()
    for text, a, b, c, d, correct in MCQS:
        db.session.add(Question(exam_id=quiz.id, text=text, option_a=a, option_b=b,
                                option_c=c, option_d=d, correct_option=correct, marks=1))

    db.session.commit()
    print("Seed complete.")
    print("Students: ABB-2026-001 se 010 | password: student123")
    print("  001,002 = unpaid challan | 003 = defaulter | 004-010 = paid + registered")
    print("Admin: admin@uni.edu / admin123")
    print("Teacher: teacher@uni.edu / student123")


if __name__ == "__main__":
    with app.app_context():
        seed()
