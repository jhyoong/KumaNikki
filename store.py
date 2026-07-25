# store.py
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class Store:
    def __init__(self, root: str):
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._db_path = self._root / "kumanikki.db"
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._create_tables()

    def _create_tables(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS state (
                key   TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE TABLE IF NOT EXISTS messages (
                msg_id     TEXT PRIMARY KEY,
                message_id TEXT,
                sender     TEXT,
                subject    TEXT,
                date       TEXT,
                body_text  TEXT,
                body_hash  TEXT,
                synced_at  TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_messages_body_hash ON messages(body_hash);
            CREATE TABLE IF NOT EXISTS events (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                type         TEXT NOT NULL,
                status       TEXT NOT NULL DEFAULT 'pending',
                payload      TEXT,
                source       TEXT,
                parent_id    INTEGER,
                created_at   TEXT,
                processed_at TEXT,
                error        TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_events_status ON events(status);
            CREATE TABLE IF NOT EXISTS reviews (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id      INTEGER,
                msg_id        TEXT,
                stage         TEXT,
                content       TEXT,
                status        TEXT DEFAULT 'pending',
                reviewer_note TEXT,
                created_at    TEXT,
                decided_at    TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_reviews_status ON reviews(status);
            CREATE TABLE IF NOT EXISTS audit (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id    INTEGER,
                action      TEXT,
                prompt      TEXT,
                output      TEXT,
                source      TEXT,
                duration_ms INTEGER,
                created_at  TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_audit_action ON audit(action);
        """)

    def _row_to_dict(self, row):
        if row is None:
            return None
        return dict(row)

    # --- State ---

    def get_state(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO state (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = ?",
            (key, value, value),
        )
        self._conn.commit()

    def delete_state(self, key: str) -> None:
        self._conn.execute("DELETE FROM state WHERE key = ?", (key,))
        self._conn.commit()

    def delete_state_prefix(self, prefix: str) -> None:
        # LIKE treats % and _ as wildcards, so a prefix containing either would
        # match more keys than asked for. Escape them (and the escape character
        # itself) rather than trusting callers to pass literal-safe prefixes.
        escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        self._conn.execute(
            "DELETE FROM state WHERE key LIKE ? ESCAPE '\\'", (escaped + "%",)
        )
        self._conn.commit()

    # --- Messages ---

    def insert_message(self, msg: dict) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        try:
            self._conn.execute(
                """INSERT INTO messages (msg_id, message_id, sender, subject, date, body_text, body_hash, synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (msg["msg_id"], msg.get("message_id", ""), msg.get("sender", ""),
                 msg.get("subject", ""), msg.get("date", ""), msg.get("body_text", ""),
                 msg.get("body_hash", ""), now),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def get_message(self, msg_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM messages WHERE msg_id = ?", (msg_id,)).fetchone()
        return self._row_to_dict(row)

    def msg_exists(self, msg_id: str) -> bool:
        row = self._conn.execute("SELECT 1 FROM messages WHERE msg_id = ?", (msg_id,)).fetchone()
        return row is not None

    def hash_exists(self, body_hash: str) -> bool:
        row = self._conn.execute("SELECT 1 FROM messages WHERE body_hash = ? LIMIT 1", (body_hash,)).fetchone()
        return row is not None

    # --- Events ---

    def insert_event(
        self,
        event_type: str,
        payload: dict,
        source: str | None = None,
        parent_id: int | None = None,
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self._conn.execute(
            """INSERT INTO events (type, status, payload, source, parent_id, created_at)
               VALUES (?, 'pending', ?, ?, ?, ?)""",
            (event_type, json.dumps(payload), source, parent_id, now),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_event(self, event_id: int) -> dict | None:
        row = self._conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return self._row_to_dict(row)

    # Process downstream events first so the pipeline drains before
    # ingesting new work (e.g. triage_complete before the next email_received).
    _TYPE_PRIORITY = {
        "wiki_updated": 0,
        "guidelines_update": 1,
        "wiki_upkeep_fix": 2,
        "wiki_write": 3,
        "review_decided": 4,
        "triage_complete": 5,
        "wiki_migrate": 6,
        "wiki_upkeep": 7,
        "email_received": 8,
    }

    def next_pending_event(self) -> dict | None:
        rows = self._conn.execute(
            "SELECT * FROM events WHERE status = 'pending' ORDER BY id"
        ).fetchall()
        if not rows:
            return None
        best = min(rows, key=lambda r: (self._TYPE_PRIORITY.get(r["type"], 99), r["id"]))
        return self._row_to_dict(best)

    def mark_event(self, event_id: int, status: str, error: str | None = None) -> None:
        processed_at = datetime.now(timezone.utc).isoformat() if status in ("done", "failed") else None
        self._conn.execute(
            "UPDATE events SET status = ?, error = ?, processed_at = ? WHERE id = ?",
            (status, error, processed_at, event_id),
        )
        self._conn.commit()

    def get_events_by_status(self, status: str) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM events WHERE status = ? ORDER BY id", (status,)
        ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_events_by_parent(self, parent_id: int) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM events WHERE parent_id = ? ORDER BY id", (parent_id,)
        ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_all_events(self, limit: int = 50, offset: int = 0) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
        ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def reset_event(self, event_id: int) -> None:
        self._conn.execute(
            "UPDATE events SET status = 'pending', error = NULL, processed_at = NULL WHERE id = ?",
            (event_id,),
        )
        self._conn.commit()

    # --- Reviews ---

    def insert_review(self, event_id: int, msg_id: str, stage: str, content: dict) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self._conn.execute(
            """INSERT INTO reviews (event_id, msg_id, stage, content, status, created_at)
               VALUES (?, ?, ?, ?, 'pending', ?)""",
            (event_id, msg_id, stage, json.dumps(content), now),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_review(self, review_id: int) -> dict | None:
        row = self._conn.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        return self._row_to_dict(row)

    def get_pending_reviews(self) -> list[dict]:
        rows = self._conn.execute("""
            SELECT r.*, m.sender, m.subject, m.date AS msg_date
            FROM reviews r
            LEFT JOIN messages m ON r.msg_id = m.msg_id
            WHERE r.status = 'pending'
            ORDER BY r.created_at DESC
        """).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def decide_review(self, review_id: int, status: str, reviewer_note: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            "UPDATE reviews SET status = ?, reviewer_note = ?, decided_at = ? WHERE id = ?",
            (status, reviewer_note, now, review_id),
        )
        self._conn.commit()

    # --- Audit ---

    def insert_audit_entry(
        self, event_id: int, action: str, prompt: str, source: str | None = None
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self._conn.execute(
            """INSERT INTO audit (event_id, action, prompt, source, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (event_id, action, prompt, source, now),
        )
        self._conn.commit()
        return cur.lastrowid

    def update_audit_entry(
        self, audit_id: int, output: str | None = None, duration_ms: int | None = None
    ) -> None:
        self._conn.execute(
            "UPDATE audit SET output = ?, duration_ms = ? WHERE id = ?",
            (output, duration_ms, audit_id),
        )
        self._conn.commit()

    def get_audit_entries(
        self,
        *,
        action: str | None = None,
        source: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        query = "SELECT * FROM audit WHERE 1=1"
        params: list = []
        if action:
            query += " AND action = ?"
            params.append(action)
        if source:
            query += " AND source = ?"
            params.append(source)
        query += " ORDER BY id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = self._conn.execute(query, params).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_audit_entries_enriched(
        self,
        *,
        action: str | None = None,
        source: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        query = """
            SELECT a.*, e.type AS event_type, e.payload AS event_payload, e.status AS event_status
            FROM audit a
            LEFT JOIN events e ON a.event_id = e.id
            WHERE 1=1
        """
        params: list = []
        if action:
            query += " AND a.action = ?"
            params.append(action)
        if source:
            query += " AND a.source = ?"
            params.append(source)
        query += " ORDER BY a.id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = self._conn.execute(query, params).fetchall()
        results = []
        for r in rows:
            d = self._row_to_dict(r)
            # confidence/relevant live in the audit output (GoHome's triage result),
            # not in the parent event payload
            output = {}
            if d.get("output"):
                try:
                    output = json.loads(d["output"])
                except (json.JSONDecodeError, TypeError):
                    pass
            d["confidence"] = output.get("confidence")
            d["relevant"] = output.get("relevant")
            results.append(d)
        return results

    # --- Messages (queries) ---

    def messages_without_events(self) -> list[str]:
        rows = self._conn.execute("""
            SELECT m.msg_id FROM messages m
            WHERE NOT EXISTS (
                SELECT 1 FROM events e
                WHERE e.type = 'email_received'
                AND json_extract(e.payload, '$.msg_id') = m.msg_id
            )
            ORDER BY m.msg_id
        """).fetchall()
        return [r["msg_id"] for r in rows]

    # --- Stats ---

    def get_stats(self) -> dict:
        msg_count = self._conn.execute("SELECT COUNT(*) AS c FROM messages").fetchone()["c"]
        rows = self._conn.execute(
            "SELECT type, status, COUNT(*) AS c FROM events GROUP BY type, status"
        ).fetchall()

        pending = 0
        processing = 0
        failed = 0
        stage_counts = {"triage": 0, "wiki_write": 0}
        for r in rows:
            etype, estatus, count = r["type"], r["status"], r["c"]
            if estatus == "failed":
                failed += count
            elif etype == "email_received" and estatus in ("pending", "processing"):
                pending += count
                if estatus == "processing":
                    processing += count
            # Stage events existing means that stage completed -- their handlers
            # only decide what happens next, so count regardless of status
            if etype == "triage_complete":
                stage_counts["triage"] += count
            elif etype == "wiki_updated":
                stage_counts["wiki_write"] += count

        reviews_pending = self._conn.execute(
            "SELECT COUNT(*) AS c FROM reviews WHERE status = 'pending'"
        ).fetchone()["c"]

        return {
            "messages": msg_count,
            "pending": pending,
            "processing": processing,
            "triaged": stage_counts["triage"],
            "written": stage_counts["wiki_write"],
            "failed": failed,
            "reviews_pending": reviews_pending,
        }
