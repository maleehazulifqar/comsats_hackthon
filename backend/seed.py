"""Repeatable seed. Run:  python -m backend.seed   (also runs automatically on first start)."""
import random
from datetime import timedelta

from . import config, db
from .security import challan_signature, hash_password
from .services import audit, grade_for

STUDENT_PW, ADMIN_PW = "student123", "admin123"

MCQS = [
    ("Which keyword defines a function in Python?", "func", "def", "function", "fun", "b"),
    ("What is the output of print(2 ** 3)?", "6", "5", "8", "9", "c"),
    ("Which data type is immutable?", "list", "dict", "set", "tuple", "d"),
    ("What does len('abc') return?", "2", "3", "4", "abc", "b"),
    ("Which symbol starts a comment in Python?", "//", "#", "--", "/*", "b"),
    ("What is the type of 3.14?", "int", "str", "float", "bool", "c"),
    ("Which loop is used to iterate over a list?", "for", "repeat", "loop", "do", "a"),
    ("What does 'break' do inside a loop?", "Skips one turn", "Exits the loop", "Restarts the loop", "Pauses the program", "b"),
    ("Which function converts a string to an int?", "str()", "float()", "int()", "chr()", "c"),
    ("What is the result of 7 // 2?", "3.5", "3", "4", "2", "b"),
]

NAMES = ["Ali Raza", "Hina Shah", "Usman Tariq", "Sana Malik", "Bilal Ahmed",
         "Ayesha Noor", "Hamza Yousaf", "Zainab Fatima", "Omar Farooq", "Maryam Iqbal"]

CURRENT = [("CS101", "Introduction to Programming", 3, 60), ("CS102", "Data Structures", 3, 40),
           ("CS201", "Database Systems", 3, 3), ("CS202", "Web Engineering", 3, 4),
           ("MT101", "Calculus", 3, 50), ("MT102", "Linear Algebra", 3, 45),
           ("EN101", "English Composition", 2, 80), ("CS301", "Operating Systems", 3, 45)]

PAST = {1: [("CS100", "Computing Fundamentals", 3), ("MT100", "Pre-Calculus", 3), ("EN100", "Functional English", 2)],
        2: [("CS110", "Object Oriented Programming", 3), ("MT110", "Discrete Mathematics", 3), ("PK110", "Pakistan Studies", 2)]}


def run():
    db.reset_db()
    now = db.now()
    rng = random.Random(2026)
    pw_student, pw_admin = hash_password(STUDENT_PW), hash_password(ADMIN_PW)
    with db.tx() as c:
        def add_user(name, roll, email, role, pw, sem=3, defaulter=0):
            return c.execute("INSERT INTO users(name,roll_number,email,password_hash,role,semester,is_defaulter) VALUES(?,?,?,?,?,?,?)",
                             (name, roll, email, pw, role, sem, defaulter)).lastrowid

        admin = add_user("Admin Office", None, "admin@uni.edu", "admin", pw_admin)
        teacher = add_user("Dr. Ahmed Khan", None, "teacher@uni.edu", "teacher", pw_student)
        students = [add_user(n, f"ABB-2026-{i:03d}", f"student{i:02d}@uni.edu", "student", pw_student, 3, 1 if i == 3 else 0)
                    for i, n in enumerate(NAMES, 1)]

        courses = {}
        for code, title, cr, seats in CURRENT:
            courses[code] = c.execute("INSERT INTO courses(code,title,credit_hours,semester,total_seats,enrolled_count,teacher_id) VALUES(?,?,?,3,?,0,?)",
                                      (code, title, cr, seats, teacher)).lastrowid

        # Fee challans: students 1-3 unpaid (3 is also a defaulter), the rest paid
        for i, sid in enumerate(students, 1):
            number = f"CH-2026-{i:04d}"
            paid = i not in (1, 2, 3)
            paid_at = db.ts(now - timedelta(days=2)) if paid else None
            code = challan_signature(number, sid, 45000, paid_at) if paid else None
            c.execute("INSERT INTO challans(challan_number,student_id,amount,due_date,status,verification_code,paid_at,created_at) VALUES(?,?,?,?,?,?,?,?)",
                      (number, sid, 45000, db.ts(now + timedelta(days=20))[:10], "paid" if paid else "generated", code, paid_at, db.ts(now - timedelta(days=10))))

        # Demo registrations (students 4-10 are paid). CS201 starts full (3/3).
        plan = {"CS101": range(4, 11), "CS102": range(4, 11), "MT101": range(4, 11), "EN101": range(4, 11),
                "CS201": [4, 5, 6], "CS202": [7, 8]}
        for code, nums in plan.items():
            for n in nums:
                c.execute("INSERT INTO registrations(student_id,course_id,status,created_at) VALUES(?,?,?,?)",
                          (students[n - 1], courses[code], "registered", db.ts(now - timedelta(minutes=30))))
                c.execute("UPDATE courses SET enrolled_count=enrolled_count+1 WHERE id=?", (courses[code],))
        # one student already waiting on CS201 so the waitlist demo works instantly
        c.execute("INSERT INTO registrations(student_id,course_id,status,created_at) VALUES(?,?,?,?)",
                  (students[6], courses["CS201"], "waitlisted", db.ts(now - timedelta(minutes=20))))

        # Registration window: open now. Slots: 001-004 now, 005-008 after 1 gap, 009-010 after 2 gaps
        c.execute("INSERT INTO registration_windows(semester,is_open,start_time,end_time) VALUES(3,1,?,?)",
                  (db.ts(now - timedelta(minutes=1)), db.ts(now + timedelta(days=7))))

        # Date sheet (6 entries) with ONE deliberate clash: CS101 and CS102, same room, same time
        d = (now + timedelta(days=5)).replace(hour=9, minute=0, second=0)
        sheet = [("CS101", "Midterm - Intro to Programming", "midterm", d, 90, "Hall-A"),
                 ("CS102", "Midterm - Data Structures", "midterm", d, 90, "Hall-A"),
                 ("MT101", "Midterm - Calculus", "midterm", d.replace(hour=11), 90, "Hall-B"),
                 ("CS201", "Midterm - Database Systems", "midterm", d + timedelta(days=1), 90, "Lab-1"),
                 ("CS202", "Midterm - Web Engineering", "midterm", (d + timedelta(days=1)).replace(hour=11), 90, "Lab-2"),
                 ("EN101", "Final - English Composition", "final", d + timedelta(days=2), 120, "Hall-C")]
        for code, title, typ, start, dur, room in sheet:
            c.execute("INSERT INTO exams(course_id,title,type,starts_at,duration_minutes,room,total_marks,is_online) VALUES(?,?,?,?,?,?,100,0)",
                      (courses[code], title, typ, db.ts(start), dur, room))

        # Ready-made online MCQ exam: 10 questions, opens right now for 24 hours
        quiz = c.execute("INSERT INTO exams(course_id,title,type,starts_at,duration_minutes,room,total_marks,is_online,opens_at,closes_at,is_datesheet_published) "
                         "VALUES(?,?,?,?,?,'Online',10,1,?,?,1)",
                         (courses["CS101"], "Online Quiz 1 - Programming Basics", "midterm", db.ts(now), 15,
                          db.ts(now - timedelta(minutes=5)), db.ts(now + timedelta(hours=24)))).lastrowid
        for text, a, b, cc, dd, ok in MCQS:
            c.execute("INSERT INTO questions(exam_id,text,option_a,option_b,option_c,option_d,correct_option,marks) VALUES(?,?,?,?,?,?,?,1)",
                      (quiz, text, a, b, cc, dd, ok))

        # Past semesters with PUBLISHED results so semester-by-semester GPA and running CGPA can be shown
        for sem, items in PAST.items():
            for idx, (code, title, cr) in enumerate(items):
                cid = c.execute("INSERT INTO courses(code,title,credit_hours,semester,total_seats,enrolled_count,teacher_id) VALUES(?,?,?,?,100,0,?)",
                                (code, title, cr, sem, teacher)).lastrowid
                eid = c.execute("INSERT INTO exams(course_id,title,type,starts_at,duration_minutes,room,total_marks,is_online,is_datesheet_published,is_result_published) "
                                "VALUES(?,?,?,?,120,'Hall-A',100,0,1,1)",
                                (cid, f"Final - {title}", "final", db.ts(now - timedelta(days=200 - sem * 60 - idx)))).lastrowid
                for sid in students:
                    marks = rng.randint(54, 97)
                    c.execute("INSERT INTO results(exam_id,student_id,semester,marks,total_marks,grade,published_at) VALUES(?,?,?,?,100,?,?)",
                              (eid, sid, sem, marks, grade_for(marks)[0], db.ts(now - timedelta(days=100))))

        for sid in students[3:]:
            c.execute("INSERT INTO notifications(user_id,message,created_at) VALUES(?,?,?)",
                      (sid, "Welcome to UniFlow! Registration is open for Semester 3.", db.ts(now - timedelta(minutes=5))))
        audit(c, "system", "SEED", "demo data created")


def run_if_empty():
    db.init_db()
    with db.read() as c:
        n = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
    if n == 0:
        run()


if __name__ == "__main__":
    run()
    print("Seed complete.")
    print("Admin   : admin@uni.edu / admin123")
    print("Teacher : teacher@uni.edu / student123")
    print("Students: ABB-2026-001 .. 010 / student123  (001,002 unpaid | 003 defaulter | 004-010 paid)")
