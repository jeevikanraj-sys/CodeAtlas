"""Language adapter boundary.

CodeAtlas ships a COBOL parser only. Another language (for example Fortran)
is added by writing an adapter with the same ``parse_file`` signature that
returns the same top-level result keys, then registering it. Retrieval,
editing, diff and validation code depend only on that result shape:

    schema_version, language, file, kind, status, source_hash, line_count,
    divisions, sections, paragraphs   (structural units with line spans)
    data_items                        (declared data with file/line spans)
    copy_statements, copybooks        (include/dependency links)
    statements, xref                  (where names are read or modified)
    unresolved, unsupported, warnings (what the parser could not establish)

Languages without a concept (e.g. divisions) return an empty list for it.
"""

from __future__ import annotations

import os
from typing import Iterable, Protocol


class LanguageParser(Protocol):
    language: str
    extensions: tuple[str, ...]

    def parse_file(self, path: str, copybook_dirs: Iterable[str] | None = None,
                   base_dir: str | None = None, source_format: str = "auto") -> dict: ...


_REGISTRY: dict[str, LanguageParser] = {}


def register(parser: LanguageParser) -> None:
    _REGISTRY[parser.language] = parser


def unregister(language: str) -> None:
    """Remove a parser adapter, primarily for tests and plugin lifecycle."""
    _REGISTRY.pop(language, None)


def registered_languages() -> list[str]:
    return sorted(_REGISTRY)


def parser_for_path(path: str) -> LanguageParser | None:
    ext = os.path.splitext(path)[1].lower()
    for parser in _REGISTRY.values():
        if ext in parser.extensions:
            return parser
    return None


class CobolParser:
    language = "cobol"
    extensions = (".cob", ".cbl", ".cobol", ".cpy", ".copy")

    def parse_file(self, path, copybook_dirs=None, base_dir=None, source_format="auto") -> dict:
        from .cobol import parse_file

        return parse_file(
            path, copybook_dirs=copybook_dirs, base_dir=base_dir,
            source_format=source_format,
        )


register(CobolParser())
