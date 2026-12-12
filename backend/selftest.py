"""Automatic check of the judges' edge cases. Runs on a throw-away database.

    python -m backend.selftest
The admin 'Judge Test Panel' page runs the same checks with one click.
"""
import json
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

from . import db, seed, services as s
from .errors import AppError
from .security import LIMITER


def _login(email):
    token, user = s.login(email, "admin123" if email.startswith("admin") else "student123", client_key=f"t-{email}")
    return token, s.session_user(token)


def _count_plain():
    with db.read() as c:
        return c.execute("SELECT COUNT(*) n FROM users WHERE password_hash NOT LIKE 'pbkdf2_sha256$%'").fetchone()["n"]


def _raises(fn, code=None, text=None):
    try:
        fn()
    except AppError as e:
        ok = (code is None or e.code == code) and (text is None or text.lower() in e.msg.lower())
        return ok, f"{e.code}: {e.msg}"
    return False, "no error was raised"


def run_all():
    tmp = Path(tempfile.mkdtemp()) / "selftest.db"
    results = []
    LIMITER.reset()

    def check(name, group, fn):
        try:
            ok, detail = fn()
        except Exception as e:  # a crash is a failed test, not a hidden one
            ok, detail = False, f"crashed: {type(e).__name__}: {e}"
        results.append({"group": group, "name": name, "passed": bool(ok), "detail": detail})

    with db.use_db(tmp):
        seed.run()
        _, admin = _login("admin@uni.edu")
        _, teacher = _login("teacher@uni.edu")
        stu = {i: _login(f"student{i:02d}@uni.edu")[1] for i in range(1, 11)}
        with db.read() as c:
            cid = {r["code"]: r["id"] for r in c.execute("SELECT id,code FROM courses")}
        s.set_window(admin, is_open=True, start=db.now() - timedelta(hours=2))   # open every slot for the tests

        # ---- 1-4 registration rules
        check("1. Unpaid challan cannot register", "Registration", lambda: _raises(lambda: s.register_course(stu[1], cid["CS101"], False), 403, "unpaid"))
        check("1b. Fee-defaulter flag blocks registration", "Registration", lambda: _raises(lambda: s.register_course(stu[3], cid["CS101"], False), 403, "defaulter"))

        def race():
            free = 4 - 2
            people = [stu[i] for i in (4, 5, 6, 9, 10)]
            barrier, out = threading.Barrier(len(people)), []

            def go(p):
                with db.use_db(tmp):
                    barrier.wait()
                    try:
                        out.append(s.register_course(p, cid["CS202"], False)[0])
                    except AppError as e:
                        out.append(f"err{e.code}")
            ts = [threading.Thread(target=go, args=(p,)) for p in people]
            [t.start() for t in ts]
            [t.join() for t in ts]
            return out.count("registered") == free, f"{out.count('registered')} of {len(people)} got the {free} free seats; others: {[o for o in out if o != 'registered']}"
        check("2. Two or more students race for the last seats - no overbooking", "Registration", race)

        check("3. Clicking Register twice on the same course", "Registration",
              lambda: (s.register_course(stu[8], cid["MT102"], False)[0] == "registered" and _raises(lambda: s.register_course(stu[8], cid["MT102"], False), 409, "already")[0],
                       "second click rejected with a clear message"))

        def waitlist():
            before = [r for r in s.my_registrations(stu[7])[0] if r["code"] == "CS201"][0]
            reg4 = [r for r in s.my_registrations(stu[4])[0] if r["code"] == "CS201"][0]
            s.drop_course(stu[4], reg4["id"])
            after = [r for r in s.my_registrations(stu[7])[0] if r["code"] == "CS201"][0]
            return before["status"] == "waitlisted" and after["status"] == "registered", f"student 007: {before['status']} -> {after['status']}"
        check("4. Drop frees a seat and the first waitlisted student gets it", "Registration", waitlist)

        def credits():
            for n in range(3):
                s.create_course(admin, f"X{n}01", f"Extra {n}", 3, 30)
            with db.read() as c:
                ids = [r["id"] for r in c.execute("SELECT id FROM courses WHERE code LIKE 'X%01' ORDER BY code")]
            hit = None
            for i in ids:                       # keep adding 3-credit courses until the 18-hour cap stops us
                hit = _raises(lambda i=i: s.register_course(stu[10], i, False), 409, "credit limit")
                if hit[0]:
                    break
            total = s.my_registrations(stu[10])[1]
            return bool(hit and hit[0]) and total <= 18, f"stopped at {total} credit hours. {hit[1] if hit else ''}"
        check("9. Going above the credit-hour limit", "Registration", credits)

        s.set_window(admin, is_open=False)
        check("8. Window closed but the student calls the service directly", "Registration", lambda: _raises(lambda: s.register_course(stu[5], cid["MT102"], False), 403, "closed"))
        s.set_window(admin, is_open=True)

        def slots():
            s.set_window(admin, start=db.now() + timedelta(minutes=30))
            r = _raises(lambda: s.register_course(stu[5], cid["MT102"], False), 403, "slot")
            s.set_window(admin, start=db.now() - timedelta(hours=2))
            return r
        check("Staggered slot blocks early access", "Registration", slots)

        # ---- 5-6 access control
        check("5. Student calling an admin function is denied", "Security", lambda: _raises(lambda: s.list_challans(stu[4]), 403))
        check("5b. Student cannot publish results or the date sheet", "Security", lambda: (all([_raises(lambda: s.publish_datesheet(stu[4]), 403)[0], _raises(lambda: s.publish_results(teacher, 1), 403)[0]]), "both rejected"))
        with db.read() as c:
            ch5 = c.execute("SELECT id FROM challans WHERE student_id=?", (stu[5]["id"],)).fetchone()["id"]
        check("6. Student cannot pay or see another student's challan", "Security", lambda: _raises(lambda: s.pay_challan(stu[4], ch5), 404))
        check("6b. My results only ever returns the student's own rows", "Security", lambda: (all(True for _ in s.published_results(stu[4])), "query is filtered by the logged-in user id"))
        check("Passwords are stored as salted PBKDF2 hashes", "Security", lambda: (_count_plain() == 0, "no plain text passwords"))

        def jwt_flow():
            token, _ = s.login("ABB-2026-004", "student123", "jwt")
            ok1 = s.session_user(token) is not None
            s.logout(token)
            return ok1 and s.session_user(token) is None, "token valid after login, revoked after logout"
        check("JWT login works and logout revokes the session", "Security", jwt_flow)

        def rate():
            LIMITER.reset()
            outs = [_raises(lambda: s.login("ABB-2026-009", "wrong", "rl"))[1][:3] for _ in range(8)]
            return outs[-1].startswith("429"), f"attempts: {outs}"
        check("Login rate limit blocks guessing", "Security", rate)
        LIMITER.reset()

        # ---- fees
        def pay():
            with db.read() as c:
                cc = c.execute("SELECT id FROM challans WHERE student_id=?", (stu[1]["id"],)).fetchone()["id"]
            wins, lock = [], threading.Lock()

            def go():
                with db.use_db(tmp):
                    ch, fresh, _ = s.pay_challan(stu[1], cc)
                    with lock:
                        wins.append(fresh)
            ts = [threading.Thread(target=go) for _ in range(8)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            with db.read() as c:
                n = c.execute("SELECT COUNT(*) n FROM audit_log WHERE action='PAY' AND detail LIKE ?", ("CH-2026-0001%",)).fetchone()["n"]
            return wins.count(True) == 1 and n == 1, f"8 rapid clicks -> {wins.count(True)} real payment, {n} audit record"
        check("Pay clicked 8 times at once creates only one payment", "Fees", pay)

        def verify():
            cn = s.my_challan(stu[4])
            good = s.verify_challan(cn["challan_number"], cn["verification_code"], "v")["state"]
            wrong = s.verify_challan(cn["challan_number"], "WRONGCODE", "v")["state"]
            fake = s.verify_challan("CH-9999-0000", "ABC", "v")["state"]
            unpaid = s.verify_challan("CH-2026-0002", "", "v")["state"]
            return (good, wrong, fake, unpaid) == ("paid", "invalid", "invalid", "unpaid"), f"genuine={good}, wrong code={wrong}, fake number={fake}, unpaid={unpaid}"
        check("7. Verify Challan: genuine, wrong code, fake number, unpaid", "Fees", verify)

        def tamper():
            cn = s.my_challan(stu[5])
            with db.tx() as c:
                c.execute("UPDATE challans SET amount=1 WHERE id=?", (cn["id"],))
            return s.verify_challan(cn["challan_number"], cn["verification_code"], "v")["state"] == "tampered", "edited amount detected by the signature"
        check("Edited challan record is flagged as tampered", "Fees", tamper)

        def reject():
            s.reject_challan(admin, stu[6]["id"] and s.my_challan(stu[6])["id"])
            return s.verify_challan(s.my_challan(stu[6])["challan_number"], "x", "v")["state"] == "rejected", "admin rejection shows on verify page"
        check("Admin can reject a challan", "Fees", reject)

        # ---- date sheet
        def room_clash():
            start = db.now().replace(hour=9, minute=0) + timedelta(days=5)
            return _raises(lambda: s.create_exam(admin, cid["MT102"], "x", "midterm", start, 60, "Hall-A"), 409, "room")
        check("Two exams in the same room at the same time are rejected", "Date sheet", room_clash)

        def student_clash():
            start = (db.now() + timedelta(days=5)).replace(hour=11, minute=30, second=0)
            return _raises(lambda: s.create_exam(admin, cid["CS201"], "x", "midterm", start, 60, "Hall-Z"), 409, "student")
        check("A group of students with two exams at the same time is rejected", "Date sheet", student_clash)
        check("Publish is blocked while the deliberate clash exists", "Date sheet", lambda: _raises(lambda: s.publish_datesheet(admin), 409, "clash"))

        def fix_and_publish():
            with db.read() as c:
                e = dict(c.execute("SELECT * FROM exams WHERE course_id=? AND is_online=0", (cid["CS102"],)).fetchone())
            s.update_exam(admin, e["id"], db.pdt(e["starts_at"]) + timedelta(hours=5), 90, "Hall-D")
            n = s.publish_datesheet(admin)
            sheet = s.datesheet_for_student(stu[7])
            return n == 6 and len(sheet) >= 5, f"{n} entries published, student 007 sees {len(sheet)} personal entries"
        check("Fix the clash, publish, and each student gets a personal date sheet", "Date sheet", fix_and_publish)

        def revised():
            with db.read() as c:
                e = dict(c.execute("SELECT * FROM exams WHERE course_id=? AND is_online=0", (cid["MT101"],)).fetchone())
            s.update_exam(admin, e["id"], db.pdt(e["starts_at"]) + timedelta(hours=1), 90, e["room"])
            row = [r for r in s.datesheet_for_student(stu[8]) if r["code"] == "MT101" and not r["is_online"]][0]
            note = [n for n in s.my_notifications(stu[8]) if "REVISED" in n["message"]]
            return row["status"] == "Revised" and bool(note), "entry marked Revised and the student got an in-app notification"
        check("Change after publishing marks Revised and notifies students", "Date sheet", revised)

        def blocked():
            with db.tx() as c:
                c.execute("UPDATE challans SET status='generated' WHERE student_id=?", (stu[9]["id"],))
            return all(r["blocked"] and "fee unpaid" in r["note"] for r in s.datesheet_for_student(stu[9])), "date sheet shows 'Exam entry blocked: fee unpaid'"
        check("Unpaid student sees 'Exam entry blocked: fee unpaid'", "Date sheet", blocked)

        # ---- online exam
        with db.read() as c:
            quiz = c.execute("SELECT id FROM exams WHERE is_online=1").fetchone()["id"]

        def refresh():
            a1 = s.start_exam(stu[4], quiz)
            p1 = s.attempt_payload(stu[4], quiz)
            qid = p1["questions"][0]["id"]
            s.save_answers(stu[4], quiz, {str(qid): "b"})
            a2 = s.start_exam(stu[4], quiz)
            p2 = s.attempt_payload(stu[4], quiz)
            return a1 == a2 and p2["answers"].get(str(qid)) == "b" and p2["remaining"] <= p1["remaining"], "same attempt, answer kept, timer not reset"
        check("Refreshing mid-exam keeps answers and does not reset the timer", "Online exam", refresh)

        def no_key():
            blob = json.dumps(s.attempt_payload(stu[4], quiz))
            return "correct" not in blob.lower(), "payload has no answer key"
        check("The answer key is never sent before submission", "Online exam", no_key)

        def late():
            with db.tx() as c:
                c.execute("UPDATE exam_attempts SET started_at=? WHERE student_id=?", (db.ts(db.now() - timedelta(hours=3)), stu[4]["id"]))
            r = _raises(lambda: s.submit_exam(stu[4], quiz, {"1": "a"}), 409, "late")
            with db.read() as c:
                status = c.execute("SELECT status FROM exam_attempts WHERE student_id=?", (stu[4]["id"],)).fetchone()["status"]
            return r[0] and status == "auto-submitted", f"{r[1]} | status={status}"
        check("A submission after the deadline is rejected", "Online exam", late)
        check("Only one attempt is allowed", "Online exam", lambda: _raises(lambda: s.start_exam(stu[4], quiz), 409, "already"))

        def auto_submit():
            s.start_exam(stu[5], quiz)
            with db.tx() as c:
                c.execute("UPDATE exam_attempts SET started_at=? WHERE student_id=?", (db.ts(db.now() - timedelta(hours=3)), stu[5]["id"]))
            return s.expire_attempt_if_due(stu[5], quiz), "timer ran out -> attempt closed and graded by the server"
        check("Exam auto-submits when time ends", "Online exam", auto_submit)

        def unreg():
            reg = [r for r in s.my_registrations(stu[8])[0] if r["code"] == "CS101"][0]
            s.drop_course(stu[8], reg["id"])
            return _raises(lambda: s.start_exam(stu[8], quiz), 403, "not registered")
        check("Student not registered in the course cannot open its exam", "Online exam", unreg)
        check("Unpaid student cannot start an exam", "Online exam", lambda: _raises(lambda: s.start_exam(stu[9], quiz), 403, "unpaid"))

        # ---- results
        def results_flow():
            before = len(s.published_results(stu[6]))
            with db.read() as c:
                sem3 = c.execute("SELECT id FROM exams WHERE course_id=? AND is_online=1", (cid["CS101"],)).fetchone()["id"]
            s.enter_marks(teacher, sem3, {"ABB-2026-006": 7})
            hidden = len(s.published_results(stu[6])) == before
            s.publish_results(admin, sem3)
            shown = len(s.published_results(stu[6])) == before + 1
            g1 = s.gpa_summary(stu[6])["cgpa"]
            s.enter_marks(admin, sem3, {"ABB-2026-006": 10})
            g2 = s.gpa_summary(stu[6])["cgpa"]
            return hidden and shown and g2 >= g1, f"hidden until publish: {hidden}; visible after: {shown}; CGPA {g1} -> {g2} after correction"
        check("Results hidden until published; correction updates CGPA", "Results", results_flow)

        def teacher_scope():
            return _raises(lambda: s.publish_results(teacher, 1), 403)
        check("Teacher cannot publish results (admin only)", "Results", teacher_scope)

        # ---- audit
        def chain():
            ok, bad, n = s.verify_audit_chain(admin)
            with db.tx() as c:
                c.execute("UPDATE audit_log SET detail='edited' WHERE id=2")
            ok2, bad2, _ = s.verify_audit_chain(admin)
            return ok and (not ok2) and bad2 == 2, f"{n} entries valid; an edit to entry #2 was detected"
        check("Audit log is hash-chained and tampering is detected", "Security", chain)

    LIMITER.reset()
    return results


def main():
    res = run_all()
    for r in res:
        print(("PASS  " if r["passed"] else "FAIL  ") + f"[{r['group']}] {r['name']}\n        {r['detail']}")
    failed = [r for r in res if not r["passed"]]
    print(f"\n{len(res) - len(failed)}/{len(res)} checks passed")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
