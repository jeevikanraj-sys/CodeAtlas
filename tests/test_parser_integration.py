"""Parser <-> API contract checks on the shared account-status sample.

Run from the repository root:

    python -m unittest tests.test_parser_integration -v

The API round-trip tests are skipped when FastAPI is not installed.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app.parser import parse_file  # noqa: E402

SAMPLE_DIR = os.path.join(ROOT, "sample-cobol")
PROGRAM = os.path.join(SAMPLE_DIR, "account.cob")
COPYBOOK = os.path.join(SAMPLE_DIR, "account-copy.cpy")
EXAMPLES = os.path.join(ROOT, "docs", "examples")
OK_EXAMPLE = os.path.join(EXAMPLES, "parser-result-account.json")
MISSING_EXAMPLE = os.path.join(EXAMPLES, "parser-result-account-unresolved-copybook.json")

# Fields whose value depends on the machine's directories, not on the source.
MACHINE_FIELDS = ("copybook_search_path",)

try:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.schemas.api import ParserResponse
except ImportError:  # backend requirements not installed
    TestClient = None


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def portable(result):
    return {k: v for k, v in result.items() if k not in MACHINE_FIELDS}


def parse_sample():
    return parse_file(PROGRAM, base_dir=SAMPLE_DIR)


def parse_sample_without_copybook():
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(PROGRAM, d)
        return parse_file(os.path.join(d, "account.cob"), base_dir=d)


class SampleSpansTest(unittest.TestCase):
    """Every span in the parser output must point at the text it describes."""

    @classmethod
    def setUpClass(cls):
        cls.r = parse_sample()
        cls.lines = {
            "account.cob": read(PROGRAM).splitlines(),
            "account-copy.cpy": read(COPYBOOK).splitlines(),
        }

    def line(self, file, n):
        lines = self.lines[file]
        self.assertTrue(1 <= n <= len(lines), f"{file}:{n} is outside the file")
        return lines[n - 1].upper()

    def test_sample_parses_cleanly(self):
        self.assertEqual(self.r["status"], "ok")
        self.assertEqual(self.r["program_id"], "ACCOUNT-STATUS")
        self.assertEqual(self.r["unresolved"], [])

    def test_copybook_link_keeps_both_locations(self):
        (copy,) = self.r["copy_statements"]
        self.assertEqual((copy["file"], copy["start_line"], copy["status"], copy["resolved_path"]),
                         ("account.cob", 5, "resolved", "account-copy.cpy"))
        self.assertIn("COPY ACCOUNT-COPY", self.line("account.cob", copy["start_line"]))

    def test_data_item_spans_point_at_their_names(self):
        for item in self.r["data_items"]:
            self.assertEqual(item["file"], "account-copy.cpy")
            self.assertIn(item["name"], self.line(item["file"], item["start_line"]))

    def test_statement_spans_point_at_their_verbs(self):
        for stmt in self.r["statements"]:
            first = self.line(stmt["file"], stmt["start_line"])
            self.assertIn(stmt["verb"], first)
            self.assertEqual(stmt["start_line"], stmt["end_line"], stmt["text"])
            self.assertNotIn("END-IF", stmt["text"])

    def test_structure_spans(self):
        for rec in self.r["divisions"] + self.r["sections"] + self.r["paragraphs"]:
            self.assertIn(rec["name"], self.line("account.cob", rec["start_line"]))
            self.assertLessEqual(rec["start_line"], rec["end_line"])

    def test_where_is_account_status_set(self):
        modified = self.r["xref"]["WS-ACCT-STATUS"]["modified"]
        self.assertEqual([(m["file"], m["line"]) for m in modified], [("account.cob", 9), ("account.cob", 11)])
        for m in modified:
            self.assertIn("TO WS-ACCT-STATUS", self.line(m["file"], m["line"]))


class ExampleFilesTest(unittest.TestCase):
    """docs/examples must match what the parser produces today."""

    def test_ok_example_is_current(self):
        self.assertEqual(portable(load(OK_EXAMPLE)), portable(parse_sample()))

    def test_unresolved_example_is_current(self):
        example = load(MISSING_EXAMPLE)
        self.assertEqual(portable(example), portable(parse_sample_without_copybook()))
        self.assertEqual(example["status"], "partial")
        self.assertEqual({(u["kind"], u["name"]) for u in example["unresolved"]}, {
            ("copybook", "ACCOUNT-COPY"),
            ("data-name", "WS-ACTIVE-FLAG"),
            ("data-name", "WS-ACCT-STATUS"),
        })


@unittest.skipIf(TestClient is None, "FastAPI not installed (pip install -r backend/requirements.txt)")
class ApiRoundTripTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.source = read(PROGRAM)
        cls.copybook = read(COPYBOOK)

    def post_parse(self, copybooks):
        response = self.client.post("/api/parse", json={
            "filename": "account.cob", "source": self.source, "copybooks": copybooks,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_parse_endpoint_returns_parser_output_unchanged(self):
        body = self.post_parse({"account-copy.cpy": self.copybook})
        ParserResponse.model_validate(body)
        self.assertEqual(portable(body), portable(load(OK_EXAMPLE)))

    def test_unresolved_copybook_survives_the_api(self):
        body = self.post_parse({})
        self.assertEqual(body["status"], "partial")
        self.assertEqual(portable(body), portable(load(MISSING_EXAMPLE)))

    def test_copybook_name_matching_is_case_insensitive(self):
        body = self.post_parse({"ACCOUNT-COPY.CPY": self.copybook})
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["copy_statements"][0]["resolved_path"], "ACCOUNT-COPY.CPY")


if __name__ == "__main__":
    unittest.main()
