from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.db.models import Meeting, MeetingInsight
from backend.services.insight_service import (
    EmptyTranscriptError,
    InsightGenerationError,
    MeetingNotFoundError,
    generate_and_save_meeting_insights,
)


router = APIRouter(
    prefix="/api/meetings",
    tags=["meeting insights"],
)


class ActionItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: str
    assignee: str | None
    deadline: str | None


class MeetingInsightsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    meeting_id: str
    summary: str
    key_points: list[str]
    action_items: list[ActionItemResponse]
    decisions: list[str]
    created_at: datetime
    updated_at: datetime


def _to_response(insight: MeetingInsight) -> dict[str, Any]:
    return {
        "id": insight.id,
        "meeting_id": insight.meeting_id,
        "summary": insight.summary or "",
        "key_points": insight.key_points or [],
        "action_items": insight.action_items or [],
        "decisions": insight.decisions or [],
        "created_at": insight.created_at,
        "updated_at": insight.updated_at,
    }


@router.get(
    "/{meeting_id}/insights",
    response_model=MeetingInsightsResponse,
)
def get_meeting_insights(
    meeting_id: str,
    db: Session = Depends(get_db),
):
    if db.get(Meeting, meeting_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting not found.",
        )

    insight = (
        db.query(MeetingInsight)
        .filter(MeetingInsight.meeting_id == meeting_id)
        .first()
    )

    if insight is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting insights have not been generated yet.",
        )

    return _to_response(insight)


@router.post(
    "/{meeting_id}/insights/generate",
    response_model=MeetingInsightsResponse,
)
def generate_insights(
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
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Meeting insights can only be generated after the meeting is completed.",
        )

    try:
        insight = generate_and_save_meeting_insights(
            db=db,
            meeting_id=meeting_id,
        )
        return _to_response(insight)

    except MeetingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except EmptyTranscriptError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    except InsightGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
