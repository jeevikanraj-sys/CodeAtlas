"""CodeAtlas source parsers.

    from app.parser import parse_file
    result = parse_file("sample-cobol/account.cob", copybook_dirs=["sample-cobol"])

The result is a plain JSON-ready dict described in docs/parser-result.md.
"""

from .base import LanguageParser, parser_for_path, register, registered_languages, unregister
from .cobol import SCHEMA_VERSION, parse_bytes, parse_file, parse_text

__all__ = [
    "SCHEMA_VERSION",
    "LanguageParser",
    "parse_bytes",
    "parse_file",
    "parse_text",
    "parser_for_path",
    "register",
    "unregister",
    "registered_languages",
]
