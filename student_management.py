"""Student Registration page: details, consent, webcam capture, registered students list."""
from __future__ import annotations

import re

import streamlit as st

import database as db
import face_service as fs

ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{2,20}$")
MIN_SAMPLES = 3
MAX_SAMPLES = 5
SEMESTERS = [str(i) for i in range(1, 11)] + ["N/A"]
FORM_KEYS = ("reg_id", "reg_name", "reg_class", "reg_sem", "reg_consent")

CONSENT_TEXT = (
    "Face data is biometric personal data. Smart Attendance AI captures photos of the student "
    "only to calculate a numeric face template used to mark attendance. The photos themselves "
    "are not saved. The template is stored encrypted on this computer, is not shared, and is "
    "used for attendance purposes only."
)


def _clear_form() -> None:
    for key in FORM_KEYS:
        st.session_state.pop(key, None)
    st.session_state["reg_samples"] = []
    st.session_state["reg_cam"] = st.session_state.get("reg_cam", 0) + 1


def _save(student_id: str, name: str, class_name: str, semester: str, consent: bool) -> None:
    samples = st.session_state.get("reg_samples", [])
    errors = []
    if not ID_PATTERN.match(student_id):
        errors.append("Student ID must be 2-20 characters: letters, numbers, - or _.")
    if not name:
        errors.append("Enter the student's full name.")
    if not class_name:
        errors.append("Enter the class.")
    if not consent:
        errors.append("Consent is required before face data can be saved.")
    if len(samples) < MIN_SAMPLES:
        errors.append(f"Capture at least {MIN_SAMPLES} face photos ({len(samples)} captured).")
    if errors:
        for message in errors:
            st.error(message)
        return

    try:
        if db.student_id_exists(student_id):
            st.error(f"Student ID '{student_id}' is already registered.")
            return
        duplicate = fs.find_duplicate_face(samples)
        if duplicate:
            st.error(f"This face is already registered as {duplicate['name']} "
                     f"({duplicate['student_id']}).")
            return
        db.add_student(student_id, name, class_name, semester, samples)
    except db.DuplicateStudentError:
        st.error(f"Student ID '{student_id}' is already registered.")
        return
    except db.DatabaseError as exc:
        st.error(f"The student could not be saved: {exc}")
        return

    st.session_state["reg_flash"] = f"{name} ({student_id}) was registered successfully."
    st.session_state["reg_reset"] = True
    st.rerun()


def _form() -> None:
    if not fs.is_available():
        st.error(fs.import_error_message())
        return

    samples = st.session_state.setdefault("reg_samples", [])
    cam = st.session_state.setdefault("reg_cam", 0)

    with st.container(key="card_register"):
        st.markdown('<div class="card-title">Student details</div>', unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        student_id = c1.text_input("Student ID", key="reg_id", max_chars=20,
                                   placeholder="e.g. CS2024001").strip()
        name = c2.text_input("Full Name", key="reg_name", max_chars=80).strip()
        c3, c4 = st.columns(2)
        class_name = c3.text_input("Class", key="reg_class", max_chars=40,
                                   placeholder="e.g. BCA or 10-A").strip()
        semester = c4.selectbox("Semester", SEMESTERS, key="reg_sem")

        st.markdown('<div class="card-title" style="margin-top:1rem">Biometric consent</div>',
                    unsafe_allow_html=True)
        st.caption(CONSENT_TEXT)
        consent = st.checkbox(
            "The student has read this notice and consents to the capture and storage of their face data.",
            key="reg_consent",
        )

        st.markdown('<div class="card-title" style="margin-top:1rem">Face capture</div>',
                    unsafe_allow_html=True)
        if not consent:
            st.info("Confirm consent above to enable the camera.")
        else:
            st.caption(f"Take {MIN_SAMPLES} to {MAX_SAMPLES} photos with slight head turns. "
                       "Only the student should be in the frame.")
            shot = st.camera_input("Capture face", key=f"reg_cam_{cam}", label_visibility="collapsed")
            if shot is not None:
                if st.button("Add this photo", disabled=len(samples) >= MAX_SAMPLES, key="reg_add"):
                    with st.spinner("Checking face..."):
                        try:
                            encoding, message = fs.encode_single_face(shot.getvalue())
                        except Exception as exc:  # dlib/OpenCV failure on a bad frame
                            encoding, message = None, f"Face processing failed: {exc}"
                    if encoding is None:
                        st.warning(message)
                    else:
                        samples.append(encoding)
                        st.session_state["reg_cam"] = cam + 1
                        st.rerun()

            st.progress(min(len(samples) / MIN_SAMPLES, 1.0),
                        text=f"Photos captured: {len(samples)} of {MIN_SAMPLES} required "
                             f"(maximum {MAX_SAMPLES})")
            if samples and st.button("Clear photos", key="reg_clear"):
                st.session_state["reg_samples"] = []
                st.session_state["reg_cam"] = cam + 1
                st.rerun()

        st.write("")
        if st.button("Save Student", type="primary", key="reg_save"):
            _save(student_id, name, class_name, semester, consent)


def _list() -> None:
    with st.container(key="card_students"):
        st.markdown('<div class="card-title">Registered students</div>', unsafe_allow_html=True)
        try:
            df = db.list_students()
        except db.DatabaseError as exc:
            st.error(str(exc))
            return
        if df.empty:
            st.info("No students registered yet. Use the Register Student tab to add the first one.")
            return
        table = df.rename(columns={
            "student_id": "Student ID", "name": "Name", "class_name": "Class",
            "semester": "Semester", "created_at": "Registered On", "samples": "Face Samples",
        })[["Student ID", "Name", "Class", "Semester", "Face Samples", "Registered On"]]
        st.markdown(f'<div class="summary-line">{len(table)} students</div>', unsafe_allow_html=True)
        st.dataframe(table, hide_index=True, use_container_width=True)


def render() -> None:
    flash = st.session_state.pop("reg_flash", None)
    if st.session_state.pop("reg_reset", False):
        _clear_form()
    if flash:
        st.success(flash)
    tab_register, tab_list = st.tabs(["Register Student", "Registered Students"])
    with tab_register:
        _form()
    with tab_list:
        _list()
