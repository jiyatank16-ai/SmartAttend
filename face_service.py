"""Face detection / recognition engine and the Live Face Recognition page.

This module is deliberately NOT called face_recognition.py: a local file with that name
would shadow the installed `face_recognition` library and break every import.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import date, datetime

import cv2
import numpy as np
import pandas as pd
import streamlit as st

import attendance
import database as db

try:
    import face_recognition as fr
    FR_IMPORT_ERROR = None
except Exception as exc:  # missing package, missing dlib, missing models ...
    fr = None
    FR_IMPORT_ERROR = str(exc)

# Matching thresholds (lower distance = more similar)
TOLERANCE = 0.50            # maximum distance to accept a match
DUPLICATE_TOLERANCE = 0.45  # registration: face already belongs to another student
AMBIGUITY_MARGIN = 0.04     # reject if two different students are this close
CONFIRM_FRAMES = 3          # consecutive recognised frames before attendance is marked
PROCESS_EVERY = 3           # run recognition on every Nth camera frame
DETECT_WIDTH = 480          # frames are downscaled to this width for detection
MAX_FAILED_READS = 30
LOG_LIMIT = 20

GREEN = (106, 163, 22)      # BGR of #16A36A
RED = (53, 69, 220)         # BGR of #DC3545


def is_available() -> bool:
    return fr is not None


def import_error_message() -> str:
    return ("The face_recognition library could not be loaded"
            + (f" ({FR_IMPORT_ERROR})" if FR_IMPORT_ERROR else "")
            + ". Run install.ps1 or follow the installation steps in README.md.")


# --------------------------------------------------------------------------- #
# Known faces
# --------------------------------------------------------------------------- #
@dataclass
class KnownFaces:
    encodings: np.ndarray   # (N, 128)
    owners: np.ndarray      # (N,) index into `students`
    students: list[dict]


def load_known_faces() -> KnownFaces:
    rows = db.load_face_encodings()
    students: list[dict] = []
    index: dict[int, int] = {}
    encodings, owners = [], []
    for r in rows:
        pk = r["student_pk"]
        if pk not in index:
            index[pk] = len(students)
            students.append({"pk": pk, "student_id": r["student_id"],
                             "name": r["name"], "class_name": r["class_name"]})
        encodings.append(r["encoding"])
        owners.append(index[pk])
    enc = np.array(encodings, dtype=np.float64) if encodings else np.empty((0, 128))
    return KnownFaces(enc, np.array(owners, dtype=int), students)


def _per_student_distances(encoding: np.ndarray, known: KnownFaces) -> list[tuple[int, float]]:
    distances = fr.face_distance(known.encodings, encoding)
    best: dict[int, float] = {}
    for owner, dist in zip(known.owners, distances):
        best[int(owner)] = min(best.get(int(owner), 9.0), float(dist))
    return sorted(best.items(), key=lambda item: item[1])


def match_encoding(encoding: np.ndarray, known: KnownFaces):
    """Return (student dict or None, best distance)."""
    if len(known.encodings) == 0:
        return None, None
    ranked = _per_student_distances(encoding, known)
    best_owner, best_dist = ranked[0]
    if best_dist > TOLERANCE:
        return None, best_dist
    if len(ranked) > 1 and ranked[1][1] <= TOLERANCE and ranked[1][1] - best_dist < AMBIGUITY_MARGIN:
        return None, best_dist  # two students look alike: not reliable
    return known.students[best_owner], best_dist


def find_duplicate_face(encodings: list[np.ndarray]):
    """Return the registered student whose face matches any of the new encodings."""
    known = load_known_faces()
    if len(known.encodings) == 0:
        return None
    for enc in encodings:
        ranked = _per_student_distances(enc, known)
        owner, dist = ranked[0]
        if dist < DUPLICATE_TOLERANCE:
            return known.students[owner]
    return None


# --------------------------------------------------------------------------- #
# Detection + encoding
# --------------------------------------------------------------------------- #
def encode_single_face(image_bytes: bytes):
    """Used by registration. Returns (encoding or None, message)."""
    if not is_available():
        return None, import_error_message()
    frame = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        return None, "The photo could not be read. Please capture it again."
    h, w = frame.shape[:2]
    if w > 800:
        frame = cv2.resize(frame, (800, int(h * 800 / w)))
    rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    locations = fr.face_locations(rgb, number_of_times_to_upsample=1, model="hog")
    if not locations:
        return None, "No face detected. Face the camera in good light and try again."
    if len(locations) > 1:
        return None, "More than one face detected. Only the student should be in the frame."
    encoding = fr.face_encodings(rgb, locations, num_jitters=2)[0]
    return encoding, "OK"


def recognise_frame(frame_bgr: np.ndarray, known: KnownFaces) -> list[dict]:
    """Detect and identify every face in a camera frame (boxes in full-frame pixels)."""
    h, w = frame_bgr.shape[:2]
    scale = DETECT_WIDTH / w if w > DETECT_WIDTH else 1.0
    small = cv2.resize(frame_bgr, (int(w * scale), int(h * scale))) if scale < 1 else frame_bgr
    rgb = np.ascontiguousarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    locations = fr.face_locations(rgb, number_of_times_to_upsample=1, model="hog")
    if not locations:
        return []
    encodings = fr.face_encodings(rgb, locations, num_jitters=1)
    results = []
    for (top, right, bottom, left), enc in zip(locations, encodings):
        student, distance = match_encoding(enc, known)
        results.append({
            "box": tuple(int(v / scale) for v in (top, right, bottom, left)),
            "student": student,
            "distance": distance,
        })
    return results


def draw_results(frame: np.ndarray, results: list[dict], marked: set[int]) -> np.ndarray:
    for r in results:
        top, right, bottom, left = r["box"]
        student = r["student"]
        if student is None:
            colour, label = RED, "Unknown Student"
        else:
            colour = GREEN
            label = f"{student['name']} | {student['student_id']}"
            if student["pk"] in marked:
                label += " | Present"
        cv2.rectangle(frame, (left, top), (right, bottom), colour, 2)
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        y0 = max(top - th - 12, 0)
        cv2.rectangle(frame, (left, y0), (left + tw + 12, y0 + th + 12), colour, cv2.FILLED)
        cv2.putText(frame, label, (left + 6, y0 + th + 4), cv2.FONT_HERSHEY_SIMPLEX,
                    0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return frame


# --------------------------------------------------------------------------- #
# Camera
# --------------------------------------------------------------------------- #
def open_camera():
    """Open the first working webcam, or return None."""
    backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY] if os.name == "nt" else [cv2.CAP_ANY]
    for index in (0, 1):
        for backend in backends:
            cap = cv2.VideoCapture(index, backend)
            if cap.isOpened():
                ok, _ = cap.read()
                if ok:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    return cap
            cap.release()
    return None


def _start_camera() -> None:
    st.session_state["camera_on"] = True


def _stop_camera() -> None:
    st.session_state["camera_on"] = False


def _log_event(student: dict, event: str) -> None:
    log = st.session_state.setdefault("live_log", [])
    log.insert(0, {"Time": datetime.now().strftime("%H:%M:%S"), "Student ID": student["student_id"],
                   "Name": student["name"], "Event": event})
    del log[LOG_LIMIT:]


def _render_log(placeholder) -> None:
    log = st.session_state.get("live_log", [])
    if log:
        placeholder.dataframe(pd.DataFrame(log), hide_index=True, use_container_width=True)
    else:
        placeholder.info("No attendance activity yet in this session.")


def _run_camera(frame_ph, status_ph, log_ph) -> None:
    try:
        known = load_known_faces()
        marked = db.marked_pks(date.today().isoformat())
    except db.DatabaseError as exc:
        st.session_state["camera_on"] = False
        status_ph.error(str(exc))
        return

    if not known.students:
        status_ph.warning("No registered faces found. Every face will show as Unknown Student.")

    status_ph.info("Opening camera...")
    cap = open_camera()
    if cap is None:
        st.session_state["camera_on"] = False
        status_ph.error("No camera available. Connect a webcam, close other apps that use it "
                        "(Teams, Zoom, Camera), check Windows Settings > Privacy & security > "
                        "Camera, then press Start Camera again.")
        return
    if known.students:
        status_ph.success("Camera is running. Face the camera to mark attendance.")

    streaks: dict[int, int] = {}
    results: list[dict] = []
    frame_no = 0
    failed = 0
    current_day = date.today().isoformat()
    try:
        while st.session_state.get("camera_on"):
            ok, frame = cap.read()
            if not ok or frame is None:
                failed += 1
                if failed >= MAX_FAILED_READS:
                    st.session_state["camera_on"] = False
                    status_ph.error("The camera stopped sending images. Reconnect it and press "
                                    "Start Camera again.")
                    break
                time.sleep(0.05)
                continue
            failed = 0
            frame = cv2.flip(frame, 1)  # mirror view
            frame_no += 1

            if frame_no % PROCESS_EVERY == 0:
                if date.today().isoformat() != current_day:  # midnight rollover
                    current_day = date.today().isoformat()
                    marked = db.marked_pks(current_day)
                    streaks.clear()
                results = recognise_frame(frame, known)
                seen = {r["student"]["pk"] for r in results if r["student"]}
                streaks = {pk: streaks.get(pk, 0) + 1 for pk in seen}
                for pk, count in streaks.items():
                    if count >= CONFIRM_FRAMES and pk not in marked:
                        student = next(r["student"] for r in results
                                       if r["student"] and r["student"]["pk"] == pk)
                        try:
                            newly = attendance.mark_present(pk)
                        except db.DatabaseError as exc:
                            status_ph.error(f"Could not save attendance: {exc}")
                            continue
                        marked.add(pk)
                        _log_event(student, "Attendance marked" if newly else "Already marked today")
                        _render_log(log_ph)
                        if newly:
                            status_ph.success(f"Attendance marked: {student['name']} ({student['student_id']})")
                        else:
                            status_ph.info(f"{student['name']} ({student['student_id']}) was already marked today.")

            annotated = draw_results(frame, results, marked)
            frame_ph.image(cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB), channels="RGB",
                           use_container_width=True)
            time.sleep(0.01)
    finally:
        cap.release()  # always free the webcam, even when Streamlit interrupts the script


# --------------------------------------------------------------------------- #
# Page
# --------------------------------------------------------------------------- #
def render() -> None:
    if not is_available():
        st.error(import_error_message())
        return

    camera_on = st.session_state.get("camera_on", False)
    left, right = st.columns([3, 2])
    with left:
        with st.container(key="card_live"):
            b1, b2, _ = st.columns([1, 1, 2])
            b1.button("Start Camera", type="primary", on_click=_start_camera,
                      disabled=camera_on, use_container_width=True)
            b2.button("Stop Camera", on_click=_stop_camera,
                      disabled=not camera_on, use_container_width=True)
            status_ph = st.empty()
            frame_ph = st.empty()
    with right:
        with st.container(key="card_activity"):
            st.markdown('<div class="card-title">Recent activity</div>', unsafe_allow_html=True)
            log_ph = st.empty()
    _render_log(log_ph)

    if camera_on:
        _run_camera(frame_ph, status_ph, log_ph)
    else:
        status_ph.info("The camera is off. Press Start Camera to begin recognising students.")
