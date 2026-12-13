"""SQLite index coverage for parser metadata and retrieval lookup."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.app.index import SQLiteCodeIndex
from backend.app.parser import parse_file

ROOT = Path(__file__).resolve().parents[1]


class SQLiteCodeIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.index = SQLiteCodeIndex(Path(self.temp_dir.name) / "index.sqlite3")
        self.result = parse_file(
            ROOT / "sample-cobol" / "account.cob",
            copybook_dirs=[ROOT / "sample-cobol"],
            base_dir=ROOT / "sample-cobol",
        )
        self.index.replace_snapshot(self.result)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_indexes_files_symbols_spans_xrefs_and_copy_replacing_links(self):
        counts = self.index.counts()
        self.assertEqual(counts["files"], 2)
        self.assertGreater(counts["symbols"], 0)
        self.assertGreater(counts["xref_entries"], 0)
        self.assertGreater(counts["spans"], 0)
        links = self.index.copy_links()
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["name"], "ACCOUNT-COPY")
        self.assertEqual(links[0]["status"], "resolved")
        self.assertEqual(links[0]["replacing"], [])

    def test_sql_lookup_matches_natural_language_aliases(self):
        matched = self.index.match_xref_names(
            {"WHERE", "IS", "ACCOUNT", "STATUS", "SET"},
            {"WHERE", "IS", "SET"},
            {"ACCOUNT": "ACCT"},
        )
        self.assertIn("WS-ACCT-STATUS", matched)

    def test_keyword_fallback_searches_indexed_spans(self):
        spans = self.index.search_spans({"MOVE", "WS-ACCT-STATUS"})
        self.assertTrue(any(item[0]["_item_type"] == "statement" for item in spans))

    def test_index_does_not_store_source_text(self):
        with sqlite3.connect(self.index.db_path) as connection:
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(spans)")
            }
            payloads = [row[0] for row in connection.execute("SELECT payload FROM spans")]
        self.assertNotIn("source", columns)
        self.assertTrue(all('"text"' not in payload for payload in payloads))
        self.assertTrue(self.index.matches_snapshot(self.result))


if __name__ == "__main__":
    unittest.main()
