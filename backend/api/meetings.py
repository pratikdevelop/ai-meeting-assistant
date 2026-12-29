from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.db.models import Meeting, Transcript


router = APIRouter(
    prefix="/api/meetings",
    tags=["meetings"],
)


class TranscriptMessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID | None = None
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1)
    timestamp: datetime | None = None


def _utc_naive(value: datetime) -> datetime:
    """Store timestamps consistently as naive UTC datetimes."""
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


@router.get("")
def list_meetings(db: Session = Depends(get_db)):
    meetings = (
        db.query(Meeting)
        .order_by(Meeting.started_at.desc())
        .all()
    )

    return [
        {
            "id": meeting.id,
            "title": meeting.title,
            "startedAt": meeting.started_at,
            "endedAt": meeting.ended_at,
            "summary": meeting.summary,
            "status": meeting.status,
        }
        for meeting in meetings
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_meeting(
    title: str = "New Meeting",
    db: Session = Depends(get_db),
):
    clean_title = title.strip() or "New Meeting"
    meeting = Meeting(
        id=str(uuid4()),
        title=clean_title,
        started_at=datetime.utcnow(),
        status="active",
    )

    db.add(meeting)
    db.commit()
    db.refresh(meeting)

    return {
        "id": meeting.id,
        "title": meeting.title,
        "startedAt": meeting.started_at,
        "status": meeting.status,
    }


@router.post("/{meeting_id}/end")
def end_meeting(
    meeting_id: str,
    db: Session = Depends(get_db),
):
    meeting = db.get(Meeting, meeting_id)

    if meeting is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting not found.",
        )

    if meeting.status != "completed":
        meeting.ended_at = datetime.utcnow()
        meeting.status = "completed"
        db.commit()
        db.refresh(meeting)

    return {
        "id": meeting.id,
        "status": meeting.status,
        "endedAt": meeting.ended_at,
    }


@router.post("/{meeting_id}/transcript")
def save_transcript(
    meeting_id: str,
    messages: list[TranscriptMessageInput],
    db: Session = Depends(get_db),
):
    meeting = db.get(Meeting, meeting_id)

    if meeting is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting not found.",
        )

    inserted = []
    skipped = 0
    seen_ids: dict[str, tuple[str, str]] = {}

    try:
        for message in messages:
            clean_text = message.text.strip()
            if not clean_text:
                continue

            transcript_id = str(message.id or uuid4())
            incoming = (message.role, clean_text)

            # Also deduplicate repeated IDs inside this same request batch.
            if transcript_id in seen_ids:
                if seen_ids[transcript_id] == incoming:
                    skipped += 1
                    continue
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A transcript message ID was reused with different content.",
                )

            seen_ids[transcript_id] = incoming
            existing = db.get(Transcript, transcript_id)

            if existing is not None:
                same_record = (
                    existing.meeting_id == meeting_id
                    and existing.speaker == message.role
                    and existing.text == clean_text
                )
                if same_record:
                    skipped += 1
                    continue

                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "A transcript message with this ID already "
                        "exists with different content."
                    ),
                )

            transcript = Transcript(
                id=transcript_id,
                meeting_id=meeting_id,
                speaker=message.role,
                text=clean_text,
                timestamp=_utc_naive(
                    message.timestamp or datetime.now(timezone.utc)
                ),
            )
            db.add(transcript)
            inserted.append({
                "id": transcript_id,
                "speaker": message.role,
                "text": clean_text,
            })

        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "meetingId": meeting_id,
        "inserted": len(inserted),
        "skipped": skipped,
        "count": len(inserted),
        "transcript": inserted,
    }


@router.get("/{meeting_id}/transcript")
def get_transcript(
    meeting_id: str,
    db: Session = Depends(get_db),
):
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting not found.",
        )

    transcripts = (
        db.query(Transcript)
        .filter(Transcript.meeting_id == meeting_id)
        .order_by(Transcript.timestamp.asc(), Transcript.id.asc())
        .all()
    )

    return [
        {
            "id": item.id,
            "speaker": item.speaker,
            "text": item.text,
            "timestamp": item.timestamp,
        }
        for item in transcripts
    ]


@router.get("/{meeting_id}")
def get_meeting(
    meeting_id: str,
    db: Session = Depends(get_db),
):
    meeting = db.get(Meeting, meeting_id)

    if meeting is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting not found.",
        )

    return {
        "id": meeting.id,
        "title": meeting.title,
        "startedAt": meeting.started_at,
        "endedAt": meeting.ended_at,
        "summary": meeting.summary,
        "status": meeting.status,
    }
