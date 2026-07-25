# config.py
import os
import sys

from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(_PROJECT_ROOT / ".env")


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        print(f"ERROR: Missing required environment variable: {name}", file=sys.stderr)
        print(f"Copy .env.example to .env and fill in your values.", file=sys.stderr)
        sys.exit(1)
    return value


STALWART_URL = _require("STALWART_URL")
STALWART_USERNAME = _require("STALWART_USERNAME")
STALWART_PASSWORD = _require("STALWART_PASSWORD")

GOHOME_BIN = os.getenv("GOHOME_BIN", "gohome")

STATE_DIR = os.getenv("STATE_DIR", ".state")
WIKI_PATH = os.getenv("WIKI_PATH", "personal-wiki")
PROMPTS_DIR = os.getenv("PROMPTS_DIR", "prompts")
GUIDELINES_PATH = os.getenv("GUIDELINES_PATH", os.path.join(WIKI_PATH, "EMAIL_APPROVAL_GUIDELINES.md"))

TRIAGE_CONFIDENCE_THRESHOLD = float(os.getenv("TRIAGE_CONFIDENCE_THRESHOLD", "0.9"))

WEB_HOST = os.getenv("WEB_HOST", "127.0.0.1")
WEB_PORT = int(os.getenv("WEB_PORT", "8788"))
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT", "8787"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

MARK_READ_AFTER_SYNC = os.getenv("MARK_READ_AFTER_SYNC", "false").lower() in ("true", "1", "yes")

UPKEEP_INTERVAL_HOURS = int(os.getenv("UPKEEP_INTERVAL_HOURS", "168"))
SYNC_INTERVAL_MINUTES = int(os.getenv("SYNC_INTERVAL_MINUTES", "5"))
