import streamlit as st

from backend import services
from . import theme
from .common import attempt, client_key, flash, goto, guard, show_flash, start_session

HOME = {"student": "dashboard", "admin": "a_dashboard", "teacher": "a_exams"}

def _do_login(ident, pw):
    with st.spinner("Signing you in..."):
        ok, res = attempt(services.login, ident, pw, client_key())
    if ok:
        token, user = res
        start_session(token)
        goto(HOME[user["role"]])
        st.rerun()


@guard
def login_page():
    nums = services.public_numbers()
    left, right = st.columns([1.25, 1], gap="large")
    with left:
        theme.h(theme.hero_style() + f"""
        <div class="hero">
          <div class="slide s1"></div><div class="slide s2"></div><div class="slide s3"></div>
          <div class="hin">
            <p class="eb">Fall / Winter 2026 &middot; {theme.esc(theme.BRAND)}</p>
            <h1>Smart Course Registration<br>&amp; Fee Portal</h1>
            <p class="sub">Complete your semester fee payment, lock course seats without clashes, view your exam schedule and track your GPA in one guided workspace.</p>
            <div class="scene"><small>Why it is fair</small>
              <div class="rot"><div><span>Fair seat allocation</span><span>Fraud-proof fee challans</span><span>Live exams with a server clock</span></div></div></div>
            <div class="chips">
              <div class="chip"><b class="count" style="--t:{nums['students']}"></b> students</div>
              <div class="chip"><b class="count" style="--t:{nums['courses']}"></b> courses</div>
              <div class="chip"><b class="count" style="--t:{nums['seats']}"></b> seats open</div>
            </div>
          </div>
        </div>""")
    with right:
        theme.h(f'<p class="eyebrow">Protected role authentication</p><h2 class="signin-h">Sign in to {theme.esc(theme.BRAND)}</h2>'
                '<p class="signin-p">Enter your university roll number or email and your password.</p>')
        show_flash()
        with st.form("login_form"):
            ident = st.text_input("Roll number or email", placeholder="Roll number or university email")
            pw = st.text_input("Password", type="password", placeholder="Your password")
            go = st.form_submit_button("Sign in & enter portal", type="primary", use_container_width=True)
        if go:
            _do_login(ident, pw)
        if st.button("Verify a fee challan", icon=":material/verified_user:", use_container_width=True):
            goto("verify")
            st.rerun()


@guard
def verify_page():
    theme.page_header("Verify a challan", "Anyone can check if a fee challan is genuine. Enter the challan number and the verification code printed on it.", "verified_user")
    qp = st.query_params
    c1, c2 = st.columns(2)
    number = c1.text_input("Challan number", value=qp.get("n", ""), placeholder="CH-2026-0004")
    code = c2.text_input("Verification code", value=qp.get("c", ""), placeholder="10 letters/numbers", type="default")
    auto = bool(qp.get("n") and qp.get("c"))
    if st.button("Check challan", type="primary") or auto:
        with st.spinner("Checking the records..."):
            ok, res = attempt(services.verify_challan, number, code, client_key())
        if ok:
            icon = {"paid": "&#10003;", "unpaid": "!", "invalid": "&#10005;", "rejected": "&#10005;", "tampered": "!"}[res["state"]]
            title = {"paid": "Genuine and PAID", "unpaid": "Genuine, but UNPAID", "invalid": "INVALID - possibly fake",
                     "rejected": "REJECTED", "tampered": "TAMPERED RECORD"}[res["state"]]
            extra = ""
            if res.get("amount"):
                extra = f"<br><small>Amount: PKR {res['amount']:,}" + (f" | Paid at {theme.esc(res['paid_at'])}" if res.get("paid_at") else "") + "</small>"
            theme.h(f'<div class="vres {res["state"]}"><div class="big">{icon}</div><h2 style="margin:0">{title}</h2>'
                    f'<p style="margin:.3rem 0 0">{theme.esc(res["message"])}{extra}</p></div>')
    st.caption("Tip: the QR code on every paid challan opens this page with both boxes filled in.")
    if not st.session_state.get("token"):
        if st.button("Back to login"):
            goto("login")
            st.rerun()
