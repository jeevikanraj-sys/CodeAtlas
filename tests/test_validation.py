"""Focused checks for diff generation and stale patch protection."""

import unittest

from backend.app.validation import (
    PatchProposal,
    SourceSpan,
    TestFixture as ProposalFixture,
    apply_proposal,
    generate_unified_diff,
    sha256_source,
)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.source = "DISPLAY 'ACTIVE'.\nSTOP RUN.\n"
        self.proposal = PatchProposal(
            target_file="sample-cobol/account.cob",
            target_span=SourceSpan(1, 1),
            original_hash=sha256_source(self.source),
            proposed_replacement="DISPLAY 'CLOSED'.",
            test_fixture=ProposalFixture(
                setup_input={"account_status": "INACTIVE"},
                expected_behavior="The account is reported as CLOSED.",
                assertions=("Output contains CLOSED",),
                validation_steps=("Run the account-status sample",),
            ),
        )

    def test_unified_diff_targets_the_proposed_file_and_lines(self):
        diff = generate_unified_diff(self.source, self.proposal)
        self.assertIn("--- sample-cobol/account.cob", diff)
        self.assertIn("-DISPLAY 'ACTIVE'.", diff)
        self.assertIn("+DISPLAY 'CLOSED'.", diff)

    def test_stale_source_is_blocked_before_candidate_is_returned(self):
        result = apply_proposal(
            self.source.replace("ACTIVE", "PENDING"), self.proposal, accepted=True
        )
        self.assertEqual("stale", result.status)
        self.assertFalse(result.applied)
        self.assertIsNone(result.updated_source)
        self.assertIn("stale patch blocked", result.message)

    def test_rejection_never_returns_updated_source(self):
        result = apply_proposal(self.source, self.proposal, accepted=False)
        self.assertEqual("rejected", result.status)
        self.assertFalse(result.applied)
        self.assertIsNone(result.updated_source)

    def test_accepted_patch_reparses_and_reports_missing_check_tools(self):
        reparsed = []
        result = apply_proposal(
            self.source,
            self.proposal,
            accepted=True,
            reparse=lambda candidate: reparsed.append(candidate) or {"ok": True},
        )
        self.assertTrue(result.applied)
        self.assertEqual("DISPLAY 'CLOSED'.\nSTOP RUN.\n", result.updated_source)
        self.assertEqual([result.updated_source], reparsed)
        self.assertEqual("passed", result.validation.parse_status)
        self.assertEqual("unavailable", result.validation.checks_status)
        self.assertEqual(("configured_checks",), result.validation.unavailable_checks)

    def test_partial_reparse_is_not_reported_as_fully_passed(self):
        result = apply_proposal(
            self.source,
            self.proposal,
            accepted=True,
            reparse=lambda candidate: {"ok": True, "status": "partial"},
        )
        self.assertEqual("partial", result.validation.parse_status)
        self.assertEqual("partial", result.validation.status)
        self.assertTrue(any("partial results" in message for message in result.validation.messages))

    def test_out_of_range_target_span_is_rejected(self):
        invalid = PatchProposal(
            target_file=self.proposal.target_file,
            target_span=SourceSpan(2, 5),
            original_hash=self.proposal.original_hash,
            proposed_replacement="DISPLAY 'CLOSED'.",
        )
        result = apply_proposal(self.source, invalid, accepted=True)
        self.assertEqual("invalid_span", result.status)
        self.assertFalse(result.applied)

    def test_fixture_uses_shared_contract_field_names(self):
        fixture = self.proposal.test_fixture
        self.assertEqual(
            {"setup_input", "expected_behavior", "assertions", "validation_steps"},
            set(fixture.to_dict()),
        )


if __name__ == "__main__":
    unittest.main()
