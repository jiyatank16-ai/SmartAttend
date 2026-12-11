"""Dashboard page: four statistic cards and the last-7-days attendance chart."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

import attendance
import database as db


def _stat_card(label: str, value: str, tone: str = "") -> str:
    return (f'<div class="stat-card"><div class="stat-label">{label}</div>'
            f'<div class="stat-value {tone}">{value}</div></div>')


def _chart(summary) -> go.Figure:
    fig = go.Figure()
    fig.add_bar(x=summary["label"], y=summary["present"], name="Present", marker_color="#2563EB")
    fig.add_bar(x=summary["label"], y=summary["absent"], name="Absent", marker_color="#DC3545")
    fig.update_layout(
        barmode="group",
        height=340,
        margin=dict(l=10, r=10, t=10, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#172B4D", family="Segoe UI, system-ui, sans-serif", size=13),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        bargap=0.35,
    )
    fig.update_xaxes(type="category", showgrid=False, linecolor="#CBD5E1")
    fig.update_yaxes(gridcolor="#E2E8F0", rangemode="tozero", tickformat="d", zeroline=False)
    return fig


def render() -> None:
    try:
        total = db.count_students()
        summary = attendance.daily_summary(7)
    except db.DatabaseError as exc:
        st.error(f"Could not load dashboard data: {exc}")
        return

    today = summary.iloc[-1]
    present, absent = int(today["present"]), int(today["absent"])
    percentage = (present / total * 100) if total else 0.0

    cols = st.columns(4)
    cards = [
        ("Total Students", str(total), ""),
        ("Present Today", str(present), "ok"),
        ("Absent Today", str(absent), "bad"),
        ("Attendance Percentage", f"{percentage:.1f}%", "primary"),
    ]
    for col, (label, value, tone) in zip(cols, cards):
        col.markdown(_stat_card(label, value, tone), unsafe_allow_html=True)

    st.write("")
    with st.container(key="card_chart"):
        st.markdown('<div class="card-title">Last 7 days attendance</div>', unsafe_allow_html=True)
        if total == 0:
            st.info("No students registered yet. Add students on the Student Registration page "
                    "to start tracking attendance.")
        else:
            st.plotly_chart(_chart(summary), use_container_width=True,
                            config={"displayModeBar": False})
