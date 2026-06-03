from __future__ import annotations

from pydantic import BaseModel, Field


class LinkedInConversationCandidate(BaseModel):
    monitor_id: str
    monitor_theme: str | None = None
    event_id: str
    event_group_id: str | None = None
    event_date: str | None = None
    source_url: str
    title: str | None = None
    person_or_company: str | None = None
    role_or_segment: str | None = None
    conversation_summary: str | None = None
    pain_signal: str | None = None
    urgency: str | None = None
    recommended_action: str | None = None
    raw_relevance_score: float | None = None
    quality_score: int = 0
    include_in_brief: bool = False
    positive_signals: list[str] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    feedback_label: str | None = None
    reply_angle: str | None = None
    suggested_comment: str | None = None


class LinkedInConversationBrief(BaseModel):
    generated_at: str
    min_quality_score: int
    monitors_checked: list[str] = Field(default_factory=list)
    event_count: int = 0
    new_event_count: int = 0
    candidate_count: int = 0
    included_count: int = 0
    candidates: list[LinkedInConversationCandidate] = Field(default_factory=list)
    output_json: str | None = None
    output_markdown: str | None = None


class LinkedInConversationFeedbackEntry(BaseModel):
    url: str
    label: str
    reason: str | None = None
    added_at: str | None = None


class LinkedInConversationFeedback(BaseModel):
    version: int = 1
    notes: str | None = None
    examples: list[LinkedInConversationFeedbackEntry] = Field(default_factory=list)
    positive_terms: list[str] = Field(default_factory=list)
    negative_terms: list[str] = Field(default_factory=list)
