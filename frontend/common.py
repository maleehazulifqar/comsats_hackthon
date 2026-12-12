"""Session, routing and error-handling helpers shared by every page."""
import functools
import traceback

import streamlit as st

from backend import config, services
from backend.errors import AppError
from . import theme


# ---------------------------------------------------------------- session
def client_key():
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        ctx = get_script_run_ctx()
        return ctx.session_id if ctx else "local"
    except Exception:
        return "local"


def current_user():
    """JWT lives in session_state and is mirrored in the URL (?sid=) so a browser refresh keeps you logged in.
    Every run it is re-verified: signature, expiry, and 'not revoked by logout'."""
    token = st.session_state.get("token") or st.query_params.get("sid")
    user = services.session_user(token) if token else None
    if user:
        st.session_state["token"] = token
        if st.query_params.get("sid") != token:
            st.query_params["sid"] = token
        return user
    st.session_state.pop("token", None)
    if "sid" in st.query_params:
        del st.query_params["sid"]
    return None


def start_session(token):
    st.session_state["token"] = token
    st.query_params["sid"] = token


def end_session():
    token = st.session_state.get("token")
    if token:
        services.logout(token)
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.query_params.clear()


def goto(page, **extra):
    st.query_params["page"] = page
    for k, v in extra.items():
        st.query_params[k] = v


def current_page(default):
    return st.query_params.get("page", default)


# ---------------------------------------------------------------- flash messages
def flash(kind, text):
    st.session_state["_flash"] = (kind, text)


def show_flash(clear=True):
    f = st.session_state.get("_flash")
    if f:
        theme.msg(*f)
        if clear:
            st.session_state.pop("_flash", None)


# ---------------------------------------------------------------- safe execution
def attempt(fn, *args, **kwargs):
    """Run a service call. Expected problems become a friendly message; returns (ok, result)."""
    try:
        return True, fn(*args, **kwargs)
    except AppError as e:
        theme.msg("error", e.msg)
        return False, None


def guard(page_fn):
    """Wrap a page so ANY failure shows a friendly card with a Retry button - never a blank page."""
    @functools.wraps(page_fn)
    def wrapper(*args, **kwargs):
        try:
            return page_fn(*args, **kwargs)
        except AppError as e:
            theme.msg("error", e.msg)
        except Exception as e:  # noqa
            theme.msg("error", "Something went wrong on our side. Your data is safe. Please try again.",
                      title="Oops")
            st.button("Try again", key=f"retry_{page_fn.__name__}", type="primary")
            with st.expander("Technical details (for the developers)"):
                st.code("".join(traceback.format_exception_only(type(e), e)))
    return wrapper


def base_url():
    if config.APP_URL:
        return config.APP_URL
    try:
        headers = st.context.headers
        host = headers.get("X-Forwarded-Host") or headers.get("Host") or "localhost:8501"
        proto = headers.get("X-Forwarded-Proto") or ("http" if host.startswith(("localhost", "127.")) else "https")
        return f"{proto}://{host}"
    except Exception:
        return "http://localhost:8501"


def verify_url(number, code):
    return f"{base_url()}/?page=verify&n={number}&c={code}"


def pager(total, per_page, key):
    """Compact pagination control. Returns the 1-based page number."""
    pages = max(1, -(-total // per_page))
    if st.session_state.get(key, 1) > pages:
        st.session_state[key] = 1
    cols = st.columns([1, 1, 3])
    page = st.session_state.setdefault(key, 1)
    if cols[0].button("Previous", key=f"{key}_p", disabled=page <= 1, use_container_width=True):
        st.session_state[key] = page - 1
        st.rerun()
    if cols[1].button("Next", key=f"{key}_n", disabled=page >= pages, use_container_width=True):
        st.session_state[key] = page + 1
        st.rerun()
    start = (page - 1) * per_page + 1 if total else 0
    cols[2].caption(f"Page {page} of {pages}  |  showing {start}-{min(page * per_page, total)} of {total}")
    return page
