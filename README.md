# Time Steward

A privacy-first calendar co-pilot demo. It uses LangGraph to interpret a time-management request, read availability, rank safe focus slots, validate the proposal, and wait for explicit approval.

## Privacy model

- **Default mode:** a synthetic teaching calendar; no account, personal data, or external API call is involved.
- **Google mode:** optional and read-only. It requests only Google Calendar's `calendar.freebusy` scope and receives busy time ranges, not event titles, attendees, notes, or meeting links.
- **Writes:** the first release never writes to a real calendar. The approval button changes only the in-memory synthetic teaching calendar.
- **Tracing:** LangSmith is optional. Do not enable it for real-calendar sessions unless trace retention is appropriate for calendar metadata.

## What it teaches

- An agentic workflow can be useful without unrestricted calendar authority.
- Scheduling policy is deterministic and explainable; the demo does not depend on an LLM to decide whether a time slot is free.
- Availability, user preferences, and approval are distinct decision inputs.
- A real calendar integration should begin with least-privilege, read-only access.

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py --server.address 127.0.0.1 --server.port 8507
```

Open `http://127.0.0.1:8507`.

## Google availability-only mode

1. Create an OAuth 2.0 web client in Google Cloud.
2. Add `http://127.0.0.1:8507` as an authorized redirect URI.
3. Copy `.env.example` to `.env` and add the client ID and client secret.
4. Restart the app and choose **Google free/busy only**.

The application asks Google only for `https://www.googleapis.com/auth/calendar.freebusy`. It does not implement event creation, update, deletion, attendee changes, or invitations.

## Run tests

```powershell
python -m unittest discover -s tests -v
```
