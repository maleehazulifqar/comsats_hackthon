"""Registration-day load test.

50 students ek saath (barrier se same moment par) 5-seat course ke liye
register request bhejte hain. Result exactly 5 hona chahiye.

Run: pehle server chalayen (python run.py), phir:
    python load_test.py
"""
import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from app import create_app
from app.extensions import db
from app.models import Challan, Course, Registration, RegistrationWindow, User
from app.security import make_token

BASE = "http://127.0.0.1:5000"
COURSE_CODE = "LOAD101"
SEATS = 5
USERS = 50

app = create_app()


def setup():
    with app.app_context():
        course = Course.query.filter_by(code=COURSE_CODE).first()
        if not course:
            course = Course(code=COURSE_CODE, title="Load Test Course", credit_hours=3,
                            semester=3, total_seats=SEATS, enrolled_count=0)
            db.session.add(course)
            db.session.flush()
        course.total_seats = SEATS
        course.enrolled_count = 0
        Registration.query.filter_by(course_id=course.id).delete()

        window = RegistrationWindow.query.filter_by(semester=3).first()
        window.is_open = True
        window.start_time = datetime.now() - timedelta(hours=2)  # sab slots khule hon
        window.end_time = None

        tokens = []
        for i in range(1, USERS + 1):
            email = f"load{i:03d}@uni.edu"
            u = User.query.filter_by(email=email).first()
            if not u:
                u = User(name=f"Load User {i}", roll_number=f"LOAD-{i:04d}", email=email,
                         role="student", semester=3)
                u.set_password("load12345")
                db.session.add(u)
                db.session.flush()
                db.session.add(Challan(challan_number=f"LD-{i:05d}", student_id=u.id,
                                       amount=45000, due_date=date(2026, 12, 31),
                                       status="paid", verification_code="LOAD",
                                       paid_at=datetime.now()))
            tokens.append(make_token(u))
        db.session.commit()
        return tokens, course.id


def fire(token, course_id, barrier):
    body = json.dumps({"course_id": course_id}).encode()
    req = urllib.request.Request(
        BASE + "/api/registrations", data=body, method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    barrier.wait()  # sab requests ek hi moment par jayen
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read())
            return r.status, data.get("status")
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:  # network error
        return 0, str(e)


def main():
    tokens, course_id = setup()
    barrier = threading.Barrier(USERS)
    with ThreadPoolExecutor(max_workers=USERS) as pool:
        results = list(pool.map(lambda t: fire(t, course_id, barrier), tokens))

    registered = sum(1 for code, st in results if code in (200, 201) and st == "registered")
    waitlisted = sum(1 for code, st in results if code in (200, 201) and st == "waitlisted")
    errors = USERS - registered - waitlisted

    with app.app_context():
        course = db.session.get(Course, course_id)
        db_enrolled = course.enrolled_count
        db_rows = Registration.query.filter_by(course_id=course_id, status="registered").count()

    print(f"Requests sent        : {USERS}")
    print(f"Course seats         : {SEATS}")
    print(f"Succeeded (registered): {registered}")
    print(f"Waitlisted           : {waitlisted}")
    print(f"Errors               : {errors}")
    print(f"DB enrolled_count    : {db_enrolled}")
    print(f"DB registered rows   : {db_rows}")
    ok = registered == SEATS and db_enrolled == SEATS and db_rows == SEATS
    print("RESULT:", "PASS (exactly 5 succeeded)" if ok else "FAIL")


if __name__ == "__main__":
    main()
