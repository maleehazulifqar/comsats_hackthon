import time
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from backend import config, db, load_test, selftest, services
from . import theme
from .common import attempt, flash, goto, guard, pager, show_flash

SAMPLE_MCQ = "\n".join([
    "What does HTML stand for? | HyperText Markup Language | High Text Machine Language | Hyper Tool Multi Language | None of these | a | 1",
    "Which tag makes a link? | <link> | <a> | <href> | <url> | b | 1",
    "Which CSS property changes text color? | font-color | text-style | color | fg | c | 1",
    "Which HTTP method is normally used to read data? | POST | GET | PUT | DELETE | b | 1",
    "What does CSS stand for? | Cascading Style Sheets | Creative Style System | Computer Style Sheets | Colorful Style Sheets | a | 1",
    "Which status code means 'Not Found'? | 200 | 301 | 404 | 500 | c | 1",
    "Which tag holds the page title shown on a browser tab? | <head> | <title> | <h1> | <meta> | b | 1",
    "Which JavaScript keyword declares a constant? | var | let | const | def | c | 1",
    "What does JSON stand for? | Java Standard Object Notation | JavaScript Object Notation | Joint Script Object Name | None | b | 1",
    "Which tag makes the largest heading? | <h6> | <head> | <h1> | <heading> | c | 1"])


def _dt_inputs(label, default, key):
    c1, c2 = st.columns(2)
    d = c1.date_input(f"{label} date", value=default.date(), key=f"{key}_d")
    t = c2.time_input(f"{label} time", value=default.time().replace(second=0), key=f"{key}_t")
    return datetime.combine(d, t)


# ================================================================== dashboard
@st.fragment(run_every=3)
def _live_seats(user):
    st.markdown('<span class="live"><i></i>LIVE seat usage (refreshes every 3 seconds)</span>', unsafe_allow_html=True)
    stats = services.admin_stats(user)
    cols = st.columns(2)
    for i, c in enumerate(stats["courses"]):
        with cols[i % 2]:
            left = c["total_seats"] - c["enrolled_count"]
            theme.h(f'<div class="card course" style="margin-bottom:.5rem"><b>{theme.esc(c["code"])}</b> - {theme.esc(c["title"])}{theme.seat_meter(left, c["total_seats"])}</div>')


@guard
def a_dashboard(user):
    theme.page_header("Admin Dashboard", "Everything that matters on registration day.", "dashboard")
    show_flash()
    s = services.admin_stats(user)
    theme.stat_cards([("Total students", s["total_students"], "", "info"), ("Challans paid", s["paid"], f"{s['unpaid']} unpaid, {s['rejected']} rejected", "ok"),
                      ("Challans unpaid", s["unpaid"], "block registration", "bad"), ("Registrations today", s["regs_today"], f"{s['waitlisted']} on waitlists", "warn"),
                      ("Courses nearly full", len(s["nearly_full"]), ", ".join(s["nearly_full"]) or "none", "warn")])
    left, right = st.columns([1, 1.2], gap="large")
    with left:
        st.markdown("#### Fee status")
        st.bar_chart(pd.DataFrame({"students": [s["paid"], s["unpaid"], s["rejected"]]}, index=["Paid", "Unpaid", "Rejected"]), height=240)
    with right:
        st.markdown("#### Seats used per course")
        st.bar_chart(pd.DataFrame({"Enrolled": [c["enrolled_count"] for c in s["courses"]], "Free seats": [c["total_seats"] - c["enrolled_count"] for c in s["courses"]]},
                                  index=[c["code"] for c in s["courses"]]), height=240)
    _live_seats(user)
    if user["role"] == "admin" and st.button("Reset demo data", icon=":material/restart_alt:", help="Re-seeds all synthetic data. Everyone stays logged in."):
        services.reset_demo(user)
        flash("success", "Demo data was reset. Slots restarted from now.")
        st.rerun()


# ================================================================== courses
@guard
def a_courses(user):
    theme.page_header("Manage Courses", "Add courses and change seat counts. Raising seats promotes the waitlist automatically.", "library_books")
    show_flash()
    q = st.text_input("Search", placeholder="code or title", label_visibility="collapsed")
    rows, total = services.list_courses_admin(user, st.session_state.get("ac_page", 1), 8, q)
    page = pager(total, 8, "ac_page")
    rows, total = services.list_courses_admin(user, page, 8, q)
    df = pd.DataFrame(rows)[["code", "title", "semester", "credit_hours", "total_seats", "enrolled_count"]]
    df.columns = ["Code", "Title", "Sem", "Credits", "Seats", "Enrolled"]
    st.dataframe(df, hide_index=True, use_container_width=True)
    t1, t2 = st.tabs(["Add a course", "Edit a course"])
    with t1, st.form("add_course", clear_on_submit=True):
        c = st.columns(4)
        code, title = c[0].text_input("Code"), c[1].text_input("Title")
        cr, seats = c[2].number_input("Credits", 1, 6, 3), c[3].number_input("Seats", 0, 500, 30)
        if st.form_submit_button("Add course", type="primary"):
            ok, _ = attempt(services.create_course, user, code, title, int(cr), int(seats))
            if ok:
                flash("success", f"Course {code.upper()} added.")
                st.rerun()
    with t2:
        cur = [r for r in services.list_courses_admin(user, 1, 100, "")[0]]
        pick = st.selectbox("Course", cur, format_func=lambda r: f"{r['code']} - {r['title']} ({r['enrolled_count']}/{r['total_seats']})")
        if pick:
            c = st.columns(3)
            nt = c[0].text_input("Title", pick["title"], key=f"et{pick['id']}")
            ns = c[1].number_input("Total seats", 0, 500, pick["total_seats"], key=f"es{pick['id']}")
            if c[2].button("Save changes", type="primary", key=f"esave{pick['id']}"):
                ok, moved = attempt(services.update_course, user, pick["id"], nt, int(ns))
                if ok:
                    flash("success", f"Saved. {moved} waitlisted student(s) were moved into new seats." if moved else "Saved.")
                    st.rerun()


# ================================================================== challans
@guard
def a_challans(user):
    theme.page_header("Challan Management", "Every challan, filter by status, reject a suspicious one.", "receipt_long")
    show_flash()
    c1, c2 = st.columns([2, 1])
    status = c1.radio("Status", ["all", "generated", "paid", "rejected"], horizontal=True, label_visibility="collapsed")
    q = c2.text_input("Search", placeholder="challan, roll, name", label_visibility="collapsed")
    _, total = services.list_challans(user, status, q, 1, 1)
    page = pager(total, 10, "ch_page")
    rows, total = services.list_challans(user, status, q, page, 10)
    if rows:
        df = pd.DataFrame(rows)[["challan_number", "roll_number", "name", "amount", "due_date", "status", "paid_at"]]
        df.columns = ["Challan", "Roll", "Name", "Amount", "Due", "Status", "Paid at"]
        st.dataframe(df, hide_index=True, use_container_width=True)
        a, b = st.columns([2, 1])
        pick = a.selectbox("Challan to reject", [r for r in rows if r["status"] != "rejected"], format_func=lambda r: f"{r['challan_number']} - {r['name']} ({r['status']})")
        if b.button("Mark as rejected", type="primary", disabled=pick is None, use_container_width=True) and pick:
            ok, _ = attempt(services.reject_challan, user, pick["id"])
            if ok:
                flash("success", f"{pick['challan_number']} was rejected and the student was notified.")
                st.rerun()
        all_rows, _ = services.list_challans(user, status, q, 1, 100000)
        st.download_button("Export this filter (CSV)", services.csv_text(["challan", "roll", "name", "amount", "due", "status", "paid_at"],
                           [[r["challan_number"], r["roll_number"], r["name"], r["amount"], r["due_date"], r["status"], r["paid_at"]] for r in all_rows]),
                           "challans.csv", "text/csv", icon=":material/download:")
    else:
        theme.msg("info", "No challans match.")


# ================================================================== window + reports + students
@guard
def a_window(user):
    theme.page_header("Registration Window & Reports", "Open or close registration, view slots, export registrations, find students.", "tune")
    show_flash()
    w = services.get_window(user)
    now = db.now()
    theme.stat_cards([("Window", "OPEN" if w["is_open"] else "CLOSED", f"{w['start_time']} to {w['end_time'] or 'no end'}", "ok" if w["is_open"] else "bad")])
    c1, c2, c3 = st.columns(3)
    if c1.button("Close registration" if w["is_open"] else "Open registration", type="primary", use_container_width=True):
        services.set_window(user, is_open=not w["is_open"])
        flash("success", "Registration is now " + ("closed." if w["is_open"] else "open."))
        st.rerun()
    if c2.button("Restart slot demo (start = now)", use_container_width=True, help="Slot 1 opens now, slot 2 two minutes later, and so on."):
        services.set_window(user, is_open=True, start=now - timedelta(seconds=5))
        flash("success", "Slots restarted. Students 001-004 can register now; later roll numbers must wait.")
        st.rerun()
    with st.expander("Set window start and end"):
        s = _dt_inputs("Start", db.pdt(w["start_time"]) if w["start_time"] else now, "ws")
        e = _dt_inputs("End", db.pdt(w["end_time"]) if w["end_time"] else now + timedelta(days=7), "we")
        if st.button("Save window times"):
            services.set_window(user, start=s, end=e)
            flash("success", "Window times saved.")
            st.rerun()
    st.markdown("#### Staggered slots")
    start = db.pdt(w["start_time"]) or now
    slots = [{"Slot": i + 1, "Roll numbers": f"ABB-2026-{i*config.SLOT_SIZE+1:03d} to {(i+1)*config.SLOT_SIZE:03d}",
              "Opens at": (start + timedelta(minutes=i * config.SLOT_GAP_MINUTES)).strftime("%H:%M:%S")} for i in range(3)]
    st.dataframe(pd.DataFrame(slots), hide_index=True, use_container_width=True)
    st.markdown("#### Registrations per course")
    courses = services.staff_courses(user)
    pick = st.selectbox("Course", courses, format_func=lambda c: f"{c['code']} - {c['title']} ({c['enrolled_count']}/{c['total_seats']})")
    if pick:
        regs = services.course_registrations(user, pick["id"])
        if regs:
            st.dataframe(pd.DataFrame(regs).rename(columns={"roll_number": "Roll", "name": "Name", "status": "Status", "created_at": "Time"}), hide_index=True, use_container_width=True)
            st.download_button("Export registrations (CSV)", services.csv_text(["roll", "name", "status", "time"], [[r["roll_number"], r["name"], r["status"], r["created_at"]] for r in regs]),
                               f"registrations_{pick['code']}.csv", "text/csv", icon=":material/download:")
        else:
            theme.msg("info", "Nobody is registered in this course yet.")
    st.markdown("#### Search students")
    q = st.text_input("Name or roll number", key="stu_q")
    rows, total = services.search_students(user, q, 1, 50)
    if rows:
        df = pd.DataFrame(rows)
        df["is_defaulter"] = df["is_defaulter"].map({0: "", 1: "DEFAULTER"})
        df.columns = ["Roll", "Name", "Sem", "Defaulter", "Fee status"]
        st.dataframe(df, hide_index=True, use_container_width=True)
        st.caption(f"{total} student(s) found")


# ================================================================== exams + date sheet
@guard
def a_exams(user):
    is_admin = user["role"] == "admin"
    theme.page_header("Exams & Date Sheet", "Create date-sheet entries with clash detection, or build an online MCQ exam." + ("" if is_admin else " (your courses only)"), "event_available")
    show_flash()
    exams = services.list_exams_staff(user)
    sheet = [e for e in exams if not e["is_online"] and e["course_semester"] == config.SEMESTER]
    online = [e for e in exams if e["is_online"]]
    courses = services.staff_courses(user)
    tabs = st.tabs(["Date sheet", "Add entry", "Edit entry", "Online exams"])
    with tabs[0]:
        if is_admin:
            clashes = services.datesheet_clashes(user)
            if clashes:
                theme.msg("error", " | ".join(clashes[:4]), title=f"{len(clashes)} clash(es) found - publishing is blocked")
            else:
                theme.msg("success", "No room or student clashes.", title="Date sheet is clash-free")
        if sheet:
            df = pd.DataFrame([{"Course": e["course_code"], "Exam": e["title"], "Type": e["type"], "Starts": e["starts_at"][:16], "Min": e["duration_minutes"], "Room": e["room"],
                                "Published": "yes" if e["is_datesheet_published"] else "no", "Revised": "yes" if e["revised"] else ""} for e in sheet])
            st.dataframe(df, hide_index=True, use_container_width=True)
        else:
            theme.msg("info", "No date-sheet entries yet.")
        if is_admin and st.button("Publish date sheet", type="primary", icon=":material/campaign:"):
            ok, n = attempt(services.publish_datesheet, user)
            if ok:
                flash("success", f"Date sheet published ({n} entries). Students were notified.")
                st.rerun()
    with tabs[1]:
        with st.form("add_exam"):
            c = st.columns(3)
            course = c[0].selectbox("Course", courses, format_func=lambda x: f"{x['code']} - {x['title']}")
            typ = c[1].selectbox("Type", ["midterm", "final"])
            title = c[2].text_input("Title (optional)")
            when = _dt_inputs("Exam", (db.now() + timedelta(days=7)).replace(hour=9, minute=0), "ne")
            c2 = st.columns(2)
            dur, room = c2[0].number_input("Duration (minutes)", 15, 240, 90), c2[1].text_input("Room or hall", "Hall-A")
            if st.form_submit_button("Add entry", type="primary") and course:
                ok, _ = attempt(services.create_exam, user, course["id"], title, typ, when, int(dur), room)
                if ok:
                    flash("success", "Entry added. No clash found.")
                    st.rerun()
        st.caption("Try the same room and time as another exam: it will be rejected with the reason.")
    with tabs[2]:
        if not sheet:
            theme.msg("info", "Nothing to edit.")
        else:
            e = st.selectbox("Entry", sheet, format_func=lambda x: f"{x['course_code']} - {x['title']} ({x['starts_at'][:16]}, {x['room']})")
            when = _dt_inputs("New", db.pdt(e["starts_at"]), f"ee{e['id']}")
            c = st.columns(2)
            dur = c[0].number_input("Duration", 15, 240, e["duration_minutes"], key=f"ed{e['id']}")
            room = c[1].text_input("Room", e["room"], key=f"er{e['id']}")
            if st.button("Save change", type="primary", key=f"esv{e['id']}"):
                ok, _ = attempt(services.update_exam, user, e["id"], when, int(dur), room)
                if ok:
                    flash("success", "Saved." + (" Entry marked Revised and affected students were notified." if e["is_datesheet_published"] else ""))
                    st.rerun()
    with tabs[3]:
        for e in online:
            st.markdown(f"**{e['course_code']} - {e['title']}**  \n{e['n_questions']} questions, {e['duration_minutes']} min, open {e['opens_at']} to {e['closes_at']}")
        st.markdown("##### Create an online MCQ exam")
        ctrl = st.columns(3)
        course = ctrl[0].selectbox("Course", courses, format_func=lambda x: f"{x['code']} - {x['title']}", key="oc")
        title = ctrl[1].text_input("Title", key="ot")
        dur = ctrl[2].number_input("Duration (minutes)", 5, 180, 20, key="od")
        opens = _dt_inputs("Opens", db.now(), "oo")
        closes = _dt_inputs("Closes", db.now() + timedelta(hours=24), "ocl")
        if st.button("Fill with 10 sample questions"):
            st.session_state["mcq_text"] = SAMPLE_MCQ
        text = st.text_area("Questions - one per line:  question | A | B | C | D | correct letter | marks", key="mcq_text", height=180)
        if st.button("Create online exam", type="primary"):
            try:
                qs = services.parse_mcq_text(text)
            except Exception as ex:
                theme.msg("error", getattr(ex, "msg", str(ex)))
            else:
                ok, _ = attempt(services.create_online_exam, user, course["id"], title, "midterm", int(dur), opens, closes, qs)
                if ok:
                    flash("success", f"Online exam created with {len(qs)} questions.")
                    st.rerun()
        if online:
            st.markdown("##### Change an online exam window")
            pick = st.selectbox("Exam", online, format_func=lambda x: f"{x['course_code']} - {x['title']}", key="ow")
            o2 = _dt_inputs("New opening", db.pdt(pick["opens_at"]), f"ow_o{pick['id']}")
            c2 = _dt_inputs("New closing", db.pdt(pick["closes_at"]), f"ow_c{pick['id']}")
            if st.button("Update window", key=f"owb{pick['id']}"):
                ok, _ = attempt(services.set_online_window, user, pick["id"], o2, c2)
                if ok:
                    flash("success", "Window updated.")
                    st.rerun()


# ================================================================== results
@guard
def a_results(user):
    is_admin = user["role"] == "admin"
    theme.page_header("Results & Marks", "Enter or correct marks, publish results, see class statistics and export CSV.", "grading")
    show_flash()
    exams = services.list_exams_staff(user)
    if not exams:
        theme.msg("info", "No exams yet.")
        return
    exam = st.selectbox("Exam", exams, format_func=lambda e: f"Sem {e['course_semester']} | {e['course_code']} - {e['title']}" + ("  [published]" if e["is_result_published"] else ""),
                        index=next((i for i, e in enumerate(exams) if e["is_online"]), 0))
    ex, rows, stats = services.exam_results_staff(user, exam["id"])
    theme.stat_cards([("Marks entered", stats["count"], f"of {len(rows)} students", "info"), ("Average", f"{stats['average']}%", "", "warn"),
                      ("Highest", f"{stats['highest']}%", "", "ok"), ("Lowest", f"{stats['lowest']}%", "", "bad")])
    st.caption(f"Marks are out of {ex['total_marks']}. Online exam scores arrive here automatically after students submit. Edit a cell to correct a mark - GPA and CGPA update by themselves.")
    df = pd.DataFrame(rows)
    edited = st.data_editor(df.rename(columns={"roll_number": "Roll", "name": "Name", "marks": "Marks", "grade": "Grade", "published": "Published"}),
                            hide_index=True, use_container_width=True, disabled=["Roll", "Name", "Grade", "Published"],
                            column_config={"Marks": st.column_config.NumberColumn(min_value=0, max_value=ex["total_marks"], step=1)}, key=f"ed{exam['id']}")
    c = st.columns(3)
    if c[0].button("Save marks", type="primary", use_container_width=True):
        marks = {r["Roll"]: (None if pd.isna(r["Marks"]) else int(r["Marks"])) for _, r in edited.iterrows()}
        ok, n = attempt(services.enter_marks, user, exam["id"], marks)
        if ok:
            flash("success", f"{n} mark(s) saved.")
            st.rerun()
    if is_admin and c[1].button("Publish results", use_container_width=True, icon=":material/campaign:"):
        ok, n = attempt(services.publish_results, user, exam["id"])
        if ok:
            flash("success", f"Results published for {n} student(s). They were notified.")
            st.rerun()
    c[2].download_button("Export CSV", services.csv_text(["roll", "name", "marks", "grade", "published"], [[r["roll_number"], r["name"], r["marks"], r["grade"], r["published"]] for r in rows]),
                         f"results_{exam['course_code']}_{exam['id']}.csv", "text/csv", use_container_width=True, icon=":material/download:")


# ================================================================== audit log
@guard
def a_audit(user):
    theme.page_header("Audit Log", "Every sensitive action is chained to the one before it. Edit any row and the chain breaks.", "policy")
    ok, bad, n = services.verify_audit_chain(user)
    if ok:
        theme.msg("success", f"{n} entries checked. Each one matches the hash of the entry before it.", title="Chain intact")
    else:
        theme.msg("error", f"Entry #{bad} does not match its hash. The log was edited after it was written.", title="Tampering detected")
    rows = services.audit_rows(user)
    st.dataframe(pd.DataFrame(rows).rename(columns={"id": "#", "ts": "Time", "actor": "Who", "action": "Action", "detail": "Detail", "hash": "Hash"}), hide_index=True, use_container_width=True)


# ================================================================== load test arena
@guard
def a_load(user):
    theme.page_header("Load Test Arena", f"{load_test.USERS} students click Register on a {load_test.SEATS}-seat course at the same instant.", "bolt")
    st.caption("Runs on a throw-away database, so your real data is untouched. Each student is its own thread with its own database connection, released by a barrier at the same moment.")
    if st.button("Fire 50 simultaneous requests", type="primary", icon=":material/bolt:"):
        bar = st.progress(0, text="Releasing the barrier...")
        r = load_test.run_load_test(on_progress=lambda done, total: None)
        for i in range(0, 101, 10):
            bar.progress(i, text="Counting results...")
            time.sleep(0.04)
        bar.empty()
        st.session_state["load_result"] = r
    r = st.session_state.get("load_result")
    if r:
        theme.stat_cards([("Got a seat", r["registered"], f"database says {r['db_enrolled_count']} enrolled", "ok" if r["passed"] else "bad"),
                          ("Waitlisted", r["waitlisted"], "no overbooking", "warn"), ("Time", f"{r['elapsed']} s", "all 50 requests", "info")])
        theme.msg("success" if r["passed"] else "error", f"Exactly {r['registered']} of {r['users']} succeeded." if r["passed"] else f"{r['registered']} succeeded. Expected {r['seats']}.",
                  title="PASS" if r["passed"] else "FAIL")
        dots = "".join(f'<div class="dot {"ok" if st_ == "registered" else ("wait" if st_ == "waitlisted" else "err")}" title="{roll}" style="animation-delay:{i*18}ms">{int(roll.split("-")[-1])}</div>'
                       for i, (roll, st_) in enumerate(sorted(r["outcomes"])))
        theme.h(f'<div class="dots">{dots}</div>')
        st.caption("Each circle is one student, in roll-number order. Green = won a seat, grey = waitlisted. The winners are scattered because the race, not the roll number, decides. Same test from a terminal: python -m backend.load_test")
    with st.expander("Why exactly 5 every time?"):
        st.markdown("""The seat is claimed with **one** SQL statement: `UPDATE courses SET enrolled_count = enrolled_count + 1 WHERE id = ? AND enrolled_count < total_seats`.
The database checks and increments in a single step, so two students can never both take the last seat. Writers also queue through `BEGIN IMMEDIATE`,
and a unique `(student, course)` constraint blocks double registration.""")


# ================================================================== judge test panel
@guard
def a_selftest(user):
    theme.page_header("Judge Test Panel", "One click runs every edge case from the competition brief on a temporary database.", "fact_check")
    if st.button("Run all edge-case checks", type="primary", icon=":material/play_arrow:"):
        with st.spinner("Seeding a temporary database and attacking it..."):
            st.session_state["selftest"] = selftest.run_all()
    res = st.session_state.get("selftest")
    if res:
        passed = sum(r["passed"] for r in res)
        theme.stat_cards([("Checks passed", passed, f"of {len(res)}", "ok" if passed == len(res) else "bad")])
        for group in dict.fromkeys(r["group"] for r in res):
            st.markdown(f"##### {group}")
            for r in [x for x in res if x["group"] == group]:
                theme.msg("success" if r["passed"] else "error", r["detail"], title=r["name"])
