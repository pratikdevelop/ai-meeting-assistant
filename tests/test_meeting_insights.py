import unittest
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.db.models import Base, Meeting, MeetingInsight, Transcript
from fastapi import HTTPException
from backend.api.insights import (
    MeetingInsightsResponse,
    _to_response,
    generate_insights,
)
from backend.api.meetings import TranscriptMessageInput, save_transcript, get_transcript
from backend.schemas.insights import MeetingInsights
from backend.services.insight_service import save_meeting_insights
from backend.services.transcript_service import prepare_meeting_transcript


class MeetingInsightTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False)
        self.db = self.Session()

        self.meeting_id = str(uuid4())
        self.db.add(
            Meeting(
                id=self.meeting_id,
                title="Test meeting",
                status="completed",
            )
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_insight_persistence_uses_uuid_and_updates_existing_row(self):
        first = MeetingInsights.model_validate({
            "summary": "Initial summary",
            "key_points": ["First point"],
            "action_items": [
                {
                    "task": "Send the proposal",
                    "assignee": None,
                    "deadline": None,
                }
            ],
            "decisions": [],
        })

        saved_first = save_meeting_insights(
            self.db,
            self.meeting_id,
            first,
        )
        first_id = saved_first.id

        second = MeetingInsights.model_validate({
            "summary": "Updated summary",
            "key_points": ["Updated point"],
            "action_items": [],
            "decisions": ["The proposal will be reviewed."],
        })
        saved_second = save_meeting_insights(
            self.db,
            self.meeting_id,
            second,
        )

        self.assertEqual(saved_second.id, first_id)
        self.assertEqual(saved_second.summary, "Updated summary")
        self.assertEqual(
            self.db.query(MeetingInsight).filter_by(
                meeting_id=self.meeting_id
            ).count(),
            1,
        )

    def test_transcript_is_returned_in_timestamp_order(self):
        later = datetime.utcnow()
        earlier = later - timedelta(minutes=1)

        self.db.add_all([
            Transcript(
                id=str(uuid4()),
                meeting_id=self.meeting_id,
                speaker="assistant",
                text="Second message",
                timestamp=later,
            ),
            Transcript(
                id=str(uuid4()),
                meeting_id=self.meeting_id,
                speaker="user",
                text="First message",
                timestamp=earlier,
            ),
        ])
        self.db.commit()

        prepared = prepare_meeting_transcript(
            self.db,
            self.meeting_id,
        )

        self.assertEqual(prepared["message_count"], 2)
        self.assertEqual(
            [message["text"] for message in prepared["messages"]],
            ["First message", "Second message"],
        )


    def test_transcript_save_is_idempotent_and_preserves_timestamp(self):
        message_id = uuid4()
        original_timestamp = datetime(2026, 12, 30, 8, 15, 0)
        message = TranscriptMessageInput(
            id=message_id,
            role="user",
            text="Hello from the meeting",
            timestamp=original_timestamp,
        )

        first = save_transcript(
            self.meeting_id,
            [message, message],
            self.db,
        )
        self.assertEqual(first["inserted"], 1)
        self.assertEqual(first["skipped"], 1)

        retry = save_transcript(
            self.meeting_id,
            [message],
            self.db,
        )
        self.assertEqual(retry["inserted"], 0)
        self.assertEqual(retry["skipped"], 1)

        saved = get_transcript(self.meeting_id, self.db)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["text"], "Hello from the meeting")
        self.assertEqual(saved[0]["timestamp"], original_timestamp)

    def test_transcript_partial_correction_updates_same_row(self):
        message_id = uuid4()
        original_timestamp = datetime(2026, 12, 30, 8, 15, 0)
        first = TranscriptMessageInput(
            id=message_id,
            role="user",
            text="The first transcription",
            timestamp=original_timestamp,
        )
        save_transcript(self.meeting_id, [first], self.db)

        corrected = TranscriptMessageInput(
            id=message_id,
            role="user",
            text="The corrected transcription",
            timestamp=datetime(2026, 12, 30, 8, 16, 0),
        )
        result = save_transcript(self.meeting_id, [corrected], self.db)

        self.assertEqual(result["updated"], 1)
        rows = get_transcript(self.meeting_id, self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "The corrected transcription")
        self.assertEqual(rows[0]["timestamp"], original_timestamp)

    def test_transcript_message_id_cannot_change_speaker(self):
        message_id = uuid4()
        first = TranscriptMessageInput(
            id=message_id,
            role="user",
            text="Original text",
        )
        save_transcript(self.meeting_id, [first], self.db)

        changed_speaker = TranscriptMessageInput(
            id=message_id,
            role="assistant",
            text="Assistant text",
        )

        with self.assertRaises(HTTPException) as context:
            save_transcript(self.meeting_id, [changed_speaker], self.db)

        self.assertEqual(context.exception.status_code, 409)

    def test_multiple_versions_of_one_message_in_a_batch_keep_latest_text(self):
        message_id = uuid4()
        first = TranscriptMessageInput(
            id=message_id,
            role="user",
            text="Partial recognition",
            timestamp=datetime(2026, 12, 30, 8, 15, 0),
        )
        corrected = TranscriptMessageInput(
            id=message_id,
            role="user",
            text="Final recognition",
            timestamp=datetime(2026, 12, 30, 8, 16, 0),
        )

        result = save_transcript(
            self.meeting_id,
            [first, corrected],
            self.db,
        )

        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["transcript"][0]["text"], "Final recognition")

        rows = get_transcript(self.meeting_id, self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "Final recognition")
        self.assertEqual(
            rows[0]["timestamp"],
            datetime(2026, 12, 30, 8, 15, 0),
        )

    def test_legacy_string_action_items_are_normalized_for_api_response(self):
        now = datetime.utcnow()
        insight = MeetingInsight(
            id=str(uuid4()),
            meeting_id=self.meeting_id,
            summary="Legacy report",
            key_points=["One point"],
            action_items=[
                "Send the meeting notes",
                {
                    "task": "Review the proposal",
                    "assignee": "Alex",
                    "deadline": "Friday",
                },
            ],
            decisions=[],
            created_at=now,
            updated_at=now,
        )

        response = _to_response(insight)
        validated = MeetingInsightsResponse.model_validate(response)

        self.assertEqual(len(validated.action_items), 2)
        self.assertEqual(
            validated.action_items[0].task,
            "Send the meeting notes",
        )
        self.assertIsNone(validated.action_items[0].assignee)
        self.assertEqual(
            validated.action_items[1].assignee,
            "Alex",
        )

    def test_insight_generation_is_rejected_for_active_meetings(self):
        active_id = str(uuid4())
        self.db.add(
            Meeting(
                id=active_id,
                title="Still active",
                status="active",
            )
        )
        self.db.commit()

        with self.assertRaises(HTTPException) as context:
            generate_insights(active_id, self.db)

        self.assertEqual(context.exception.status_code, 409)

    def test_transcript_for_unknown_meeting_returns_404(self):
        with self.assertRaises(HTTPException) as context:
            get_transcript(str(uuid4()), self.db)

        self.assertEqual(context.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
