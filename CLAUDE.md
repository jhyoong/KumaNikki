# KumaNikki

Event-driven personal wiki pipeline that syncs emails via JMAP, delegates triage and wiki writing to GoHome CLI, and compiles facts into a personal wiki.

## Setup

- Python >=3.12, managed with `uv`
- Virtual environment: `.venv/` (always activate before running commands)
- Install: `uv sync`
- Config: copy `.env.example` to `.env` and fill in values (Stalwart mail server credentials)
- Requires GoHome CLI (`gohome`) to be available on PATH (or set `GOHOME_BIN` in `.env`)

## CLI

Entry point: `kumanikki` (defined in `cli.py`, registered via `pyproject.toml` console_scripts).

```
kumanikki start       # Run everything in one process (web UI, webhook, upkeep, event processor)
kumanikki run         # One-shot sync + process
kumanikki serve       # Web UI on port 8788
kumanikki webhook     # EventSource listener
kumanikki upkeep      # One-shot wiki upkeep
kumanikki migrate     # One-shot OKF migration of existing wiki pages
kumanikki retry <id>  # Retry a failed event by ID
kumanikki status      # Show pipeline statistics
```

## Running services

Preferred: run everything in a single process:

    .venv/bin/kumanikki start

Individual components can also be run separately in tmux sessions if needed.

## Testing

```bash
uv run pytest tests/ -v
```

## Architecture

Event-driven pipeline backed by SQLite (`.state/kumanikki.db`). Email sync creates `email_received` events, an event loop dispatches them to handlers that call GoHome CLI via subprocess. A FastAPI web UI provides review, wiki browsing, and audit views.

Event flow: `email_received` -> `triage_complete` -> `wiki_write` -> `wiki_updated`

Wiki upkeep: `wiki_upkeep` -> review items -> `review_decided` -> `wiki_write` -> `wiki_updated`

Wiki pages follow OKF v0.2 format (frontmatter with `type`, `generated`, `sources`, `status`, `stale_after`). See `docs/references/okf/SPEC.md` for the spec and `personal-wiki/SCHEMA.md` for the wiki-specific profile.

Low-confidence results are routed to human review. Review decisions update the email approval guidelines via GoHome.

## Project structure

- `cli.py` -- CLI entry point and subcommand dispatch
- `config.py` -- All configuration via environment variables (dotenv)
- `store.py` -- SQLite store (single DB file for messages, events, reviews, audit, state)
- `sync.py` -- Email sync via JMAP + event creation
- `jmap.py` -- JMAP protocol helpers
- `normalize.py` -- Email body text extraction and normalization
- `event_loop.py` -- Event dispatcher and handlers (triage, review, wiki write, guidelines update, wiki upkeep)
- `gohome.py` -- GoHome CLI subprocess wrapper with audit logging
- `web.py` -- FastAPI web UI (single-page dashboard with review, wiki, audit, guidelines, prompts, settings)
- `webhook.py` -- Webhook HTTP listener for push notifications
- `prompts/` -- GoHome prompt templates (triage, wiki_write, guidelines_update, upkeep)
- `templates/dashboard.html` -- Single-page dashboard UI
- `personal-wiki/` -- The generated wiki output

## Key ports

- 8788: Web UI (`kumanikki serve`)
- 8787: Webhook listener (`kumanikki webhook`)

## Key config vars

- `STALWART_URL`, `STALWART_USERNAME`, `STALWART_PASSWORD` -- JMAP mail server (required)
- `GOHOME_BIN` -- Path to GoHome CLI (default: `gohome`)
- `TRIAGE_CONFIDENCE_THRESHOLD` -- Auto-approve triage above this confidence (default: 0.9). Can also be set via web UI settings.
- `STATE_DIR` -- SQLite store directory (default: `.state`)
- `WIKI_PATH` -- Wiki output directory (default: `personal-wiki`)
- `PROMPTS_DIR` -- GoHome prompt templates directory (default: `prompts`)
- `GUIDELINES_PATH` -- Email approval guidelines file (default: `personal-wiki/EMAIL_APPROVAL_GUIDELINES.md`)
- `MARK_READ_AFTER_SYNC` -- Mark emails as read after sync (default: false)
- `UPKEEP_INTERVAL_HOURS` -- Wiki upkeep interval in hours (default: 168 = weekly)
