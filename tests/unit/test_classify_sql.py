"""Unit tests for SQL statement classification."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.db.sql_tools import classify_sql
from aigis.tools.registry import ToolError


class TestClassifySql(unittest.TestCase):
    """Verify read, write, multi-statement, and comment handling."""

    def test_read_queries(self):
        self.assertEqual(classify_sql("SELECT * FROM desa;"), "read")
        self.assertEqual(
            classify_sql("-- comment\nWITH cte AS (SELECT 1) SELECT * FROM cte"),
            "read",
        )
        self.assertEqual(classify_sql("/* block */ EXPLAIN SELECT 1"), "read")

    def test_write_queries(self):
        self.assertEqual(classify_sql("UPDATE desa SET pop = 10"), "write")
        self.assertEqual(classify_sql("CREATE TABLE t2 (id INT)"), "write")
        self.assertEqual(classify_sql("DELETE FROM desa WHERE id = 1"), "write")

    def test_multi_statement_rejected(self):
        self.assertEqual(classify_sql("SELECT 1; DROP TABLE desa"), "multi")
        with self.assertRaises(ToolError):
            classify_sql("   -- empty")


if __name__ == "__main__":
    unittest.main()
