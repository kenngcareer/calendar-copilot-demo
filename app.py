"""Time Steward: an explainable, privacy-first calendar planning demo."""

from __future__ import annotations

import os
from datetime import datetime

import streamlit as st
from dotenv import load_dotenv

from calendar_sources import (
    add_demo_focus_block,
    blocks_from_session,
    demo_calendar,
    exchange_google_code,
    google_authorization_url,
    google_freebusy,
    google_is_configured,
    week_start,
)
from copilot import PlanningPreferences, build_copilot, run_copilot

load_dotenv()

STARTERS = {
    "Interview preparation": "Protect two 45-minute focus blocks this week for interview preparation, without touching customer meetings.",
    "Project planning": "Find a 60-minute uninterrupted planning block before Friday afternoon.",
    "Recovery time": "Suggest a 30-minute recovery block after my busiest day this week.",
}


def configure_tracing(api_key: str, project: str) -> None:
    if api_key:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGSMITH_API_KEY"] = api_key
        os.environ["LANGSMITH_PROJECT"] = project
    elif "LANGSMITH_API_KEY" not in os.environ:
        os.environ["LANGSMITH_TRACING"] = "false"


def format_block(item: dict) -> str:
    start = datetime.fromisoformat(item["start"])
    end = datetime.fromisoformat(item["end"])
    start_time = start.strftime("%I:%M %p").lstrip("0")
    end_time = end.strftime("%I:%M %p").lstrip("0")
    return f"{start.strftime('%a, %b')} {start.day} · {start_time} to {end_time}"


def initialise_demo_calendar() -> None:
    if "demo_blocks" not in st.session_state:
        st.session_state.demo_blocks = [block.as_dict() for block in demo_calendar()]


def handle_google_callback() -> None:
    code = st.query_params.get("code")
    returned_state = st.query_params.get("state")
    if not code or "google_credentials" in st.session_state:
        return
    if returned_state != st.session_state.get("google_oauth_state"):
        st.error("Google sign-in could not be verified. Start the connection again.")
        return
    try:
        st.session_state.google_credentials = exchange_google_code(code)
        st.query_params.clear()
        st.rerun()
    except Exception as error:
        st.error(f"Google connection failed: {error}")


def render_calendar(blocks) -> None:
    rows = [
        {
            "Day": f"{block.start.strftime('%a %b')} {block.start.day}",
            "Time": f"{block.start.strftime('%I:%M %p').lstrip('0')} - {block.end.strftime('%I:%M %p').lstrip('0')}",
            "Block": block.label,
            "Type": block.kind,
        }
        for block in sorted(blocks, key=lambda item: item.start)
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)


st.set_page_config(page_title="Time Steward", page_icon="TS", layout="wide")
initialise_demo_calendar()
handle_google_callback()

st.title("Time Steward")
st.caption("An AI calendar co-pilot that plans around availability, explains its choices, and waits for your approval.")

with st.sidebar:
    st.header("Privacy controls")
    mode = st.radio("Calendar source", ["Synthetic teaching calendar", "Google free/busy only"], index=0)
    st.caption("The agent receives busy intervals only. It does not need event names, attendees, or descriptions.")
    entered_langsmith_key = st.text_input("LangSmith API key (optional)", type="password")
    langsmith_project = st.text_input("LangSmith project", value=os.getenv("LANGSMITH_PROJECT", "calendar-copilot-demo"))

configure_tracing(entered_langsmith_key or os.getenv("LANGSMITH_API_KEY", ""), langsmith_project)

if mode == "Synthetic teaching calendar":
    calendar_blocks = blocks_from_session(st.session_state.demo_blocks)
    source_name = "the synthetic teaching calendar"
    reader = lambda _start, _end: calendar_blocks
else:
    st.subheader("Google Calendar connection")
    st.info("This mode requests the narrow Google free/busy permission only. It does not read event titles or write changes.")
    if not google_is_configured():
        st.warning("Google OAuth is not configured for this local copy. Add the client ID and secret shown in `.env.example`, then restart the app.")
    elif "google_credentials" not in st.session_state:
        if st.button("Connect Google Calendar", type="primary"):
            url, state = google_authorization_url()
            st.session_state.google_oauth_state = state
            st.link_button("Continue to Google sign-in", url, type="primary")
    if "google_credentials" in st.session_state:
        st.success("Google Calendar is connected in availability-only mode for this browser session.")
        source_name = "Google Calendar availability"
        reader = lambda start, end: google_freebusy(st.session_state.google_credentials, start, end)
        calendar_blocks = []
    else:
        source_name = "Google Calendar availability"
        reader = lambda _start, _end: []
        calendar_blocks = []

left, right = st.columns([1.25, 1])
with left:
    starter = st.selectbox("Starter request", list(STARTERS), index=0)
    with st.form("time_steward_request"):
        request = st.text_area("What would you like to protect time for?", value=STARTERS[starter], height=110)
        duration = st.select_slider("Focus-block duration", options=[30, 45, 60, 90, 120], value=45)
        work_hours = st.slider("Working hours", min_value=6, max_value=21, value=(9, 17))
        avoid_mornings = st.checkbox("Prefer afternoons", value=False)
        plan_clicked = st.form_submit_button("Plan my time", type="primary")

with right:
    st.subheader("Autonomy boundary")
    st.code("Read availability -> propose focus blocks -> user approval -> demo-only write", language="text")
    st.caption("Real Google Calendar access in this version is read-only. The approval action below changes only the synthetic teaching calendar.")
    with st.expander("What the agent can and cannot do"):
        st.markdown(
            "**Can:** read busy intervals, rank open slots, explain trade-offs, and create a focus block in the synthetic calendar after approval.\n\n"
            "**Cannot:** see event titles in Google mode, send invitations, reschedule meetings, delete events, or write to a real calendar."
        )

if plan_clicked:
    if not request.strip():
        st.warning("Describe what you need time for before planning.")
    elif mode == "Google free/busy only" and "google_credentials" not in st.session_state:
        st.warning("Connect Google Calendar first, or switch to the synthetic teaching calendar.")
    else:
        preferences = PlanningPreferences(
            duration_minutes=duration,
            workday_start_hour=work_hours[0],
            workday_end_hour=work_hours[1],
            avoid_mornings=avoid_mornings,
        )
        graph = build_copilot(reader)
        with st.spinner("Time Steward is checking availability and ranking safe focus blocks..."):
            st.session_state.plan_result = run_copilot(graph, request.strip(), preferences, week_start(), source_name)
        st.session_state.plan_preferences = preferences

st.subheader("Calendar view")
if mode == "Synthetic teaching calendar":
    render_calendar(calendar_blocks)
else:
    st.caption("Google mode intentionally displays availability only after you ask for a plan. No event names are shown or retained.")

result = st.session_state.get("plan_result")
if result:
    st.subheader("Agent proposal")
    st.write(result["summary"])
    proposal = result.get("proposal", [])
    if proposal:
        proposal_rows = [
            {
                "Rank": index + 1,
                "Suggested focus block": format_block(slot),
                "Why this fits": "; ".join(slot["reasons"]),
                "Score": slot["score"],
            }
            for index, slot in enumerate(proposal)
        ]
        st.dataframe(proposal_rows, use_container_width=True, hide_index=True)
        if mode == "Synthetic teaching calendar":
            if st.button("Approve top focus block in teaching calendar", type="primary"):
                chosen = proposal[0]
                updated = add_demo_focus_block(
                    blocks_from_session(st.session_state.demo_blocks),
                    datetime.fromisoformat(chosen["start"]),
                    datetime.fromisoformat(chosen["end"]),
                    title="Approved focus time",
                )
                st.session_state.demo_blocks = [block.as_dict() for block in updated]
                st.success("Added an approved focus block to the synthetic teaching calendar. No external calendar was changed.")
                st.rerun()
        else:
            st.info("This proposal remains read-only. Real-calendar writes are intentionally outside this demo's first release.")

    st.subheader("Decision trail")
    for event in result.get("trace", []):
        st.markdown(f"- **{event['phase']}**: {event['detail']}")

if entered_langsmith_key:
    st.caption(f"LangSmith tracing is configured for project: `{langsmith_project}`. Avoid tracing real calendar sessions unless your trace-retention policy permits it.")
