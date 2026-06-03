from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ln_monitor.clients.parallel_monitor_client import ParallelMonitorClient
from ln_monitor.clients.parallel_research_client import ParallelResearchClient
from ln_monitor.config import Settings
from ln_monitor.models.linkedin_signal import (
    LinkedInMonitorBootstrapSummary,
    LinkedInSignalResult,
    LinkedInSignalSearchSummary,
    LinkedInSignalTheme,
)


DEFAULT_LINKEDIN_SIGNAL_THEMES = [
    LinkedInSignalTheme(
        name="vc_deal_flow_overload",
        display_name="VC deal-flow overload",
        objective=(
            "Find public LinkedIn or web-visible conversations where VC partners, principals, "
            "analysts, scouts, or growing venture firms discuss too much inbound deal flow, "
            "pipeline overload, manual screening, investor CRM workflows, prioritization, "
            "filtering, or missed conversion from poor follow-up."
        ),
        search_queries=[
            "site:linkedin.com/posts VC deal flow overload CRM prioritization",
            "site:linkedin.com/posts venture deal flow inbound decks filtering analyst",
            "VC deal flow CRM prioritization analyst time conversion",
        ],
    ),
    LinkedInSignalTheme(
        name="angel_syndicate_crm_pain",
        display_name="Angel and syndicate CRM pain",
        objective=(
            "Find public LinkedIn or web-visible conversations where angel networks, angel "
            "syndicates, syndicate leads, or active angels discuss direct-deal tracking, "
            "follow-up hygiene, CRM/database pain, manual matching, Notion/Airtable workflows, "
            "or losing deals because deal flow is hard to manage."
        ),
        search_queries=[
            "site:linkedin.com/posts angel syndicate deal flow CRM follow-up",
            "site:linkedin.com/posts angel investor deal tracking Notion Airtable",
            "angel syndicate CRM deal flow matching follow-up hygiene",
        ],
    ),
    LinkedInSignalTheme(
        name="sell_side_buyer_matching",
        display_name="Sell-side buyer/investor matching",
        objective=(
            "Find public LinkedIn or web-visible conversations where sell-side advisors, M&A "
            "advisors, investment bankers, placement agents, or capital advisors discuss buyer "
            "lists, investor matching, deal routing, CRM/database quality, outreach conversion, "
            "or manual filtering of investors and acquirers."
        ),
        search_queries=[
            "site:linkedin.com/posts sell-side advisor buyer list CRM matching",
            "site:linkedin.com/posts placement agent investor matching CRM outreach",
            "M&A advisor buyer list deal routing CRM outreach conversion",
        ],
    ),
    LinkedInSignalTheme(
        name="fundraising_lp_outreach",
        display_name="Fundraising and LP outreach",
        objective=(
            "Find public LinkedIn or web-visible conversations where placement agents, capital "
            "advisory firms, GPs, investor relations teams, or fundraising advisors discuss LP "
            "outreach, fundraising mandates, investor databases, campaign prioritization, "
            "conversion, or analyst time spent managing fundraising pipelines."
        ),
        search_queries=[
            "site:linkedin.com/posts LP outreach fundraising CRM investor database",
            "site:linkedin.com/posts placement agent fundraising mandate investor database",
            "private funds fundraising LP outreach CRM conversion analyst time",
        ],
    ),
    LinkedInSignalTheme(
        name="uhnw_direct_private_market_deals",
        display_name="UHNW direct private-market deals",
        objective=(
            "Find public LinkedIn or web-visible conversations where family offices, UHNW "
            "investors, direct private-market investors, or high-volume direct-deal investors "
            "discuss inbound private deals, direct PE opportunities, deal screening, manual "
            "filtering, investor CRM/database workflows, or routing deals to the right person."
        ),
        search_queries=[
            "site:linkedin.com/posts family office direct deals CRM screening",
            "site:linkedin.com/posts UHNW direct private market deals filtering",
            "family office direct deals deal flow CRM screening prioritization",
        ],
    ),
]

ICP_TERMS = [
    "placement agent",
    "sell-side",
    "advisory",
    "angel",
    "syndicate",
    "direct deal",
    "direct-deal",
    "vc",
    "venture",
    "uhnw",
    "family office",
    "investor",
    "private market",
    "private equity",
    "lp",
    "gp",
    "fundraising",
    "capital advisor",
]

PAIN_TERMS = [
    "deal flow",
    "overload",
    "crm",
    "database",
    "matching",
    "prioritization",
    "prioritise",
    "prioritize",
    "filtering",
    "screening",
    "analyst",
    "conversion",
    "routing",
    "inbound",
    "outbound",
    "mandate",
    "follow-up",
    "follow up",
    "notion",
    "airtable",
    "spreadsheet",
    "pipeline",
    "buyer list",
]

HUMAN_CONVERSATION_DOMAINS = {
    "linkedin.com",
    "reddit.com",
    "x.com",
    "twitter.com",
    "medium.com",
    "substack.com",
}

VENDOR_OR_TEMPLATE_DOMAINS = {
    "affinity.co",
    "finbursa.com",
    "folk.app",
    "navatargroup.com",
    "notion.com",
    "pipelineroad.com",
    "vcstack.io",
    "zapflow.com",
}

VENDOR_MARKETING_TERMS = [
    "request demo",
    "schedule a demo",
    "book a demo",
    "start trial",
    "software",
    "platform",
    "template",
    "pricing",
]


ICP_SIGNAL_OUTPUT_SCHEMA = {
    "type": "json",
    "json_schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "source_url": {"type": "string"},
            "person_or_company": {"type": "string"},
            "role_or_segment": {"type": "string"},
            "conversation_summary": {"type": "string"},
            "icp_segment": {"type": "string"},
            "pain_signal": {"type": "string"},
            "urgency": {"type": "string"},
            "relevance_score": {"type": "number"},
            "recommended_action": {"type": "string"},
        },
        "required": [
            "source_url",
            "person_or_company",
            "conversation_summary",
            "icp_segment",
            "pain_signal",
            "urgency",
            "relevance_score",
            "recommended_action",
        ],
    },
}


class LinkedInSignalService:
    def __init__(
        self,
        *,
        settings: Settings,
        research_client: ParallelResearchClient,
        monitor_client: ParallelMonitorClient,
    ) -> None:
        self.settings = settings
        self.research_client = research_client
        self.monitor_client = monitor_client

    def search_signals(
        self,
        *,
        output_dir: str = "exports/linkedin_signals",
        themes: list[str] | None = None,
        limit_per_theme: int = 10,
        max_chars_total: int = 24000,
        linkedin_only: bool = False,
    ) -> LinkedInSignalSearchSummary:
        selected_themes = _select_themes(themes)
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        raw_result_count = 0
        by_url: dict[str, LinkedInSignalResult] = {}
        for theme in selected_themes:
            queries = _linkedin_only_queries(theme.search_queries) if linkedin_only else theme.search_queries
            response = self.research_client.search(
                objective=_search_objective(theme, self.settings.icp_description, linkedin_only=linkedin_only),
                queries=queries,
                max_chars_total=max_chars_total,
                include_domains=["linkedin.com"] if linkedin_only else None,
            )
            results = response.get("results") or []
            raw_result_count += len(results)
            for item in results[:limit_per_theme]:
                url = item.get("url")
                if not url:
                    continue
                signal = _score_result(theme.name, item)
                previous = by_url.get(url)
                if previous is None or signal.relevance_score > previous.relevance_score:
                    by_url[url] = signal

        sorted_results = sorted(
            by_url.values(),
            key=lambda result: (result.relevance_score, result.url),
            reverse=True,
        )

        run_id = datetime.now(UTC).strftime("linkedin_signals_%Y%m%d_%H%M%S")
        json_path = output_path / f"{run_id}.json"
        csv_path = output_path / f"{run_id}.csv"
        json_path.write_text(
            json.dumps([result.model_dump() for result in sorted_results], indent=2, ensure_ascii=True),
            encoding="utf-8",
        )
        _write_csv(csv_path, sorted_results)

        return LinkedInSignalSearchSummary(
            run_id=run_id,
            searched_themes=[theme.name for theme in selected_themes],
            raw_result_count=raw_result_count,
            unique_result_count=len(sorted_results),
            output_json=str(json_path),
            output_csv=str(csv_path),
            top_results=sorted_results[:10],
        )

    def bootstrap_monitors(
        self,
        *,
        frequency: str = "1d",
        processor: str = "base",
        webhook_url: str | None = None,
        include_backfill: bool = True,
        structured_output: bool = True,
        linkedin_only: bool = False,
        themes: list[str] | None = None,
        dry_run: bool = False,
    ) -> LinkedInMonitorBootstrapSummary:
        selected_themes = _select_themes(themes)
        monitors: list[dict[str, object]] = []
        monitor_ids: list[str] = []
        existing_by_theme = (
            _existing_signal_monitors(self.monitor_client.list_monitors(limit=100))
            if not dry_run
            else {}
        )
        for theme in selected_themes:
            existing = existing_by_theme.get(theme.name)
            if existing:
                existing_with_skip = dict(existing)
                existing_with_skip["skipped"] = True
                existing_with_skip["skip_reason"] = "active_theme_monitor_already_exists"
                monitors.append(existing_with_skip)
                monitor_id = existing.get("monitor_id")
                if isinstance(monitor_id, str):
                    monitor_ids.append(monitor_id)
                continue

            query = _monitor_query(theme, self.settings.icp_description, linkedin_only=linkedin_only)
            metadata = {
                "kind": "linkedin_icp_signal",
                "theme": theme.name,
                "prompt_version": self.settings.prompt_version,
                "scope": "linkedin" if linkedin_only else "public_web",
            }
            if dry_run:
                monitors.append(
                    self.monitor_client.build_event_stream_monitor_payload(
                        query=query,
                        frequency=frequency,
                        processor=processor,
                        webhook_url=webhook_url,
                        include_backfill=include_backfill,
                        output_schema=ICP_SIGNAL_OUTPUT_SCHEMA if structured_output else None,
                        metadata=metadata,
                        source_policy=_source_policy(linkedin_only),
                    )
                )
                continue

            monitor = self.monitor_client.create_event_stream_monitor(
                query=query,
                frequency=frequency,
                processor=processor,
                webhook_url=webhook_url,
                include_backfill=include_backfill,
                output_schema=ICP_SIGNAL_OUTPUT_SCHEMA if structured_output else None,
                metadata=metadata,
                source_policy=_source_policy(linkedin_only),
            )
            monitors.append(monitor)
            monitor_id = monitor.get("monitor_id")
            if isinstance(monitor_id, str):
                monitor_ids.append(monitor_id)

        return LinkedInMonitorBootstrapSummary(
            created_count=0 if dry_run else sum(1 for monitor in monitors if not monitor.get("skipped")),
            dry_run=dry_run,
            monitor_ids=monitor_ids,
            monitors=monitors,
        )


def _select_themes(names: list[str] | None) -> list[LinkedInSignalTheme]:
    if not names:
        return DEFAULT_LINKEDIN_SIGNAL_THEMES
    wanted = set(names)
    selected = [theme for theme in DEFAULT_LINKEDIN_SIGNAL_THEMES if theme.name in wanted]
    missing = sorted(wanted - {theme.name for theme in selected})
    if missing:
        raise ValueError(f"Unknown signal theme(s): {', '.join(missing)}")
    return selected


def _existing_signal_monitors(monitors: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    existing: dict[str, dict[str, Any]] = {}
    for monitor in monitors:
        if monitor.get("status") == "canceled":
            continue
        metadata = monitor.get("metadata") or {}
        if not isinstance(metadata, dict):
            continue
        if metadata.get("kind") != "linkedin_icp_signal":
            continue
        theme = metadata.get("theme")
        if isinstance(theme, str):
            existing[theme] = monitor
    return existing


def _search_objective(theme: LinkedInSignalTheme, icp_description: str, *, linkedin_only: bool) -> str:
    scope = "public LinkedIn posts" if linkedin_only else "public LinkedIn posts and web-visible conversations"
    return (
        f"{theme.objective}\n\n"
        f"ICP source of truth: {icp_description}\n\n"
        f"Scope: {scope}. Prioritize recent, human-authored conversations over vendor landing pages. "
        "Return URLs with enough excerpt text to judge whether the signal is actionable."
    )


def _monitor_query(theme: LinkedInSignalTheme, icp_description: str, *, linkedin_only: bool) -> str:
    scope = "public LinkedIn sources" if linkedin_only else "public LinkedIn and web-visible sources"
    return (
        f"Monitor {scope} for new meaningful conversations related to this theme: "
        f"{theme.display_name}. {theme.objective} "
        f"Use this ICP definition: {icp_description} "
        "Only emit events when the source shows a real ICP participant or buyer-adjacent person "
        "expressing active pain, operational pressure, hiring/expansion, workflow change, or a buying trigger. "
        "Ignore generic vendor marketing pages unless they reveal a concrete buyer pain or market signal."
    )


def _source_policy(linkedin_only: bool) -> dict[str, list[str]] | None:
    if not linkedin_only:
        return None
    return {"include_domains": ["linkedin.com"]}


def _linkedin_only_queries(queries: list[str]) -> list[str]:
    linkedin_queries = []
    for query in queries:
        if "site:linkedin.com" in query:
            linkedin_queries.append(query)
        else:
            linkedin_queries.append(f"site:linkedin.com/posts {query}")
    return linkedin_queries


def _score_result(theme_name: str, item: dict[str, Any]) -> LinkedInSignalResult:
    excerpts = [str(excerpt) for excerpt in item.get("excerpts", [])]
    haystack = " ".join(
        [
            str(item.get("title") or ""),
            str(item.get("url") or ""),
            " ".join(excerpts),
        ]
    ).lower()
    matched_icp_terms = [term for term in ICP_TERMS if term in haystack]
    matched_pain_terms = [term for term in PAIN_TERMS if term in haystack]
    url = str(item.get("url"))
    domain = urlparse(url).netloc.lower().removeprefix("www.")

    score = 10
    score += min(35, len(matched_icp_terms) * 5)
    score += min(40, len(matched_pain_terms) * 6)
    if "linkedin.com/posts" in url:
        score += 25
    elif "linkedin.com/pulse" in url:
        score += 8
    elif domain in HUMAN_CONVERSATION_DOMAINS:
        score += 15
    if domain in VENDOR_OR_TEMPLATE_DOMAINS:
        score -= 25
    if any(term in haystack for term in VENDOR_MARKETING_TERMS):
        score -= 10
    if item.get("publish_date"):
        score += 5
    score = max(0, min(score, 100))

    if score >= 75:
        signal_strength = "high"
    elif score >= 50:
        signal_strength = "medium"
    else:
        signal_strength = "low"

    return LinkedInSignalResult(
        theme_name=theme_name,
        title=item.get("title"),
        url=url,
        source_domain=domain,
        publish_date=item.get("publish_date"),
        excerpts=excerpts,
        relevance_score=score,
        signal_strength=signal_strength,
        matched_icp_terms=matched_icp_terms,
        matched_pain_terms=matched_pain_terms,
        review_note=_review_note(signal_strength, matched_icp_terms, matched_pain_terms),
    )


def _review_note(signal_strength: str, icp_terms: list[str], pain_terms: list[str]) -> str:
    if signal_strength == "high":
        return "Review first: strong overlap between ICP and deal-flow/CRM pain language."
    if signal_strength == "medium":
        return "Review manually: some ICP or pain evidence, but may need validation."
    if not icp_terms:
        return "Weak ICP evidence."
    if not pain_terms:
        return "Weak pain evidence."
    return "Low-confidence match."


def _write_csv(path: Path, results: list[LinkedInSignalResult]) -> None:
    fieldnames = [
        "theme_name",
        "signal_strength",
        "relevance_score",
        "title",
        "url",
        "source_domain",
        "publish_date",
        "matched_icp_terms",
        "matched_pain_terms",
        "review_note",
        "excerpt",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            writer.writerow(
                {
                    "theme_name": result.theme_name,
                    "signal_strength": result.signal_strength,
                    "relevance_score": result.relevance_score,
                    "title": result.title,
                    "url": result.url,
                    "source_domain": result.source_domain,
                    "publish_date": result.publish_date,
                    "matched_icp_terms": "; ".join(result.matched_icp_terms),
                    "matched_pain_terms": "; ".join(result.matched_pain_terms),
                    "review_note": result.review_note,
                    "excerpt": " ".join(result.excerpts)[:1000],
                }
            )
