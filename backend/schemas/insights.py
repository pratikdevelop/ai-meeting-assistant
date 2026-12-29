from pydantic import BaseModel, ConfigDict, Field, field_validator


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: str = Field(min_length=1, max_length=500)
    assignee: str | None
    deadline: str | None

    @field_validator("task")
    @classmethod
    def clean_task(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Action item task cannot be empty.")
        return value


class MeetingInsights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=10000)
    key_points: list[str]
    action_items: list[ActionItem]
    decisions: list[str]

    @field_validator("summary")
    @classmethod
    def clean_summary(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Meeting summary cannot be empty.")
        return value

    @field_validator("key_points", "decisions")
    @classmethod
    def clean_string_lists(cls, values: list[str]) -> list[str]:
        return [value.strip() for value in values if value.strip()]
