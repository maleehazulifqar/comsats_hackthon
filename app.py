"""Bogazici University - Smart Registration & Fee Portal (CITE 2026: University Chaos).

Run locally:   streamlit run app.py
Deploy:        point Streamlit Community Cloud at this file.
"""
import streamlit as st

from backend import seed, services
from frontend import pages_public, pages_staff, pages_student, theme
from frontend.common import current_page, current_user, end_session, goto

st.set_page_config(page_title="Bogazici University - Smart Registration & Fee Portal", page_icon=":material/school:",
                   layout="wide", initial_sidebar_state="auto")


@st.cache_resource(show_spinner="Preparing the database...")
def _boot():
    seed.run_if_empty()      # first start (or a fresh cloud container) creates the demo data
    return True


# page id -> (label, material icon, function)
PAGES = {
    "dashboard": ("Dashboard", "home", pages_student.dashboard),
    "fee": ("Fee & Challan", "payments", pages_student.fee),
    "register": ("Course Registration", "edit_note", pages_student.register),
    "my_courses": ("My Courses", "menu_book", pages_student.my_courses),
    "datesheet": ("My Date Sheet", "event", pages_student.datesheet),
    "exam": ("Take Exam", "timer", pages_student.exam),
    "results": ("My Results", "workspace_premium", pages_student.results),
    "planner": ("CGPA Planner", "calculate", pages_student.planner),
    "notifications": ("Notifications", "notifications", pages_student.notifications),
    "a_dashboard": ("Admin Dashboard", "dashboard", pages_staff.a_dashboard),
    "a_courses": ("Manage Courses", "library_books", pages_staff.a_courses),
    "a_challans": ("Challan Management", "receipt_long", pages_staff.a_challans),
    "a_window": ("Window & Reports", "tune", pages_staff.a_window),
    "a_exams": ("Exams & Date Sheet", "event_available", pages_staff.a_exams),
    "a_results": ("Results & Marks", "grading", pages_staff.a_results),
    "a_audit": ("Audit Log", "policy", pages_staff.a_audit),
    "a_load": ("Load Test Arena", "bolt", pages_staff.a_load),
    "a_selftest": ("Judge Test Panel", "fact_check", pages_staff.a_selftest),
    "verify": ("Verify Challan", "verified_user", pages_public.verify_page),
}
MENU = {
    "student": ["dashboard", "fee", "register", "my_courses", "datesheet", "exam", "results", "planner", "notifications", "verify"],
    "admin": ["a_dashboard", "a_courses", "a_challans", "a_window", "a_exams", "a_results", "a_audit", "a_load", "a_selftest", "verify"],
    "teacher": ["a_exams", "a_results", "verify"],
}
HOME = pages_public.HOME


def access_denied(user):
    theme.h('<div class="vres invalid"><div class="big">&#10005;</div><h2 style="margin:0">Access denied</h2>'
            f'<p style="margin:.3rem 0 0">Your account ({theme.esc(user["role"])}) is not allowed to open this page.</p></div>')
    if st.button("Take me back to my home page", type="primary"):
        goto(HOME[user["role"]])
        st.rerun()


def sidebar(user, page):
    with st.sidebar:
        theme.h('<div class="brand"><span class="logo">B</span><b>Bogazici University</b></div>')
        label = user["roll_number"] or user["email"]
        theme.h(f'<div class="userchip"><b>{theme.esc(user["name"])}</b><br><small>{theme.esc(label)} | {theme.esc(user["role"])}</small></div>')
        for pid in MENU[user["role"]]:
            name, icon, _ = PAGES[pid]
            badge = ""
            if pid == "notifications":
                n = services.unread_count(user)
                badge = f"  ({n})" if n else ""
            if st.button(name + badge, key=f"nav_{pid}", icon=f":material/{icon}:", use_container_width=True,
                         type="primary" if pid == page else "secondary"):
                goto(pid)
                st.rerun()
        st.divider()
        if st.button("Log out", key="logout", icon=":material/logout:", use_container_width=True):
            end_session()
            st.rerun()


def route():
    _boot()
    user = current_user()
    theme.topbar(user)
    page = current_page("login")

    if st.session_state.pop("_balloons", False):
        st.balloons()

    if not user:
        if page == "verify":
            pages_public.verify_page()
        else:
            if page not in ("login", ""):
                st.session_state["_flash"] = ("warn", "Please log in to open that page.")
            pages_public.login_page()
        return

    if page in ("login", "") or page not in PAGES:
        goto(HOME[user["role"]])
        st.rerun()
    sidebar(user, page)
    if page not in MENU[user["role"]]:
        access_denied(user)
        return
    if page == "verify":
        pages_public.verify_page()
    else:
        PAGES[page][2](user)


def main():
    theme.inject()
    route()
    theme.footer()


main()
