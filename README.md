# KumaNikki

An event-driven personal wiki pipeline that syncs emails from a [Stalwart](https://stalw.art/) mail server via JMAP, delegates triage and extraction to [GoHome](https://github.com/nicholasgasior/gohome) CLI, and compiles approved facts into a structured markdown wiki. The wiki serves as a persistent knowledge base that any LLM or agent can read to answer personalized questions — the [Karpathy LLM Wiki pattern](https://x.com/karpathy/status/1867316809590571391).

## How it works

```
Stalwart (JMAP) --> Sync --> Events --> GoHome CLI --> Review --> Wiki
```

1. **Sync** — Connects to Stalwart via JMAP, fetches new emails incrementally, normalizes them, and emits `email_received` events.
2. **Triage** — GoHome CLI classifies each email. High-confidence results proceed automatically; low-confidence results are routed to human review.
3. **Extract** — GoHome CLI pulls structured facts from triaged messages.
4. **Review** — Low-confidence extractions land in a review queue accessible via the web UI. Review decisions update the email approval guidelines via GoHome.
5. **Wiki write** — Approved facts are written to markdown wiki pages by GoHome.

Event flow: `email_received` -> `triage_complete` -> `extraction_needed` -> `extraction_complete` -> `wiki_write` -> `wiki_updated`

Wiki upkeep: `wiki_upkeep` -> review items -> `review_decided` -> `wiki_write` -> `wiki_updated`

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) for environment management
- A running [Stalwart](https://stalw.art/) mail server with JMAP enabled
- [GoHome CLI](https://github.com/nicholasgasior/gohome) (`gohome`) available on PATH
- macOS

## Setup

```sh
# Clone and install
git clone <repo-url> && cd KumaNikki
uv sync

# Configure
cp .env.example .env
# Edit .env with your Stalwart credentials
```

### Environment variables

| Variable | Required | Description |
|---|---|---|
| `STALWART_URL` | Yes | Stalwart server URL (e.g. `https://mail.example.com`) |
| `STALWART_USERNAME` | Yes | Email address / username |
| `STALWART_PASSWORD` | Yes | App password (not your primary password) |
| `GOHOME_BIN` | No | Path to GoHome CLI binary (default: `gohome`) |
| `STATE_DIR` | No | SQLite store directory (default: `.state`) |
| `WIKI_PATH` | No | Wiki output directory (default: `personal-wiki`) |
| `PROMPTS_DIR` | No | GoHome prompt templates directory (default: `prompts`) |
| `GUIDELINES_PATH` | No | Email approval guidelines file (default: `personal-wiki/EMAIL_APPROVAL_GUIDELINES.md`) |
| `TRIAGE_CONFIDENCE_THRESHOLD` | No | Auto-approve triage above this confidence (default: `0.9`) |
| `EXTRACTION_CONFIDENCE_THRESHOLD` | No | Auto-approve extraction above this confidence (default: `0.8`) |
| `WEB_HOST` | No | Web UI bind address (default: `127.0.0.1`) |
| `WEB_PORT` | No | Web review UI port (default: `8788`) |
| `WEBHOOK_PORT` | No | Webhook listener port (default: `8787`) |
| `WEBHOOK_SECRET` | No | Bearer token for webhook auth |
| `MARK_READ_AFTER_SYNC` | No | Mark emails as read after sync (default: `false`) |
| `UPKEEP_INTERVAL_HOURS` | No | Wiki upkeep interval in hours (default: `168` = weekly) |

## Usage

All commands go through the `kumanikki` CLI (registered via `pyproject.toml` console_scripts):

```sh
kumanikki start       # Run everything in one process (web UI, webhook, upkeep, event processor)
kumanikki run         # One-shot sync + process
kumanikki serve       # Web UI on port 8788
kumanikki webhook     # EventSource listener
kumanikki upkeep      # One-shot wiki upkeep
kumanikki retry <id>  # Retry a failed event by ID
kumanikki status      # Show pipeline statistics
```

## Running

Preferred: run everything in a single process:

```sh
.venv/bin/kumanikki start
```

Individual components can also be run separately if needed.

## Data storage

Pipeline state is stored in a SQLite database (`.state/kumanikki.db`, configurable via `STATE_DIR`). This includes messages, events, audit logs, reviews, and JMAP sync state. The directory is gitignored.

## Consuming the wiki

**With an LLM agent (e.g. Claude Code):** Point the agent at the `personal-wiki/` directory.

**With Obsidian:** Open `personal-wiki/` as an Obsidian vault for a human-friendly browser/editor over the same files.

## Project structure

- `cli.py` — CLI entry point and subcommand dispatch
- `config.py` — All configuration via environment variables (dotenv)
- `store.py` — SQLite store (single DB file for messages, events, reviews, audit, state)
- `sync.py` — Email sync via JMAP + event creation
- `jmap.py` — JMAP protocol helpers
- `normalize.py` — Email body text extraction and normalization
- `event_loop.py` — Event dispatcher and handlers (triage, extraction, review, wiki write, guidelines update, wiki upkeep)
- `gohome.py` — GoHome CLI subprocess wrapper with audit logging
- `web.py` — FastAPI web UI (single-page dashboard with review, wiki, audit, guidelines, prompts, settings)
- `webhook.py` — JMAP EventSource listener for push notifications
- `prompts/` — GoHome prompt templates (triage, extract, wiki_write, guidelines_update, upkeep)
- `templates/dashboard.html` — Single-page dashboard UI
- `personal-wiki/` — The generated wiki output

## Testing

```sh
uv run pytest tests/ -v
```
