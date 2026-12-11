"""Attendance logic (marking, summaries, records) and the Attendance Records page."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import database as db

RECORD_COLUMNS = ["Student ID", "Name", "Class", "Semester", "Date", "Time", "Status"]
MAX_RANGE_DAYS = 366


def mark_present(student_pk: int) -> bool:
    """Mark a student present for today. False means already marked today."""
    now = datetime.now()
    return db.mark_attendance(student_pk, now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"))


def daily_summary(days: int = 7) -> pd.DataFrame:
    """Present / absent counts for the last `days` days (ending today).

    Absent = students registered on or before that day without a Present record.
    """
    today = date.today()
    day_list = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    students = db.list_students()
    present = db.present_counts(day_list[0].isoformat(), today.isoformat())
    counts = dict(zip(present["attendance_date"], present["present"]))
    rows = []
    for d in day_list:
        iso = d.isoformat()
        total = int((students["created_date"] <= iso).sum()) if not students.empty else 0
        p = int(counts.get(iso, 0))
        rows.append({"date": iso, "label": d.strftime("%a %d %b"), "total": total,
                     "present": p, "absent": max(total - p, 0)})
    return pd.DataFrame(rows)


def build_records(start: date, end: date, class_name: str | None = None,
                  search: str = "") -> pd.DataFrame:
    """One row per student per day in the range, Present or Absent."""
    empty = pd.DataFrame(columns=RECORD_COLUMNS)
    students = db.list_students()
    end = min(end, date.today())
    if students.empty or start > end:
        return empty

    days = pd.DataFrame(
        {"attendance_date": [d.date().isoformat() for d in pd.date_range(start, end)]}
    )
    grid = students.merge(days, how="cross")
    grid = grid[grid["created_date"] <= grid["attendance_date"]]
    att = db.get_attendance(start.isoformat(), end.isoformat())
    merged = grid.merge(
        att, left_on=["pk", "attendance_date"], right_on=["student_pk", "attendance_date"], how="left"
    )
    merged["status"] = merged["status"].fillna("Absent")
    merged["attendance_time"] = merged["attendance_time"].fillna("-")

    df = pd.DataFrame({
        "Student ID": merged["student_id"],
        "Name": merged["name"],
        "Class": merged["class_name"],
        "Semester": merged["semester"],
        "Date": merged["attendance_date"],
        "Time": merged["attendance_time"],
        "Status": merged["status"],
    })
    if class_name:
        df = df[df["Class"] == class_name]
    query = search.strip()
    if query:
        mask = (df["Name"].str.contains(query, case=False, regex=False)
                | df["Student ID"].str.contains(query, case=False, regex=False))
        df = df[mask]
    df = df.sort_values(["Date", "Status", "Name"], ascending=[False, True, True])
    return df.reset_index(drop=True)


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    """UTF-8 with BOM so Excel opens it correctly."""
    return df.to_csv(index=False).encode("utf-8-sig")


def _status_style(value: str) -> str:
    if value == "Present":
        return "color: #16A36A; font-weight: 600;"
    if value == "Absent":
        return "color: #DC3545; font-weight: 600;"
    return ""


def render() -> None:
    today = date.today()
    with st.container(key="card_filters"):
        c1, c2, c3 = st.columns([2, 1.5, 2])
        picked = c1.date_input("Date range", value=(today, today), max_value=today,
                               key="rec_range")
        try:
            classes = db.list_classes()
        except db.DatabaseError as exc:
            st.error(str(exc))
            return
        class_name = c2.selectbox("Class", ["All classes"] + classes, key="rec_class")
        search = c3.text_input("Search by name or ID", key="rec_search",
                               placeholder="Type a student name or ID")

    if not isinstance(picked, (tuple, list)) or len(picked) != 2:
        st.info("Select an end date to complete the date range.")
        return
    start, end = picked
    if (end - start).days > MAX_RANGE_DAYS:
        st.warning(f"Please choose a range of at most {MAX_RANGE_DAYS} days.")
        return

    df = build_records(start, end, None if class_name == "All classes" else class_name, search)

    st.write("")
    with st.container(key="card_records"):
        st.markdown('<div class="card-title">Attendance records</div>', unsafe_allow_html=True)
        if df.empty:
            st.info("No records for the selected filters. Register students and mark attendance "
                    "with Live Face Recognition to see records here.")
        else:
            present = int((df["Status"] == "Present").sum())
            absent = int((df["Status"] == "Absent").sum())
            st.markdown(
                f'<div class="summary-line">{len(df)} records: {present} present, {absent} absent</div>',
                unsafe_allow_html=True,
            )
            st.dataframe(df.style.map(_status_style, subset=["Status"]),
                         hide_index=True, use_container_width=True, height=min(640, 38 * (len(df) + 1) + 3))
        st.download_button(
            "Download CSV",
            data=to_csv_bytes(df),
            file_name=f"attendance_{start.isoformat()}_to_{end.isoformat()}.csv",
            mime="text/csv",
            type="primary",
            disabled=df.empty,
            key="rec_download",
        )
