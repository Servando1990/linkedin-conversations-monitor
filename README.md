# LinkedIn Conversations Monitor

Standalone monitor for finding public LinkedIn conversations related to the ControlThrive ICP.

The workflow is:

```text
one-shot signal search
-> review CSV/JSON results
-> create narrow recurring Parallel monitors
-> poll monitor events
-> generate a strict daily conversation brief
```

## Setup

```bash
uv sync
cp .env.example .env
```

Add `PARALLEL_API_KEY` to `.env`.

## One-Shot Discovery

Run this first when testing market signal quality:

```bash
uv run prospect-engine linkedin-signal-search --limit-per-theme 10
```

Outputs are saved to:

```text
exports/linkedin_signals/
```

Use `--linkedin-only` when you specifically want to restrict discovery to `linkedin.com`.

## Create Recurring Monitors

Preview payloads:

```bash
uv run prospect-engine linkedin-monitor-bootstrap --dry-run
```

Create the default monitor pack:

```bash
uv run prospect-engine linkedin-monitor-bootstrap
```

Default themes:

- `vc_deal_flow_overload`
- `angel_syndicate_crm_pain`
- `sell_side_buyer_matching`
- `fundraising_lp_outreach`
- `uhnw_direct_private_market_deals`

By default, monitors are daily `event_stream` monitors using structured output and no webhook. Poll them manually:

```bash
uv run prospect-engine monitor-events --monitor-id MONITOR_ID --limit 20
```

To confirm a monitor is running even if it found nothing:

```bash
uv run prospect-engine monitor-events --monitor-id MONITOR_ID --include-completions --limit 20
```

## Daily Conversation Brief

Generate a brief from active LinkedIn ICP monitors:

```bash
uv run prospect-engine linkedin-conversation-brief --mark-seen
```

The brief:

- polls active LinkedIn ICP monitors
- ignores events already recorded in `state/linkedin_conversation_brief_state.json`
- keeps only high-quality LinkedIn post conversations
- rejects jobs, vendor launches, workshops, market articles, and generic signals
- writes Markdown and JSON briefs to `exports/linkedin_conversation_briefs/`
- includes the URL, pain summary, reply angle, and draft LinkedIn comment

Review without changing state:

```bash
uv run prospect-engine linkedin-conversation-brief --include-seen --no-write-files
```

Print JSON for downstream automation:

```bash
uv run prospect-engine linkedin-conversation-brief --format json --mark-seen
```

## Feedback

Record feedback after reviewing a result:

```bash
uv run prospect-engine linkedin-conversation-feedback \
  --url "https://www.linkedin.com/posts/..." \
  --label accepted \
  --reason "Concrete buyer pain worth replying to"
```

Suppress a bad result permanently:

```bash
uv run prospect-engine linkedin-conversation-feedback \
  --url "https://www.linkedin.com/posts/..." \
  --label rejected \
  --reason "Vendor pitch, not a buyer conversation"
```

The seed quality filter lives in `data/quality_feedback.json`.
