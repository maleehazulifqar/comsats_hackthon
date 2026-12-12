from flask import Blueprint, redirect, render_template, url_for

from .security import current_user

pages_bp = Blueprint("pages", __name__)


def _render(page, role=None, **extra):
    user = current_user()
    if role:
        if not user:
            return redirect(url_for("pages.login_page"))
        if user.role != role:
            # Student admin URL kholay to access denied; admin student URL kholay to bhi
            return render_template("page.html", page="denied", user=user, exam_id=None), 403
    return render_template("page.html", page=page, user=user, **extra)


@pages_bp.get("/")
def index():
    user = current_user()
    if not user:
        return redirect(url_for("pages.login_page"))
    return redirect("/admin" if user.role == "admin" else "/dashboard")


@pages_bp.get("/login")
def login_page():
    return _render("login")


@pages_bp.get("/verify")
def verify_page():
    return _render("verify")


# Student pages
@pages_bp.get("/dashboard")
def dashboard():
    return _render("student_dashboard", "student")


@pages_bp.get("/fees")
def fees():
    return _render("fees", "student")


@pages_bp.get("/register-courses")
def courses():
    return _render("courses", "student")


@pages_bp.get("/my-courses")
def my_courses():
    return _render("my_courses", "student")


@pages_bp.get("/datesheet")
def datesheet():
    return _render("datesheet", "student")


@pages_bp.get("/exam/<int:exam_id>")
def exam_page(exam_id):
    return _render("exam", "student", exam_id=exam_id)


@pages_bp.get("/results")
def results():
    return _render("results", "student")


# Admin pages
@pages_bp.get("/admin")
def admin_home():
    return _render("admin_dashboard", "admin")


@pages_bp.get("/admin/courses")
def admin_courses():
    return _render("admin_courses", "admin")


@pages_bp.get("/admin/challans")
def admin_challans():
    return _render("admin_challans", "admin")


@pages_bp.get("/admin/window")
def admin_window():
    return _render("admin_window", "admin")


@pages_bp.get("/admin/exams")
def admin_exams():
    return _render("admin_exams", "admin")


@pages_bp.get("/admin/results")
def admin_results():
    return _render("admin_results", "admin")
