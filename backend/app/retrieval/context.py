
import re
from typing import Any

from ..index import SQLiteCodeIndex


def tokenize(text: str) -> set[str]:
    return {
        token.upper()
        for token in re.findall(
            r"[A-Z0-9][A-Z0-9-]*",
            text,
            flags=re.IGNORECASE,
        )
        if len(token) > 1
    }


# Natural-language terms that commonly appear in questions about
# COBOL identifiers. Keep this mapping conservative to avoid false matches.
IDENTIFIER_ALIASES = {
    "ACCOUNT": "ACCT",
    "ACCOUNTS": "ACCT",
}

QUERY_STOPWORDS = {
    "WHERE", "IS", "THE", "A", "AN", "OF", "IN", "ON",
    "TO", "FOR", "AND", "OR", "HOW", "WHAT", "WHICH",
    "SET", "SETS", "SETTING", "MODIFY", "MODIFIED",
    "CHANGE", "CHANGED", "UPDATE", "UPDATED", "ASSIGN",
    "ASSIGNED", "WRITE", "WRITES", "WRITTEN",
    "READ", "READS", "DISPLAY", "DISPLAYED",
    "DECLARE", "DECLARED", "DEFINE", "DEFINED",
}


def match_xref_names(
    query_tokens: set[str],
    xref: dict,
    code_index: SQLiteCodeIndex | None = None,
) -> dict[str, set[str]]:
    """Match names through SQLite when available, preserving the pure fallback."""
    if code_index is not None:
        return code_index.match_xref_names(query_tokens, QUERY_STOPWORDS, IDENTIFIER_ALIASES)

    exact = {
        name: {name}
        for name in query_tokens
        if name in xref
    }
    if exact:
        return exact

    terms = {
        IDENTIFIER_ALIASES.get(token, token)
        for token in query_tokens
        if token not in QUERY_STOPWORDS and len(token) > 1
    }

    # Require at least two meaningful terms for a descriptive match.
    if len(terms) < 2:
        return {}

    candidates = {}
    for name in xref:
        identifier_parts = {
            IDENTIFIER_ALIASES.get(part, part)
            for part in re.findall(r"[A-Z0-9]+", name.upper())
        }
        matched = terms.intersection(identifier_parts)
        if terms.issubset(identifier_parts):
            candidates[name] = matched

    return candidates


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


def asks_about_control_flow(query: str) -> bool:
    """Check whether the question needs surrounding IF/ELSE logic."""
    return bool(
        re.search(
            r"\b(condition|conditions|logic|branch|branches|"
            r"if-else|if else|control flow|determines|"
            r"determine|under what conditions|decision)\b",
            query.lower(),
        )
    )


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
    code_index: SQLiteCodeIndex | None = None,
) -> tuple[list[dict[str, Any]], set[str]]:
    """Retrieve exact declarations, modifications and references."""
    xref = parser_result.get("xref", {})
    matched_names = match_xref_names(query_tokens, xref, code_index)

    if not matched_names:
        return [], set()

    matching_names = set(matched_names)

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


def find_enclosing_if_lines(
    source: str,
    target_line: int,
) -> list[int]:
    """
    Find the IF, ELSE and END-IF lines surrounding a target line.

    COBOL source line numbers are one-based.
    """
    lines = source.splitlines()

    if target_line < 1 or target_line > len(lines):
        return []

    if_stack = []

    # Find the IF blocks that are still open immediately before
    # the target statement.
    for index, line in enumerate(lines[:target_line - 1]):
        stripped = line.strip()

        if re.match(r"^IF\b", stripped, re.IGNORECASE):
            if_stack.append(index)

        elif re.match(r"^END-IF\b", stripped, re.IGNORECASE):
            if if_stack:
                if_stack.pop()

    if not if_stack:
        return []

    # The innermost unmatched IF is the relevant enclosing block.
    if_index = if_stack[-1]
    relevant_lines = [if_index + 1]

    depth = 1

    for index in range(if_index + 1, len(lines)):
        stripped = lines[index].strip()

        if re.match(r"^IF\b", stripped, re.IGNORECASE):
            depth += 1

        elif re.match(r"^END-IF\b", stripped, re.IGNORECASE):
            depth -= 1

            if depth == 0:
                relevant_lines.append(index + 1)
                break

        elif depth == 1 and re.match(
            r"^ELSE\b", stripped, re.IGNORECASE
        ):
            relevant_lines.append(index + 1)

    return relevant_lines


def retrieve_control_flow_evidence(
    evidence: list[dict[str, Any]],
    source_by_file: dict[str, str],
    main_file: str | None,
) -> list[dict[str, Any]]:
    """
    Add enclosing IF/ELSE/END-IF lines for retrieved evidence.

    This intentionally works for both cross-reference retrieval and
    keyword-based fallback retrieval. Neither path is required to assign
    a particular relationship to its evidence.
    """
    control_evidence = []
    seen = set()

    for item in evidence:
        file_name = item.get("file", main_file)
        source = source_by_file.get(file_name)

        if source is None:
            continue

        relevant_lines = find_enclosing_if_lines(
            source,
            item["start_line"],
        )

        source_lines = source.splitlines()

        for line_number in relevant_lines:
            identity = (file_name, line_number)

            if identity in seen:
                continue

            seen.add(identity)

            line_text = source_lines[line_number - 1]
            stripped = line_text.strip()

            if re.match(r"^IF\b", stripped, re.IGNORECASE):
                name = "IF"
            elif re.match(r"^ELSE\b", stripped, re.IGNORECASE):
                name = "ELSE"
            else:
                name = "END-IF"

            control_evidence.append(
                {
                    "type": "control_flow",
                    "file": file_name,
                    "name": name,
                    "relationship": "condition",
                    "start_line": line_number,
                    "end_line": line_number,
                    "source": line_text,
                    "matched_tokens": item.get("matched_tokens", []),
                }
            )

    return control_evidence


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
    code_index = SQLiteCodeIndex()
    if not code_index.matches_snapshot(parser_result):
        code_index.replace_snapshot(parser_result)
    intent = detect_intent(query)

    # First try exact parser cross-reference retrieval.
    evidence, missing = retrieve_from_xref(
        query_tokens=query_tokens,
        parser_result=parser_result,
        source_by_file=source_by_file,
        main_file=main_file,
        intent=intent,
        code_index=code_index,
    )

    missing_files.update(missing)

    # If no exact variable cross-reference was found, use the
    # original keyword-based retrieval as a fallback.
    if not evidence:
        for item, matched_tokens in code_index.search_spans(query_tokens):
            result = build_evidence(
                item.get("_item_type", "statement"),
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

    # Add enclosing IF/ELSE context only when the question asks
    # about conditions, logic, branches or decision-making.
    if asks_about_control_flow(query):
        evidence.extend(
            retrieve_control_flow_evidence(
                evidence,
                source_by_file,
                main_file,
            )
        )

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
