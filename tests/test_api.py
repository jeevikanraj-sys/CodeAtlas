"""API behavior checks using in-process endpoint calls."""

import json
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import main  # noqa: E402
from app.ai.groq import _generate_json, generate_edit  # noqa: E402
from app.schemas.api import AskRequest, EditRequest, EditValidationRequest, ParseRequest  # noqa: E402
from app.validation import sha256_source  # noqa: E402

SOURCE = """IDENTIFICATION DIVISION.
PROGRAM-ID. PAYROLL.
DATA DIVISION.
WORKING-STORAGE SECTION.
01 WS-AMOUNT PIC S9(5) COMP-3.
01 WS-STATUS PIC X(10).
PROCEDURE DIVISION.
    MOVE 100 TO WS-AMOUNT.
    MOVE 'VALID' TO WS-STATUS.
    DISPLAY WS-STATUS.
    STOP RUN.
"""


class ApiEndpointTests(unittest.TestCase):
    def test_make_evidence_preserves_relationship_for_trace_to_change(self):
        evidence = main.make_evidence({
            "parser_status": "ok",
            "evidence": [{
                "file": "account-copy.cpy",
                "start_line": 4,
                "end_line": 4,
                "name": "WS-STATUS",
                "source": "05 WS-STATUS PIC X(10).",
                "relationship": "definitions",
            }],
        })
        response = main.ExplanationResponse(answer="Found it.", evidence=evidence)
        self.assertEqual(response.evidence[0].relationship, "definitions")
        self.assertEqual(response.evidence[0].file, "account-copy.cpy")

    def test_health_reports_groq_configuration_without_exposing_credentials(self):
        with patch.object(main, "GROQ_API_KEY", "configured-secret"):
            response = main.health()
        self.assertEqual(
            response,
            {"status": "ok", "groq_configured": True, "registered_languages": ["cobol"]},
        )

    def test_allowed_origins_support_multiple_deployment_hosts(self):
        with patch.dict(os.environ, {"CODEATLAS_ALLOWED_ORIGINS": "https://app.example, https://review.example/"}):
            self.assertEqual(
                main.configured_origins(),
                ["https://app.example", "https://review.example"],
            )

    def test_registered_language_adapter_is_used_by_parse_endpoint(self):
        from pathlib import Path
        from app.parser import register, unregister

        class TestAdapter:
            language = "fortran-test"
            extensions = (".f90",)

            def parse_file(self, path, copybook_dirs=None, base_dir=None, source_format="auto"):
                source = Path(path).read_text(encoding="utf-8")
                return {
                    "schema_version": "0.1.0", "language": self.language,
                    "file": Path(path).name, "kind": "program", "status": "ok",
                    "source_hash": sha256_source(source), "source_format": "free",
                    "line_count": len(source.splitlines()), "divisions": [], "sections": [],
                    "paragraphs": [], "data_items": [], "copy_statements": [],
                    "copybooks": [], "statements": [], "xref": {}, "unresolved": [],
                    "unsupported": [], "warnings": [],
                }

        adapter = TestAdapter()
        register(adapter)
        try:
            response = main.parse_endpoint(
                ParseRequest(filename="sample.f90", source="program demo\nend program demo\n")
            )
            self.assertEqual(response["language"], "fortran-test")
            self.assertEqual(response["status"], "ok")
        finally:
            unregister(adapter.language)

    def test_parse_endpoint(self):
        response = main.parse_endpoint(ParseRequest(filename="PAYROLL.cob", source=SOURCE))
        self.assertEqual(response["status"], "ok")
        self.assertIn("WS-STATUS", [item["name"] for item in response["data_items"]])

    @patch.object(main, "generate_explanation", return_value="WS-STATUS is displayed.")
    def test_ask_endpoint_returns_display_evidence(self, _generate):
        response = main.ask_endpoint(
            AskRequest(
                filename="PAYROLL.cob",
                source=SOURCE,
                query="Explain how WS-STATUS is assigned and displayed.",
            )
        )
        self.assertEqual(response.answer, "WS-STATUS is displayed.")
        self.assertTrue(any(item.start_line == 10 for item in response.evidence))

    @patch.object(main, "generate_edit")
    def test_edit_endpoint_proposes_reviewable_change(self, generate):
        generate.return_value = {
            "target_file": "PAYROLL.cob",
            "start_line": 9,
            "end_line": 9,
            "proposed_replacement": "MOVE 'PENDING' TO WS-STATUS.",
            "expected_behavior": "Status is pending.",
            "setup_input": None,
            "assertions": ["Status is pending"],
            "validation_steps": ["Reparse source"],
        }
        response = main.edit_endpoint(
            EditRequest(
                filename="PAYROLL.cob",
                source=SOURCE,
                query="Change WS-STATUS assignment.",
            )
        )
        self.assertEqual(response.validation_status, "proposal_only")
        self.assertIn("PENDING", response.unified_diff)
        self.assertEqual(response.original_source_hash, sha256_source(SOURCE))

    def _validation_request(self, *, source=SOURCE, accepted=True):
        return EditValidationRequest(
            filename="PAYROLL.cob",
            source=source,
            proposed_replacement="MOVE 'PENDING' TO WS-STATUS.",
            start_line=9,
            end_line=9,
            original_source_hash=sha256_source(SOURCE),
            accepted=accepted,
            evidence_references=[],
        )

    def test_edit_validate_accepts_and_reparses_candidate(self):
        result = main.validate_edit_endpoint(self._validation_request())
        self.assertEqual(result.status, "accepted")
        self.assertTrue(result.applied)
        self.assertIn("PENDING", result.updated_source)
        self.assertEqual(result.validation["parse_status"], "passed")

    def test_edit_validate_rejects_without_candidate(self):
        result = main.validate_edit_endpoint(self._validation_request(accepted=False))
        self.assertEqual(result.status, "rejected")
        self.assertFalse(result.applied)
        self.assertIsNone(result.updated_source)

    def test_edit_validate_blocks_stale_source(self):
        changed = SOURCE.replace("MOVE 100", "MOVE 200")
        result = main.validate_edit_endpoint(self._validation_request(source=changed))
        self.assertEqual(result.status, "stale")
        self.assertFalse(result.applied)
        self.assertIsNone(result.updated_source)

    def test_edit_validate_blocks_changed_target_span(self):
        changed = SOURCE.replace("MOVE 'VALID' TO WS-STATUS", "MOVE 'CLOSED' TO WS-STATUS")
        result = main.validate_edit_endpoint(self._validation_request(source=changed))
        self.assertEqual(result.status, "stale")
        self.assertFalse(result.applied)
        self.assertIsNone(result.updated_source)

    def test_edit_validate_preserves_partial_reparse_status(self):
        with patch.object(
            main,
            "parse_source",
            return_value=({"status": "partial"}, {}),
        ):
            result = main.validate_edit_endpoint(self._validation_request())
        self.assertEqual(result.status, "accepted")
        self.assertEqual(result.validation["parse_status"], "partial")
        self.assertEqual(result.validation["status"], "partial")

    @patch.object(main, "generate_edit")
    def test_day3_validation_demo_flow_reports_each_review_state(self, generate):
        generate.return_value = {
            "target_file": "PAYROLL.cob",
            "start_line": 9,
            "end_line": 9,
            "proposed_replacement": "MOVE 'PENDING' TO WS-STATUS.",
            "expected_behavior": "Status is pending.",
            "setup_input": {"status": "VALID"},
            "assertions": ["WS-STATUS is PENDING"],
            "validation_steps": ["Reparse the modified program"],
        }
        client = TestClient(main.app)
        proposal_response = client.post(
            "/api/edit",
            json={
                "filename": "PAYROLL.cob",
                "source": SOURCE,
                "query": "Change WS-STATUS assignment.",
            },
        )
        self.assertEqual(proposal_response.status_code, 200)
        proposal = proposal_response.json()

        self.assertEqual(proposal["validation_status"], "proposal_only")
        self.assertIn("PENDING", proposal["unified_diff"])
        self.assertEqual(
            {"setup_input", "expected_behavior", "assertions", "validation_steps"},
            set(proposal["test_fixture"]),
        )

        def decision_request(source, accepted):
            return {
                "filename": proposal["target_file"],
                "source": source,
                "proposed_replacement": proposal["proposed_replacement"],
                "start_line": proposal["start_line"],
                "end_line": proposal["end_line"],
                "original_source_hash": proposal["original_source_hash"],
                "accepted": accepted,
                "evidence_references": proposal["evidence_references"],
                "test_fixture": proposal["test_fixture"],
            }

        rejected_request = decision_request(SOURCE, accepted=False)
        rejected_response = client.post("/api/edit/validate", json=rejected_request)
        self.assertEqual(rejected_response.status_code, 200)
        rejected = rejected_response.json()
        self.assertEqual(rejected["status"], "rejected")
        self.assertFalse(rejected["applied"])
        self.assertIsNone(rejected["updated_source"])
        self.assertEqual(SOURCE, rejected_request["source"])

        changed_source = SOURCE.replace(
            "MOVE 'VALID' TO WS-STATUS", "MOVE 'CLOSED' TO WS-STATUS"
        )
        stale_response = client.post(
            "/api/edit/validate", json=decision_request(changed_source, accepted=True)
        )
        self.assertEqual(stale_response.status_code, 200)
        stale = stale_response.json()
        self.assertEqual(stale["status"], "stale")
        self.assertFalse(stale["applied"])
        self.assertIsNone(stale["updated_source"])

        accepted_response = client.post(
            "/api/edit/validate", json=decision_request(SOURCE, accepted=True)
        )
        self.assertEqual(accepted_response.status_code, 200)
        accepted = accepted_response.json()
        self.assertEqual(accepted["status"], "accepted")
        self.assertTrue(accepted["applied"])
        self.assertIn("PENDING", accepted["updated_source"])
        self.assertEqual(accepted["original_hash"], proposal["original_source_hash"])
        self.assertEqual(accepted["current_hash"], proposal["original_source_hash"])
        self.assertEqual("passed", accepted["validation"]["parse_status"])
        self.assertEqual("unavailable", accepted["validation"]["checks_status"])
        self.assertIn("configured_checks", accepted["validation"]["unavailable_checks"])
        self.assertTrue(
            any(
                "No compiler or test runner is configured" in message
                for message in accepted["validation"]["messages"]
            )
        )


class GroqJsonRecoveryTests(unittest.TestCase):
    def test_json_parser_accepts_markdown_fenced_object(self):
        with patch("app.ai.groq._generate", return_value='```json\n{"answer":"ok"}\n```'):
            self.assertEqual(_generate_json("prompt"), {"answer": "ok"})

    def test_edit_json_repair_handles_literal_newline_in_string(self):
        malformed = '{"proposed_replacement": "DISPLAY WS-STATUS.\nSTOP RUN."}'
        repaired = json.dumps({"proposed_replacement": "DISPLAY WS-STATUS.\nSTOP RUN."})
        with patch("app.ai.groq._generate", side_effect=[malformed, repaired]):
            result = _generate_json("generate an edit")
        self.assertEqual(result["proposed_replacement"], "DISPLAY WS-STATUS.\nSTOP RUN.")

    def test_unrepairable_json_returns_upstream_error(self):
        with patch("app.ai.groq._generate", side_effect=["{bad", "{still bad"]):
            with self.assertRaises(HTTPException) as error:
                _generate_json("generate an edit")
        self.assertEqual(error.exception.status_code, 502)


class GroqEditResponseTests(unittest.TestCase):
    def _generate(self, payload):
        with patch("app.ai.groq.GROQ_API_KEY", "configured"), patch(
            "app.ai.groq._generate_json", return_value=payload
        ):
            return generate_edit("change status", "PAYROLL.cob", SOURCE, {}, {})

    def test_missing_source_critical_fields_fail_without_inventing_values(self):
        with self.assertRaisesRegex(ValueError, "missing: start_line, end_line"):
            self._generate(
                {
                    "target_file": "PAYROLL.cob",
                    "proposed_replacement": "MOVE 'PENDING' TO WS-STATUS.",
                    "expected_behavior": "Status is pending.",
                }
            )

    def test_partial_nested_fixture_fields_are_normalized(self):
        result = self._generate(
            {
                "target_file": "PAYROLL.cob",
                "start_line": 9,
                "end_line": 9,
                "proposed_replacement": "MOVE 'PENDING' TO WS-STATUS.",
                "test_fixture": {
                    "expected_behavior": "Status is pending.",
                    "assertions": ["Status is pending"],
                },
            }
        )
        self.assertEqual(result["expected_behavior"], "Status is pending.")
        self.assertEqual(result["assertions"], ["Status is pending"])
        self.assertEqual(result["validation_steps"], [])
        self.assertIsNone(result["setup_input"])

    def test_wrapped_camel_case_edit_is_normalized_without_changing_span(self):
        result = self._generate(
            {
                "proposal": {
                    "targetFile": "PAYROLL.cob",
                    "startLine": 9,
                    "endLine": 10,
                    "proposedReplacement": "MOVE 'PENDING' TO WS-STATUS.",
                    "expectedBehavior": "Status is pending.",
                }
            }
        )
        self.assertEqual((result["start_line"], result["end_line"]), (9, 10))
        self.assertEqual(result["target_file"], "PAYROLL.cob")


if __name__ == "__main__":
    unittest.main()
