
import unittest

from backend.app.retrieval.context import retrieve_context, tokenize


class TestContextRetrieval(unittest.TestCase):

    def setUp(self):
        self.source = """IDENTIFICATION DIVISION.
PROGRAM-ID. ACCOUNT.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 ACCT-STATUS PIC X.
PROCEDURE DIVISION.
UPDATE-ACCOUNT.
    MOVE 'A' TO ACCT-STATUS.
    DISPLAY ACCT-STATUS.
    STOP RUN.
"""

        self.parser_result = {
            "file": "account.cob",
            "status": "ok",
            "warnings": [],
            "unresolved": [],
            "statements": [
                {
                    "verb": "MOVE",
                    "text": "MOVE 'A' TO ACCT-STATUS",
                    "start_line": 8,
                    "end_line": 8,
                    "file": "account.cob",
                },
                {
                    "verb": "DISPLAY",
                    "text": "DISPLAY ACCT-STATUS",
                    "start_line": 9,
                    "end_line": 9,
                    "file": "account.cob",
                },
            ],
            "paragraphs": [
                {
                    "name": "UPDATE-ACCOUNT",
                    "start_line": 7,
                    "end_line": 10,
                    "file": "account.cob",
                }
            ],
            "data_items": [
                {
                    "name": "ACCT-STATUS",
                    "start_line": 5,
                    "end_line": 5,
                    "file": "account.cob",
                }
            ],
        }

    def test_tokenize(self):
        tokens = tokenize("UPDATE ACCT-STATUS")
        self.assertIn("UPDATE", tokens)
        self.assertIn("ACCT-STATUS", tokens)

    def test_retrieve_matching_statements(self):
        result = retrieve_context(
            "ACCT-STATUS",
            self.parser_result,
            self.source,
        )

        self.assertGreater(len(result["evidence"]), 0)
        self.assertEqual(result["parser_status"], "ok")

    def test_evidence_contains_correct_source_lines(self):
        result = retrieve_context(
            "DISPLAY ACCT-STATUS",
            self.parser_result,
            self.source,
        )

        matching = [
            item for item in result["evidence"]
            if item["type"] == "statement"
            and item["name"] == "DISPLAY"
        ]

        self.assertEqual(len(matching), 1)
        self.assertEqual(matching[0]["start_line"], 9)
        self.assertIn("DISPLAY ACCT-STATUS", matching[0]["source"])

    def test_unmatched_query_returns_empty_evidence(self):
        result = retrieve_context(
            "CUSTOMER-ADDRESS",
            self.parser_result,
            self.source,
        )

        self.assertEqual(result["evidence"], [])


if __name__ == "__main__":
    unittest.main()
