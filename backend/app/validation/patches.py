"""Create reviewable diffs and guard patch application against stale source.

This module is deliberately filesystem-agnostic: callers must explicitly accept
a proposal, and the module returns candidate text without writing any files.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from difflib import unified_diff
from hashlib import sha256
from typing import Any, Callable, Mapping


@dataclass(frozen=True)
class SourceSpan:
    """One-based, inclusive line range in a source file."""

    start_line: int
    end_line: int

    def validate(self, line_count: int) -> str | None:
        if self.start_line < 1 or self.end_line < self.start_line:
            return "Target span must be a non-empty, one-based inclusive range."
        if self.end_line > line_count:
            return f"Target span ends at line {self.end_line}, but source has {line_count} lines."
        return None


@dataclass(frozen=True)
class TestFixture:
    """Small, language-neutral legacy behavior fixture returned with a proposal."""

    setup_input: Any
    expected_behavior: str
    assertions: tuple[str, ...] = ()
    validation_steps: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return the stable JSON-compatible API representation."""
        return asdict(self)


@dataclass(frozen=True)
class PatchProposal:
    """A proposed replacement bound to an exact source snapshot and line span."""

    target_file: str
    target_span: SourceSpan
    original_hash: str
    proposed_replacement: str
    evidence_references: tuple[Mapping[str, Any], ...] = ()
    test_fixture: TestFixture | None = None


@dataclass(frozen=True)
class ValidationResult:
    """Honest parse/check outcome after a candidate patch is assembled."""

    status: str
    parse_status: str
    checks_status: str
    checks_run: tuple[str, ...] = ()
    unavailable_checks: tuple[str, ...] = ()
    messages: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PatchResult:
    """Outcome of a review decision and guarded patch attempt."""

    status: str
    applied: bool
    target_file: str
    original_hash: str
    current_hash: str
    unified_diff: str = ""
    updated_source: str | None = None
    validation: ValidationResult = field(
        default_factory=lambda: ValidationResult(
            status="not_run",
            parse_status="not_run",
            checks_status="not_run",
        )
    )
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sha256_source(source: str) -> str:
    """Hash the exact UTF-8 source text, including line endings and final newline."""
    return sha256(source.encode("utf-8")).hexdigest()


def _replace_span(source: str, span: SourceSpan, replacement: str) -> tuple[str | None, str | None]:
    lines = source.splitlines(keepends=True)
    error = span.validate(len(lines))
    if error:
        return None, error

    # A replacement occupies complete lines. Preserve the original line ending
    # convention when the replacement does not provide a final line ending.
    selected = lines[span.start_line - 1 : span.end_line]
    newline = "\r\n" if any(line.endswith("\r\n") for line in selected) else "\n"
    normalized = replacement.replace("\r\n", "\n").replace("\r", "\n")
    replacement_lines = normalized.splitlines(keepends=True)
    if replacement_lines and not replacement_lines[-1].endswith(("\n", "\r")):
        had_final_newline = selected[-1].endswith(("\n", "\r"))
        if had_final_newline:
            replacement_lines[-1] += newline
    updated = "".join(lines[: span.start_line - 1] + replacement_lines + lines[span.end_line :])
    return updated, None


def generate_unified_diff(
    source: str,
    proposal: PatchProposal,
    *,
    context_lines: int = 3,
) -> str:
    """Generate a standard unified diff for a proposal's target span."""
    updated, error = _replace_span(source, proposal.target_span, proposal.proposed_replacement)
    if error:
        raise ValueError(error)
    assert updated is not None
    return "".join(
        unified_diff(
            source.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=proposal.target_file,
            tofile=proposal.target_file,
            n=context_lines,
        )
    )


def _validation_for(
    updated_source: str,
    reparse: Callable[[str], Any] | None,
    run_checks: Callable[[str], Any] | None,
) -> ValidationResult:
    messages: list[str] = []
    parse_status = "unavailable"
    checks_status = "unavailable"
    checks_run: tuple[str, ...] = ()
    unavailable: tuple[str, ...] = ()

    if reparse is None:
        messages.append("No parser is configured; re-parse was not run.")
    else:
        try:
            parsed = reparse(updated_source)
            if isinstance(parsed, Mapping):
                reported_status = str(parsed.get("status", "")).lower()
                if parsed.get("ok") is False or reported_status in {"failed", "error"}:
                    parse_status = "failed"
                elif reported_status == "partial":
                    parse_status = "partial"
                else:
                    parse_status = "passed"
            else:
                parse_status = "failed" if parsed is False else "passed"
            if parse_status == "failed":
                messages.append("Re-parse reported a failure.")
            elif parse_status == "partial":
                messages.append("Re-parse returned partial results; review parser warnings.")
        except Exception as exc:  # Surface parser errors as validation data.
            parse_status = "failed"
            messages.append(f"Re-parse failed: {exc}")

    if run_checks is None:
        unavailable = ("configured_checks",)
        messages.append("No compiler or test runner is configured; checks were not run.")
    else:
        try:
            result = run_checks(updated_source)
            if isinstance(result, Mapping):
                checks_run = tuple(str(item) for item in result.get("checks_run", ()))
                unavailable = tuple(str(item) for item in result.get("unavailable_checks", ()))
                checks_ok = result.get("ok") is not False
            else:
                checks_ok = result is not False
                checks_run = ("configured_checks",)
            checks_status = "failed" if not checks_ok else ("partial" if unavailable else "passed")
            if unavailable:
                messages.append("Some configured checks are unavailable.")
            if not checks_ok:
                messages.append("One or more configured checks failed.")
        except Exception as exc:
            checks_status = "failed"
            messages.append(f"Configured checks failed: {exc}")

    states = (parse_status, checks_status)
    overall = "failed" if "failed" in states else ("partial" if "unavailable" in states or "partial" in states else "passed")
    return ValidationResult(overall, parse_status, checks_status, checks_run, unavailable, tuple(messages))


def apply_proposal(
    source: str,
    proposal: PatchProposal,
    *,
    accepted: bool,
    reparse: Callable[[str], Any] | None = None,
    run_checks: Callable[[str], Any] | None = None,
) -> PatchResult:
    """Return a candidate patch only after explicit acceptance and safety checks.

    The caller remains responsible for persisting ``updated_source`` after any
    desired validation or further human review. A stale hash or invalid span is
    always blocked, even when the proposal was accepted.
    """
    current_hash = sha256_source(source)
    base = dict(
        target_file=proposal.target_file,
        original_hash=proposal.original_hash,
        current_hash=current_hash,
    )
    if not accepted:
        return PatchResult(
            status="rejected", applied=False, **base,
            message="Proposal was rejected; source was not changed.",
        )
    if current_hash != proposal.original_hash:
        return PatchResult(
            status="stale", applied=False, **base,
            message="Source hash changed since proposal generation; stale patch blocked.",
        )

    updated, error = _replace_span(source, proposal.target_span, proposal.proposed_replacement)
    if error:
        return PatchResult(
            status="invalid_span", applied=False, **base, message=error,
        )
    assert updated is not None
    diff = generate_unified_diff(source, proposal)
    validation = _validation_for(updated, reparse, run_checks)
    return PatchResult(
        status="accepted", applied=True, **base, unified_diff=diff,
        updated_source=updated, validation=validation,
        message="Proposal passed source hash and target span checks; candidate returned for review.",
    )
