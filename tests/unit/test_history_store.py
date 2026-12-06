"""Unit tests for SQLite HistoryStore."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.storage.history import HistoryStore


class TestHistoryStore(unittest.TestCase):
    """Verify session creation, message retrieval, listing, and deletion."""

    def test_crud_sessions_and_messages(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "aigis.db")
            store = HistoryStore(db_path)

            sid = store.new_session("Test session", "byok")
            store.add_message(sid, "user", "Halo")
            store.add_message(sid, "assistant", "Hai juga")

            sessions = store.list_sessions()
            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0]["id"], sid)
            self.assertEqual(sessions[0]["backend"], "byok")

            msgs = store.get_messages(sid)
            self.assertEqual(len(msgs), 2)
            self.assertEqual(msgs[0]["role"], "user")
            self.assertEqual(msgs[1]["content"], "Hai juga")

            store.delete_session(sid)
            self.assertEqual(store.list_sessions(), [])
            self.assertEqual(store.get_messages(sid), [])


if __name__ == "__main__":
    unittest.main()
