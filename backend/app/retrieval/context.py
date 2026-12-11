
import re
from typing import Any


def tokenize(text: str) -> set[str]:
    return {
        token.upper()
        for token in re.findall(r"[A-Z0-9][A-Z0-9-]*", text)
        if len(token) > 1
    }


def detect_intent(query: str) -> str:
    """Identify what the user wants to know about a COBOL variable."""

    text = query.lower()

    asks_about_modifications = bool(
        re.search(
            r"\b(modif(?:y|ied|ies|ication)|chang(?:e|ed|es)|"
            r"updat(?:e|ed|es)|writ(?:e|s|ten)|assign(?:ed)?|set)\b",
            text,
        )
    )
    asks_about_references = bool(
        re.search(
            r"\b(read|reads|reading|referenc(?:e|ed|es)|"
            r"display(?:ed|s)?|access(?:ed|es)?)\b",
            text,
        )
    )
    if asks_about_modifications and asks_about_references:
        return "all"
    if asks_about_modifications:
        return "modified"

    if re.search(
        r"\b(declar(?:e|ed|ation)|defin(?:e|ed|ition)|"
        r"initiali[sz](?:e|ed|ation))\b",
        text,
    ):
        return "definitions"

    if asks_about_references:
        return "referenced"

    return "all"


def build_evidence(
    item_type: str,
    item: dict[str, Any],
    source_by_file: dict[str, str],
    matched_tokens: set[str],
    main_file: str | None,
) -> dict[str, Any] | None:
    """Build evidence using the original physical source lines."""

    file_name = item.get("file", main_file)
    file_source = source_by_file.get(file_name)

    if file_source is None:
        return None

    source_lines = file_source.splitlines()

    start = item.get("start_line", item.get("line"))
    end = item.get("end_line", start)

    if not isinstance(start, int) or not isinstance(end, int):
        return None

    if start < 1 or end < start or end > len(source_lines):
        return None

    return {
        "type": item_type,
        "file": file_name,
        "name": item.get("name") or item.get("verb"),
        "start_line": start,
        "end_line": end,
        "source": "\n".join(source_lines[start - 1:end]),
        "matched_tokens": sorted(matched_tokens),
    }


def retrieve_from_xref(
    query_tokens: set[str],
    parser_result: dict[str, Any],
    source_by_file: dict[str, str],
    main_file: str | None,
    intent: str,
) -> tuple[list[dict[str, Any]], set[str]]:
    """Retrieve exact declarations, modifications and references."""

    xref = parser_result.get("xref", {})
    matching_names = query_tokens.intersection(xref.keys())

    if not matching_names:
        return [], set()

    statements = {
        statement.get("id"): statement
        for statement in parser_result.get("statements", [])
    }

    data_items = {
        item.get("id"): item
        for item in parser_result.get("data_items", [])
    }

    results = []
    missing_files = set()

    relationships = (
        ["definitions", "modified", "referenced"]
        if intent == "all"
        else [intent]
    )

    for variable_name in matching_names:
        variable_info = xref[variable_name]

        for relationship in relationships:
            entries = variable_info.get(relationship, [])

            for entry in entries:
                if relationship == "definitions":
                    item = data_items.get(entry)

                    if item is None:
                        continue

                    evidence = build_evidence(
                        "data_item",
                        item,
                        source_by_file,
                        {variable_name},
                        main_file,
                    )

                else:
                    statement = statements.get(entry.get("statement"))

                    # The xref line remains usable even if the statement
                    # record cannot be found.
                    item = statement or entry

                    evidence = build_evidence(
                        "statement",
                        item,
                        source_by_file,
                        {variable_name},
                        main_file,
                    )

                if evidence is None:
                    file_name = (
                        item.get("file", main_file)
                        if isinstance(item, dict)
                        else main_file
                    )
                    if file_name:
                        missing_files.add(file_name)
                    continue

                evidence["relationship"] = relationship
                results.append(evidence)

    return results, missing_files


def retrieve_context(
    query: str,
    parser_result: dict[str, Any],
    source_text: str | None = None,
    max_results: int = 10,
    source_by_file: dict[str, str] | None = None,
) -> dict[str, Any]:

    query_tokens = tokenize(query)
    source_by_file = dict(source_by_file or {})

    main_file = parser_result.get("file")

    if source_text is not None and main_file:
        source_by_file.setdefault(main_file, source_text)

    warnings = list(parser_result.get("warnings", []))
    missing_files = set()

    intent = detect_intent(query)

    # First try exact parser cross-reference retrieval.
    evidence, missing = retrieve_from_xref(
        query_tokens=query_tokens,
        parser_result=parser_result,
        source_by_file=source_by_file,
        main_file=main_file,
        intent=intent,
    )

    missing_files.update(missing)

    # If no exact variable cross-reference was found, use the
    # original keyword-based retrieval as a fallback.
    if not evidence:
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
                        "name",
                        "verb",
                        "text",
                        "paragraph",
                        "section",
                        "path",
                        "picture",
                        "usage",
                    )
                )

                matched_tokens = query_tokens & tokenize(searchable_text)

                if not matched_tokens:
                    continue

                result = build_evidence(
                    item_type,
                    item,
                    source_by_file,
                    matched_tokens,
                    main_file,
                )

                if result is None:
                    file_name = item.get("file", main_file)
                    if file_name:
                        missing_files.add(file_name)
                    continue

                evidence.append(result)

    if missing_files:
        warnings.append(
            "Source text unavailable for: "
            + ", ".join(sorted(missing_files))
        )

    evidence.sort(
        key=lambda item: (
            -len(item["matched_tokens"]),
            item["start_line"],
        )
    )

    return {
        "query": query,
        "file": main_file,
        "parser_status": parser_result.get("status", "unknown"),
        "intent": intent,
        "evidence": evidence[:max_results],
        "warnings": warnings,
        "unresolved": parser_result.get("unresolved", []),
    }
