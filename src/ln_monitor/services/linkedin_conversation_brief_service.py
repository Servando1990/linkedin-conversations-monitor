from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

from ln_monitor.clients.parallel_monitor_client import ParallelMonitorClient
from ln_monitor.config import Settings
from ln_monitor.models.linkedin_conversation_brief import (
    LinkedInConversationBrief,
    LinkedInConversationCandidate,
    LinkedInConversationFeedback,
    LinkedInConversationFeedbackEntry,
)


DEFAULT_ACCEPTED_URLS = {
    "https://www.linkedin.com/posts/zerina-zimic_a-founder-once-told-me-i-dont-even-know-activity-7463589034754412545-JupG",
    "https://www.linkedin.com/posts/gaeton-panfili-041937271_most-lower-middle-market-buyers-do-not-have-activity-7464374714736537600-YUMY",
}

DEFAULT_REJECTED_URLS = {
    "https://www.linkedin.com/posts/finacplus_privateequity-dealorigination-investmentanalysis-activity-7463235256624558080-jeI4",
    "https://www.linkedin.com/jobs/view/private-equity-analyst-remote-at-dark-alpha-capital-llc-4413621810",
    "https://www.linkedin.com/jobs/view/vp-investment-sales-at-senwell-senior-investment-advisors-4417717681",
    "https://www.linkedin.com/posts/gokulrajaram1_heard-from-a-growth-investor-if-companies-activity-7465138334332465154-IDqM",
    "https://www.linkedin.com/posts/ignacioprma_i-am-giving-gps-and-fund-managers-the-full-activity-7464986242217144320--wUQ",
    "https://www.linkedin.com/posts/savannahfeder_building-product-is-the-easy-part-getting-activity-7463288532510552064-SU6r",
    "https://alejandrocremades.com/why-investors-forget-most-startup-pitches-within-24-hours/",
    "https://www.forbes.com/councils/forbesfinancecouncil/2026/05/21/why-operational-ai-is-quietly-becoming-an-investment-category/",
    "https://www.santandercareers.com/job/miami/sr-direct-private-investment-associate/1771/95406556176",
    "https://www.thesisdriven.com/letters/new-workshop-ai-in-capital-raising/",
}

DEFAULT_POSITIVE_TERMS = [
    "outdated databases",
    "stale databases",
    "precision problem",
    "large crms",
    "hundreds of contacts",
    "cognitive overload",
    "manual outreach",
    "manual filtering",
    "analyst bandwidth",
    "screening bottleneck",
    "screening bottlenecks",
    "deal screening",
    "deal evaluation",
    "evaluation bottleneck",
    "evaluation bottlenecks",
    "high volume",
    "low conversion",
    "pipeline tracking",
    "deal teams",
    "buyer list",
    "investor database",
    "lp list",
    "screening",
    "prioritize",
    "prioritise",
    "filtering",
    "prioritization",
    "prioritisation",
    "routing",
    "crm overload",
]

DEFAULT_NEGATIVE_TERMS = [
    "job posting",
    "hiring trigger",
    "role being recruited",
    "posted a vp",
    "posted a sr.",
    "workshop",
    "webinar",
    "book a call",
    "product update",
    "request demo",
    "provider",
    "vendor",
    "market validation",
    "industry-level",
    "market-level",
    "buyer-adjacent signal",
    "trend piece",
    "career page",
]

ICP_TERMS = [
    "placement agent",
    "placement agents",
    "gp",
    "gps",
    "fund manager",
    "fund managers",
    "lower middle market buyer",
    "lower-middle-market buyer",
    "deal team",
    "deal teams",
    "family office",
    "private equity",
    "vc",
    "venture",
    "lp",
    "lps",
    "sell-side",
    "capital rais",
    "direct deal",
    "direct private",
]

PERSON_COMPANY_TERMS = [
    "llc",
    "inc",
    "ltd",
    "partners",
    "capital",
    "advisors",
    "bank",
    "forbes",
    "thesis",
    "santander",
    "finacplus",
    "company",
]


class LinkedInConversationBriefService:
    def __init__(self, *, settings: Settings, monitor_client: ParallelMonitorClient | None) -> None:
        self.settings = settings
        self.monitor_client = monitor_client

    def build_brief(
        self,
        *,
        output_dir: str | None = None,
        state_path: str | None = None,
        feedback_path: str | None = None,
        monitor_ids: list[str] | None = None,
        limit_per_monitor: int = 20,
        min_quality_score: int | None = None,
        max_results: int = 5,
        include_seen: bool = False,
        mark_seen: bool = False,
        write_files: bool = True,
    ) -> LinkedInConversationBrief:
        generated_at = datetime.now(UTC).isoformat()
        effective_min_score = min_quality_score or self.settings.linkedin_brief_min_score
        output_path = Path(output_dir or self.settings.linkedin_brief_output_dir)
        state_file = Path(state_path or self.settings.linkedin_brief_state_path)
        feedback_file = Path(feedback_path or self.settings.linkedin_brief_feedback_path)

        feedback = load_feedback(feedback_file)
        state = _load_state(state_file)
        seen_event_ids = set(state.get("seen_event_ids") or [])
        seen_urls = set(state.get("seen_urls") or [])

        monitor_records = self._select_monitors(monitor_ids)
        events: list[dict[str, Any]] = []
        candidates_by_url: dict[str, LinkedInConversationCandidate] = {}
        new_event_count = 0
        for monitor in monitor_records:
            monitor_id = str(monitor["monitor_id"])
            response = self.monitor_client.list_events(monitor_id, limit=limit_per_monitor)
            for event in response.get("events") or []:
                if event.get("event_type") != "event_stream" or not event.get("event_id"):
                    continue
                events.append(event)
                source_url = _extract_source_url(event)
                normalized_url = normalize_url(source_url) if source_url else None
                is_seen = event["event_id"] in seen_event_ids or (normalized_url in seen_urls if normalized_url else False)
                if is_seen and not include_seen:
                    continue
                new_event_count += 1
                candidate = _candidate_from_event(
                    event=event,
                    monitor_id=monitor_id,
                    monitor_theme=_monitor_theme(monitor),
                )
                if not candidate.source_url:
                    continue
                scored_candidate = score_candidate(candidate, feedback, min_score=effective_min_score)
                candidate_key = normalize_url(scored_candidate.source_url)
                previous_candidate = candidates_by_url.get(candidate_key)
                if previous_candidate is None or _candidate_rank(scored_candidate) > _candidate_rank(previous_candidate):
                    candidates_by_url[candidate_key] = scored_candidate

        candidates = list(candidates_by_url.values())

        sorted_candidates = sorted(
            candidates,
            key=lambda candidate: (candidate.include_in_brief, candidate.quality_score, candidate.event_date or ""),
            reverse=True,
        )
        included = [candidate for candidate in sorted_candidates if candidate.include_in_brief][:max_results]
        remainder = [candidate for candidate in sorted_candidates if not candidate.include_in_brief]
        final_candidates = included + remainder

        brief = LinkedInConversationBrief(
            generated_at=generated_at,
            min_quality_score=effective_min_score,
            monitors_checked=[str(monitor["monitor_id"]) for monitor in monitor_records],
            event_count=len(events),
            new_event_count=new_event_count,
            candidate_count=len(candidates),
            included_count=len(included),
            candidates=final_candidates,
        )

        if write_files:
            output_path.mkdir(parents=True, exist_ok=True)
            run_id = datetime.now(UTC).strftime("linkedin_conversation_brief_%Y%m%d_%H%M%S")
            json_path = output_path / f"{run_id}.json"
            markdown_path = output_path / f"{run_id}.md"
            brief.output_json = str(json_path)
            brief.output_markdown = str(markdown_path)
            json_path.write_text(brief.model_dump_json(indent=2), encoding="utf-8")
            markdown_path.write_text(render_markdown_brief(brief), encoding="utf-8")

        if mark_seen:
            _save_state(
                state_file,
                {
                    "updated_at": generated_at,
                    "seen_event_ids": sorted(seen_event_ids | {str(event["event_id"]) for event in events if event.get("event_id")}),
                    "seen_urls": sorted(
                        seen_urls
                        | {
                            normalize_url(candidate.source_url)
                            for candidate in candidates
                            if candidate.source_url
                        }
                    ),
                },
            )

        return brief

    def record_feedback(
        self,
        *,
        url: str,
        label: str,
        reason: str | None = None,
        feedback_path: str | None = None,
    ) -> LinkedInConversationFeedback:
        feedback_file = Path(feedback_path or self.settings.linkedin_brief_feedback_path)
        feedback = load_feedback(feedback_file)
        normalized = normalize_url(url)
        label_value = label.strip().lower()
        if label_value not in {"accepted", "rejected"}:
            raise ValueError("Feedback label must be 'accepted' or 'rejected'.")

        remaining = [
            entry
            for entry in feedback.examples
            if normalize_url(entry.url) != normalized
        ]
        remaining.append(
            LinkedInConversationFeedbackEntry(
                url=normalized,
                label=label_value,
                reason=reason,
                added_at=datetime.now(UTC).isoformat(),
            )
        )
        feedback.examples = remaining
        _write_feedback(feedback_file, feedback)
        return feedback

    def _select_monitors(self, monitor_ids: list[str] | None) -> list[dict[str, Any]]:
        if self.monitor_client is None:
            raise RuntimeError("A Parallel monitor client is required to build a conversation brief.")
        if monitor_ids:
            return [self.monitor_client.get_monitor(monitor_id) for monitor_id in monitor_ids]

        monitors = self.monitor_client.list_monitors(limit=100)
        selected: list[dict[str, Any]] = []
        for monitor in monitors:
            if monitor.get("status") != "active":
                continue
            metadata = monitor.get("metadata") or {}
            if metadata.get("kind") == "linkedin_icp_signal":
                selected.append(monitor)
                continue
            if metadata.get("company_name") == "ControlThrive ICP LinkedIn Conversations":
                selected.append(monitor)
        return selected


def score_candidate(
    candidate: LinkedInConversationCandidate,
    feedback: LinkedInConversationFeedback,
    *,
    min_score: int,
) -> LinkedInConversationCandidate:
    text = _candidate_text(candidate)
    url = normalize_url(candidate.source_url)
    accepted_urls, rejected_urls = _feedback_url_sets(feedback)
    positive_terms = [*DEFAULT_POSITIVE_TERMS, *feedback.positive_terms]
    negative_terms = [*DEFAULT_NEGATIVE_TERMS, *feedback.negative_terms]

    score = 0
    positive_signals: list[str] = []
    rejection_reasons: list[str] = []

    if _is_linkedin_post(url):
        score += 30
        positive_signals.append("linkedin_post")
    else:
        rejection_reasons.append("not_linkedin_post_conversation")
        score -= 60

    if "/jobs/" in url:
        rejection_reasons.append("linkedin_job_not_conversation")
        score -= 60

    if _looks_like_person(candidate.person_or_company, candidate.title):
        score += 20
        positive_signals.append("individual_author")
    else:
        rejection_reasons.append("not_individual_author")
        score -= 15

    icp_matches = _matched_terms(text, ICP_TERMS)
    if icp_matches:
        score += min(25, len(icp_matches) * 6)
        positive_signals.append("icp_match:" + ",".join(icp_matches[:3]))
    else:
        rejection_reasons.append("weak_icp_match")

    pain_matches = _matched_terms(text, positive_terms)
    if pain_matches:
        score += min(35, 12 + len(pain_matches) * 7)
        positive_signals.append("workflow_pain:" + ",".join(pain_matches[:3]))
    else:
        rejection_reasons.append("no_concrete_workflow_pain")
        score -= 25

    negative_matches = _matched_terms(text, negative_terms)
    if negative_matches:
        score -= min(45, len(negative_matches) * 12)
        rejection_reasons.append("negative_pattern:" + ",".join(negative_matches[:3]))

    raw_relevance = _normalize_relevance(candidate.raw_relevance_score)
    if raw_relevance is not None and raw_relevance >= 80:
        score += 5

    if url in accepted_urls:
        candidate.feedback_label = "accepted"
        score = max(score, 95)
        rejection_reasons = [reason for reason in rejection_reasons if reason not in {"weak_icp_match", "no_concrete_workflow_pain"}]
        positive_signals.append("feedback_accepted")
    elif url in rejected_urls:
        candidate.feedback_label = "rejected"
        score = min(score, 10)
        rejection_reasons.append("feedback_rejected")

    score = max(0, min(100, score))
    hard_rejected = any(
        reason in rejection_reasons
        for reason in {
            "not_linkedin_post_conversation",
            "linkedin_job_not_conversation",
            "feedback_rejected",
        }
    )
    candidate.quality_score = score
    candidate.positive_signals = sorted(set(positive_signals))
    candidate.rejection_reasons = sorted(set(rejection_reasons))
    candidate.include_in_brief = score >= min_score and not hard_rejected
    candidate.reply_angle = _reply_angle(candidate)
    candidate.suggested_comment = _suggested_comment(candidate)
    return candidate


def load_feedback(path: Path) -> LinkedInConversationFeedback:
    if path.exists():
        return LinkedInConversationFeedback.model_validate_json(path.read_text(encoding="utf-8"))
    feedback = LinkedInConversationFeedback(
        notes=(
            "Seeded from user feedback: Zerina Zimic and Gaeton Panfili were useful; "
            "jobs, vendor pieces, workshops, market articles, and generic investor posts were not."
        ),
        examples=[
            *[
                LinkedInConversationFeedbackEntry(url=normalize_url(url), label="accepted", reason="Seed positive example.")
                for url in sorted(DEFAULT_ACCEPTED_URLS)
            ],
            *[
                LinkedInConversationFeedbackEntry(url=normalize_url(url), label="rejected", reason="Seed negative example.")
                for url in sorted(DEFAULT_REJECTED_URLS)
            ],
        ],
        positive_terms=DEFAULT_POSITIVE_TERMS,
        negative_terms=DEFAULT_NEGATIVE_TERMS,
    )
    _write_feedback(path, feedback)
    return feedback


def render_markdown_brief(brief: LinkedInConversationBrief) -> str:
    lines = [
        "# LinkedIn Conversation Brief",
        "",
        f"Generated: {brief.generated_at}",
        f"Quality threshold: {brief.min_quality_score}",
        f"Events checked: {brief.event_count}",
        f"New events considered: {brief.new_event_count}",
        f"High-quality results: {brief.included_count}",
        "",
    ]

    included = [candidate for candidate in brief.candidates if candidate.include_in_brief]
    if not included:
        lines.extend(
            [
                "No high-quality LinkedIn conversations passed the filter today.",
                "",
                "The filter is intentionally strict: individual LinkedIn posts with concrete CRM, database, filtering, routing, or outreach pain.",
            ]
        )
    for index, candidate in enumerate(included, start=1):
        lines.extend(
            [
                f"## {index}. {candidate.person_or_company or candidate.title or 'LinkedIn conversation'}",
                "",
                f"- Score: {candidate.quality_score}",
                f"- URL: {candidate.source_url}",
                f"- Pain: {_clean_line(candidate.pain_signal)}",
                f"- Why it matters: {_clean_line(candidate.conversation_summary)}",
                f"- Reply angle: {_clean_line(candidate.reply_angle)}",
                f"- Draft comment: {_clean_line(candidate.suggested_comment)}",
                "",
            ]
        )

    rejected = [candidate for candidate in brief.candidates if not candidate.include_in_brief]
    if rejected:
        lines.extend(["## Rejected / Learning Queue", ""])
        for candidate in rejected[:10]:
            lines.extend(
                [
                    f"- {candidate.quality_score} | {candidate.person_or_company or candidate.title or candidate.source_url}",
                    f"  {candidate.source_url}",
                    f"  Reasons: {', '.join(candidate.rejection_reasons) or 'below threshold'}",
                ]
            )

    return "\n".join(lines).rstrip() + "\n"


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = parsed.scheme or "https"
    netloc = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    return urlunparse((scheme, netloc, path, "", "", ""))


def _candidate_from_event(
    *,
    event: dict[str, Any],
    monitor_id: str,
    monitor_theme: str | None,
) -> LinkedInConversationCandidate:
    output = event.get("output") or {}
    content = output.get("content")
    content_dict = content if isinstance(content, dict) else {}
    source_url = _extract_source_url(event) or ""
    citation = _first_citation(event)
    return LinkedInConversationCandidate(
        monitor_id=monitor_id,
        monitor_theme=monitor_theme,
        event_id=str(event.get("event_id")),
        event_group_id=event.get("event_group_id"),
        event_date=event.get("event_date"),
        source_url=source_url,
        title=(citation or {}).get("title"),
        person_or_company=content_dict.get("person_or_company") or _infer_author_from_content(content),
        role_or_segment=content_dict.get("role_or_segment"),
        conversation_summary=_string_or_none(content_dict.get("conversation_summary") or (content if isinstance(content, str) else None)),
        pain_signal=_string_or_none(content_dict.get("pain_signal")) or _infer_pain_signal_from_content(content),
        urgency=_string_or_none(content_dict.get("urgency")),
        recommended_action=_string_or_none(content_dict.get("recommended_action")),
        raw_relevance_score=_float_or_none(content_dict.get("relevance_score")),
    )


def _extract_source_url(event: dict[str, Any]) -> str | None:
    output = event.get("output") or {}
    content = output.get("content")
    if isinstance(content, dict) and content.get("source_url"):
        return str(content["source_url"])
    citation = _first_citation(event)
    if citation and citation.get("url"):
        return str(citation["url"])
    return None


def _first_citation(event: dict[str, Any]) -> dict[str, Any] | None:
    output = event.get("output") or {}
    for basis in output.get("basis") or []:
        for citation in basis.get("citations") or []:
            if citation.get("url"):
                return citation
    return None


def _monitor_theme(monitor: dict[str, Any]) -> str | None:
    metadata = monitor.get("metadata") or {}
    theme = metadata.get("theme")
    if isinstance(theme, str):
        return theme
    company_name = metadata.get("company_name")
    if isinstance(company_name, str):
        return company_name
    return None


def _feedback_url_sets(feedback: LinkedInConversationFeedback) -> tuple[set[str], set[str]]:
    accepted = {normalize_url(entry.url) for entry in feedback.examples if entry.label == "accepted"}
    rejected = {normalize_url(entry.url) for entry in feedback.examples if entry.label == "rejected"}
    return accepted, rejected


def _candidate_rank(candidate: LinkedInConversationCandidate) -> tuple[bool, int, str]:
    return (candidate.include_in_brief, candidate.quality_score, candidate.event_date or "")


def _candidate_text(candidate: LinkedInConversationCandidate) -> str:
    return " ".join(
        value
        for value in [
            candidate.source_url,
            candidate.title,
            candidate.person_or_company,
            candidate.role_or_segment,
            candidate.conversation_summary,
            candidate.pain_signal,
            candidate.urgency,
            candidate.recommended_action,
        ]
        if value
    ).lower()


def _infer_author_from_content(content: Any) -> str | None:
    if not isinstance(content, str):
        return None
    match = re.search(
        r"\blinkedin post by\s+(.+?)\s+"
        r"(?:discusses|states|asserts|highlights|notes|announc(?:es|ing)|describes)\b",
        content,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    author = match.group(1).strip(" .,-")
    return author or None


def _infer_pain_signal_from_content(content: Any) -> str | None:
    if not isinstance(content, str):
        return None
    positive_terms = sorted(DEFAULT_POSITIVE_TERMS, key=len, reverse=True)
    sentences = [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", content) if sentence.strip()]
    for sentence in sentences:
        lowered = sentence.lower()
        if any(term.lower() in lowered for term in positive_terms):
            return sentence
    return None


def _matched_terms(text: str, terms: list[str]) -> list[str]:
    return [term for term in terms if term.lower() in text]


def _is_linkedin_post(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.netloc.endswith("linkedin.com") and "/posts/" in parsed.path


def _looks_like_person(person_or_company: str | None, title: str | None) -> bool:
    value = (person_or_company or title or "").lower()
    if not value:
        return False
    value = re.split(r"\(|\+|;", value, maxsplit=1)[0].strip()
    if any(term in value for term in PERSON_COMPANY_TERMS):
        return False
    if "'s post" in value:
        return True
    words = re.findall(r"[a-zA-Z.]+", value)
    return 1 <= len(words) <= 6


def _normalize_relevance(value: float | None) -> float | None:
    if value is None:
        return None
    if value <= 1:
        return value * 100
    return value


def _reply_angle(candidate: LinkedInConversationCandidate) -> str:
    text = _candidate_text(candidate)
    if "outdated" in text or "stale" in text or "lp list" in text:
        return (
            "Agree and ask how they keep investor data fresh enough to route the right opportunity "
            "without turning the workflow into manual list maintenance."
        )
    if "precision problem" in text or "cognitive overload" in text or "large crm" in text:
        return (
            "Lean into the precision point: the bottleneck is trusted triage and routing, not more names "
            "in the CRM."
        )
    return (
        "Ask a practical workflow question about how they identify which deals or investors deserve "
        "attention first."
    )


def _suggested_comment(candidate: LinkedInConversationCandidate) -> str:
    text = _candidate_text(candidate)
    if "outdated" in text or "stale" in text or "lp list" in text:
        return (
            "This resonates. The hidden cost is not just finding LP names, it is keeping the data fresh "
            "enough to route the right opportunity quickly. Curious how teams are balancing verified "
            "investor data with relationship context in the CRM."
        )
    if "precision problem" in text or "cognitive overload" in text or "large crm" in text:
        return (
            "Precision problem is exactly it. Once the CRM has hundreds of relationships, the hard part "
            "is trusted triage and routing before an analyst burns time. Curious which filters teams "
            "actually trust enough to use."
        )
    return (
        "Strong point. In these workflows the gap often seems to be deciding what deserves attention "
        "first, then routing it cleanly. Curious what signal you see teams relying on most."
    )


def _clean_line(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.split())


def _string_or_none(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"seen_event_ids": [], "seen_urls": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=True), encoding="utf-8")


def _write_feedback(path: Path, feedback: LinkedInConversationFeedback) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(feedback.model_dump_json(indent=2), encoding="utf-8")
