"""SQLite conversation history store for AIGIS."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
import sqlite3
import uuid
from typing import Optional


class HistoryStore:
    """Stores chat sessions and messages in a local SQLite database."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    backend TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    context_tokens INTEGER NOT NULL DEFAULT 0,
                    context_is_estimated INTEGER NOT NULL DEFAULT 1
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    mentions_json TEXT NOT NULL DEFAULT '[]',
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
                """
            )
            # Safe schema migration for pre-v1.5.1 / pre-v1.6.0 databases
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            if "context_tokens" not in cols:
                conn.execute(
                    "ALTER TABLE sessions ADD COLUMN context_tokens INTEGER NOT NULL DEFAULT 0"
                )
            if "context_is_estimated" not in cols:
                conn.execute(
                    "ALTER TABLE sessions ADD COLUMN context_is_estimated INTEGER NOT NULL DEFAULT 1"
                )
            msg_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "mentions_json" not in msg_cols:
                conn.execute(
                    "ALTER TABLE messages ADD COLUMN mentions_json TEXT NOT NULL DEFAULT '[]'"
                )
            conn.commit()

    def new_session(self, title: str, backend: str = "acp") -> str:
        """Create a new chat session and return its ID."""
        sid = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO sessions (id, title, backend, created_at) VALUES (?, ?, ?, ?)",
                (sid, (title or "New Chat")[:120], backend, now),
            )
            conn.commit()
        return sid

    @staticmethod
    def _sanitize_mentions(mentions: Optional[list[dict]]) -> list[dict]:
        clean: list[dict] = []
        for m in mentions or ():
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or "").strip()
            if not name:
                continue
            clean.append(
                {
                    "id": str(m.get("id") or ""),
                    "name": name,
                    "entity_type": str(m.get("entity_type") or "layer").strip().lower(),
                    "trigger": str(m.get("trigger") or "@").strip() or "@",
                }
            )
        return clean

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        mentions: Optional[list[dict]] = None,
    ) -> None:
        """Append a message (and optional structured mention metadata) to an existing session."""
        now = datetime.now(timezone.utc).isoformat()
        mentions_raw = json.dumps(self._sanitize_mentions(mentions), ensure_ascii=False)
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at, mentions_json) VALUES (?, ?, ?, ?, ?)",
                (session_id, role, content, now, mentions_raw),
            )
            conn.commit()

    def list_sessions(self, limit: int = 100) -> list[dict]:
        """Return recent sessions ordered newest first."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, title, backend, created_at, context_tokens, context_is_estimated "
                "FROM sessions ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        result: list[dict] = []
        for r in rows:
            item = dict(r)
            item["context_tokens"] = max(0, int(item.get("context_tokens") or 0))
            item["context_is_estimated"] = bool(item.get("context_is_estimated", 1))
            result.append(item)
        return result

    def update_session_context(
        self, session_id: str, tokens: int, is_estimated: bool = True
    ) -> None:
        """Persist the latest context window token count and estimation flag for a session."""
        if not session_id:
            return
        tok_val = max(0, int(tokens or 0))
        est_flag = 1 if is_estimated else 0
        with closing(self._connect()) as conn:
            conn.execute(
                "UPDATE sessions SET context_tokens = ?, context_is_estimated = ? WHERE id = ?",
                (tok_val, est_flag, session_id),
            )
            conn.commit()

    def estimate_session_tokens(self, session_id: str) -> int:
        """Recompute an estimated token count (~4 chars/token) from all messages in *session_id*."""
        if not session_id:
            return 0
        rows = self.get_messages(session_id)
        total_chars = sum(len((r.get("content") or "")) for r in rows)
        if total_chars <= 0:
            return 0
        return max(1, total_chars // 4)

    def get_session_context(self, session_id: str) -> tuple[int, bool]:
        """Return (tokens, is_estimated) for *session_id*, recomputing from messages if unset."""
        if not session_id:
            return 0, True
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT context_tokens, context_is_estimated FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        if row is not None:
            stored_tokens = max(0, int(row["context_tokens"] or 0))
            if stored_tokens > 0:
                return stored_tokens, bool(row["context_is_estimated"])
        estimated = self.estimate_session_tokens(session_id)
        return estimated, True

    def get_messages(self, session_id: str) -> list[dict]:
        """Return all messages in *session_id* ordered chronologically."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, session_id, role, content, created_at, mentions_json "
                "FROM messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
        out: list[dict] = []
        for r in rows:
            item = dict(r)
            raw_m = item.pop("mentions_json", "[]") or "[]"
            try:
                parsed = json.loads(raw_m)
                item["mentions"] = parsed if isinstance(parsed, list) else []
            except Exception:
                item["mentions"] = []
            out.append(item)
        return out

    def delete_session(self, session_id: str) -> None:
        """Delete a session and its messages."""
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.commit()

    def build_handoff_context(
        self,
        session_id: str,
        max_messages: int = 20,
        max_chars: int = 8000,
    ) -> str:
        """Format recent conversation turns from *session_id* for cross-service handoff."""
        if not session_id:
            return ""
        rows = self.get_messages(session_id)
        turns = [
            r
            for r in rows
            if (r.get("role") or "").lower() in ("user", "assistant")
            and (r.get("content") or "").strip()
        ]
        if not turns:
            return ""

        selected: list[str] = []
        used_chars = 0
        for row in reversed(turns[-max(1, max_messages) :]):
            role = "User" if row["role"].lower() == "user" else "Assistant"
            text = (row.get("content") or "").strip()
            if len(text) > 1200:
                text = text[:1200].rstrip() + "..."
            line = f"{role}: {text}"
            if selected and used_chars + len(line) + 1 > max_chars:
                break
            selected.append(line)
            used_chars += len(line) + 1

        selected.reverse()
        omitted = len(turns) - len(selected)
        header = ["[Context Handoff from previous conversation]"]
        if omitted > 0:
            header.append(f"(Earlier messages omitted: {omitted})")
        return "\n".join(header + selected)
