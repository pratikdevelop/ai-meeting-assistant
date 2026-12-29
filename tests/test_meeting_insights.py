import unittest
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.db.models import Base, Meeting, MeetingInsight, Transcript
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


if __name__ == "__main__":
    unittest.main()
