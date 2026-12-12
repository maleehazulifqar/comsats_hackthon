"""All business rules. The UI only calls these functions; each one re-checks the user's role and
ownership on the server side, so a student cannot reach admin data even by tampering with the UI."""
import csv
import hashlib
import io
import json
import random
import secrets
import threading
import time
from datetime import datetime, timedelta

from . import config, db
from .errors import AppError
from .security import (LIMITER, challan_signature, check_password, decode_token, make_token)

GRADE_SCALE = [(90, "A", 4.0), (80, "B", 3.0), (70, "C", 2.0), (60, "D", 1.0), (0, "F", 0.0)]
OPTIONS = ("a", "b", "c", "d")


# ------------------------------------------------------------------ helpers
def _all(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def _one(c, sql, args=()):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


def _user_dict(row):
    if not row:
        return None
    d = dict(row)
    d["is_defaulter"] = bool(d.get("is_defaulter"))
    d.pop("password_hash", None)
    return d


def _need(user, *roles):
    if not user or user.get("role") not in roles:
        raise AppError("Access denied. You do not have permission for this action.", 403)


def grade_for(pct):
    for floor, letter, points in GRADE_SCALE:
        if pct >= floor:
            return letter, points
    return "F", 0.0


def notify(c, user_id, message):
    c.execute("INSERT INTO notifications(user_id,message,created_at) VALUES(?,?,?)",
              (user_id, message, db.ts(db.now())))


def audit(c, actor, action, detail):
    """Hash-chained audit log: every row stores the hash of the row before it."""
    last = c.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["hash"] if last else "GENESIS"
    stamp = db.ts(db.now())
    digest = hashlib.sha256(f"{prev}|{stamp}|{actor}|{action}|{detail}".encode()).hexdigest()
    c.execute("INSERT INTO audit_log(ts,actor,action,detail,prev_hash,hash) VALUES(?,?,?,?,?,?)",
              (stamp, actor, action, detail, prev, digest))


def verify_audit_chain(user):
    _need(user, "admin")
    with db.read() as c:
        rows = _all(c, "SELECT * FROM audit_log ORDER BY id")
    prev = "GENESIS"
    for r in rows:
        expect = hashlib.sha256(
            f"{prev}|{r['ts']}|{r['actor']}|{r['action']}|{r['detail']}".encode()).hexdigest()
        if r["prev_hash"] != prev or r["hash"] != expect:
            return False, r["id"], len(rows)
        prev = r["hash"]
    return True, None, len(rows)


def audit_rows(user, limit=200):
    _need(user, "admin")
    with db.read() as c:
        return _all(c, "SELECT id,ts,actor,action,detail,hash FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))


# ------------------------------------------------------------------ auth
def login(identifier, password, client_key="local"):
    ident = (identifier or "").strip()
    if not ident or not password:
        raise AppError("Enter your roll number or email and your password.", 400)
    if not (LIMITER.allow(f"login-id:{ident.lower()}", 6, 60) and LIMITER.allow(f"login-s:{client_key}", 20, 60)):
        raise AppError("Too many login attempts. Please wait one minute and try again.", 429)
    with db.read() as c:
        row = _one(c, "SELECT * FROM users WHERE roll_number=? OR email=?", (ident.upper(), ident.lower()))
    if not row or not check_password(password, row["password_hash"]):
        raise AppError("Wrong roll number/email or password.", 401)
    token, jti, exp = make_token(row["id"], row["role"])
    with db.tx() as c:
        c.execute("DELETE FROM sessions WHERE expires_at<?", (db.ts(db.now()),))
        c.execute("INSERT INTO sessions(jti,user_id,expires_at) VALUES(?,?,?)",
                  (jti, row["id"], db.ts(db.now() + timedelta(hours=config.JWT_HOURS))))
    return token, _user_dict(row)


def session_user(token):
    """Verify the JWT, check it was not revoked by logout, and load the user fresh from the DB."""
    if not token:
        return None
    claims = decode_token(token)
    if not claims:
        return None
    with db.read() as c:
        sess = _one(c, "SELECT * FROM sessions WHERE jti=? AND expires_at>?", (claims["jti"], db.ts(db.now())))
        if not sess:
            return None
        row = _one(c, "SELECT * FROM users WHERE id=?", (sess["user_id"],))
    return _user_dict(row)


def logout(token):
    claims = decode_token(token) if token else None
    if claims:
        with db.tx() as c:
            c.execute("DELETE FROM sessions WHERE jti=?", (claims["jti"],))


# ------------------------------------------------------------------ registration window + slots
def _window(c, semester):
    w = _one(c, "SELECT * FROM registration_windows WHERE semester=?", (semester,))
    if not w:
        c.execute("INSERT INTO registration_windows(semester,is_open) VALUES(?,0)", (semester,))
        w = _one(c, "SELECT * FROM registration_windows WHERE semester=?", (semester,))
    return w


def slot_index(roll):
    try:
        number = int(str(roll).split("-")[-1])
    except (ValueError, AttributeError):
        number = 1
    return max(0, (number - 1) // config.SLOT_SIZE)


def _window_info(c, user):
    w = _window(c, user["semester"])
    now = db.now()
    start, end = db.pdt(w["start_time"]), db.pdt(w["end_time"])
    slot = slot_index(user.get("roll_number"))
    opens = start + timedelta(minutes=slot * config.SLOT_GAP_MINUTES) if start else None
    allowed, message = True, "Registration is open for you."
    if not w["is_open"]:
        allowed, message = False, "Registration window is closed right now."
    elif end and now > end:
        allowed, message = False, "The registration window has ended."
    elif opens and now < opens:
        allowed, message = False, f"Your slot opens at {opens:%H:%M:%S}. Please wait; early access is blocked."
    return {"is_open": bool(w["is_open"]), "allowed": allowed, "message": message, "slot": slot + 1,
            "slot_opens_at": db.ts(opens), "start_time": w["start_time"], "end_time": w["end_time"],
            "seconds_to_slot": max(0, int((opens - now).total_seconds())) if opens else 0}


def window_info(user):
    with db.tx() as c:   # tx because _window may insert the default row
        return _window_info(c, user)


def get_window(user):
    _need(user, "admin")
    with db.tx() as c:
        return _window(c, config.SEMESTER)


def set_window(user, is_open=None, start=None, end=None, clear_end=False):
    _need(user, "admin")
    with db.tx() as c:
        w = _window(c, config.SEMESTER)
        if is_open is not None:
            c.execute("UPDATE registration_windows SET is_open=? WHERE id=?", (1 if is_open else 0, w["id"]))
        if start is not None:
            c.execute("UPDATE registration_windows SET start_time=? WHERE id=?", (db.ts(start), w["id"]))
        if end is not None or clear_end:
            c.execute("UPDATE registration_windows SET end_time=? WHERE id=?", (db.ts(end), w["id"]))
        audit(c, user["email"], "WINDOW", f"open={is_open} start={db.ts(start)} end={db.ts(end)}")


# ------------------------------------------------------------------ fees
def _current_challan(c, student_id):
    return _one(c, "SELECT * FROM challans WHERE student_id=? ORDER BY id DESC LIMIT 1", (student_id,))


def _fee_paid(c, student_id):
    ch = _current_challan(c, student_id)
    return bool(ch and ch["status"] == "paid")


def my_challan(user):
    _need(user, "student")
    with db.read() as c:
        ch = _current_challan(c, user["id"])
    if ch and ch["status"] != "paid":
        ch["verification_code"] = None
    return ch


def pay_challan(user, challan_id):
    """Simulated payment. Only the one request that flips generated -> paid wins; a double click,
    refresh or replayed request changes nothing and creates no second record."""
    _need(user, "student")
    with db.tx() as c:
        ch = _one(c, "SELECT * FROM challans WHERE id=?", (challan_id,))
        if not ch or ch["student_id"] != user["id"]:
            raise AppError("Challan not found.", 404)
        if ch["status"] == "rejected":
            raise AppError("This challan was rejected by the accounts office. Please contact them.", 409)
        if ch["status"] == "paid":
            return ch, False, "This fee is already paid. A second payment was not made."
        paid_at = db.ts(db.now())
        code = challan_signature(ch["challan_number"], ch["student_id"], ch["amount"], paid_at)
        res = c.execute("UPDATE challans SET status='paid', paid_at=?, verification_code=? "
                        "WHERE id=? AND status='generated'", (paid_at, code, ch["id"]))
        if res.rowcount != 1:
            return ch, False, "This fee is already paid. A second payment was not made."
        audit(c, user["roll_number"], "PAY", f"{ch['challan_number']} amount={ch['amount']}")
        notify(c, user["id"], f"Payment received for {ch['challan_number']}. You can register for courses now.")
        ch = _one(c, "SELECT * FROM challans WHERE id=?", (ch["id"],))
    return ch, True, f"Payment successful. Your verification code is {code}."


def verify_challan(number, code, client_key="public"):
    if not LIMITER.allow(f"verify:{client_key}", 15, 60):
        raise AppError("Too many verification attempts. Please wait a minute.", 429)
    number = (number or "").strip().upper()
    code = (code or "").strip().upper()
    if not number:
        raise AppError("Enter a challan number.", 400)
    with db.read() as c:
        ch = _one(c, "SELECT * FROM challans WHERE challan_number=?", (number,))
    if not ch:
        return {"state": "invalid", "message": "No challan with this number exists. It may be fake."}
    if ch["status"] == "rejected":
        return {"state": "rejected", "message": "This challan was rejected by the accounts office."}
    if ch["status"] == "generated":
        return {"state": "unpaid", "message": "This challan is genuine, but the fee is still unpaid.",
                "amount": ch["amount"], "due_date": ch["due_date"]}
    if not code or code != (ch["verification_code"] or ""):
        return {"state": "invalid", "message": "The verification code is wrong. Do not trust this challan."}
    expected = challan_signature(ch["challan_number"], ch["student_id"], ch["amount"], ch["paid_at"])
    if expected != ch["verification_code"]:
        return {"state": "tampered", "message": "Record was edited after payment. Signature does not match."}
    return {"state": "paid", "message": "Genuine and paid.", "amount": ch["amount"], "paid_at": ch["paid_at"]}


def list_challans(user, status="all", q="", page=1, per_page=10):
    _need(user, "admin")
    where, args = [], []
    if status != "all":
        where.append("ch.status=?")
        args.append(status)
    if q:
        where.append("(ch.challan_number LIKE ? OR u.roll_number LIKE ? OR u.name LIKE ?)")
        args += [f"%{q}%"] * 3
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with db.read() as c:
        total = c.execute(f"SELECT COUNT(*) n FROM challans ch JOIN users u ON u.id=ch.student_id {clause}", args).fetchone()["n"]
        rows = _all(c, f"SELECT ch.id,ch.challan_number,u.roll_number,u.name,ch.amount,ch.due_date,ch.status,ch.paid_at "
                       f"FROM challans ch JOIN users u ON u.id=ch.student_id {clause} "
                       f"ORDER BY ch.id LIMIT ? OFFSET ?", args + [per_page, (page - 1) * per_page])
    return rows, total


def reject_challan(user, challan_id):
    _need(user, "admin")
    with db.tx() as c:
        ch = _one(c, "SELECT * FROM challans WHERE id=?", (challan_id,))
        if not ch:
            raise AppError("Challan not found.", 404)
        c.execute("UPDATE challans SET status='rejected' WHERE id=?", (challan_id,))
        notify(c, ch["student_id"], f"Your challan {ch['challan_number']} was rejected. Contact accounts.")
        audit(c, user["email"], "REJECT", ch["challan_number"])
    invalidate_cache()


# ------------------------------------------------------------------ courses (cached list)
_cache, _cache_lock = {}, threading.Lock()


def invalidate_cache():
    with _cache_lock:
        _cache.clear()


def _course_dict(r):
    return {"id": r["id"], "code": r["code"], "title": r["title"], "credit_hours": r["credit_hours"],
            "total_seats": r["total_seats"], "seats_left": max(0, r["total_seats"] - r["enrolled_count"])}


def courses_for(user, page=1, per_page=6, q=""):
    """Course list for the student's semester. Cached for a few seconds; only needed fields are sent."""
    _need(user, "student")
    key = (db.current_path(), user["semester"], page, per_page, q)
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < config.COURSE_CACHE_SECONDS:
        data = hit[1]
    else:
        like = f"%{q}%"
        with db.read() as c:
            total = c.execute("SELECT COUNT(*) n FROM courses WHERE semester=? AND (code LIKE ? OR title LIKE ?)",
                              (user["semester"], like, like)).fetchone()["n"]
            rows = _all(c, "SELECT id,code,title,credit_hours,total_seats,enrolled_count FROM courses "
                           "WHERE semester=? AND (code LIKE ? OR title LIKE ?) ORDER BY code LIMIT ? OFFSET ?",
                        (user["semester"], like, like, per_page, (page - 1) * per_page))
        data = {"items": [_course_dict(r) for r in rows], "total": total}
        with _cache_lock:
            _cache[key] = (now, data)
    with db.read() as c:
        mine = {r["course_id"]: r["status"] for r in c.execute(
            "SELECT course_id,status FROM registrations WHERE student_id=? AND status!='dropped'", (user["id"],))}
    items = [dict(i, my_status=mine.get(i["id"])) for i in data["items"]]
    return {"items": items, "total": data["total"]}


# ------------------------------------------------------------------ registration
def _credits_taken(c, student_id):
    return c.execute("SELECT COALESCE(SUM(co.credit_hours),0) n FROM registrations r JOIN courses co ON co.id=r.course_id "
                     "WHERE r.student_id=? AND r.status='registered'", (student_id,)).fetchone()["n"]


def register_course(user, course_id, rate_limit=True):
    _need(user, "student")
    if rate_limit and not LIMITER.allow(f"reg:{user['id']}", 20, 60):
        raise AppError("Too many requests. Please slow down and try again in a minute.", 429)
    with db.tx() as c:
        info = _window_info(c, user)
        if not info["allowed"]:
            raise AppError(info["message"], 403)
        if user["is_defaulter"]:
            raise AppError("Your account has a fee-defaulter flag. Registration is blocked until accounts clears it.", 403)
        if not _fee_paid(c, user["id"]):
            raise AppError("Your fee is unpaid. Pay your challan first, then register.", 403)
        course = _one(c, "SELECT * FROM courses WHERE id=?", (course_id,))
        if not course or course["semester"] != user["semester"]:
            raise AppError("This course is not available for your semester.", 404)
        existing = _one(c, "SELECT * FROM registrations WHERE student_id=? AND course_id=?", (user["id"], course_id))
        if existing and existing["status"] in ("registered", "waitlisted"):
            raise AppError(f"You are already {existing['status']} in {course['code']}. Nothing was changed.", 409)
        if _credits_taken(c, user["id"]) + course["credit_hours"] > config.MAX_CREDIT_HOURS:
            raise AppError(f"Credit limit exceeded. You can take at most {config.MAX_CREDIT_HOURS} credit hours.", 409)
        # Atomic seat claim: the database checks and increments in ONE statement.
        res = c.execute("UPDATE courses SET enrolled_count=enrolled_count+1 "
                        "WHERE id=? AND enrolled_count<total_seats", (course_id,))
        claimed = res.rowcount == 1
        status = "registered" if claimed else "waitlisted"
        stamp = db.ts(db.now())
        if existing:
            c.execute("UPDATE registrations SET status=?, created_at=? WHERE id=?", (status, stamp, existing["id"]))
        else:
            c.execute("INSERT INTO registrations(student_id,course_id,status,created_at) VALUES(?,?,?,?)",
                      (user["id"], course_id, status, stamp))
    invalidate_cache()
    if claimed:
        return "registered", f"You are registered in {course['code']} - {course['title']}."
    return "waitlisted", f"{course['code']} is full. You joined the waitlist and will get the seat automatically if one frees up."


def _promote_waitlist(c, course_id):
    promoted = []
    while True:
        course = _one(c, "SELECT * FROM courses WHERE id=?", (course_id,))
        if course["enrolled_count"] >= course["total_seats"]:
            break
        waiting = _all(c, "SELECT * FROM registrations WHERE course_id=? AND status='waitlisted' ORDER BY created_at,id", (course_id,))
        got = False
        for cand in waiting:
            if _credits_taken(c, cand["student_id"]) + course["credit_hours"] > config.MAX_CREDIT_HOURS:
                continue
            res = c.execute("UPDATE courses SET enrolled_count=enrolled_count+1 WHERE id=? AND enrolled_count<total_seats", (course_id,))
            if res.rowcount == 1:
                c.execute("UPDATE registrations SET status='registered' WHERE id=?", (cand["id"],))
                notify(c, cand["student_id"], f"Good news! A seat opened in {course['code']} and you were moved off the waitlist.")
                promoted.append(cand["student_id"])
                got = True
            break
        if not got:
            break
    return promoted


def drop_course(user, reg_id):
    _need(user, "student")
    promoted = []
    with db.tx() as c:
        w = _window(c, user["semester"])
        end = db.pdt(w["end_time"])
        if not w["is_open"] or (end and db.now() > end):
            raise AppError("The registration window is closed, so you cannot drop courses now.", 403)
        reg = _one(c, "SELECT * FROM registrations WHERE id=?", (reg_id,))
        if not reg or reg["student_id"] != user["id"] or reg["status"] not in ("registered", "waitlisted"):
            raise AppError("Registration not found.", 404)
        was_registered = reg["status"] == "registered"
        c.execute("UPDATE registrations SET status='dropped' WHERE id=?", (reg_id,))
        if was_registered:
            c.execute("UPDATE courses SET enrolled_count=enrolled_count-1 WHERE id=? AND enrolled_count>0", (reg["course_id"],))
            promoted = _promote_waitlist(c, reg["course_id"])
    invalidate_cache()
    msg = "Course dropped."
    if promoted:
        msg += " The first student on the waitlist received your seat automatically."
    return msg


def my_registrations(user):
    _need(user, "student")
    with db.read() as c:
        rows = _all(c, "SELECT r.id,r.status,r.created_at,co.id course_id,co.code,co.title,co.credit_hours "
                       "FROM registrations r JOIN courses co ON co.id=r.course_id "
                       "WHERE r.student_id=? AND r.status!='dropped' ORDER BY r.created_at,r.id", (user["id"],))
        for r in rows:
            if r["status"] == "waitlisted":
                r["position"] = c.execute(
                    "SELECT COUNT(*) n FROM registrations WHERE course_id=? AND status='waitlisted' "
                    "AND (created_at<? OR (created_at=? AND id<=?))",
                    (r["course_id"], r["created_at"], r["created_at"], r["id"])).fetchone()["n"]
    total = sum(r["credit_hours"] for r in rows if r["status"] == "registered")
    return rows, total


# ------------------------------------------------------------------ admin: courses, students, reports
def staff_courses(user):
    _need(user, "admin", "teacher")
    with db.read() as c:
        if user["role"] == "admin":
            return _all(c, "SELECT * FROM courses WHERE semester=? ORDER BY code", (config.SEMESTER,))
        return _all(c, "SELECT * FROM courses WHERE teacher_id=? ORDER BY semester,code", (user["id"],))


def list_courses_admin(user, page=1, per_page=10, q=""):
    _need(user, "admin")
    like = f"%{q}%"
    with db.read() as c:
        total = c.execute("SELECT COUNT(*) n FROM courses WHERE code LIKE ? OR title LIKE ?", (like, like)).fetchone()["n"]
        rows = _all(c, "SELECT * FROM courses WHERE code LIKE ? OR title LIKE ? ORDER BY semester,code LIMIT ? OFFSET ?",
                    (like, like, per_page, (page - 1) * per_page))
    return rows, total


def create_course(user, code, title, credits, seats, semester=None):
    _need(user, "admin")
    code, title = (code or "").strip().upper(), (title or "").strip()
    if not code or not title:
        raise AppError("Course code and title are required.", 400)
    if credits < 1 or seats < 0:
        raise AppError("Credit hours must be at least 1 and seats cannot be negative.", 400)
    with db.tx() as c:
        if c.execute("SELECT 1 FROM courses WHERE code=?", (code,)).fetchone():
            raise AppError("A course with this code already exists.", 409)
        teacher = c.execute("SELECT id FROM users WHERE role='teacher' LIMIT 1").fetchone()
        c.execute("INSERT INTO courses(code,title,credit_hours,semester,total_seats,enrolled_count,teacher_id) VALUES(?,?,?,?,?,0,?)",
                  (code, title, credits, semester or config.SEMESTER, seats, teacher["id"] if teacher else None))
        audit(c, user["email"], "COURSE_ADD", f"{code} seats={seats}")
    invalidate_cache()


def update_course(user, course_id, title=None, seats=None, credits=None):
    _need(user, "admin")
    with db.tx() as c:
        course = _one(c, "SELECT * FROM courses WHERE id=?", (course_id,))
        if not course:
            raise AppError("Course not found.", 404)
        if seats is not None:
            if seats < course["enrolled_count"]:
                raise AppError(f"Seats cannot be lower than the {course['enrolled_count']} students already enrolled.", 409)
            c.execute("UPDATE courses SET total_seats=? WHERE id=?", (seats, course_id))
        if title:
            c.execute("UPDATE courses SET title=? WHERE id=?", (title.strip(), course_id))
        if credits:
            c.execute("UPDATE courses SET credit_hours=? WHERE id=?", (credits, course_id))
        promoted = _promote_waitlist(c, course_id) if seats is not None else []
        audit(c, user["email"], "COURSE_EDIT", f"{course['code']} seats={seats} title={title}")
    invalidate_cache()
    return len(promoted)


def search_students(user, q="", page=1, per_page=10):
    _need(user, "admin")
    like = f"%{q}%"
    with db.read() as c:
        total = c.execute("SELECT COUNT(*) n FROM users WHERE role='student' AND (name LIKE ? OR roll_number LIKE ?)", (like, like)).fetchone()["n"]
        rows = _all(c, "SELECT u.roll_number,u.name,u.semester,u.is_defaulter, "
                       "(SELECT status FROM challans WHERE student_id=u.id ORDER BY id DESC LIMIT 1) fee_status "
                       "FROM users u WHERE role='student' AND (name LIKE ? OR roll_number LIKE ?) "
                       "ORDER BY roll_number LIMIT ? OFFSET ?", (like, like, per_page, (page - 1) * per_page))
    return rows, total


def course_registrations(user, course_id):
    _need(user, "admin", "teacher")
    with db.read() as c:
        course = _one(c, "SELECT * FROM courses WHERE id=?", (course_id,))
        if not course:
            raise AppError("Course not found.", 404)
        if user["role"] == "teacher" and course["teacher_id"] != user["id"]:
            raise AppError("You can only see registrations of your own courses.", 403)
        return _all(c, "SELECT u.roll_number,u.name,r.status,r.created_at FROM registrations r "
                       "JOIN users u ON u.id=r.student_id WHERE r.course_id=? AND r.status!='dropped' "
                       "ORDER BY r.created_at,r.id", (course_id,))


def csv_text(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def admin_stats(user):
    _need(user, "admin")
    today = db.now().strftime("%Y-%m-%d")
    with db.read() as c:
        courses = _all(c, "SELECT code,title,total_seats,enrolled_count FROM courses WHERE semester=? ORDER BY code", (config.SEMESTER,))
        return {
            "total_students": c.execute("SELECT COUNT(*) n FROM users WHERE role='student'").fetchone()["n"],
            "paid": c.execute("SELECT COUNT(*) n FROM challans WHERE status='paid'").fetchone()["n"],
            "unpaid": c.execute("SELECT COUNT(*) n FROM challans WHERE status='generated'").fetchone()["n"],
            "rejected": c.execute("SELECT COUNT(*) n FROM challans WHERE status='rejected'").fetchone()["n"],
            "regs_today": c.execute("SELECT COUNT(*) n FROM registrations WHERE created_at>=? AND status!='dropped'", (today,)).fetchone()["n"],
            "nearly_full": [x["code"] for x in courses if x["total_seats"] and x["enrolled_count"] >= 0.8 * x["total_seats"]],
            "courses": courses,
            "waitlisted": c.execute("SELECT COUNT(*) n FROM registrations WHERE status='waitlisted'").fetchone()["n"],
        }


# ------------------------------------------------------------------ date sheet + clash detection
def _students_of(c, course_id):
    return {r["student_id"] for r in c.execute("SELECT student_id FROM registrations WHERE course_id=? AND status='registered'", (course_id,))}


def _find_clashes(c, course_id, starts, duration, room, exclude_id=None):
    end = starts + timedelta(minutes=duration)
    problems, mine = [], None
    for other in _all(c, "SELECT e.*, co.code FROM exams e JOIN courses co ON co.id=e.course_id WHERE e.is_online=0"):
        if exclude_id and other["id"] == exclude_id:
            continue
        o_start = db.pdt(other["starts_at"])
        o_end = o_start + timedelta(minutes=other["duration_minutes"])
        if not (starts < o_end and o_start < end):
            continue
        if other["room"].strip().lower() == room.strip().lower():
            problems.append(f"Room {room} is already used by {other['code']} at that time.")
        if mine is None:
            mine = _students_of(c, course_id)
        shared = mine & _students_of(c, other["course_id"])
        if shared and other["course_id"] != course_id:
            problems.append(f"{len(shared)} student(s) would have {other['code']} at the same time.")
    return problems


def _can_manage(c, user, course_id):
    course = _one(c, "SELECT * FROM courses WHERE id=?", (course_id,))
    if not course:
        raise AppError("Course not found.", 404)
    if user["role"] == "teacher" and course["teacher_id"] != user["id"]:
        raise AppError("You can only manage exams of your own courses.", 403)
    return course


def create_exam(user, course_id, title, exam_type, starts_at, duration, room):
    _need(user, "admin", "teacher")
    if exam_type not in ("midterm", "final"):
        raise AppError("Exam type must be midterm or final.", 400)
    if duration <= 0 or not (room or "").strip():
        raise AppError("Duration must be positive and a room or hall is required.", 400)
    with db.tx() as c:
        course = _can_manage(c, user, course_id)
        clashes = _find_clashes(c, course_id, starts_at, duration, room)
        if clashes:
            raise AppError("Clash found: " + " ".join(clashes), 409)
        title = (title or "").strip() or f"{exam_type.title()} - {course['title']}"
        c.execute("INSERT INTO exams(course_id,title,type,starts_at,duration_minutes,room,total_marks,is_online) VALUES(?,?,?,?,?,?,100,0)",
                  (course_id, title, exam_type, db.ts(starts_at), duration, room.strip()))
        audit(c, user["email"], "EXAM_ADD", f"{course['code']} {db.ts(starts_at)} {room}")


def parse_mcq_text(text):
    """One question per line:  question | a | b | c | d | correct letter | marks"""
    out = []
    for n, line in enumerate([ln.strip() for ln in (text or "").splitlines() if ln.strip()], 1):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 6:
            raise AppError(f"Line {n}: use  question | A | B | C | D | correct letter | marks", 400)
        correct = parts[5].lower()
        try:
            marks = int(parts[6]) if len(parts) > 6 and parts[6] else 1
        except ValueError:
            raise AppError(f"Line {n}: marks must be a number.", 400)
        if correct not in OPTIONS or not all(parts[:5]) or marks < 1:
            raise AppError(f"Line {n}: the correct answer must be a, b, c or d, and no field can be empty.", 400)
        out.append({"text": parts[0], "a": parts[1], "b": parts[2], "c": parts[3], "d": parts[4], "correct": correct, "marks": marks})
    return out


def create_online_exam(user, course_id, title, exam_type, duration, opens_at, closes_at, questions):
    _need(user, "admin", "teacher")
    if len(questions) < 10:
        raise AppError("An online MCQ exam needs at least 10 questions.", 400)
    if not closes_at or closes_at <= opens_at:
        raise AppError("The closing time must be after the opening time.", 400)
    if duration <= 0:
        raise AppError("Duration must be positive.", 400)
    with db.tx() as c:
        course = _can_manage(c, user, course_id)
        title = (title or "").strip() or f"Online {exam_type.title()} - {course['title']}"
        total = sum(int(q["marks"]) for q in questions)
        cur = c.execute("INSERT INTO exams(course_id,title,type,starts_at,duration_minutes,room,total_marks,is_online,opens_at,closes_at,is_datesheet_published) "
                        "VALUES(?,?,?,?,?,'Online',?,1,?,?,1)",
                        (course_id, title, exam_type, db.ts(opens_at), duration, total, db.ts(opens_at), db.ts(closes_at)))
        for q in questions:
            c.execute("INSERT INTO questions(exam_id,text,option_a,option_b,option_c,option_d,correct_option,marks) VALUES(?,?,?,?,?,?,?,?)",
                      (cur.lastrowid, q["text"], q["a"], q["b"], q["c"], q["d"], q["correct"], int(q["marks"])))
        audit(c, user["email"], "ONLINE_EXAM_ADD", f"{course['code']} {len(questions)} questions")


def set_online_window(user, exam_id, opens_at, closes_at):
    _need(user, "admin", "teacher")
    if closes_at <= opens_at:
        raise AppError("The closing time must be after the opening time.", 400)
    with db.tx() as c:
        exam = _one(c, "SELECT * FROM exams WHERE id=? AND is_online=1", (exam_id,))
        if not exam:
            raise AppError("Online exam not found.", 404)
        _can_manage(c, user, exam["course_id"])
        c.execute("UPDATE exams SET opens_at=?, closes_at=?, starts_at=? WHERE id=?", (db.ts(opens_at), db.ts(closes_at), db.ts(opens_at), exam_id))
        audit(c, user["email"], "ONLINE_WINDOW", f"exam {exam_id} {db.ts(opens_at)} -> {db.ts(closes_at)}")


def update_exam(user, exam_id, starts_at, duration, room, title=None):
    _need(user, "admin", "teacher")
    with db.tx() as c:
        exam = _one(c, "SELECT * FROM exams WHERE id=?", (exam_id,))
        if not exam or exam["is_online"]:
            raise AppError("Date-sheet entry not found.", 404)
        course = _can_manage(c, user, exam["course_id"])
        clashes = _find_clashes(c, exam["course_id"], starts_at, duration, room, exclude_id=exam_id)
        if clashes:
            raise AppError("Clash found: " + " ".join(clashes), 409)
        changed = (room.strip() != exam["room"] or db.ts(starts_at) != exam["starts_at"] or duration != exam["duration_minutes"])
        revised = 1 if (exam["is_datesheet_published"] and changed) else exam["revised"]
        c.execute("UPDATE exams SET starts_at=?, duration_minutes=?, room=?, title=?, revised=? WHERE id=?",
                  (db.ts(starts_at), duration, room.strip(), (title or exam["title"]).strip(), revised, exam_id))
        if exam["is_datesheet_published"] and changed:
            for sid in _students_of(c, exam["course_id"]):
                notify(c, sid, f"Date sheet REVISED: {course['code']} is now {starts_at:%d %b %H:%M} in {room.strip()}.")
        audit(c, user["email"], "EXAM_EDIT", f"{course['code']} -> {db.ts(starts_at)} {room}")


def publish_datesheet(user):
    _need(user, "admin")
    with db.tx() as c:
        exams = _all(c, "SELECT e.* FROM exams e JOIN courses co ON co.id=e.course_id WHERE e.is_online=0 AND co.semester=?", (config.SEMESTER,))
        problems = []
        for e in exams:
            for p in _find_clashes(c, e["course_id"], db.pdt(e["starts_at"]), e["duration_minutes"], e["room"], exclude_id=e["id"]):
                if p not in problems:
                    problems.append(p)
        if problems:
            raise AppError("Not published. Fix these clashes first: " + " ".join(problems), 409)
        c.execute("UPDATE exams SET is_datesheet_published=1, revised=0 WHERE is_online=0 AND course_id IN (SELECT id FROM courses WHERE semester=?)", (config.SEMESTER,))
        told = set()
        for e in exams:
            for sid in _students_of(c, e["course_id"]):
                if sid not in told:
                    notify(c, sid, "Your exam date sheet has been published. Check My Date Sheet.")
                    told.add(sid)
        audit(c, user["email"], "DATESHEET_PUBLISH", f"{len(exams)} entries")
    return len(exams)


def datesheet_for_student(user):
    _need(user, "student")
    with db.read() as c:
        paid = _fee_paid(c, user["id"])
        rows = _all(c, "SELECT e.id,e.title,e.type,e.starts_at,e.duration_minutes,e.room,e.is_online,e.revised,co.code,co.title course_title "
                       "FROM exams e JOIN courses co ON co.id=e.course_id "
                       "JOIN registrations r ON r.course_id=e.course_id AND r.student_id=? AND r.status='registered' "
                       "WHERE e.is_datesheet_published=1 ORDER BY e.starts_at", (user["id"],))
    for r in rows:
        r["status"] = "Revised" if r["revised"] else "Scheduled"
        r["blocked"] = not paid
        r["note"] = "" if paid else "Exam entry blocked: fee unpaid"
    return rows


def list_exams_staff(user):
    _need(user, "admin", "teacher")
    with db.read() as c:
        sql = ("SELECT e.*, co.code course_code, co.title course_title, co.semester course_semester, "
               "(SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id) n_questions "
               "FROM exams e JOIN courses co ON co.id=e.course_id ")
        if user["role"] == "teacher":
            return _all(c, sql + "WHERE co.teacher_id=? ORDER BY e.starts_at", (user["id"],))
        return _all(c, sql + "ORDER BY e.is_online, e.starts_at")


def datesheet_clashes(user):
    _need(user, "admin")
    out = []
    with db.read() as c:
        for e in _all(c, "SELECT e.*, co.code FROM exams e JOIN courses co ON co.id=e.course_id WHERE e.is_online=0 AND co.semester=?", (config.SEMESTER,)):
            for p in _find_clashes(c, e["course_id"], db.pdt(e["starts_at"]), e["duration_minutes"], e["room"], exclude_id=e["id"]):
                out.append(f"{e['code']}: {p}")
    return out


# ------------------------------------------------------------------ online exams
def _deadline(attempt, exam):
    end = db.pdt(attempt["started_at"]) + timedelta(minutes=exam["duration_minutes"])
    closes = db.pdt(exam["closes_at"])
    return min(end, closes) if closes else end


def _eligible_exam(c, user, exam_id):
    exam = _one(c, "SELECT e.*, co.code course_code FROM exams e JOIN courses co ON co.id=e.course_id WHERE e.id=? AND e.is_online=1", (exam_id,))
    if not exam:
        raise AppError("Online exam not found.", 404)
    if not c.execute("SELECT 1 FROM registrations WHERE student_id=? AND course_id=? AND status='registered'", (user["id"], exam["course_id"])).fetchone():
        raise AppError("You are not registered in this course, so you cannot take its exam.", 403)
    if not _fee_paid(c, user["id"]):
        raise AppError("Exam entry blocked: fee unpaid.", 403)
    return exam


def _finalize(c, attempt, exam, status):
    answers = json.loads(attempt["answers"] or "{}")
    score = total = 0
    for q in _all(c, "SELECT id,correct_option,marks FROM questions WHERE exam_id=?", (exam["id"],)):
        total += q["marks"]
        if answers.get(str(q["id"])) == q["correct_option"]:
            score += q["marks"]
    letter, _ = grade_for(score * 100 / total if total else 0)
    c.execute("UPDATE exam_attempts SET score=?, status=?, submitted_at=? WHERE id=?", (score, status, db.ts(db.now()), attempt["id"]))
    course = _one(c, "SELECT semester FROM courses WHERE id=?", (exam["course_id"],))
    c.execute("INSERT INTO results(exam_id,student_id,semester,marks,total_marks,grade) VALUES(?,?,?,?,?,?) "
              "ON CONFLICT(exam_id,student_id) DO UPDATE SET marks=excluded.marks,total_marks=excluded.total_marks,grade=excluded.grade",
              (exam["id"], attempt["student_id"], course["semester"], score, total, letter))
    return score, total


def _expire(c, attempt, exam):
    if attempt["status"] == "in progress" and db.now() > _deadline(attempt, exam):
        _finalize(c, attempt, exam, "auto-submitted")
        return True
    return False


def online_exams_for_student(user):
    _need(user, "student")
    out = []
    now = db.now()
    with db.tx() as c:
        paid = _fee_paid(c, user["id"])
        exams = _all(c, "SELECT e.*, co.code course_code, co.title course_title FROM exams e JOIN courses co ON co.id=e.course_id "
                        "JOIN registrations r ON r.course_id=e.course_id AND r.student_id=? AND r.status='registered' "
                        "WHERE e.is_online=1 ORDER BY e.opens_at", (user["id"],))
        for e in exams:
            att = _one(c, "SELECT * FROM exam_attempts WHERE exam_id=? AND student_id=?", (e["id"], user["id"]))
            if att:
                _expire(c, att, e)
                att = _one(c, "SELECT * FROM exam_attempts WHERE id=?", (att["id"],))
            if not paid:
                state, note = "blocked", "Exam entry blocked: fee unpaid."
            elif att and att["status"] != "in progress":
                state, note = "done", "You have already submitted this exam. One attempt only."
            elif att:
                state, note = "in_progress", "You started this exam. Continue where you left off."
            elif now < db.pdt(e["opens_at"]):
                state, note = "not_open", f"Opens at {db.pdt(e['opens_at']):%d %b %H:%M}."
            elif now > db.pdt(e["closes_at"]):
                state, note = "closed", "The exam window has closed."
            else:
                state, note = "open", f"Open until {db.pdt(e['closes_at']):%d %b %H:%M}."
            out.append({"id": e["id"], "title": e["title"], "course_code": e["course_code"], "course_title": e["course_title"],
                        "duration": e["duration_minutes"], "total_marks": e["total_marks"], "state": state, "note": note})
    return out


def start_exam(user, exam_id):
    """The start time is stored on the server. Reopening or refreshing returns the SAME attempt."""
    _need(user, "student")
    with db.tx() as c:
        exam = _eligible_exam(c, user, exam_id)
        att = _one(c, "SELECT * FROM exam_attempts WHERE exam_id=? AND student_id=?", (exam_id, user["id"]))
        if att:
            if _expire(c, att, exam):
                raise AppError("Your time is over. Your saved answers were submitted automatically.", 409)
            if att["status"] != "in progress":
                raise AppError("You already took this exam. Only one attempt is allowed.", 409)
            return att["id"]
        now = db.now()
        if now < db.pdt(exam["opens_at"]):
            raise AppError(f"This exam opens at {db.pdt(exam['opens_at']):%d %b %H:%M}.", 403)
        if now > db.pdt(exam["closes_at"]):
            raise AppError("The exam window has closed.", 403)
        cur = c.execute("INSERT INTO exam_attempts(exam_id,student_id,started_at,answers,status) VALUES(?,?,?,?, 'in progress')",
                        (exam_id, user["id"], db.ts(now), "{}"))
        return cur.lastrowid


def attempt_payload(user, exam_id):
    """What the browser may see. Correct answers are never included. Order is shuffled per student."""
    _need(user, "student")
    with db.read() as c:
        exam = _eligible_exam(c, user, exam_id)
        att = _one(c, "SELECT * FROM exam_attempts WHERE exam_id=? AND student_id=?", (exam_id, user["id"]))
        if not att:
            raise AppError("Start the exam first.", 409)
        qs = _all(c, "SELECT id,text,option_a,option_b,option_c,option_d,marks FROM questions WHERE exam_id=? ORDER BY id", (exam_id,))
    rng = random.Random(att["id"] * 7919)
    rng.shuffle(qs)
    questions = []
    for q in qs:
        opts = [(k, q[f"option_{k}"]) for k in OPTIONS]
        random.Random(att["id"] * 31 + q["id"]).shuffle(opts)
        questions.append({"id": q["id"], "text": q["text"], "marks": q["marks"], "options": opts})
    deadline = _deadline(att, exam)
    return {"attempt_id": att["id"], "title": exam["title"], "course_code": exam["course_code"], "status": att["status"],
            "deadline": db.ts(deadline), "remaining": max(0, int((deadline - db.now()).total_seconds())),
            "answers": json.loads(att["answers"] or "{}"), "questions": questions}


def _clean(c, exam_id, raw):
    valid = {str(r["id"]) for r in c.execute("SELECT id FROM questions WHERE exam_id=?", (exam_id,))}
    return {str(k): str(v).lower() for k, v in (raw or {}).items() if str(k) in valid and str(v).lower() in OPTIONS}


def save_answers(user, exam_id, raw):
    _need(user, "student")
    with db.tx() as c:
        exam = _eligible_exam(c, user, exam_id)
        att = _one(c, "SELECT * FROM exam_attempts WHERE exam_id=? AND student_id=?", (exam_id, user["id"]))
        if not att:
            raise AppError("Start the exam first.", 409)
        if _expire(c, att, exam):
            raise AppError("Time is over. Your answers were submitted automatically.", 409)
        if att["status"] != "in progress":
            raise AppError("This exam was already submitted.", 409)
        c.execute("UPDATE exam_attempts SET answers=? WHERE id=?", (json.dumps(_clean(c, exam_id, raw)), att["id"]))


def submit_exam(user, exam_id, raw=None):
    _need(user, "student")
    late = False
    with db.tx() as c:
        exam = _eligible_exam(c, user, exam_id)
        att = _one(c, "SELECT * FROM exam_attempts WHERE exam_id=? AND student_id=?", (exam_id, user["id"]))
        if not att:
            raise AppError("This exam was never started.", 409)
        if att["status"] != "in progress":
            raise AppError("You already submitted this exam.", 409)
        if db.now() > _deadline(att, exam):
            _finalize(c, att, exam, "auto-submitted")   # late: the new answers are rejected, saved ones are graded
            late = True
        else:
            if raw is not None:
                c.execute("UPDATE exam_attempts SET answers=? WHERE id=?", (json.dumps(_clean(c, exam_id, raw)), att["id"]))
                att = _one(c, "SELECT * FROM exam_attempts WHERE id=?", (att["id"],))
            _finalize(c, att, exam, "submitted")
    if late:
        raise AppError("Time was already over. This late submission was rejected; your earlier saved answers were graded.", 409)
    return "Exam submitted. Your result will appear after the admin publishes results."


def expire_attempt_if_due(user, exam_id):
    """Called by the exam page every second. True when the server deadline has passed."""
    with db.tx() as c:
        exam = _one(c, "SELECT * FROM exams WHERE id=?", (exam_id,))
        att = _one(c, "SELECT * FROM exam_attempts WHERE exam_id=? AND student_id=?", (exam_id, user["id"]))
        return bool(exam and att and _expire(c, att, exam))


# ------------------------------------------------------------------ results, GPA, CGPA
def _pct(marks, total):
    return marks * 100 / total if total else 0.0


def published_results(user):
    _need(user, "student")
    with db.read() as c:
        rows = _all(c, "SELECT r.marks,r.total_marks,r.grade,e.title exam_title,co.code,co.title course_title,co.semester,co.credit_hours "
                       "FROM results r JOIN exams e ON e.id=r.exam_id JOIN courses co ON co.id=e.course_id "
                       "WHERE r.student_id=? AND r.published_at IS NOT NULL ORDER BY co.semester,co.code,e.starts_at", (user["id"],))
    for r in rows:
        r["percentage"] = round(_pct(r["marks"], r["total_marks"]), 2)
    return rows


def gpa_summary(user):
    """Course grade = average of its published exam percentages. GPA/CGPA are weighted by credit hours."""
    rows = published_results(user)
    by_course = {}
    for r in rows:
        d = by_course.setdefault(r["code"], {"semester": r["semester"], "code": r["code"], "title": r["course_title"],
                                             "credits": r["credit_hours"], "pcts": []})
        d["pcts"].append(_pct(r["marks"], r["total_marks"]))
    sems = {}
    for d in by_course.values():
        pct = sum(d["pcts"]) / len(d["pcts"])
        letter, pts = grade_for(pct)
        s = sems.setdefault(d["semester"], {"points": 0.0, "credits": 0, "courses": []})
        s["points"] += pts * d["credits"]
        s["credits"] += d["credits"]
        s["courses"].append({"code": d["code"], "title": d["title"], "credits": d["credits"], "percentage": round(pct, 2), "grade": letter, "points": pts})
    out, run_p, run_c = [], 0.0, 0
    for sem in sorted(sems):
        s = sems[sem]
        run_p += s["points"]
        run_c += s["credits"]
        out.append({"semester": sem, "gpa": round(s["points"] / s["credits"], 2) if s["credits"] else 0.0,
                    "credits": s["credits"], "running_cgpa": round(run_p / run_c, 2), "courses": s["courses"]})
    return {"semesters": out, "cgpa": round(run_p / run_c, 2) if run_c else 0.0, "total_points": run_p, "total_credits": run_c}


def enter_marks(user, exam_id, marks_by_roll):
    """Admin or the course teacher types marks for an exam (used for paper exams)."""
    _need(user, "admin", "teacher")
    with db.tx() as c:
        exam = _one(c, "SELECT * FROM exams WHERE id=?", (exam_id,))
        if not exam:
            raise AppError("Exam not found.", 404)
        course = _can_manage(c, user, exam["course_id"])
        total = exam["total_marks"]
        n = 0
        for roll, marks in marks_by_roll.items():
            if marks is None:
                continue
            if not isinstance(marks, (int, float)) or marks < 0 or marks > total:
                raise AppError(f"Marks for {roll} must be between 0 and {total}.", 400)
            stu = _one(c, "SELECT id FROM users WHERE roll_number=? AND role='student'", (roll,))
            if not stu:
                continue
            letter, _ = grade_for(_pct(marks, total))
            pub = db.ts(db.now()) if exam["is_result_published"] else None
            old = _one(c, "SELECT marks FROM results WHERE exam_id=? AND student_id=?", (exam_id, stu["id"]))
            c.execute("INSERT INTO results(exam_id,student_id,semester,marks,total_marks,grade,published_at) VALUES(?,?,?,?,?,?,?) "
                      "ON CONFLICT(exam_id,student_id) DO UPDATE SET marks=excluded.marks,total_marks=excluded.total_marks,grade=excluded.grade",
                      (exam_id, stu["id"], course["semester"], int(marks), total, letter, pub))
            if old and old["marks"] != int(marks):
                audit(c, user["email"], "MARK_CORRECT", f"{roll} {course['code']} {old['marks']}->{int(marks)}")
                if exam["is_result_published"]:
                    notify(c, stu["id"], f"Your mark in {course['code']} was corrected. GPA updated.")
            n += 1
        audit(c, user["email"], "MARKS_ENTER", f"{course['code']} exam {exam_id} rows={n}")
    return n


def publish_results(user, exam_id):
    _need(user, "admin")
    with db.tx() as c:
        exam = _one(c, "SELECT e.*, co.code FROM exams e JOIN courses co ON co.id=e.course_id WHERE e.id=?", (exam_id,))
        if not exam:
            raise AppError("Exam not found.", 404)
        n = c.execute("SELECT COUNT(*) n FROM results WHERE exam_id=?", (exam_id,)).fetchone()["n"]
        if n == 0:
            raise AppError("There are no marks for this exam yet. Enter marks or let students finish the exam first.", 409)
        c.execute("UPDATE exams SET is_result_published=1 WHERE id=?", (exam_id,))
        c.execute("UPDATE results SET published_at=? WHERE exam_id=? AND published_at IS NULL", (db.ts(db.now()), exam_id))
        for r in _all(c, "SELECT student_id FROM results WHERE exam_id=?", (exam_id,)):
            notify(c, r["student_id"], f"Results published for {exam['code']} - {exam['title']}.")
        audit(c, user["email"], "RESULTS_PUBLISH", f"{exam['code']} exam {exam_id} rows={n}")
    return n


def exam_results_staff(user, exam_id):
    _need(user, "admin", "teacher")
    with db.read() as c:
        exam = _one(c, "SELECT * FROM exams WHERE id=?", (exam_id,))
        if not exam:
            raise AppError("Exam not found.", 404)
        _can_manage(c, user, exam["course_id"])
        enrolled = _all(c, "SELECT u.roll_number,u.name FROM registrations r JOIN users u ON u.id=r.student_id "
                           "WHERE r.course_id=? AND r.status='registered' ORDER BY u.roll_number", (exam["course_id"],))
        have = {r["roll_number"]: r for r in _all(c, "SELECT u.roll_number,r.marks,r.grade,r.published_at FROM results r "
                                                     "JOIN users u ON u.id=r.student_id WHERE r.exam_id=?", (exam_id,))}
        rows = [{"roll_number": s["roll_number"], "name": s["name"], "marks": have.get(s["roll_number"], {}).get("marks"),
                 "grade": have.get(s["roll_number"], {}).get("grade"), "published": bool(have.get(s["roll_number"], {}).get("published_at"))}
                for s in enrolled]
        for roll, r in have.items():   # results of students who are no longer enrolled still show
            if roll not in {x["roll_number"] for x in rows}:
                rows.append({"roll_number": roll, "name": "", "marks": r["marks"], "grade": r["grade"], "published": bool(r["published_at"])})
        pcts = [_pct(r["marks"], exam["total_marks"]) for r in rows if r["marks"] is not None]
    stats = {"count": len(pcts), "average": round(sum(pcts) / len(pcts), 2) if pcts else 0,
             "highest": round(max(pcts), 2) if pcts else 0, "lowest": round(min(pcts), 2) if pcts else 0}
    return exam, rows, stats


# ------------------------------------------------------------------ notifications + misc
def my_notifications(user, mark_read=False):
    with db.tx() as c:
        rows = _all(c, "SELECT id,message,created_at,is_read FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", (user["id"],))
        if mark_read:
            c.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (user["id"],))
    return rows


def unread_count(user):
    with db.read() as c:
        return c.execute("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND is_read=0", (user["id"],)).fetchone()["n"]


def public_numbers():
    """Anonymous totals for the login page hero."""
    with db.read() as c:
        return {"students": c.execute("SELECT COUNT(*) n FROM users WHERE role='student'").fetchone()["n"],
                "courses": c.execute("SELECT COUNT(*) n FROM courses WHERE semester=?", (config.SEMESTER,)).fetchone()["n"],
                "seats": c.execute("SELECT COALESCE(SUM(total_seats-enrolled_count),0) n FROM courses WHERE semester=?", (config.SEMESTER,)).fetchone()["n"]}


def reset_demo(user):
    """Re-seed all demo data but keep every logged-in session alive."""
    _need(user, "admin")
    from . import seed
    with db.read() as c:
        keep = _all(c, "SELECT * FROM sessions")
    seed.run()
    with db.tx() as c:
        for s in keep:
            c.execute("INSERT OR IGNORE INTO sessions(jti,user_id,expires_at) VALUES(?,?,?)", (s["jti"], s["user_id"], s["expires_at"]))
        audit(c, user["email"], "DEMO_RESET", "all demo data re-seeded")
    invalidate_cache()
