from flask import Blueprint, Response, current_app, jsonify, make_response, request
from sqlalchemy import or_

from . import services as S
from .extensions import db
from .models import Challan, Course, Exam, Registration, User
from .security import (COOKIE_NAME, api_login_required, current_user, ip_key,
                       make_token, rate_limited, user_key)

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _page_args():
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(100, max(1, request.args.get("per_page", 10, type=int)))
    return page, per_page


def _json():
    return request.get_json(silent=True) or {}


def _csv_response(filename, body):
    return Response(body, mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _user_brief(u):
    return {"id": u.id, "name": u.name, "roll_number": u.roll_number, "email": u.email,
            "role": u.role, "semester": u.semester, "is_defaulter": u.is_defaulter}


def _window_dict(w):
    return {"is_open": w.is_open,
            "start_time": w.start_time.isoformat() if w.start_time else None,
            "end_time": w.end_time.isoformat() if w.end_time else None}


# ---------------- Auth ----------------
@api_bp.post("/auth/login")
@rate_limited((20, 60), ip_key)
def login():
    data = _json()
    ident = (data.get("identifier") or "").strip()
    password = data.get("password") or ""
    user = User.query.filter(or_(User.roll_number == ident, User.email == ident.lower())).first()
    if not user or not user.check_password(password):
        return jsonify(error="Roll number/email ya password galat hai."), 401
    token = make_token(user)
    resp = make_response(jsonify(token=token, user=_user_brief(user)))
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="Lax", max_age=8 * 3600)
    return resp


@api_bp.post("/auth/logout")
def logout():
    resp = make_response(jsonify(ok=True))
    resp.delete_cookie(COOKIE_NAME)
    return resp


@api_bp.get("/auth/me")
@api_login_required()
def me():
    return jsonify(_user_brief(current_user()))


# ---------------- Fees ----------------
@api_bp.get("/fees/my-challan")
@api_login_required("student")
def my_challan():
    c = S.current_challan(current_user())
    return jsonify(challan=S.challan_dict(c) if c else None)


@api_bp.post("/fees/pay/<int:challan_id>")
@api_login_required("student")
def pay(challan_id):
    c, msg = S.pay_challan(current_user(), challan_id)
    return jsonify(message=msg, challan=S.challan_dict(c))


@api_bp.get("/fees/verify/<challan_number>")
def verify(challan_number):
    status, msg = S.verify_challan(challan_number.strip().upper(),
                                   (request.args.get("code") or "").strip().upper())
    return jsonify(status=status, message=msg)


# ---------------- Courses & registrations ----------------
@api_bp.get("/courses")
@api_login_required("student")
def list_courses():
    user = current_user()
    page, per_page = _page_args()
    data = S.course_page(user.semester, page, per_page)
    mine = {r.course_id: r.status for r in Registration.query.filter_by(student_id=user.id).all()}
    items = [dict(item, my_status=mine.get(item["id"])) for item in data["items"]]
    return jsonify(items=items, total=data["total"], page=page, per_page=per_page)


@api_bp.get("/registrations/window")
@api_login_required("student")
def student_window():
    user = current_user()
    info = S.window_info(user)
    info.update(credits_taken=S.credits_taken(user.id),
                max_credits=current_app.config["MAX_CREDIT_HOURS"])
    return jsonify(info)


@api_bp.post("/registrations")
@api_login_required("student")
@rate_limited((10, 60), user_key)
def register():
    data = _json()
    try:
        course_id = int(data.get("course_id"))
    except (TypeError, ValueError):
        return jsonify(error="course_id zaroori hai."), 400
    status, msg = S.register_course(current_user(), course_id)
    return jsonify(status=status, message=msg), 201


@api_bp.get("/registrations/my")
@api_login_required("student")
def my_registrations():
    items, total = S.my_registrations(current_user())
    return jsonify(items=items, total_credits=total,
                   max_credits=current_app.config["MAX_CREDIT_HOURS"])


@api_bp.delete("/registrations/<int:reg_id>")
@api_login_required("student")
def drop(reg_id):
    return jsonify(message=S.drop_course(current_user(), reg_id))


# ---------------- Exams ----------------
@api_bp.get("/exams/datesheet/my")
@api_login_required("student")
def datesheet():
    user = current_user()
    return jsonify(items=S.datesheet_for_student(user), fee_paid=S.fee_paid(user))


@api_bp.post("/exams/<int:exam_id>/start")
@api_login_required("student")
def start_exam(exam_id):
    attempt, exam = S.start_exam(current_user(), exam_id)
    return jsonify(S.attempt_payload(attempt, exam))


@api_bp.post("/exams/<int:exam_id>/save")
@api_login_required("student")
def save_exam(exam_id):
    attempt = S.save_answers(current_user(), exam_id, _json().get("answers"))
    return jsonify(ok=True, status=attempt.status)


@api_bp.post("/exams/<int:exam_id>/submit")
@api_login_required("student")
def submit_exam(exam_id):
    raw = _json().get("answers")
    result = S.submit_exam(current_user(), exam_id, raw)
    return jsonify(message="Exam submit ho gaya.", **result)


# ---------------- Results ----------------
@api_bp.get("/results/my")
@api_login_required("student")
def my_results():
    return jsonify(items=S.published_results(current_user()))


@api_bp.get("/results/cgpa")
@api_login_required("student")
def cgpa():
    return jsonify(S.gpa_summary(current_user()))


# ---------------- Admin: dashboard & window ----------------
@api_bp.get("/admin/stats")
@api_login_required("admin")
def stats_view():
    return jsonify(S.admin_stats())


@api_bp.get("/admin/window")
@api_login_required("admin")
def window_get():
    return jsonify(_window_dict(S.get_window()))


@api_bp.patch("/admin/window")
@api_login_required("admin")
def window_patch():
    return jsonify(_window_dict(S.update_window(_json())))


@api_bp.get("/admin/students")
@api_login_required("admin")
def students_search():
    rows = S.search_students((request.args.get("q") or "").strip())
    return jsonify(items=[{"id": u.id, "name": u.name, "roll_number": u.roll_number,
                           "email": u.email, "semester": u.semester} for u in rows])


# ---------------- Admin: courses ----------------
@api_bp.get("/admin/courses")
@api_login_required("admin")
def admin_courses_list():
    page, per_page = _page_args()
    q = Course.query.order_by(Course.code)
    total = q.count()
    rows = q.offset((page - 1) * per_page).limit(per_page).all()
    items = [dict(S.course_summary(c), semester=c.semester, enrolled_count=c.enrolled_count)
             for c in rows]
    return jsonify(items=items, total=total, page=page, per_page=per_page)


@api_bp.post("/admin/courses")
@api_login_required("admin")
def admin_course_create():
    c = S.create_course(_json())
    return jsonify(S.course_summary(c)), 201


@api_bp.patch("/admin/courses/<int:course_id>")
@api_login_required("admin")
def admin_course_update(course_id):
    c = S.update_course(course_id, _json())
    return jsonify(S.course_summary(c))


@api_bp.get("/admin/courses/<int:course_id>/registrations.csv")
@api_login_required("admin")
def course_csv(course_id):
    course = db.session.get(Course, course_id)
    if not course:
        return jsonify(error="Course nahi mila."), 404
    body = S.csv_text(["roll_number", "name", "status", "created_at"],
                      S.course_registration_rows(course_id))
    return _csv_response(f"{course.code}_registrations.csv", body)


# ---------------- Admin: challans ----------------
@api_bp.get("/admin/challans")
@api_login_required("admin")
def challans_list():
    page, per_page = _page_args()
    status = request.args.get("status") or None
    q = db.session.query(Challan, User).join(User, Challan.student_id == User.id)
    if status:
        q = q.filter(Challan.status == status)
    q = q.order_by(Challan.id)
    total = q.count()
    rows = q.offset((page - 1) * per_page).limit(per_page).all()
    items = [{"id": c.id, "challan_number": c.challan_number, "amount": c.amount,
              "status": c.status, "paid_at": c.paid_at.isoformat() if c.paid_at else None,
              "student": {"name": u.name, "roll_number": u.roll_number}} for c, u in rows]
    return jsonify(items=items, total=total, page=page, per_page=per_page)


@api_bp.patch("/admin/challans/<int:challan_id>/reject")
@api_login_required("admin")
def challan_reject(challan_id):
    c = S.reject_challan(challan_id)
    return jsonify(id=c.id, status=c.status)


# ---------------- Admin: exams & date sheet ----------------
@api_bp.get("/admin/exams")
@api_login_required("admin")
def admin_exams_list():
    exams = Exam.query.order_by(Exam.starts_at).all()
    return jsonify(items=[S.admin_exam_dict(e) for e in exams])


@api_bp.post("/admin/exams")
@api_login_required("admin")
def admin_exam_create():
    e = S.create_exam(_json())
    return jsonify(S.admin_exam_dict(e)), 201


@api_bp.patch("/admin/exams/<int:exam_id>")
@api_login_required("admin")
def admin_exam_update(exam_id):
    e = S.update_exam(exam_id, _json())
    return jsonify(S.admin_exam_dict(e))


@api_bp.patch("/admin/datesheet/publish")
@api_login_required("admin")
def datesheet_publish():
    return jsonify(message=S.publish_datesheet())


# ---------------- Admin: results ----------------
@api_bp.patch("/admin/results/publish")
@api_login_required("admin")
def results_publish():
    count = S.publish_results(S._int(_json().get("exam_id"), "exam_id"))
    return jsonify(message=f"Results publish ho gaye ({count} students).")


@api_bp.get("/admin/results")
@api_login_required("admin")
def admin_results_list():
    exam_id = request.args.get("exam_id", type=int)
    return jsonify(items=S.admin_results(exam_id) if exam_id else [])


@api_bp.get("/admin/results/stats")
@api_login_required("admin")
def admin_results_stats():
    exam_id = request.args.get("exam_id", type=int)
    return jsonify(S.result_stats(exam_id) if exam_id else {"count": 0})


@api_bp.patch("/admin/results/<int:result_id>")
@api_login_required("admin")
def admin_result_correct(result_id):
    marks = S._int(_json().get("marks"), "marks")
    r = S.correct_result(result_id, marks)
    return jsonify(id=r.id, marks=r.marks, total_marks=r.total_marks, grade=r.grade)


@api_bp.get("/admin/results/export.csv")
@api_login_required("admin")
def results_export():
    exam_id = request.args.get("exam_id", type=int)
    if not exam_id:
        return jsonify(error="exam_id zaroori hai."), 400
    body = S.csv_text(["roll_number", "name", "course", "exam", "marks", "total", "grade"],
                      S.results_export_rows(exam_id))
    return _csv_response(f"results_exam_{exam_id}.csv", body)
