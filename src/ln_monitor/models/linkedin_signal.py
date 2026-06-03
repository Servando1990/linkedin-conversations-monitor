from __future__ import annotations

from pydantic import BaseModel, Field


class LinkedInSignalTheme(BaseModel):
    name: str
    display_name: str
    objective: str
    search_queries: list[str] = Field(default_factory=list)


class LinkedInSignalResult(BaseModel):
    theme_name: str
    title: str | None = None
    url: str
    source_domain: str | None = None
    publish_date: str | None = None
    excerpts: list[str] = Field(default_factory=list)
    relevance_score: int = 0
    signal_strength: str = "low"
    matched_icp_terms: list[str] = Field(default_factory=list)
    matched_pain_terms: list[str] = Field(default_factory=list)
    review_note: str | None = None


class LinkedInSignalSearchSummary(BaseModel):
    run_id: str
    searched_themes: list[str]
    raw_result_count: int
    unique_result_count: int
    output_json: str
    output_csv: str
    top_results: list[LinkedInSignalResult] = Field(default_factory=list)


class LinkedInMonitorBootstrapSummary(BaseModel):
    created_count: int
    dry_run: bool = False
    monitor_ids: list[str] = Field(default_factory=list)
    monitors: list[dict[str, object]] = Field(default_factory=list)
