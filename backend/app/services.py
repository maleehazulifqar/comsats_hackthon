"""Business logic. Routes sirf yahan ke functions call karte hain."""
import csv
import io
import secrets
import threading
import time
from datetime import date, datetime, timedelta

from flask import current_app
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import (Challan, Course, Exam, ExamAttempt, Question, Registration,
                     RegistrationWindow, Result, User)

GRADE_SCALE = [(90, "A", 4.0), (80, "B", 3.0), (70, "C", 2.0), (60, "D", 1.0), (0, "F", 0.0)]
OPTIONS = ("a", "b", "c", "d")


class RegError(Exception):
    """Expected errors. app/__init__.py inhe JSON response mein convert karta hai."""

    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg = msg
        self.code = code


def grade_for(pct):
    for min_pct, letter, points in GRADE_SCALE:
        if pct >= min_pct:
            return letter, points
    return "F", 0.0


def _int(value, name):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise RegError(f"{name} sahi number nahi hai.", 400)


def parse_dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise RegError("Date/time ka format galat hai.", 400)


def commit_or_conflict(msg):
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise RegError(msg, 409)


# ---------------- Course list cache (short TTL) ----------------
_cache = {}
_cache_lock = threading.Lock()


def invalidate_cache():
    with _cache_lock:
        _cache.clear()


def course_summary(c):
    return {
        "id": c.id,
        "code": c.code,
        "title": c.title,
        "credit_hours": c.credit_hours,
        "total_seats": c.total_seats,
        "seats_left": max(0, c.total_seats - c.enrolled_count),
    }


def course_page(semester, page, per_page):
    key = (semester, page, per_page)
    ttl = current_app.config["COURSE_CACHE_SECONDS"]
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    q = Course.query.filter_by(semester=semester).order_by(Course.code)
    total = q.count()
    rows = q.offset((page - 1) * per_page).limit(per_page).all()
    data = {"items": [course_summary(c) for c in rows], "total": total}
    with _cache_lock:
        _cache[key] = (now, data)
    return data


# ---------------- Registration window & staggered slots ----------------
def get_window(semester=None):
    semester = semester or current_app.config["SEMESTER"]
    w = RegistrationWindow.query.filter_by(semester=semester).first()
    if not w:
        w = RegistrationWindow(semester=semester, is_open=False)
        db.session.add(w)
        db.session.commit()
    return w


def slot_for(student):
    try:
        number = int(student.roll_number.split("-")[-1])
    except (AttributeError, ValueError):
        number = 1
    return max(0, (number - 1) // current_app.config["SLOT_SIZE"])


def window_info(student):
    w = get_window(student.semester)
    now = datetime.now()
    slot = slot_for(student)
    gap = current_app.config["SLOT_GAP_MINUTES"]
    slot_opens = w.start_time + timedelta(minutes=slot * gap) if w.start_time else None
    allowed, message = True, "Registration open hai."
    if not w.is_open:
        allowed, message = False, "Registration window abhi band hai."
    elif w.end_time and now > w.end_time:
        allowed, message = False, "Registration window khatam ho chuki hai."
    elif slot_opens and now < slot_opens:
        allowed, message = False, f"Aap ka slot {slot_opens:%H:%M} par khulega."
    return {
        "is_open": w.is_open,
        "allowed": allowed,
        "message": message,
        "slot": slot + 1,
        "slot_opens_at": slot_opens.isoformat() if slot_opens else None,
        "start_time": w.start_time.isoformat() if w.start_time else None,
        "end_time": w.end_time.isoformat() if w.end_time else None,
    }


def update_window(d):
    w = get_window()
    if "is_open" in d:
        w.is_open = bool(d["is_open"])
    if "start_time" in d:
        w.start_time = parse_dt(d["start_time"])
    if "end_time" in d:
        w.end_time = parse_dt(d["end_time"])
    db.session.commit()
    return w


# ---------------- Fees & challans ----------------
def current_challan(student):
    return Challan.query.filter_by(student_id=student.id).order_by(Challan.id.desc()).first()


def fee_paid(student):
    c = current_challan(student)
    return bool(c and c.status == "paid")


def challan_dict(c):
    return {
        "id": c.id,
        "challan_number": c.challan_number,
        "amount": c.amount,
        "due_date": c.due_date.isoformat(),
        "status": c.status,
        "paid_at": c.paid_at.isoformat() if c.paid_at else None,
        # verification code sirf paid challan par dikhta hai
        "verification_code": c.verification_code if c.status == "paid" else None,
    }


def pay_challan(student, challan_id):
    c = db.session.get(Challan, challan_id)
    if not c or c.student_id != student.id:
        raise RegError("Challan nahi mila.", 404)
    if c.status == "rejected":
        raise RegError("Yeh challan reject ho chuka hai. Admin office se rabta karein.", 409)
    if c.status == "paid":
        return c, "Fee pehle hi paid hai. Dobara payment nahi hoti."
    code = secrets.token_hex(4).upper()
    # Conditional update: sirf wohi request jeet sakti hai jo status 'generated' se 'paid' karti hai
    res = db.session.execute(
        update(Challan)
        .where(Challan.id == c.id, Challan.status == "generated")
        .values(status="paid", paid_at=datetime.now(), verification_code=code)
        .execution_options(synchronize_session=False)
    )
    db.session.commit()
    db.session.refresh(c)
    if res.rowcount == 1:
        return c, f"Payment kamyab. Aap ka verification code: {code}"
    return c, "Fee pehle hi paid ho chuki hai (duplicate payment nahi hui)."


def verify_challan(number, code):
    c = Challan.query.filter_by(challan_number=number).first()
    if not c:
        return "invalid", "Challan number maujood nahi hai. Yeh fake ho sakta hai."
    if c.status == "rejected":
        return "rejected", "Yeh challan admin ne reject kiya hai."
    if c.status == "generated":
        return "unpaid", "Challan genuine hai lekin fee abhi unpaid hai."
    if code and code == (c.verification_code or ""):
        return "paid", "Genuine aur paid challan."
    return "invalid", "Verification code galat hai."


def reject_challan(challan_id):
    c = db.session.get(Challan, challan_id)
    if not c:
        raise RegError("Challan nahi mila.", 404)
    c.status = "rejected"
    db.session.commit()
    return c


# ---------------- Course registration ----------------
def credits_taken(student_id):
    total = (
        db.session.query(func_sum_credits())
        .select_from(Registration)
        .join(Course, Registration.course_id == Course.id)
        .filter(Registration.student_id == student_id, Registration.status == "registered")
        .scalar()
    )
    return int(total or 0)


def func_sum_credits():
    from sqlalchemy import func
    return func.coalesce(func.sum(Course.credit_hours), 0)


def register_course(student, course_id):
    info = window_info(student)
    if not info["allowed"]:
        raise RegError(info["message"], 403)
    if student.is_defaulter:
        raise RegError("Aap defaulter flag par hain. Registration band hai.", 403)
    challan = current_challan(student)
    if not challan or challan.status != "paid":
        raise RegError("Fee unpaid hai. Pehle fee challan pay karein.", 403)
    course = db.session.get(Course, course_id)
    if not course or course.semester != student.semester:
        raise RegError("Yeh course is semester ke liye available nahi hai.", 404)
    existing = Registration.query.filter_by(student_id=student.id, course_id=course.id).first()
    if existing and existing.status in ("registered", "waitlisted"):
        raise RegError("Aap is course mein pehle se registered ya waitlisted hain.", 409)
    max_cr = current_app.config["MAX_CREDIT_HOURS"]
    if credits_taken(student.id) + course.credit_hours > max_cr:
        raise RegError(f"Credit limit exceed. Maximum {max_cr} credit hours allowed hain.", 409)

    try:
        # Atomic seat claim: read-then-write nahi. Database khud check karke increment karta hai.
        seat = db.session.execute(
            update(Course)
            .where(Course.id == course.id, Course.enrolled_count < Course.total_seats)
            .values(enrolled_count=Course.enrolled_count + 1)
            .execution_options(synchronize_session=False)
        )
        claimed = seat.rowcount == 1
        status = "registered" if claimed else "waitlisted"
        if existing:
            existing.status = status
            existing.created_at = datetime.now()
        else:
            db.session.add(Registration(student_id=student.id, course_id=course.id, status=status))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise RegError("Duplicate request. Aap pehle hi is course mein hain.", 409)
    invalidate_cache()
    if claimed:
        return "registered", "Course register ho gaya."
    return "waitlisted", "Course full hai. Aap waitlist mein hain; seat khali hone par automatic mil jayegi."


def drop_course(student, reg_id):
    w = get_window(student.semester)
    if not w.is_open or (w.end_time and datetime.now() > w.end_time):
        raise RegError("Registration window band hai, ab course drop nahi ho sakta.", 403)
    reg = db.session.get(Registration, reg_id)
    if not reg or reg.student_id != student.id or reg.status not in ("registered", "waitlisted"):
        raise RegError("Registration nahi mili.", 404)
    was_registered = reg.status == "registered"
    reg.status = "dropped"
    if was_registered:
        db.session.execute(
            update(Course)
            .where(Course.id == reg.course_id)
            .values(enrolled_count=Course.enrolled_count - 1)
            .execution_options(synchronize_session=False)
        )
        waiting = (Registration.query.filter_by(course_id=reg.course_id, status="waitlisted")
                   .order_by(Registration.created_at, Registration.id).all())
        max_cr = current_app.config["MAX_CREDIT_HOURS"]
        for cand in waiting:
            if credits_taken(cand.student_id) + cand.course.credit_hours > max_cr:
                continue
            claimed = db.session.execute(
                update(Course)
                .where(Course.id == reg.course_id, Course.enrolled_count < Course.total_seats)
                .values(enrolled_count=Course.enrolled_count + 1)
                .execution_options(synchronize_session=False)
            ).rowcount == 1
            if claimed:
                cand.status = "registered"  # pehla eligible waitlisted student seat le gaya
                break
    db.session.commit()
    invalidate_cache()
    return "Course drop ho gaya."


def my_registrations(student):
    rows = (db.session.query(Registration, Course)
            .join(Course, Registration.course_id == Course.id)
            .filter(Registration.student_id == student.id, Registration.status != "dropped")
            .order_by(Registration.created_at).all())
    items = [{"id": r.id, "status": r.status,
              "course": {"id": c.id, "code": c.code, "title": c.title, "credit_hours": c.credit_hours}}
             for r, c in rows]
    total = sum(i["course"]["credit_hours"] for i in items if i["status"] == "registered")
    return items, total


def create_course(d):
    code = (d.get("code") or "").strip().upper()
    title = (d.get("title") or "").strip()
    if not code or not title:
        raise RegError("Course code aur title zaroori hain.", 400)
    if Course.query.filter_by(code=code).first():
        raise RegError("Yeh course code pehle se maujood hai.", 409)
    course = Course(
        code=code, title=title,
        credit_hours=_int(d.get("credit_hours", 3), "credit_hours"),
        semester=_int(d.get("semester", current_app.config["SEMESTER"]), "semester"),
        total_seats=_int(d.get("total_seats", 30), "total_seats"),
        enrolled_count=0,
    )
    db.session.add(course)
    db.session.commit()
    invalidate_cache()
    return course


def update_course(course_id, d):
    course = db.session.get(Course, course_id)
    if not course:
        raise RegError("Course nahi mila.", 404)
    if "total_seats" in d:
        seats = _int(d["total_seats"], "total_seats")
        if seats < course.enrolled_count:
            raise RegError(f"Seats {course.enrolled_count} se kam nahi ho sakti (already enrolled).", 409)
        course.total_seats = seats
    if d.get("title"):
        course.title = d["title"].strip()
    db.session.commit()
    invalidate_cache()
    return course


def search_students(q):
    query = User.query.filter_by(role="student")
    if q:
        like = f"%{q}%"
        query = query.filter(or_(User.name.ilike(like), User.roll_number.ilike(like)))
    return query.order_by(User.roll_number).limit(100).all()


def course_registration_rows(course_id):
    rows = (db.session.query(Registration, User)
            .join(User, Registration.student_id == User.id)
            .filter(Registration.course_id == course_id)
            .order_by(Registration.created_at).all())
    return [(u.roll_number, u.name, r.status,
             r.created_at.isoformat() if r.created_at else "") for r, u in rows]


def csv_text(header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue()


# ---------------- Exams & date sheet ----------------
def students_of(course_id):
    return {r.student_id for r in Registration.query.filter_by(course_id=course_id, status="registered").all()}


def find_clashes(course_id, starts_at, duration, room, exclude_id=None):
    end = starts_at + timedelta(minutes=duration)
    query = Exam.query.filter(Exam.is_online.is_(False))
    if exclude_id:
        query = query.filter(Exam.id != exclude_id)
    problems = []
    my_students = None
    for other in query.all():
        other_end = other.starts_at + timedelta(minutes=other.duration_minutes)
        if not (starts_at < other_end and other.starts_at < end):
            continue
        if other.room == room:
            problems.append(f"Room {room} par {other.title} pehle se overlap karta hai.")
        if my_students is None:
            my_students = students_of(course_id)
        shared = my_students & students_of(other.course_id)
        if shared:
            problems.append(f"{len(shared)} students ka {other.title} ke saath time clash hai.")
    return problems


def build_question(exam_id, q):
    try:
        text = str(q["text"]).strip()
        opts = {k: str(q[k]).strip() for k in OPTIONS}
        correct = str(q["correct"]).strip().lower()
        marks = int(q.get("marks", 1))
    except (KeyError, TypeError, ValueError):
        raise RegError("Question format galat hai. Har question mein text, a, b, c, d, correct, marks hon.", 400)
    if correct not in OPTIONS or not text or not all(opts.values()):
        raise RegError("Question mein text ya sahi option (a/b/c/d) nahi hai.", 400)
    return Question(exam_id=exam_id, text=text, option_a=opts["a"], option_b=opts["b"],
                    option_c=opts["c"], option_d=opts["d"], correct_option=correct, marks=marks)


def create_exam(d):
    course = db.session.get(Course, _int(d.get("course_id"), "course_id"))
    if not course:
        raise RegError("Course nahi mila.", 404)
    exam_type = d.get("type", "midterm")
    if exam_type not in ("midterm", "final"):
        raise RegError("Exam type midterm ya final hona chahiye.", 400)
    title = (d.get("title") or f"{exam_type.title()} - {course.title}").strip()
    duration = _int(d.get("duration_minutes", 60), "duration_minutes")
    if duration <= 0:
        raise RegError("Duration 0 se bada hona chahiye.", 400)

    questions = []
    if d.get("is_online"):
        opens = parse_dt(d.get("opens_at")) or datetime.now()
        closes = parse_dt(d.get("closes_at"))
        if not closes or closes <= opens:
            raise RegError("closes_at, opens_at ke baad hona chahiye.", 400)
        questions = d.get("questions") or []
        if len(questions) < 10:
            raise RegError("Online MCQ exam mein kam az kam 10 questions hon.", 400)
        exam = Exam(course_id=course.id, title=title, type=exam_type, starts_at=opens,
                    duration_minutes=duration, room="Online",
                    total_marks=sum(int(q.get("marks", 1)) for q in questions),
                    is_online=True, opens_at=opens, closes_at=closes,
                    is_datesheet_published=True)
    else:
        starts = parse_dt(d.get("starts_at"))
        if not starts:
            raise RegError("Exam ka start time zaroori hai.", 400)
        room = (d.get("room") or "").strip()
        if not room:
            raise RegError("Room ya hall zaroori hai.", 400)
        clashes = find_clashes(course.id, starts, duration, room)
        if clashes:
            raise RegError("Clash mila: " + " | ".join(clashes), 409)
        exam = Exam(course_id=course.id, title=title, type=exam_type, starts_at=starts,
                    duration_minutes=duration, room=room, total_marks=100,
                    is_online=False, is_datesheet_published=False)

    db.session.add(exam)
    db.session.flush()
    for q in questions:
        db.session.add(build_question(exam.id, q))
    db.session.commit()
    return exam


def update_exam(exam_id, d):
    exam = db.session.get(Exam, exam_id)
    if not exam:
        raise RegError("Exam nahi mila.", 404)
    if exam.is_online:
        raise RegError("Online exam ki details yahan change nahi hoti.", 400)
    room = (d.get("room") or exam.room).strip()
    starts = parse_dt(d.get("starts_at")) or exam.starts_at
    duration = _int(d.get("duration_minutes", exam.duration_minutes), "duration_minutes")
    clashes = find_clashes(exam.course_id, starts, duration, room, exclude_id=exam.id)
    if clashes:
        raise RegError("Clash mila: " + " | ".join(clashes), 409)
    changed = room != exam.room or starts != exam.starts_at or duration != exam.duration_minutes
    exam.room, exam.starts_at, exam.duration_minutes = room, starts, duration
    if d.get("title"):
        exam.title = d["title"].strip()
    if exam.is_datesheet_published and changed:
        exam.revised = True  # student ko Revised dikhega
    db.session.commit()
    return exam


def publish_datesheet():
    exams = Exam.query.filter(Exam.is_online.is_(False)).all()
    problems = []
    for e in exams:
        for p in find_clashes(e.course_id, e.starts_at, e.duration_minutes, e.room, exclude_id=e.id):
            if p not in problems:
                problems.append(p)
    if problems:
        raise RegError("Date sheet publish nahi hui, pehle clash hatayein: " + " | ".join(problems), 409)
    for e in exams:
        e.is_datesheet_published = True
        e.revised = False
    db.session.commit()
    return f"Date sheet publish ho gayi ({len(exams)} entries)."


def exam_row(e, paid):
    return {
        "id": e.id,
        "course_code": e.course.code,
        "course_title": e.course.title,
        "title": e.title,
        "type": e.type,
        "is_online": e.is_online,
        "starts_at": e.starts_at.isoformat(),
        "duration_minutes": e.duration_minutes,
        "room": e.room,
        "status": "Revised" if e.revised else "Scheduled",
        "blocked": not paid,
        "blocked_message": "" if paid else "Exam entry blocked: fee unpaid",
    }


def datesheet_for_student(student):
    course_ids = [r.course_id for r in
                  Registration.query.filter_by(student_id=student.id, status="registered").all()]
    if not course_ids:
        return []
    paid = fee_paid(student)
    exams = (Exam.query.filter(Exam.course_id.in_(course_ids),
                               Exam.is_datesheet_published.is_(True))
             .order_by(Exam.starts_at).all())
    return [exam_row(e, paid) for e in exams]


def admin_exam_dict(e):
    return {
        "id": e.id,
        "course_id": e.course_id,
        "course_code": e.course.code,
        "course_title": e.course.title,
        "title": e.title,
        "type": e.type,
        "starts_at": e.starts_at.isoformat(),
        "duration_minutes": e.duration_minutes,
        "room": e.room,
        "is_online": e.is_online,
        "opens_at": e.opens_at.isoformat() if e.opens_at else None,
        "closes_at": e.closes_at.isoformat() if e.closes_at else None,
        "is_datesheet_published": e.is_datesheet_published,
        "revised": e.revised,
        "is_result_published": e.is_result_published,
    }


# ----- Online exam: start / save / submit -----
def attempt_deadline(attempt, exam):
    end = attempt.started_at + timedelta(minutes=exam.duration_minutes)
    if exam.closes_at and exam.closes_at < end:
        end = exam.closes_at
    return end


def _exam_for_student(student, exam_id):
    exam = db.session.get(Exam, exam_id)
    if not exam or not exam.is_online:
        raise RegError("Online exam nahi mila.", 404)
    reg = Registration.query.filter_by(student_id=student.id, course_id=exam.course_id,
                                       status="registered").first()
    if not reg:
        raise RegError("Aap is course mein registered nahi hain. Exam nahi de sakte.", 403)
    if not fee_paid(student):
        raise RegError("Exam entry blocked: fee unpaid.", 403)
    return exam


def _finalize(attempt, exam, status):
    answers = attempt.answers or {}
    score, total = 0, 0
    for q in exam.questions:
        total += q.marks
        if answers.get(str(q.id)) == q.correct_option:
            score += q.marks
    attempt.score = score
    attempt.status = status
    attempt.submitted_at = datetime.now()
    pct = score * 100 / total if total else 0
    letter, _ = grade_for(pct)
    res = Result.query.filter_by(exam_id=exam.id, student_id=attempt.student_id).first()
    if res:
        res.marks, res.total_marks, res.grade = score, total, letter
    else:
        db.session.add(Result(exam_id=exam.id, student_id=attempt.student_id,
                              semester=exam.course.semester, marks=score,
                              total_marks=total, grade=letter))
    return score, total


def expire_if_due(attempt, exam):
    if attempt.status == "in progress" and datetime.now() > attempt_deadline(attempt, exam):
        _finalize(attempt, exam, "auto-submitted")
        db.session.commit()
        return True
    return False


def _clean_answers(exam, raw):
    if not isinstance(raw, dict):
        raise RegError("answers object hona chahiye.", 400)
    valid = {str(q.id) for q in exam.questions}
    return {str(k): str(v).lower() for k, v in raw.items()
            if str(k) in valid and str(v).lower() in OPTIONS}


def start_exam(student, exam_id):
    exam = _exam_for_student(student, exam_id)
    attempt = ExamAttempt.query.filter_by(exam_id=exam.id, student_id=student.id).first()
    if attempt:
        if expire_if_due(attempt, exam):
            raise RegError("Time khatam ho chuka hai. Aap ke saved answers submit ho gaye.", 409)
        if attempt.status != "in progress":
            raise RegError("Aap yeh exam pehle de chuke hain. Ek hi attempt allowed hai.", 409)
        return attempt, exam  # refresh ke baad same attempt, timer server se
    now = datetime.now()
    if exam.opens_at and now < exam.opens_at:
        raise RegError(f"Exam {exam.opens_at:%d %b %H:%M} par khulega.", 403)
    if exam.closes_at and now > exam.closes_at:
        raise RegError("Exam ka time window band ho chuka hai.", 403)
    attempt = ExamAttempt(exam_id=exam.id, student_id=student.id, started_at=now,
                          answers={}, status="in progress")
    db.session.add(attempt)
    commit_or_conflict("Exam pehle hi start ho chuka hai.")
    return attempt, exam


def attempt_payload(attempt, exam):
    remaining = max(0, int((attempt_deadline(attempt, exam) - datetime.now()).total_seconds()))
    return {
        "exam": {"id": exam.id, "title": exam.title, "course_code": exam.course.code,
                 "duration_minutes": exam.duration_minutes},
        "status": attempt.status,
        "remaining_seconds": remaining,
        "answers": attempt.answers or {},
        "questions": [{"id": q.id, "text": q.text, "marks": q.marks,
                       "options": {"a": q.option_a, "b": q.option_b, "c": q.option_c, "d": q.option_d}}
                      for q in exam.questions],
    }


def save_answers(student, exam_id, raw):
    exam = _exam_for_student(student, exam_id)
    attempt = ExamAttempt.query.filter_by(exam_id=exam.id, student_id=student.id).first()
    if not attempt:
        raise RegError("Pehle exam start karein.", 409)
    if expire_if_due(attempt, exam):
        raise RegError("Time khatam. Answers auto-submit ho gaye.", 409)
    if attempt.status != "in progress":
        raise RegError("Exam submit ho chuka hai.", 409)
    attempt.answers = _clean_answers(exam, raw)
    db.session.commit()
    return attempt


def submit_exam(student, exam_id, raw):
    exam = _exam_for_student(student, exam_id)
    attempt = ExamAttempt.query.filter_by(exam_id=exam.id, student_id=student.id).first()
    if not attempt:
        raise RegError("Exam start nahi hua.", 409)
    if attempt.status != "in progress":
        raise RegError("Aap yeh exam pehle submit kar chuke hain.", 409)
    if datetime.now() > attempt_deadline(attempt, exam):
        # Late submission reject. Pehle se saved answers grade ho jate hain.
        _finalize(attempt, exam, "auto-submitted")
        db.session.commit()
        raise RegError("Time khatam. Late submission reject hua; saved answers auto-submit ho gaye.", 409)
    if raw is not None:
        attempt.answers = _clean_answers(exam, raw)
    score, total = _finalize(attempt, exam, "submitted")
    db.session.commit()
    return {"score": score, "total": total}


# ---------------- Results & CGPA ----------------
def _published_rows(student):
    return (db.session.query(Result, Exam, Course)
            .join(Exam, Result.exam_id == Exam.id)
            .join(Course, Exam.course_id == Course.id)
            .filter(Result.student_id == student.id, Result.published_at.isnot(None))
            .order_by(Course.semester, Course.code, Exam.starts_at).all())


def published_results(student):
    out = []
    for r, e, c in _published_rows(student):
        pct = round(r.marks * 100 / r.total_marks, 2) if r.total_marks else 0
        out.append({"exam_id": e.id, "exam_title": e.title, "course_code": c.code,
                    "course_title": c.title, "semester": c.semester, "marks": r.marks,
                    "total_marks": r.total_marks, "percentage": pct, "grade": r.grade})
    return out


def gpa_summary(student):
    by_course = {}
    for r, e, c in _published_rows(student):
        d = by_course.setdefault(c.id, {"semester": c.semester, "code": c.code, "title": c.title,
                                        "credits": c.credit_hours, "pcts": []})
        d["pcts"].append(r.marks * 100 / r.total_marks if r.total_marks else 0)
    semesters = {}
    for d in by_course.values():
        pct = sum(d["pcts"]) / len(d["pcts"])
        letter, points = grade_for(pct)
        s = semesters.setdefault(d["semester"], {"points": 0.0, "credits": 0, "courses": []})
        s["points"] += points * d["credits"]
        s["credits"] += d["credits"]
        s["courses"].append({"code": d["code"], "title": d["title"], "credits": d["credits"],
                             "percentage": round(pct, 2), "grade": letter, "points": points})
    out, run_pts, run_cr = [], 0.0, 0
    for sem in sorted(semesters):
        s = semesters[sem]
        run_pts += s["points"]
        run_cr += s["credits"]
        out.append({"semester": sem,
                    "gpa": round(s["points"] / s["credits"], 2) if s["credits"] else 0.0,
                    "running_cgpa": round(run_pts / run_cr, 2),
                    "courses": s["courses"]})
    return {
        "semesters": out,
        "cgpa": round(run_pts / run_cr, 2) if run_cr else 0.0,
        "scale": [{"min": m, "grade": g, "points": p} for m, g, p in GRADE_SCALE],
    }


def publish_results(exam_id):
    exam = db.session.get(Exam, exam_id)
    if not exam:
        raise RegError("Exam nahi mila.", 404)
    exam.is_result_published = True
    Result.query.filter_by(exam_id=exam.id).update(
        {"published_at": datetime.now()}, synchronize_session=False)
    db.session.commit()
    return Result.query.filter_by(exam_id=exam.id).count()


def admin_results(exam_id):
    rows = (db.session.query(Result, User)
            .join(User, Result.student_id == User.id)
            .filter(Result.exam_id == exam_id).order_by(User.roll_number).all())
    return [{"id": r.id, "name": u.name, "roll_number": u.roll_number, "marks": r.marks,
             "total_marks": r.total_marks, "grade": r.grade,
             "published": r.published_at is not None} for r, u in rows]


def result_stats(exam_id):
    pcts = [r.marks * 100 / r.total_marks for r in Result.query.filter_by(exam_id=exam_id).all()
            if r.total_marks]
    if not pcts:
        return {"count": 0, "average": 0, "highest": 0, "lowest": 0}
    return {"count": len(pcts), "average": round(sum(pcts) / len(pcts), 2),
            "highest": round(max(pcts), 2), "lowest": round(min(pcts), 2)}


def correct_result(result_id, marks):
    r = db.session.get(Result, result_id)
    if not r:
        raise RegError("Result nahi mila.", 404)
    if marks < 0 or marks > r.total_marks:
        raise RegError(f"Marks 0 se {r.total_marks} ke beech hone chahiye.", 400)
    r.marks = marks
    r.grade = grade_for(marks * 100 / r.total_marks if r.total_marks else 0)[0]
    db.session.commit()
    return r


def results_export_rows(exam_id):
    rows = (db.session.query(Result, User, Exam, Course)
            .join(User, Result.student_id == User.id)
            .join(Exam, Result.exam_id == Exam.id)
            .join(Course, Exam.course_id == Course.id)
            .filter(Result.exam_id == exam_id).order_by(User.roll_number).all())
    return [(u.roll_number, u.name, c.code, e.title, r.marks, r.total_marks, r.grade)
            for r, u, e, c in rows]


# ---------------- Admin stats ----------------
def admin_stats():
    today_start = datetime.combine(date.today(), datetime.min.time())
    full = [c.code for c in Course.query.all()
            if c.total_seats and c.enrolled_count >= 0.8 * c.total_seats]
    return {
        "total_students": User.query.filter_by(role="student").count(),
        "challans_paid": Challan.query.filter_by(status="paid").count(),
        "challans_unpaid": Challan.query.filter_by(status="generated").count(),
        "registrations_today": Registration.query.filter(
            Registration.created_at >= today_start, Registration.status != "dropped").count(),
        "courses_nearly_full": full,
    }
