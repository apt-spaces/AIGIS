"""SQLite conversation history store for AIGIS."""

from contextlib import closing
from datetime import datetime, timezone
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
                    created_at TEXT NOT NULL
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
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
                """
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

    def add_message(self, session_id: str, role: str, content: str) -> None:
        """Append a message to an existing session."""
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (session_id, role, content, now),
            )
            conn.commit()

    def list_sessions(self, limit: int = 100) -> list[dict]:
        """Return recent sessions ordered newest first."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, title, backend, created_at FROM sessions ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_messages(self, session_id: str) -> list[dict]:
        """Return all messages in *session_id* ordered chronologically."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, session_id, role, content, created_at FROM messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
        return [dict(r) for r in rows]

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
