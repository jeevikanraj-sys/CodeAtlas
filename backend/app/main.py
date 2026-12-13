
import logging
import os
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.ai import generate_edit, generate_explanation
from app.ai.groq import GROQ_API_KEY
from app.parser import parser_for_path, registered_languages
from app.retrieval.context import retrieve_context
from app.schemas.api import (
    AskRequest,
    EditDecisionResponse,
    EditRequest,
    EditValidationRequest,
    ExplanationResponse,
    ParseRequest,
    ParserResponse,
    ProposedEditResponse,
)
from app.validation import (
    PatchProposal,
    SourceSpan,
    TestFixture as ValidationTestFixture,
    apply_proposal,
    generate_unified_diff,
    sha256_source,
)

logger = logging.getLogger(__name__)


def configured_origins() -> list[str]:
    raw_origins = os.getenv("CODEATLAS_ALLOWED_ORIGINS", "http://localhost:5173")
    return [origin.strip().rstrip("/") for origin in raw_origins.split(",") if origin.strip()]

app = FastAPI(
    title="CodeAtlas API",
    description="AI-powered coding assistant for legacy COBOL programs.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def validate_filename(filename: str) -> str:
    """Accept a single safe filename, not an arbitrary filesystem path."""
    if not filename or filename in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    path = PurePosixPath(filename)

    if path.is_absolute() or len(path.parts) != 1 or ".." in path.parts:
        raise HTTPException(
            status_code=400,
            detail="Only a single filename is allowed.",
        )

    return filename


def write_copybooks(root: Path, copybooks: dict[str, str], main_filename: str):
    """Write supplied COPYBOOK contents into the temporary project directory."""
    sources = {}

    for filename, content in copybooks.items():
        if not filename or filename in {".", ".."}:
            raise HTTPException(status_code=400, detail="Invalid COPYBOOK filename.")

        path = PurePosixPath(filename)

        if path.is_absolute() or ".." in path.parts:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid COPYBOOK path: {filename}",
            )

        if len(path.parts) != 1:
            raise HTTPException(
                status_code=400,
                detail="COPYBOOK filenames must not contain directories.",
            )

        if filename == main_filename:
            raise HTTPException(
                status_code=400,
                detail="A COPYBOOK cannot overwrite the main source file.",
            )

        (root / filename).write_text(content, encoding="utf-8")
        sources[filename] = content

    return sources


def parse_source(
    filename: str,
    source: str,
    source_format: str = "auto",
    copybooks: dict[str, str] | None = None,
):
    """Parse source and supplied COPYBOOKs inside an isolated temporary directory."""
    filename = validate_filename(filename)
    copybooks = copybooks or {}

    with TemporaryDirectory(prefix="codeatlas-") as temporary_directory:
        root = Path(temporary_directory)
        source_path = root / filename

        source_path.write_text(source, encoding="utf-8")
        copybook_sources = write_copybooks(root, copybooks, filename)

        parser = parser_for_path(str(source_path))
        if parser is None:
            extension = source_path.suffix or "(no extension)"
            raise HTTPException(
                status_code=422,
                detail=f"No language parser is registered for {extension}.",
            )
        result = parser.parse_file(
            source_path,
            copybook_dirs=[root, root / "copybooks"],
            base_dir=root,
            source_format=source_format,
        )

        return result, copybook_sources


def format_warning(item: Any) -> str:
    """Turn parser warning records into readable API warning text."""
    if not isinstance(item, dict):
        return str(item)

    kind = str(item.get("kind") or item.get("severity") or "Parser warning").replace("_", " ").title()
    name = item.get("name") or item.get("construct")
    message = item.get("reason") or item.get("message") or "Review this parser result."
    locations = item.get("locations") or []
    if locations:
        location = locations[0]
        file_name = location.get("file") or item.get("file")
        line = location.get("line") or location.get("start_line") or item.get("line") or item.get("start_line")
    else:
        file_name = item.get("file")
        line = item.get("line") or item.get("start_line")
    label = f" {name}" if name else ""
    where = f" ({file_name}:{line})" if file_name and line else (f" ({file_name})" if file_name else "")
    return f"{kind}{label}: {message}{where}"


def make_evidence(context: dict) -> list[dict]:
    """Convert retrieval evidence into API evidence records."""
    evidence_items = []

    for item in context.get("evidence", []):
        evidence_items.append(
            {
                "file": item.get("file", ""),
                "start_line": item.get("start_line", item.get("line", 1)),
                "end_line": item.get(
                    "end_line",
                    item.get("start_line", item.get("line", 1)),
                ),
                "symbol": item.get("symbol") or item.get("name"),
                "excerpt": item.get("source"),
                "parser_status": context.get("parser_status", "unknown"),
                "relationship": item.get("relationship"),
            }
        )

    return evidence_items


def make_test_fixture(fixture: dict) -> ValidationTestFixture:
    """Convert the generated fixture into the validation module's dataclass."""
    return ValidationTestFixture(
        setup_input=fixture.get("setup_input"),
        expected_behavior=fixture["expected_behavior"],
        assertions=tuple(fixture.get("assertions", [])),
        validation_steps=tuple(fixture.get("validation_steps", [])),
    )


@app.get("/")
def root():
    return {"message": "CodeAtlas API is running."}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "groq_configured": bool(GROQ_API_KEY),
        "registered_languages": registered_languages(),
    }


@app.post("/api/parse", response_model=ParserResponse)
def parse_endpoint(request: ParseRequest):
    try:
        parser_result, _ = parse_source(
            filename=request.filename,
            source=request.source,
            source_format=request.source_format,
            copybooks=request.copybooks,
        )
        return parser_result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Parsing failed.")
        raise HTTPException(
            status_code=500,
            detail=f"Parsing failed: {exc}",
        ) from exc


@app.post("/api/ask", response_model=ExplanationResponse)
def ask_endpoint(request: AskRequest):
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    try:
        parser_result, copybook_sources = parse_source(
            filename=request.filename,
            source=request.source,
            source_format=request.source_format,
            copybooks=request.copybooks,
        )

        if parser_result.get("status") == "failed":
            raise HTTPException(
                status_code=422,
                detail="The source could not be parsed.",
            )

        context = retrieve_context(
            request.query,
            parser_result,
            source_text=request.source,
            source_by_file=copybook_sources,
        )

        evidence = make_evidence(context)

        warnings = list(context.get("warnings", []))
        warnings.extend(parser_result.get("unresolved", []))
        warnings.extend(parser_result.get("unsupported", []))

        if parser_result.get("status") == "partial":
            warnings.append(
                "The parser returned partial results. Some syntax may not be understood."
            )

        if not evidence:
            answer = (
                "I couldn't find relevant source evidence for this question. "
                "Try asking about a specific data item, paragraph, or COBOL statement."
            )
            warnings.append(
                "No relevant source evidence was retrieved. "
                "The AI explanation was not generated."
            )
        else:
            try:
                answer = generate_explanation(request.query, context)

                if not isinstance(answer, str) or not answer.strip():
                    raise RuntimeError("AI provider returned an empty explanation.")

            except Exception:
                logger.exception("AI explanation generation failed.")
                answer = (
                    "AI explanation is currently unavailable. "
                    "The retrieved source evidence is included below."
                )
                warnings.append(
                    "The AI provider could not generate an explanation. "
                    "This response contains retrieved evidence only."
                )

        return ExplanationResponse(
            answer=answer,
            evidence=evidence,
            warnings=[format_warning(item) for item in warnings],
        )

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Question answering failed.")
        raise HTTPException(
            status_code=500,
            detail=f"Unable to answer the question: {exc}",
        ) from exc


@app.post("/api/edit", response_model=ProposedEditResponse)
def edit_endpoint(request: EditRequest):
    """Generate a proposed edit without modifying the original source."""
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Edit request cannot be empty.")

    try:
        parser_result, copybook_sources = parse_source(
            filename=request.filename,
            source=request.source,
            source_format=request.source_format,
            copybooks=request.copybooks,
        )

        if parser_result.get("status") == "failed":
            raise HTTPException(
                status_code=422,
                detail="The source could not be parsed. An edit cannot be proposed safely.",
            )

        context = retrieve_context(
            request.query,
            parser_result,
            source_text=request.source,
            source_by_file=copybook_sources,
        )

        evidence = make_evidence(context)

        if not evidence:
            raise HTTPException(
                status_code=422,
                detail=(
                    "No relevant source evidence was found. "
                    "CodeAtlas cannot safely propose an edit without supporting evidence."
                ),
            )

        proposal_data = generate_edit(
            query=request.query,
            filename=request.filename,
            source=request.source,
            parser_result=parser_result,
            context=context,
        )

        target_file = proposal_data["target_file"]
        if target_file != request.filename:
            raise HTTPException(
                status_code=422,
                detail="The generated proposal targets an unsupported file.",
            )

        start_line = proposal_data["start_line"]
        end_line = proposal_data["end_line"]

        line_count = len(request.source.splitlines())

        if (
            start_line < 1
            or end_line < start_line
            or end_line > line_count
        ):
            raise HTTPException(
                status_code=422,
                detail="The generated edit contains an invalid source line range.",
            )

        replacement = proposal_data["proposed_replacement"]
        if not replacement.strip():
            raise HTTPException(
                status_code=422,
                detail="The generated replacement is empty.",
            )

        fixture_data = proposal_data.get("test_fixture") or {
            "expected_behavior": proposal_data.get(
                "expected_behavior",
                "The modified program should preserve the requested behavior.",
            ),
            "setup_input": proposal_data.get("setup_input"),
            "assertions": proposal_data.get("assertions", []),
            "validation_steps": proposal_data.get("validation_steps", []),
        }

        fixture = make_test_fixture(fixture_data)

        patch_proposal = PatchProposal(
            target_file=target_file,
            target_span=SourceSpan(
                start_line=start_line,
                end_line=end_line,
            ),
            original_hash=sha256_source(request.source),
            proposed_replacement=replacement,
            evidence_references=tuple(evidence),
            test_fixture=fixture,
        )

        diff = generate_unified_diff(request.source, patch_proposal)

        return ProposedEditResponse(
            target_file=target_file,
            start_line=start_line,
            end_line=end_line,
            original_source_hash=sha256_source(request.source),
            proposed_replacement=replacement,
            unified_diff=diff,
            evidence_references=evidence,
            test_fixture=fixture.to_dict(),
            validation_status="proposal_only",
            unavailable_checks=[
                "Compiler execution is not configured.",
                "Automated test execution is not configured.",
            ],
        )

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Edit proposal generation failed.")
        raise HTTPException(
            status_code=500,
            detail=f"Unable to generate edit proposal: {exc}",
        ) from exc


@app.post("/api/edit/validate", response_model=EditDecisionResponse)
def validate_edit_endpoint(request: EditValidationRequest):
    """Accept or reject a proposal, checking source freshness and reparsing candidates."""
    try:
        filename = validate_filename(request.filename)

        proposal = PatchProposal(
            target_file=filename,
            target_span=SourceSpan(
                start_line=request.start_line,
                end_line=request.end_line,
            ),
            original_hash=request.original_source_hash,
            proposed_replacement=request.proposed_replacement,
            evidence_references=tuple(request.evidence_references),
            test_fixture=(
                make_test_fixture(request.test_fixture)
                if request.test_fixture
                else None
            ),
        )

        def reparse_candidate(candidate_source: str):
            try:
                candidate_result, _ = parse_source(
                    filename=filename,
                    source=candidate_source,
                    source_format=request.source_format,
                    copybooks=request.copybooks,
                )

                return {
                    "ok": candidate_result.get("status") != "failed",
                    "status": candidate_result.get("status", "unknown"),
                }
            except Exception as exc:
                logger.exception("Candidate reparse failed.")
                return {
                    "ok": False,
                    "message": str(exc),
                }

        result = apply_proposal(
            request.source,
            proposal,
            accepted=request.accepted,
            reparse=reparse_candidate if request.accepted else None,
        )

        validation_data = {
            "status": result.validation.status,
            "parse_status": result.validation.parse_status,
            "checks_status": result.validation.checks_status,
            "checks_run": list(result.validation.checks_run),
            "unavailable_checks": list(result.validation.unavailable_checks),
            "messages": list(result.validation.messages),
        }

        return EditDecisionResponse(
            status=result.status,
            applied=result.applied,
            target_file=result.target_file,
            original_hash=result.original_hash,
            current_hash=result.current_hash,
            unified_diff=result.unified_diff,
            updated_source=result.updated_source,
            validation=validation_data,
            message=result.message,
        )

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Edit validation failed.")
        raise HTTPException(
            status_code=500,
            detail=f"Unable to validate edit: {exc}",
        ) from exc
