"""Registration-day load test.

Fires 50 students at the SAME moment at a 5-seat course and prints how many got a seat.
The answer must be exactly 5.

    python -m backend.load_test

It runs on a throw-away database (your real data is never touched). Streamlit has no REST
endpoint, so the test calls the same service function the Register button calls, from 50
threads, each with its own database connection - that is the race the database must win.
"""
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from . import config, db, services
from .errors import AppError

USERS, SEATS = 50, 5


def build_fixture(path, users=USERS, seats=SEATS):
    with db.use_db(path):
        db.reset_db()
        now = db.now()
        with db.tx() as c:
            c.execute("INSERT INTO registration_windows(semester,is_open,start_time,end_time) VALUES(?,?,?,?)",
                      (config.SEMESTER, 1, db.ts(now - timedelta(hours=2)), db.ts(now + timedelta(days=1))))
            cid = c.execute("INSERT INTO courses(code,title,credit_hours,semester,total_seats,enrolled_count) VALUES('LOAD101','Load Test Course',3,?,?,0)",
                            (config.SEMESTER, seats)).lastrowid
            for i in range(1, users + 1):
                uid = c.execute("INSERT INTO users(name,roll_number,email,password_hash,role,semester) VALUES(?,?,?,?,'student',?)",
                                (f"Load User {i}", f"LOAD-{i:04d}", f"load{i:03d}@uni.edu", "x", config.SEMESTER)).lastrowid
                c.execute("INSERT INTO challans(challan_number,student_id,amount,due_date,status,verification_code,paid_at,created_at) "
                          "VALUES(?,?,45000,'2099-01-01','paid','LOAD',?,?)", (f"LD-{i:05d}", uid, db.ts(now), db.ts(now)))
    return cid


def run_load_test(users=USERS, seats=SEATS, on_progress=None):
    tmp = Path(tempfile.mkdtemp()) / "load.db"
    course_id = build_fixture(tmp, users, seats)
    with db.use_db(tmp), db.read() as c:
        people = [dict(r, is_defaulter=False) for r in c.execute("SELECT * FROM users WHERE role='student' ORDER BY id")]
    barrier = threading.Barrier(users)
    outcomes, lock = [], threading.Lock()

    def worker(person):
        with db.use_db(tmp):
            barrier.wait()                      # everybody clicks "Register" at the same moment
            try:
                status, _ = services.register_course(person, course_id, rate_limit=False)
            except AppError as e:
                status = f"error:{e.code}"
            except Exception as e:              # never hide unexpected failures
                status = f"crash:{type(e).__name__}"
        with lock:
            outcomes.append((person["roll_number"], status))
            if on_progress:
                on_progress(len(outcomes), users)

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=users) as pool:
        list(pool.map(worker, people))
    elapsed = time.perf_counter() - t0
    with db.use_db(tmp), db.read() as c:
        enrolled = c.execute("SELECT enrolled_count n FROM courses WHERE id=?", (course_id,)).fetchone()["n"]
        rows = c.execute("SELECT COUNT(*) n FROM registrations WHERE course_id=? AND status='registered'", (course_id,)).fetchone()["n"]
    counts = Counter(s for _, s in outcomes)
    registered = counts.get("registered", 0)
    return {"users": users, "seats": seats, "registered": registered, "waitlisted": counts.get("waitlisted", 0),
            "other": dict((k, v) for k, v in counts.items() if k not in ("registered", "waitlisted")),
            "db_enrolled_count": enrolled, "db_registered_rows": rows, "elapsed": round(elapsed, 2),
            "passed": registered == seats == enrolled == rows,
            "outcomes": sorted(outcomes)}


def main():
    print(f"Firing {USERS} simultaneous registration requests at a {SEATS}-seat course...")
    r = run_load_test()
    print(f"  Succeeded (registered): {r['registered']}")
    print(f"  Waitlisted            : {r['waitlisted']}")
    print(f"  Other / errors        : {r['other'] or 0}")
    print(f"  Database enrolled_count = {r['db_enrolled_count']}, registered rows = {r['db_registered_rows']}")
    print(f"  Time taken            : {r['elapsed']} s")
    print("RESULT:", "PASS (exactly %d succeeded)" % SEATS if r["passed"] else "FAIL")
    raise SystemExit(0 if r["passed"] else 1)


if __name__ == "__main__":
    main()
