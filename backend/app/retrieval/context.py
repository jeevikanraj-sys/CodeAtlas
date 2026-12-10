
import re
from typing import Any


def tokenize(text: str) -> set[str]:
    """Convert a query or source identifier into searchable tokens."""
    return {
        token.upper()
        for token in re.findall(r"[A-Z0-9][A-Z0-9-]*", text)
        if len(token) > 1
    }


def retrieve_context(
    query: str,
    parser_result: dict[str, Any],
    source_text: str,
    max_results: int = 10,
) -> dict[str, Any]:
    """
    Retrieve source-grounded COBOL context relevant to a query.

    Uses parser metadata to identify relevant statements, paragraphs
    and data items, then attaches the original source lines.
    """
    query_tokens = tokenize(query)
    source_lines = source_text.splitlines()

    results = []

    collections = [
        ("statement", parser_result.get("statements", [])),
        ("paragraph", parser_result.get("paragraphs", [])),
        ("data_item", parser_result.get("data_items", [])),
    ]

    for item_type, items in collections:
        for item in items:
            searchable_text = " ".join(
                str(item.get(key, ""))
                for key in (
                    "name", "verb", "text", "paragraph",
                    "section", "path", "picture", "usage"
                )
            )

            item_tokens = tokenize(searchable_text)
            matched_tokens = query_tokens & item_tokens

            if not matched_tokens:
                continue

            start = item.get("start_line")
            end = item.get("end_line", start)

            if not isinstance(start, int) or not isinstance(end, int):
                continue

            if start < 1 or end < start or end > len(source_lines):
                continue

            results.append({
                "type": item_type,
                "file": item.get("file", parser_result.get("file")),
                "name": item.get("name") or item.get("verb"),
                "start_line": start,
                "end_line": end,
                "source": "\n".join(source_lines[start - 1:end]),
                "matched_tokens": sorted(matched_tokens),
            })

    results.sort(
        key=lambda item: (
            -len(item["matched_tokens"]),
            item["start_line"],
        )
    )

    return {
        "query": query,
        "file": parser_result.get("file"),
        "parser_status": parser_result.get("status", "unknown"),
        "evidence": results[:max_results],
        "warnings": parser_result.get("warnings", []),
        "unresolved": parser_result.get("unresolved", []),
    }
