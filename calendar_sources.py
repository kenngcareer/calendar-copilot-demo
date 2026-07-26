"""Calendar adapters for Time Steward. The Google adapter is deliberately read-only."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

GOOGLE_SCOPES = ["https://www.googleapis.com/auth/calendar.freebusy"]


@dataclass(frozen=True)
class CalendarBlock:
    id: str
    label: str
    start: datetime
    end: datetime
    kind: str = "busy"

    def as_dict(self) -> dict[str, str]:
        data = asdict(self)
        data["start"] = self.start.isoformat()
        data["end"] = self.end.isoformat()
        return data


def week_start(reference: date | None = None) -> date:
    value = reference or date.today()
    return value - timedelta(days=value.weekday())


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute))


def demo_calendar(reference: date | None = None) -> list[CalendarBlock]:
    """Return a synthetic, non-personal work week used by the teaching demo."""
    monday = week_start(reference)
    return [
        CalendarBlock("demo-1", "Customer review", _at(monday, 9), _at(monday, 10), "locked"),
        CalendarBlock("demo-2", "Team planning", _at(monday, 11), _at(monday, 12), "locked"),
        CalendarBlock("demo-3", "Project sync", _at(monday + timedelta(days=1), 10), _at(monday + timedelta(days=1), 11), "locked"),
        CalendarBlock("demo-4", "Design review", _at(monday + timedelta(days=2), 13), _at(monday + timedelta(days=2), 14), "locked"),
        CalendarBlock("demo-5", "Customer workshop", _at(monday + timedelta(days=3), 9), _at(monday + timedelta(days=3), 10, 30), "locked"),
        CalendarBlock("demo-6", "Weekly closeout", _at(monday + timedelta(days=4), 15), _at(monday + timedelta(days=4), 16), "locked"),
    ]


def blocks_from_session(data: list[dict[str, str]]) -> list[CalendarBlock]:
    return [
        CalendarBlock(
            id=item["id"],
            label=item["label"],
            start=datetime.fromisoformat(item["start"]),
            end=datetime.fromisoformat(item["end"]),
            kind=item.get("kind", "busy"),
        )
        for item in data
    ]


def add_demo_focus_block(
    blocks: list[CalendarBlock],
    start: datetime,
    end: datetime,
    title: str = "Focus time",
) -> list[CalendarBlock]:
    """Return a new demo calendar. It never contacts a real calendar provider."""
    new_block = CalendarBlock(
        id=f"focus-{secrets.token_hex(4)}",
        label=title,
        start=start,
        end=end,
        kind="focus",
    )
    return [*blocks, new_block]


def google_is_configured() -> bool:
    return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))


def _google_client_config() -> dict[str, Any]:
    if not google_is_configured():
        raise RuntimeError("Google OAuth is not configured. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env.")
    return {
        "web": {
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [os.getenv("GOOGLE_REDIRECT_URI", "http://127.0.0.1:8507")],
        }
    }


def google_authorization_url() -> tuple[str, str]:
    """Create an OAuth URL requesting only availability access."""
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(
        _google_client_config(),
        scopes=GOOGLE_SCOPES,
        redirect_uri=os.getenv("GOOGLE_REDIRECT_URI", "http://127.0.0.1:8507"),
    )
    state = secrets.token_urlsafe(24)
    url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        state=state,
        prompt="consent",
    )
    return url, state


def exchange_google_code(code: str) -> str:
    """Exchange the callback code and return credentials kept only in Streamlit session state."""
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_config(
        _google_client_config(),
        scopes=GOOGLE_SCOPES,
        redirect_uri=os.getenv("GOOGLE_REDIRECT_URI", "http://127.0.0.1:8507"),
    )
    flow.fetch_token(code=code)
    return flow.credentials.to_json()


def google_freebusy(credentials_json: str, start: datetime, end: datetime) -> list[CalendarBlock]:
    """Fetch only busy intervals from the signed-in user's primary Google calendar."""
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    credentials = Credentials.from_authorized_user_info(json.loads(credentials_json), GOOGLE_SCOPES)
    service = build("calendar", "v3", credentials=credentials, cache_discovery=False)
    response = service.freebusy().query(
        body={
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "timeZone": str(datetime.now().astimezone().tzinfo),
            "items": [{"id": "primary"}],
        }
    ).execute()
    intervals = response.get("calendars", {}).get("primary", {}).get("busy", [])
    return [
        CalendarBlock(
            id=f"google-busy-{index}",
            label="Busy",
            start=datetime.fromisoformat(item["start"].replace("Z", "+00:00")).replace(tzinfo=None),
            end=datetime.fromisoformat(item["end"].replace("Z", "+00:00")).replace(tzinfo=None),
            kind="busy",
        )
        for index, item in enumerate(intervals)
    ]
