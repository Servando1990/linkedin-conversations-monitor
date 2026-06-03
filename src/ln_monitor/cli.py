from __future__ import annotations

import argparse
import json
from typing import Any

from ln_monitor.clients.parallel_monitor_client import ParallelMonitorClient
from ln_monitor.clients.parallel_research_client import ParallelResearchClient
from ln_monitor.config import Settings
from ln_monitor.models.linkedin_conversation_brief import LinkedInConversationBrief
from ln_monitor.services.linkedin_conversation_brief_service import (
    LinkedInConversationBriefService,
    render_markdown_brief,
)
from ln_monitor.services.linkedin_signal_service import LinkedInSignalService


def build_runtime(settings: Settings | None = None) -> dict[str, Any]:
    current_settings = settings or Settings.from_env()
    research_client = ParallelResearchClient(current_settings)
    monitor_client = ParallelMonitorClient(current_settings)
    signal_service = LinkedInSignalService(
        settings=current_settings,
        research_client=research_client,
        monitor_client=monitor_client,
    )
    brief_service = LinkedInConversationBriefService(
        settings=current_settings,
        monitor_client=monitor_client,
    )
    return {
        "settings": current_settings,
        "monitor_client": monitor_client,
        "signal_service": signal_service,
        "brief_service": brief_service,
    }


def run_signal_search(
    *,
    output_dir: str = "exports/linkedin_signals",
    themes: list[str] | None = None,
    limit_per_theme: int = 10,
    max_chars_total: int = 24000,
    linkedin_only: bool = False,
) -> dict[str, Any]:
    runtime = build_runtime()
    settings: Settings = runtime["settings"]
    settings.require_parallel()
    service: LinkedInSignalService = runtime["signal_service"]
    return service.search_signals(
        output_dir=output_dir,
        themes=themes,
        limit_per_theme=limit_per_theme,
        max_chars_total=max_chars_total,
        linkedin_only=linkedin_only,
    ).model_dump()


def run_monitor_bootstrap(
    *,
    frequency: str = "1d",
    processor: str = "base",
    webhook_url: str | None = None,
    include_backfill: bool = True,
    structured_output: bool = True,
    linkedin_only: bool = False,
    themes: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    runtime = build_runtime()
    settings: Settings = runtime["settings"]
    if not dry_run:
        settings.require_parallel()
    service: LinkedInSignalService = runtime["signal_service"]
    return service.bootstrap_monitors(
        frequency=frequency,
        processor=processor,
        webhook_url=webhook_url,
        include_backfill=include_backfill,
        structured_output=structured_output,
        linkedin_only=linkedin_only,
        themes=themes,
        dry_run=dry_run,
    ).model_dump()


def run_monitor_events(
    *,
    monitor_id: str,
    limit: int | None = None,
    include_completions: bool = False,
    cursor: str | None = None,
    event_group_id: str | None = None,
) -> dict[str, Any]:
    runtime = build_runtime()
    settings: Settings = runtime["settings"]
    settings.require_parallel()
    monitor_client: ParallelMonitorClient = runtime["monitor_client"]
    return monitor_client.list_events(
        monitor_id,
        limit=limit,
        include_completions=include_completions,
        cursor=cursor,
        event_group_id=event_group_id,
    )


def run_conversation_brief(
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
) -> dict[str, Any]:
    runtime = build_runtime()
    settings: Settings = runtime["settings"]
    settings.require_parallel()
    service: LinkedInConversationBriefService = runtime["brief_service"]
    return service.build_brief(
        output_dir=output_dir,
        state_path=state_path,
        feedback_path=feedback_path,
        monitor_ids=monitor_ids,
        limit_per_monitor=limit_per_monitor,
        min_quality_score=min_quality_score,
        max_results=max_results,
        include_seen=include_seen,
        mark_seen=mark_seen,
        write_files=write_files,
    ).model_dump()


def run_conversation_feedback(
    *,
    url: str,
    label: str,
    reason: str | None = None,
    feedback_path: str | None = None,
) -> dict[str, Any]:
    settings = Settings.from_env()
    service = LinkedInConversationBriefService(settings=settings, monitor_client=None)
    return service.record_feedback(
        url=url,
        label=label,
        reason=reason,
        feedback_path=feedback_path,
    ).model_dump()


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ln-monitor")
    subparsers = parser.add_subparsers(dest="command", required=True)

    monitor_list = subparsers.add_parser("monitor-list", help="List existing Parallel monitors.")
    monitor_list.add_argument("--limit", type=int, default=None, help="Optional page size.")

    monitor_get = subparsers.add_parser("monitor-get", help="Show one Parallel monitor by ID.")
    monitor_get.add_argument("--monitor-id", required=True, help="Parallel monitor ID.")

    monitor_events = subparsers.add_parser("monitor-events", help="List detected events for a Parallel monitor.")
    monitor_events.add_argument("--monitor-id", required=True, help="Parallel monitor ID.")
    monitor_events.add_argument("--limit", type=int, default=20, help="Maximum events to return.")
    monitor_events.add_argument("--cursor", default=None, help="Pagination cursor from a previous response.")
    monitor_events.add_argument("--event-group-id", default=None, help="Optional execution/event group filter.")
    monitor_events.add_argument(
        "--include-completions",
        action="store_true",
        help="Also include runs that completed without detected events.",
    )

    signal_search = subparsers.add_parser(
        "signal-search",
        aliases=["linkedin-signal-search"],
        help="Run one-shot discovery for ICP conversation signals and save CSV/JSON review files.",
    )
    signal_search.add_argument("--output-dir", default="exports/linkedin_signals")
    signal_search.add_argument("--theme", action="append", dest="themes", default=None)
    signal_search.add_argument("--limit-per-theme", type=int, default=10)
    signal_search.add_argument("--max-chars-total", type=int, default=24000)
    signal_search.add_argument("--linkedin-only", action="store_true")

    signal_bootstrap = subparsers.add_parser(
        "monitor-bootstrap",
        aliases=["linkedin-monitor-bootstrap"],
        help="Create the default pack of daily ICP signal monitors.",
    )
    signal_bootstrap.add_argument("--frequency", default="1d", help="Monitor frequency, for example 1d or 12h.")
    signal_bootstrap.add_argument("--processor", default="base", help="Parallel processor, usually lite or base.")
    signal_bootstrap.add_argument("--webhook-url", default=None)
    signal_bootstrap.add_argument("--theme", action="append", dest="themes", default=None)
    signal_bootstrap.add_argument("--no-backfill", action="store_true")
    signal_bootstrap.add_argument("--no-structured-output", action="store_true")
    signal_bootstrap.add_argument("--linkedin-only", action="store_true")
    signal_bootstrap.add_argument("--dry-run", action="store_true")

    conversation_brief = subparsers.add_parser(
        "conversation-brief",
        aliases=["linkedin-conversation-brief"],
        help="Poll LinkedIn ICP monitors, score events for quality, and write a daily brief.",
    )
    conversation_brief.add_argument("--output-dir", default=None)
    conversation_brief.add_argument("--state-path", default=None)
    conversation_brief.add_argument("--feedback-path", default=None)
    conversation_brief.add_argument("--monitor-id", action="append", dest="monitor_ids", default=None)
    conversation_brief.add_argument("--limit-per-monitor", type=int, default=20)
    conversation_brief.add_argument("--min-quality-score", type=int, default=None)
    conversation_brief.add_argument("--max-results", type=int, default=5)
    conversation_brief.add_argument("--include-seen", action="store_true")
    conversation_brief.add_argument("--mark-seen", action="store_true")
    conversation_brief.add_argument("--no-write-files", action="store_true")
    conversation_brief.add_argument("--format", choices=["json", "markdown"], default="markdown")

    conversation_feedback = subparsers.add_parser(
        "conversation-feedback",
        aliases=["linkedin-conversation-feedback"],
        help="Record accepted/rejected feedback so future LinkedIn briefs improve.",
    )
    conversation_feedback.add_argument("--url", required=True)
    conversation_feedback.add_argument("--label", required=True, choices=["accepted", "rejected"])
    conversation_feedback.add_argument("--reason", default=None)
    conversation_feedback.add_argument("--feedback-path", default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "monitor-list":
        runtime = build_runtime()
        runtime["settings"].require_parallel()
        _print_json(runtime["monitor_client"].list_monitors(limit=args.limit))
        return 0
    if args.command == "monitor-get":
        runtime = build_runtime()
        runtime["settings"].require_parallel()
        _print_json(runtime["monitor_client"].get_monitor(args.monitor_id))
        return 0
    if args.command == "monitor-events":
        _print_json(
            run_monitor_events(
                monitor_id=args.monitor_id,
                limit=args.limit,
                include_completions=args.include_completions,
                cursor=args.cursor,
                event_group_id=args.event_group_id,
            )
        )
        return 0
    if args.command in {"signal-search", "linkedin-signal-search"}:
        _print_json(
            run_signal_search(
                output_dir=args.output_dir,
                themes=args.themes,
                limit_per_theme=args.limit_per_theme,
                max_chars_total=args.max_chars_total,
                linkedin_only=args.linkedin_only,
            )
        )
        return 0
    if args.command in {"monitor-bootstrap", "linkedin-monitor-bootstrap"}:
        _print_json(
            run_monitor_bootstrap(
                frequency=args.frequency,
                processor=args.processor,
                webhook_url=args.webhook_url,
                include_backfill=not args.no_backfill,
                structured_output=not args.no_structured_output,
                linkedin_only=args.linkedin_only,
                themes=args.themes,
                dry_run=args.dry_run,
            )
        )
        return 0
    if args.command in {"conversation-brief", "linkedin-conversation-brief"}:
        payload = run_conversation_brief(
            output_dir=args.output_dir,
            state_path=args.state_path,
            feedback_path=args.feedback_path,
            monitor_ids=args.monitor_ids,
            limit_per_monitor=args.limit_per_monitor,
            min_quality_score=args.min_quality_score,
            max_results=args.max_results,
            include_seen=args.include_seen,
            mark_seen=args.mark_seen,
            write_files=not args.no_write_files,
        )
        if args.format == "json":
            _print_json(payload)
        else:
            print(render_markdown_brief(LinkedInConversationBrief.model_validate(payload)), end="")
        return 0
    if args.command in {"conversation-feedback", "linkedin-conversation-feedback"}:
        _print_json(
            run_conversation_feedback(
                url=args.url,
                label=args.label,
                reason=args.reason,
                feedback_path=args.feedback_path,
            )
        )
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
