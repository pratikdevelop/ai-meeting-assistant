from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Meeting, Transcript


class MeetingNotFoundError(Exception):
    """Raised when a requested meeting does not exist."""


def _timestamp_to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _display_speaker(value: str | None) -> str:
    speaker = (value or "unknown").strip().lower()
    if speaker in {"user", "human"}:
        return "User"
    if speaker in {"assistant", "ai", "bot"}:
        return "Assistant"
    return speaker.title()


def prepare_meeting_transcript(
    db: Session,
    meeting_id: str,
) -> dict:
    """Load a meeting and return its transcript in chronological order."""
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise MeetingNotFoundError(
            f"Meeting with ID {meeting_id} was not found."
        )

    statement = (
        select(Transcript)
        .where(Transcript.meeting_id == meeting_id)
        .order_by(Transcript.timestamp.asc(), Transcript.id.asc())
    )
    rows = db.execute(statement).scalars().all()

    messages = []
    lines = []

    for row in rows:
        text = (row.text or "").strip()
        if not text:
            continue

        timestamp = _timestamp_to_iso(row.timestamp)
        speaker = _display_speaker(row.speaker)

        messages.append({
            "id": row.id,
            "speaker": speaker,
            "text": text,
            "timestamp": timestamp,
        })

        prefix = f"[{timestamp}] " if timestamp else ""
        lines.append(f"{prefix}{speaker}: {text}")

    return {
        "meeting_id": meeting.id,
        "meeting_title": meeting.title,
        "started_at": _timestamp_to_iso(meeting.started_at),
        "ended_at": _timestamp_to_iso(meeting.ended_at),
        "status": meeting.status,
        "message_count": len(messages),
        "messages": messages,
        "transcript_text": "\n".join(lines),
    }
