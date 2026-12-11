"""Smart Attendance AI - application entry point.

Run with:  streamlit run app.py
"""
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Smart Attendance AI", page_icon="🎓", layout="wide")

import attendance  # noqa: E402
import dashboard  # noqa: E402
import database as db  # noqa: E402
import face_service  # noqa: E402
import student_management  # noqa: E402

ASSETS = Path(__file__).resolve().parent / "assets"

# page name -> (icon, subtitle, render function)
PAGES = {
    "Dashboard": ("▦", "Today's attendance at a glance.", dashboard.render),
    "Student Registration": ("✚", "Register students and capture their face data.",
                             student_management.render),
    "Live Face Recognition": ("◉", "Recognise students with the webcam and mark attendance automatically.",
                              face_service.render),
    "Attendance Records": ("☰", "Browse, filter and export attendance records.", attendance.render),
}


def load_css() -> None:
    try:
        css = (ASSETS / "style.css").read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    except OSError:
        st.warning("assets/style.css could not be loaded; the default theme is used.")


def load_logo() -> str:
    try:
        return (ASSETS / "logo.svg").read_text(encoding="utf-8")
    except OSError:
        return ""


def sidebar() -> str:
    with st.sidebar:
        st.markdown(
            f'<div class="brand">{load_logo()}<div><div class="brand-title">Smart Attendance AI</div>'
            f'<div class="brand-sub">Face recognition attendance</div></div></div>',
            unsafe_allow_html=True,
        )
        page = st.radio("Navigation", list(PAGES), key="nav_page", label_visibility="collapsed",
                        format_func=lambda name: f"{PAGES[name][0]}   {name}")
        st.markdown('<div class="sidebar-note">Face data is stored encrypted on this computer.</div>',
                    unsafe_allow_html=True)
    return page


def main() -> None:
    load_css()
    if not st.session_state.get("db_ready"):
        try:
            db.init_db()
            st.session_state["db_ready"] = True
        except db.DatabaseError as exc:
            st.error(f"The database could not be initialised: {exc}")
            st.stop()

    page = sidebar()
    if page != "Live Face Recognition":
        st.session_state["camera_on"] = False  # never leave the webcam running on other pages

    _, subtitle, render = PAGES[page]
    st.markdown(f'<div class="page-title">{page}</div><div class="page-sub">{subtitle}</div>',
                unsafe_allow_html=True)
    try:
        render()
    except db.DatabaseError as exc:
        st.error(f"Database problem: {exc}")


main()
