"""LangGraph workflow for a privacy-first calendar planning agent."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, model_validator

from calendar_sources import CalendarBlock


class PlanningPreferences(BaseModel):
    duration_minutes: int = Field(ge=15, le=180)
    workday_start_hour: int = Field(ge=0, le=23)
    workday_end_hour: int = Field(ge=1, le=23)
    avoid_mornings: bool = False
    days_to_search: int = Field(ge=1, le=10, default=5)

    @model_validator(mode="after")
    def validate_workday(self):
        if self.workday_end_hour <= self.workday_start_hour:
            raise ValueError("Working hours must end after they begin.")
        return self


class CandidateSlot(BaseModel):
    start: datetime
    end: datetime
    score: int
    reasons: list[str]


class CopilotState(TypedDict, total=False):
    request: str
    preferences: dict[str, Any]
    start_date: str
    source_name: str
    busy_blocks: list[dict[str, str]]
    candidates: list[dict[str, Any]]
    proposal: list[dict[str, Any]]
    status: str
    summary: str
    trace: list[dict[str, str]]


def _trace(state: CopilotState, phase: str, detail: str) -> list[dict[str, str]]:
    return [*state.get("trace", []), {"phase": phase, "detail": detail}]


def _overlaps(start: datetime, end: datetime, blocks: list[CalendarBlock]) -> bool:
    return any(start < block.end and end > block.start for block in blocks)


def find_candidates(
    busy_blocks: list[CalendarBlock],
    start_date: date,
    preferences: PlanningPreferences,
) -> list[CandidateSlot]:
    """Generate scored, explainable focus slots from busy intervals and declared rules."""
    candidates: list[CandidateSlot] = []
    duration = timedelta(minutes=preferences.duration_minutes)
    for day_offset in range(preferences.days_to_search):
        day = start_date + timedelta(days=day_offset)
        if day.weekday() >= 5:
            continue
        cursor = datetime.combine(day, time(preferences.workday_start_hour))
        workday_end = datetime.combine(day, time(preferences.workday_end_hour % 24))
        while cursor + duration <= workday_end:
            end = cursor + duration
            if not _overlaps(cursor, end, busy_blocks):
                score = 100 - day_offset * 6
                reasons = ["inside your working hours", "does not overlap a busy interval"]
                if preferences.avoid_mornings and cursor.hour < 12:
                    score -= 28
                    reasons.append("morning slot penalized by your preference")
                elif preferences.avoid_mornings:
                    score += 8
                    reasons.append("afternoon slot matches your preference")
                if any(end == block.start or cursor == block.end for block in busy_blocks):
                    score += 4
                    reasons.append("uses an existing open gap efficiently")
                candidates.append(CandidateSlot(start=cursor, end=end, score=score, reasons=reasons))
            cursor += timedelta(minutes=15)
    return sorted(candidates, key=lambda item: (-item.score, item.start))


def build_copilot(calendar_reader):
    """Build the agent graph. The reader returns only redacted busy intervals."""

    def interpret(state: CopilotState) -> CopilotState:
        preferences = PlanningPreferences.model_validate(state["preferences"])
        objective = state["request"].strip()
        detail = f"Interpreted a {preferences.duration_minutes}-minute planning request: {objective}"
        return {"trace": _trace(state, "Intent", detail), "status": "planning"}

    def inspect_availability(state: CopilotState) -> CopilotState:
        preferences = PlanningPreferences.model_validate(state["preferences"])
        start_day = date.fromisoformat(state["start_date"])
        window_start = datetime.combine(start_day, time.min)
        window_end = window_start + timedelta(days=preferences.days_to_search + 2)
        blocks = calendar_reader(window_start, window_end)
        redacted = [{"start": block.start.isoformat(), "end": block.end.isoformat()} for block in blocks]
        return {
            "busy_blocks": redacted,
            "trace": _trace(
                state,
                "Availability",
                f"Read {len(blocks)} busy interval(s) from {state['source_name']}; titles and attendees were not used.",
            ),
        }

    def rank_slots(state: CopilotState) -> CopilotState:
        preferences = PlanningPreferences.model_validate(state["preferences"])
        blocks = [
            CalendarBlock("redacted", "Busy", datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
            for item in state.get("busy_blocks", [])
        ]
        candidates = find_candidates(blocks, date.fromisoformat(state["start_date"]), preferences)
        return {
            "candidates": [candidate.model_dump(mode="json") for candidate in candidates],
            "trace": _trace(state, "Planner", f"Ranked {len(candidates)} eligible focus slots against declared constraints."),
        }

    def validate(state: CopilotState) -> CopilotState:
        top_slots = state.get("candidates", [])[:3]
        if not top_slots:
            return {
                "proposal": [],
                "status": "no_slots",
                "summary": "No eligible focus blocks were found in the requested window. Try a shorter duration or wider working hours.",
                "trace": _trace(state, "Policy", "No proposed changes were created because no safe slot met the rules."),
            }
        return {
            "proposal": top_slots,
            "status": "awaiting_approval",
            "summary": "The agent produced recommendations only. A real calendar has not been changed.",
            "trace": _trace(state, "Policy", "Validated that the proposal only contains free, in-hours blocks and requires user approval."),
        }

    graph = StateGraph(CopilotState)
    graph.add_node("interpret", interpret)
    graph.add_node("inspect_availability", inspect_availability)
    graph.add_node("rank_slots", rank_slots)
    graph.add_node("validate", validate)
    graph.add_edge(START, "interpret")
    graph.add_edge("interpret", "inspect_availability")
    graph.add_edge("inspect_availability", "rank_slots")
    graph.add_edge("rank_slots", "validate")
    graph.add_edge("validate", END)
    return graph.compile()


def run_copilot(
    graph: Any,
    request: str,
    preferences: PlanningPreferences,
    start_date: date,
    source_name: str,
) -> CopilotState:
    return graph.invoke(
        {
            "request": request,
            "preferences": preferences.model_dump(),
            "start_date": start_date.isoformat(),
            "source_name": source_name,
            "trace": [],
        },
        config={
            "run_name": "calendar_copilot_plan",
            "tags": ["streamlit-demo", "langgraph", "calendar", "privacy-first"],
        },
    )
