from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class ParserResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: str
    language: str
    file: str
    kind: str
    status: Literal["ok", "partial", "failed"]
    source_hash: str
    source_format: str
    line_count: int
    divisions: list[dict[str, Any]] = Field(default_factory=list)
    sections: list[dict[str, Any]] = Field(default_factory=list)
    paragraphs: list[dict[str, Any]] = Field(default_factory=list)
    data_items: list[dict[str, Any]] = Field(default_factory=list)
    copy_statements: list[dict[str, Any]] = Field(default_factory=list)
    copybooks: list[dict[str, Any]] = Field(default_factory=list)
    statements: list[dict[str, Any]] = Field(default_factory=list)
    unresolved: list[Any] = Field(default_factory=list)
    unsupported: list[Any] = Field(default_factory=list)
    warnings: list[Any] = Field(default_factory=list)


class Evidence(BaseModel):
    file: str
    start_line: int
    end_line: int
    symbol: str | None = None
    parser_status: str


class ExplanationResponse(BaseModel):
    answer: str
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class TestFixture(BaseModel):
    setup: str | None = None
    input: str | None = None
    expected_behavior: str | None = None
    assertions: list[str] = Field(default_factory=list)


class ProposedEditResponse(BaseModel):
    target_file: str
    start_line: int
    end_line: int
    original_source_hash: str
    proposed_replacement: str
    unified_diff: str
    evidence_references: list[Evidence] = Field(default_factory=list)
    test_fixture: TestFixture
    validation_status: str
    unavailable_checks: list[str] = Field(default_factory=list)