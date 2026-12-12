import time
from datetime import datetime

import pandas as pd
import streamlit as st

from backend import config, db, pdfs, services
from backend.errors import AppError
from . import theme
from .common import attempt, base_url, flash, goto, guard, pager, show_flash, verify_url


# ================================================================== dashboard
@guard
def dashboard(user):
    theme.page_header(f"Hello, {user['name'].split()[0]}", f"{user['roll_number']}  |  Semester {user['semester']}  |  {user['department']}", "home")
    show_flash()
    ch = services.my_challan(user)
    regs, credits = services.my_registrations(user)
    info = services.window_info(user)
    sheet = services.datesheet_for_student(user)
    gpa = services.gpa_summary(user)
    paid = bool(ch and ch["status"] == "paid")
    registered = [r for r in regs if r["status"] == "registered"]

    steps = [("Pay your fee", "Simulated payment, instant code", "done" if paid else "now"),
             ("Register courses", "Fair seats, waitlist if full", "done" if registered else ("now" if paid else "todo")),
             ("Check date sheet", "Personal and printable", "done" if sheet and registered else "todo"),
             ("Take exams", "Server-timed online MCQs", "todo"),
             ("See results", "GPA and CGPA", "done" if gpa["semesters"] else "todo")]
    theme.stepper(steps)

    fee_text = {"paid": "Paid", "generated": "Unpaid", "rejected": "Rejected"}.get(ch["status"] if ch else "", "No challan")
    theme.stat_cards([("Fee status", fee_text, f"Challan {ch['challan_number']}" if ch else "", "ok" if paid else "bad"),
                      ("Credit hours", int(credits), f"of {config.MAX_CREDIT_HOURS} allowed", "info"),
                      ("CGPA", f"{gpa['cgpa']:.2f}" if gpa["semesters"] else "-", f"{len(gpa['semesters'])} semester(s) published", "warn"),
                      ("Unread alerts", int(services.unread_count(user)), "see Notifications", "info")])

    left, right = st.columns([1.2, 1], gap="large")
    with left:
        st.markdown("#### Your registration slot")
        theme.msg("success" if info["allowed"] else "warn", info["message"], title=f"Slot {info['slot']}")
        if info["seconds_to_slot"] > 0 and info["is_open"]:
            theme.countdown(info["seconds_to_slot"], "Your slot opens in", total=max(info["seconds_to_slot"], 60))
        st.caption(f"Slots are allocated by roll number, {config.SLOT_SIZE} students per slot, one slot every {config.SLOT_GAP_MINUTES} minutes. This keeps everyone from clicking at the same second.")
    with right:
        st.markdown("#### Quick actions")
        for label, page, icon in [("Pay fee", "fee", ":material/payments:"), ("Register for courses", "register", ":material/edit_note:"),
                                  ("My date sheet", "datesheet", ":material/event:"), ("Take an exam", "exam", ":material/timer:")]:
            if st.button(label, key=f"qa_{page}", icon=icon, use_container_width=True):
                goto(page)
                st.rerun()


# ================================================================== fee + challan
@guard
def fee(user):
    theme.page_header("Fee & Challan", "Your semester fee challan, simulated payment and verification code.", "payments")
    show_flash()
    ch = services.my_challan(user)
    if not ch:
        theme.msg("info", "No challan has been generated for you yet.")
        return
    tone = theme.STATUS_TONE.get(ch["status"], "gray")
    stamp = {"paid": '<div class="stamp">PAID</div>', "rejected": '<div class="stamp bad">REJECTED</div>'}.get(ch["status"], "")
    rows = [("Student", f"{user['name']} ({user['roll_number']})"), ("Amount", f"PKR {ch['amount']:,}"),
            ("Due date", ch["due_date"]), ("Status", theme.pill(ch["status"].upper(), tone))]
    if ch["status"] == "paid":
        rows += [("Paid at", ch["paid_at"]), ("Verification code", f'<span class="code">{theme.esc(ch["verification_code"])}</span>')]
    body = "".join(f"<tr><td>{k}</td><td>{v if k in ('Status', 'Verification code') else theme.esc(v)}</td></tr>" for k, v in rows)
    left, right = st.columns([1.6, 1], gap="large")
    with left:
        theme.h(f'<div class="challan">{stamp}<small style="color:#64748b">Semester {user["semester"]} fee challan</small>'
                f'<div class="no">{theme.esc(ch["challan_number"])}</div><table>{body}</table></div>')
    with right:
        if ch["status"] == "generated":
            st.markdown("#### Pay this challan")
            st.caption("This is a simulated payment. No real money or card details are used.")
            if st.button("Pay now", type="primary", use_container_width=True, icon=":material/lock:"):
                with st.spinner("Contacting the simulated bank..."):
                    time.sleep(1.1)
                ok, res = attempt(services.pay_challan, user, ch["id"])
                if ok:
                    _, fresh, text = res
                    flash("success" if fresh else "info", text)
                    if fresh:
                        st.session_state["_balloons"] = True
                    st.rerun()
        elif ch["status"] == "paid":
            url = verify_url(ch["challan_number"], ch["verification_code"])
            theme.h(f'<div class="card" style="text-align:center"><b>Scan to verify</b><br>{pdfs.qr_svg(url)}<br><small>Opens the public Verify page</small></div>')
            st.download_button("Download challan (PDF)", pdfs.challan_pdf(user, ch, url), f"{ch['challan_number']}.pdf",
                               "application/pdf", use_container_width=True, icon=":material/download:")
        else:
            theme.msg("error", "This challan was rejected. Contact the accounts office.")
    if ch["status"] == "paid":
        st.caption("Share the challan number and code with anyone who needs proof. They can check it on the Verify page.")


# ================================================================== course registration
def _reg_action(fn, user, arg, ok_kind="success"):
    try:
        res = fn(user, arg)
        status, text = (res if isinstance(res, tuple) else (None, res))
        st.session_state["_flash_reg"] = ("warn" if status == "waitlisted" else ok_kind, text)
        if status == "registered":
            st.session_state["_balloons"] = True
    except AppError as e:
        st.session_state["_flash_reg"] = ("error", e.msg)


@st.fragment(run_every=4)
def _course_grid(user, q, page):
    """Re-runs every 4 seconds on its own, so students watch seat numbers change live."""
    f = st.session_state.get("_flash_reg")
    if f:
        theme.msg(*f)
    data = services.courses_for(user, page, 6, q)
    regs, credits = services.my_registrations(user)
    st.markdown(f'<span class="live"><i></i>LIVE seats</span> &nbsp; <small>Your credit hours: <b>{credits}</b> / {config.MAX_CREDIT_HOURS}</small>', unsafe_allow_html=True)
    cols = st.columns(2)
    for i, c in enumerate(data["items"]):
        with cols[i % 2]:
            pill = theme.pill(c["my_status"].title(), theme.STATUS_TONE.get(c["my_status"], "gray")) if c["my_status"] else (
                theme.pill("Full", "bad") if c["seats_left"] == 0 else theme.pill("Open", "ok"))
            theme.h(f'<div class="card course"><div style="display:flex;justify-content:space-between;gap:.5rem"><div><h4>{theme.esc(c["code"])} - {theme.esc(c["title"])}</h4>'
                    f'<div class="meta">{c["credit_hours"]} credit hours</div></div><div>{pill}</div></div>{theme.seat_meter(c["seats_left"], c["total_seats"])}</div>')
            reg = next((r for r in regs if r["course_id"] == c["id"]), None)
            if reg:
                label = "Drop course" if reg["status"] == "registered" else "Leave waitlist"
                if st.button(label, key=f"drop{c['id']}", use_container_width=True):
                    _reg_action(services.drop_course, user, reg["id"], "info")
                    st.rerun(scope="fragment")
            else:
                label = "Register" if c["seats_left"] else "Join waitlist"
                if st.button(label, key=f"reg{c['id']}", type="primary" if c["seats_left"] else "secondary", use_container_width=True):
                    _reg_action(services.register_course, user, c["id"])
                    st.rerun(scope="fragment")
    if not data["items"]:
        theme.msg("info", "No courses match your search.")


@guard
def register(user):
    theme.page_header("Course Registration", f"Semester {user['semester']} courses. First valid click wins - the database, not your internet speed, decides.", "edit_note")
    st.session_state.pop("_flash_reg", None)   # old messages disappear on a fresh page load
    show_flash()
    info = services.window_info(user)
    ch = services.my_challan(user)
    if not info["allowed"]:
        theme.msg("warn", info["message"], title="Registration is not open for you yet")
        if info["seconds_to_slot"] > 0 and info["is_open"]:
            theme.countdown(info["seconds_to_slot"], "Your slot opens in", total=max(info["seconds_to_slot"], 60))
    if not ch or ch["status"] != "paid":
        theme.msg("warn", "Your fee challan is not paid. You can browse courses, but registering is blocked until you pay.", title="Fee unpaid")
    if user["is_defaulter"]:
        theme.msg("error", "Your account has a fee-defaulter flag. Registration is blocked.", title="Defaulter")
    q = st.text_input("Search courses", placeholder="Search by code or title, e.g. CS201", label_visibility="collapsed")
    total = services.courses_for(user, 1, 6, q)["total"]
    page = pager(total, 6, "reg_page") if total > 6 else 1
    _course_grid(user, q, page)


# ================================================================== my courses
@guard
def my_courses(user):
    theme.page_header("My Courses", "Registered and waitlisted courses with your total credit hours.", "menu_book")
    show_flash()
    regs, total = services.my_registrations(user)
    theme.stat_cards([("Registered courses", len([r for r in regs if r["status"] == "registered"]), "confirmed seats", "ok"),
                      ("Credit hours", int(total), f"limit {config.MAX_CREDIT_HOURS}", "info"),
                      ("On waitlist", len([r for r in regs if r["status"] == "waitlisted"]), "auto-promoted when a seat frees", "warn")])
    if not regs:
        theme.msg("info", "You have no courses yet. Go to Course Registration.")
        return
    for r in regs:
        with st.container(border=True):
            a, b, c = st.columns([3, 1.3, 1.2])
            extra = f" | waitlist position {r['position']}" if r["status"] == "waitlisted" else ""
            a.markdown(f"**{r['code']} - {r['title']}**  \n{r['credit_hours']} credit hours{extra}")
            b.markdown(theme.pill(r["status"].title(), theme.STATUS_TONE[r["status"]]), unsafe_allow_html=True)
            if c.button("Drop", key=f"mc_drop{r['id']}", use_container_width=True):
                ok, text = attempt(services.drop_course, user, r["id"])
                if ok:
                    flash("success", text)
                    st.rerun()
    st.download_button("Download registration slip (PDF)", pdfs.slip_pdf(user, [r for r in regs if r["status"] == "registered"], total),
                       f"slip_{user['roll_number']}.pdf", "application/pdf", icon=":material/download:")


# ================================================================== date sheet
@guard
def datesheet(user):
    theme.page_header("My Date Sheet", "Built automatically from the courses you are registered in.", "event")
    rows = services.datesheet_for_student(user)
    if not rows:
        theme.msg("info", "Your date sheet is hidden until the admin publishes it, or you have no registered courses yet.")
        return
    if any(r["blocked"] for r in rows):
        theme.msg("error", "Exam entry blocked: fee unpaid. Pay your challan to unlock your exams.", title="Fee unpaid")
    for i, r in enumerate(rows):
        when = datetime.strptime(r["starts_at"], db.FMT)
        tone = "bad" if r["blocked"] else theme.STATUS_TONE.get(r["status"], "info")
        label = r["note"] if r["blocked"] else r["status"]
        online = " | online exam" if r["is_online"] else f" | {theme.esc(r['room'])} | {r['duration_minutes']} min"
        theme.h(f'<div class="card" style="margin-bottom:.6rem;animation-delay:{i*60}ms"><div style="display:flex;justify-content:space-between;gap:.6rem;flex-wrap:wrap">'
                f'<div><b>{theme.esc(r["code"])} - {theme.esc(r["title"])}</b><br><small>{when:%A, %d %b %Y at %H:%M}{online}</small></div>'
                f'<div>{theme.pill(label, tone)}</div></div></div>')
    c1, c2 = st.columns(2)
    c1.download_button("Download date sheet (PDF)", pdfs.datesheet_pdf(user, rows), "datesheet.pdf", "application/pdf", icon=":material/download:", use_container_width=True)
    with c2:
        theme.embed('<button onclick="window.parent.print()" style="width:100%;padding:.55rem;border-radius:12px;border:1px solid #d5dbe6;background:#fff;font-weight:700;font-family:Arial;cursor:pointer">Print this page</button>', 48)


# ================================================================== online exam
def _save_cb(exam_id, qids, attempt_id):
    answers = {str(q): st.session_state.get(f"q_{attempt_id}_{q}") for q in qids if st.session_state.get(f"q_{attempt_id}_{q}")}
    try:
        services.save_answers(st.session_state["_user"], exam_id, answers)
        st.session_state["_saved_at"] = time.strftime("%H:%M:%S")
    except AppError as e:
        flash("error", e.msg)
        st.session_state["_exam_over"] = True


def _clear_exam():
    st.session_state.pop("exam_active", None)
    st.session_state.pop("_confirm_submit", None)
    if "exam" in st.query_params:
        del st.query_params["exam"]


def _active_exam():
    """The exam id is kept in the URL (?exam=) so a browser refresh drops the student straight back in."""
    if st.session_state.get("exam_active"):
        return st.session_state["exam_active"]
    raw = st.query_params.get("exam")
    return int(raw) if raw and raw.isdigit() else None


@st.fragment(run_every=2)
def _exam_watch(user, exam_id, deadline):
    """Server-side watchdog: the moment the server deadline passes, the exam is graded and closed."""
    if db.now() >= deadline:
        services.expire_attempt_if_due(user, exam_id)
        flash("warn", "Time is up. Your exam was submitted automatically.")
        _clear_exam()
        st.rerun(scope="app")


@guard
def exam(user):
    theme.page_header("Take Exam", "Online MCQ exams. The server keeps the clock, so a refresh never resets your timer.", "timer")
    st.session_state["_user"] = user
    show_flash()
    active = _active_exam()
    if active and not st.session_state.get("_exam_over"):
        _exam_taking(user, active)
        return
    st.session_state.pop("_exam_over", None)
    _clear_exam()
    exams = services.online_exams_for_student(user)
    if not exams:
        theme.msg("info", "You have no online exams. They appear here for courses you are registered in.")
        return
    for e in exams:
        tone = {"open": "ok", "in_progress": "warn", "done": "gray", "closed": "bad", "blocked": "bad", "not_open": "info"}[e["state"]]
        theme.h(f'<div class="card" style="margin-bottom:.4rem"><div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:.5rem"><div><b>{theme.esc(e["course_code"])} - {theme.esc(e["title"])}</b><br>'
                f'<small>{e["duration"]} minutes | {e["total_marks"]} marks | {theme.esc(e["note"])}</small></div><div>{theme.pill(e["state"].replace("_", " ").title(), tone)}</div></div></div>')
        if e["state"] in ("open", "in_progress"):
            if st.button("Continue exam" if e["state"] == "in_progress" else "Take Exam", key=f"take{e['id']}", type="primary"):
                ok, _ = attempt(services.start_exam, user, e["id"])
                if ok:
                    st.session_state["exam_active"] = e["id"]
                    st.query_params["exam"] = str(e["id"])
                    st.rerun()


def _exam_taking(user, exam_id):
    ok, p = attempt(services.attempt_payload, user, exam_id)
    if not ok:
        _clear_exam()
        return
    if p["status"] != "in progress" or p["remaining"] <= 0:
        services.expire_attempt_if_due(user, exam_id)
        _clear_exam()
        flash("warn", "This exam is finished. Your result appears after the admin publishes results.")
        st.rerun()
    deadline = db.pdt(p["deadline"])
    top = st.columns([2, 1.3])
    top[0].markdown(f"### {p['course_code']} - {p['title']}")
    top[0].caption(f"Answers save automatically as you click. Last saved: {st.session_state.get('_saved_at', 'nothing yet')}. Question and option order is shuffled for each student.")
    with top[1]:
        theme.countdown(p["remaining"], "Time left", total=p["remaining"], big=True, height=110)
    _exam_watch(user, exam_id, deadline)
    qids = [q["id"] for q in p["questions"]]
    for n, q in enumerate(p["questions"], 1):
        texts = dict(q["options"])
        saved = p["answers"].get(str(q["id"]))
        key = f"q_{p['attempt_id']}_{q['id']}"
        if key not in st.session_state and saved:
            st.session_state[key] = saved
        with st.container(border=True):
            st.radio(f"**{n}. {q['text']}**  ({q['marks']} mark{'s' if q['marks'] > 1 else ''})", [k for k, _ in q["options"]],
                     format_func=lambda k, t=texts: f"{'ABCD'[[o for o, _ in q['options']].index(k)]}.  {t[k]}",
                     index=None, key=key, on_change=_save_cb, args=(exam_id, qids, p["attempt_id"]))
    answered = sum(1 for q in qids if st.session_state.get(f"q_{p['attempt_id']}_{q}"))
    st.progress(answered / len(qids), text=f"{answered} of {len(qids)} answered")
    if not st.session_state.get("_confirm_submit"):
        if st.button("Submit exam", type="primary"):
            st.session_state["_confirm_submit"] = True
            st.rerun()
    else:
        theme.msg("warn", f"You answered {answered} of {len(qids)} questions. You cannot change answers after submitting.", title="Submit now?")
        c1, c2, _ = st.columns([1, 1, 3])
        if c1.button("Yes, submit", type="primary"):
            answers = {str(q): st.session_state.get(f"q_{p['attempt_id']}_{q}") for q in qids if st.session_state.get(f"q_{p['attempt_id']}_{q}")}
            ok, text = attempt(services.submit_exam, user, exam_id, answers)
            _clear_exam()
            if ok:
                flash("success", text)
                st.session_state["_balloons"] = True
            st.rerun()
        if c2.button("Keep working"):
            st.session_state.pop("_confirm_submit", None)
            st.rerun()


# ================================================================== results + CGPA
@guard
def results(user):
    theme.page_header("My Results", "Only published results appear here. GPA is weighted by credit hours.", "workspace_premium")
    gpa = services.gpa_summary(user)
    rows = services.published_results(user)
    if not rows:
        theme.msg("info", "No results have been published for you yet.")
    else:
        theme.stat_cards([("Total CGPA", f"{gpa['cgpa']:.2f}", f"{gpa['total_credits']} credit hours counted", "warn"),
                          ("Semesters", len(gpa["semesters"]), "with published results", "info"),
                          ("Courses graded", sum(len(s["courses"]) for s in gpa["semesters"]), "published", "ok")])
        if len(gpa["semesters"]) > 1:
            st.markdown("#### Running CGPA")
            st.line_chart(pd.DataFrame({"Semester GPA": [s["gpa"] for s in gpa["semesters"]], "Running CGPA": [s["running_cgpa"] for s in gpa["semesters"]]},
                                       index=[f"Sem {s['semester']}" for s in gpa["semesters"]]), height=240)
        for s in gpa["semesters"]:
            with st.expander(f"Semester {s['semester']}  -  GPA {s['gpa']:.2f}   |   running CGPA {s['running_cgpa']:.2f}", expanded=s is gpa["semesters"][-1]):
                st.dataframe(pd.DataFrame(s["courses"]).rename(columns={"code": "Code", "title": "Course", "credits": "Credits", "percentage": "Average %", "grade": "Grade", "points": "Points"}),
                             hide_index=True, use_container_width=True)
        st.markdown("#### Every published exam")
        df = pd.DataFrame(rows)[["semester", "code", "exam_title", "marks", "total_marks", "percentage", "grade"]]
        df.columns = ["Semester", "Course", "Exam", "Marks", "Out of", "Percentage", "Grade"]
        st.dataframe(df, hide_index=True, use_container_width=True)
    st.markdown("#### Grading scale")
    st.dataframe(pd.DataFrame([{"Percentage": f"{m}% and above" if m else "below 60%", "Grade": g, "Grade points": p} for m, g, p in services.GRADE_SCALE]),
                 hide_index=True, use_container_width=True)
    st.caption("Course grade = average of that course's exam percentages. GPA = sum(points x credits) / sum(credits). CGPA does the same across all semesters.")


# ================================================================== unique: CGPA what-if planner
@guard
def planner(user):
    theme.page_header("CGPA Planner", "What if you score an A in one course and a C in another? Try it before the results come.", "calculate")
    gpa = services.gpa_summary(user)
    regs, _ = services.my_registrations(user)
    current = [r for r in regs if r["status"] == "registered"]
    if not current:
        theme.msg("info", "Register for courses first. The planner uses your current semester courses.")
        return
    points = {g: p for _, g, p in services.GRADE_SCALE}
    st.caption(f"Your CGPA so far: {gpa['cgpa']:.2f} over {gpa['total_credits']} credit hours.")
    pts, cr = 0.0, 0
    cols = st.columns(2)
    for i, r in enumerate(current):
        g = cols[i % 2].select_slider(f"{r['code']} ({r['credit_hours']} cr)", options=["F", "D", "C", "B", "A"], value="B", key=f"plan{r['course_id']}")
        pts += points[g] * r["credit_hours"]
        cr += r["credit_hours"]
    sem = pts / cr if cr else 0
    proj = (gpa["total_points"] + pts) / (gpa["total_credits"] + cr) if (gpa["total_credits"] + cr) else 0
    theme.stat_cards([("Projected semester GPA", f"{sem:.2f}", f"{cr} credit hours", "info"),
                      ("Projected CGPA", f"{proj:.2f}", f"change {proj - gpa['cgpa']:+.2f}" if gpa["semesters"] else "first semester", "ok" if proj >= gpa["cgpa"] else "bad")])


# ================================================================== notifications
@guard
def notifications(user):
    theme.page_header("Notifications", "In-app alerts: payments, waitlist seats, revised exams and results.", "notifications")
    rows = services.my_notifications(user, mark_read=True)
    if not rows:
        theme.msg("info", "Nothing yet.")
    for r in rows:
        tone = "info" if r["is_read"] else "success"
        theme.msg(tone, r["message"], title=r["created_at"][:16] + ("  (new)" if not r["is_read"] else ""))
