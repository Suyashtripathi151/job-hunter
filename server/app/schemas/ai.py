from __future__ import annotations

from pydantic import BaseModel, Field


class JobRef(BaseModel):
    title: str = ""
    company: str = ""
    link: str = ""


class AIAnswerRequest(BaseModel):
    question: str
    question_key: str = ""  # normalized client-side; server re-normalizes anyway
    options: list[str] | None = None
    input_type: str = "text"
    positivity: str = "balanced"
    profile_context: str = ""
    run_id: str | None = None
    job: JobRef | None = None


class AnswerUpsertRequest(BaseModel):
    question_key: str
    answer_value: str
    source: str = "manual"
    options_snapshot: list[str] | None = None


class AnswerDeleteRequest(BaseModel):
    question_key: str


class BulkAnswerItem(BaseModel):
    question_key: str
    answer_value: str


class BulkAnswerRequest(BaseModel):
    answers: list[BulkAnswerItem] = Field(default_factory=list)
