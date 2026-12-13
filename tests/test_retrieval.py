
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
                    "id": "stmt-1",
                    "verb": "MOVE",
                    "text": "MOVE 'A' TO ACCT-STATUS",
                    "start_line": 8,
                    "end_line": 8,
                    "file": "account.cob",
                    "reads": [],
                    "writes": ["ACCT-STATUS"],
                },
                {
                    "id": "stmt-2",
                    "verb": "DISPLAY",
                    "text": "DISPLAY ACCT-STATUS",
                    "start_line": 9,
                    "end_line": 9,
                    "file": "account.cob",
                    "reads": ["ACCT-STATUS"],
                    "writes": [],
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
                    "id": "data-1",
                    "name": "ACCT-STATUS",
                    "start_line": 5,
                    "end_line": 5,
                    "file": "account.cob",
                }
            ],
            "xref": {
                "ACCT-STATUS": {
                    "definitions": ["data-1"],
                    "modified": [
                        {
                            "statement": "stmt-1",
                            "file": "account.cob",
                            "line": 8,
                            "verb": "MOVE",
                            "paragraph": "UPDATE-ACCOUNT",
                        }
                    ],
                    "referenced": [
                        {
                            "statement": "stmt-2",
                            "file": "account.cob",
                            "line": 9,
                            "verb": "DISPLAY",
                            "paragraph": "UPDATE-ACCOUNT",
                        }
                    ],
                }
            },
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

    def test_copybook_evidence_uses_its_own_source_file(self):
        parser_result = {
            "file": "account.cob",
            "status": "ok",
            "warnings": [],
            "unresolved": [],
            "statements": [],
            "paragraphs": [],
            "data_items": [
                {
                    "name": "CUSTOMER-BALANCE",
                    "start_line": 3,
                    "end_line": 3,
                    "file": "copybooks/customer.cpy",
                }
            ],
        }

        main_source = """IDENTIFICATION DIVISION.
PROGRAM-ID. ACCOUNT.
DATA DIVISION.
"""

        copybook_source = """01 CUSTOMER-RECORD.
   05 CUSTOMER-ID PIC X(10).
   05 CUSTOMER-BALANCE PIC 9(7)V99.
"""

        result = retrieve_context(
            "CUSTOMER-BALANCE",
            parser_result,
            source_text=main_source,
            source_by_file={
                "copybooks/customer.cpy": copybook_source,
            },
        )

        self.assertEqual(len(result["evidence"]), 1)

        evidence = result["evidence"][0]
        self.assertEqual(evidence["file"], "copybooks/customer.cpy")
        self.assertEqual(evidence["start_line"], 3)
        self.assertIn("CUSTOMER-BALANCE PIC 9(7)V99", evidence["source"])

    def test_natural_language_account_status_query(self):
        result = retrieve_context(
            "Where is account status set?",
            self.parser_result,
            self.source,
        )

        evidence = result["evidence"]
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["relationship"], "modified")
        self.assertEqual(evidence[0]["name"], "MOVE")
        self.assertEqual(evidence[0]["start_line"], 8)

    def test_modified_query_returns_only_modification(self):
        result = retrieve_context(
            "Where is ACCT-STATUS modified?",
            self.parser_result,
            self.source,
        )

        evidence = result["evidence"]

        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["relationship"], "modified")
        self.assertEqual(evidence[0]["name"], "MOVE")
        self.assertEqual(evidence[0]["start_line"], 8)

    def test_assigned_and_displayed_query_includes_display_reference(self):
        result = retrieve_context(
            "Explain how ACCT-STATUS is assigned and displayed.",
            self.parser_result,
            self.source,
        )

        relationships = {item["relationship"] for item in result["evidence"]}
        self.assertIn("modified", relationships)
        self.assertIn("referenced", relationships)
        self.assertTrue(
            any(item["name"] == "DISPLAY" for item in result["evidence"])
        )

    def test_read_query_returns_only_references(self):
        result = retrieve_context(
            "Where is ACCT-STATUS read?",
            self.parser_result,
            self.source,
        )

        evidence = result["evidence"]

        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["relationship"], "referenced")
        self.assertEqual(evidence[0]["name"], "DISPLAY")
        self.assertEqual(evidence[0]["start_line"], 9)

    def test_declaration_query_returns_data_item(self):
        result = retrieve_context(
            "Where is ACCT-STATUS declared?",
            self.parser_result,
            self.source,
        )

        evidence = result["evidence"]

        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["relationship"], "definitions")
        self.assertEqual(evidence[0]["type"], "data_item")
        self.assertEqual(evidence[0]["start_line"], 5)


if __name__ == "__main__":
    unittest.main()
