"""Unit tests for TaskJournal LIFO undo behavior."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.tools.journal import TaskJournal


class TestTaskJournal(unittest.TestCase):
    """Verify LIFO ordering, double-undo safety, and error resilience."""

    def test_lifo_undo_and_double_undo_safe(self):
        journal = TaskJournal()
        events = []

        journal.begin_task("Task 1")
        journal.record("step 1", lambda: events.append(1))
        journal.record("step 2", lambda: events.append(2))
        journal.record("step 3", lambda: events.append(3))

        self.assertTrue(journal.can_undo())
        self.assertEqual(journal.pending_undo_count(), 3)

        count, errors = journal.undo_task()
        self.assertEqual(count, 3)
        self.assertEqual(errors, [])
        self.assertEqual(events, [3, 2, 1])
        self.assertFalse(journal.can_undo())
        self.assertEqual(journal.pending_undo_count(), 0)

        # Second undo does nothing safely
        count2, errors2 = journal.undo_task()
        self.assertEqual(count2, 0)
        self.assertEqual(errors2, [])

    def test_error_resilience_during_undo(self):
        journal = TaskJournal()
        events = []

        journal.begin_task("Resilient")
        journal.record("good 1", lambda: events.append("ok1"))

        def _boom():
            raise RuntimeError("boom")

        journal.record("bad step", _boom)
        journal.record("good 2", lambda: events.append("ok2"))

        count, errors = journal.undo_task()
        self.assertEqual(count, 2)
        self.assertEqual(len(errors), 1)
        self.assertIn("boom", errors[0])
        self.assertEqual(events, ["ok2", "ok1"])


if __name__ == "__main__":
    unittest.main()
