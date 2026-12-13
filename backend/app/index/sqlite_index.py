"""SQLite index for parser metadata, symbols, spans and COPY relationships.

The database stores parser metadata only. It does not store COBOL source text;
callers supply the current source snapshot when evidence excerpts are assembled.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INDEX_PATH = PROJECT_ROOT / ".codeatlas" / "index.sqlite3"


def _parts(name: str) -> list[str]:
    return re.findall(r"[A-Z0-9]+", name.upper())


def _limited_payload(item: dict[str, Any]) -> dict[str, Any]:
    """Keep only retrieval metadata. Omit source text and literal values."""
    fields = (
        "id", "name", "verb", "file", "start_line", "end_line", "line",
        "paragraph", "section", "division", "path", "picture", "usage",
        "copybook", "level", "reads", "writes", "targets", "calls", "files",
        "assign", "organization", "access", "file_status", "record_key",
        "type", "records",
    )
    return {key: item[key] for key in fields if key in item}


def _search_text(item: dict[str, Any]) -> str:
    values = []
    for key in ("name", "verb", "paragraph", "section", "division", "path", "reads", "writes", "targets", "calls", "files"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            values.extend(str(entry) for entry in value)
        elif value is not None:
            values.append(str(value))
    return " ".join(values)


class SQLiteCodeIndex:
    """Replaceable SQLite snapshot used by parser-backed retrieval."""

    def __init__(self, db_path: str | os.PathLike[str] | None = None):
        configured_path = db_path or os.environ.get("CODEATLAS_INDEX_PATH")
        self.db_path = str(configured_path or DEFAULT_INDEX_PATH)
        if self.db_path != ":memory:":
            Path(self.db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        except Exception:
            connection.rollback()
            raise
        else:
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS snapshot (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    snapshot_hash TEXT NOT NULL,
                    main_file TEXT NOT NULL,
                    language TEXT NOT NULL,
                    parser_status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS files (
                    path TEXT PRIMARY KEY,
                    source_hash TEXT,
                    line_count INTEGER,
                    source_format TEXT,
                    kind TEXT
                );
                CREATE TABLE IF NOT EXISTS symbols (
                    name TEXT PRIMARY KEY,
                    kind TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS symbol_parts (
                    name TEXT NOT NULL,
                    part TEXT NOT NULL,
                    PRIMARY KEY (name, part)
                );
                CREATE TABLE IF NOT EXISTS xref_entries (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    relationship TEXT NOT NULL,
                    entity_id TEXT,
                    file TEXT,
                    start_line INTEGER,
                    end_line INTEGER,
                    paragraph TEXT,
                    verb TEXT,
                    via TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_xref_name ON xref_entries(name);
                CREATE TABLE IF NOT EXISTS spans (
                    id INTEGER PRIMARY KEY,
                    item_type TEXT NOT NULL,
                    file TEXT,
                    start_line INTEGER,
                    end_line INTEGER,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS span_terms (
                    span_id INTEGER NOT NULL,
                    term TEXT NOT NULL,
                    PRIMARY KEY (span_id, term)
                );
                CREATE INDEX IF NOT EXISTS idx_span_terms_term ON span_terms(term);
                CREATE TABLE IF NOT EXISTS copy_links (
                    id INTEGER PRIMARY KEY,
                    source_file TEXT,
                    copy_name TEXT NOT NULL,
                    library TEXT,
                    status TEXT NOT NULL,
                    target_path TEXT,
                    start_line INTEGER,
                    end_line INTEGER,
                    replacing TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_copy_links_name ON copy_links(copy_name);
                """
            )

    @staticmethod
    def snapshot_hash(parser_result: dict[str, Any]) -> str:
        signature = {
            "file": parser_result.get("file"),
            "source_hash": parser_result.get("source_hash"),
            "copybooks": sorted(
                (item.get("path"), item.get("source_hash"))
                for item in parser_result.get("copybooks", [])
            ),
            "language": parser_result.get("language", "unknown"),
            # Parser results without source hashes are common in unit tests and
            # adapter integrations. Include indexed metadata so one such result
            # cannot accidentally reuse a different snapshot's rows.
            "symbols": sorted(parser_result.get("xref", {})),
            "collections": {
                key: [_limited_payload(item) for item in parser_result.get(key, [])]
                for key in (
                    "statements", "paragraphs", "data_items", "file_control",
                    "file_descriptions", "copy_statements",
                )
            },
        }
        serialized = json.dumps(signature, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def matches_snapshot(self, parser_result: dict[str, Any]) -> bool:
        with self._connect() as connection:
            row = connection.execute("SELECT snapshot_hash FROM snapshot WHERE id = 1").fetchone()
        return bool(row and row["snapshot_hash"] == self.snapshot_hash(parser_result))

    def replace_snapshot(self, parser_result: dict[str, Any]) -> None:
        """Atomically index one parsed repository snapshot without source text."""
        file = parser_result.get("file", "")
        snapshot_hash = self.snapshot_hash(parser_result)
        statements = {item.get("id"): item for item in parser_result.get("statements", [])}
        data_items = {item.get("id"): item for item in parser_result.get("data_items", [])}

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            for table in ("snapshot", "files", "symbols", "symbol_parts", "xref_entries", "spans", "span_terms", "copy_links"):
                connection.execute(f"DELETE FROM {table}")

            connection.execute(
                "INSERT INTO snapshot VALUES (1, ?, ?, ?, ?)",
                (snapshot_hash, file, parser_result.get("language", "unknown"), parser_result.get("status", "unknown")),
            )
            connection.execute(
                "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
                (file, parser_result.get("source_hash"), parser_result.get("line_count"), parser_result.get("source_format"), parser_result.get("kind")),
            )
            for item in parser_result.get("copybooks", []):
                connection.execute(
                    "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
                    (item.get("path"), item.get("source_hash"), item.get("line_count"), item.get("format"), "copybook"),
                )

            symbol_kinds: dict[str, str] = {}
            for name in parser_result.get("xref", {}):
                symbol_kinds[name] = "data_item"
            for item in parser_result.get("data_items", []):
                if item.get("name"):
                    symbol_kinds[item["name"]] = "data_item"
            for item in parser_result.get("paragraphs", []):
                if item.get("name"):
                    symbol_kinds.setdefault(item["name"], "paragraph")
            for item in parser_result.get("copy_statements", []):
                if item.get("name"):
                    symbol_kinds.setdefault(item["name"], "copybook")
            for name, kind in symbol_kinds.items():
                connection.execute("INSERT OR IGNORE INTO symbols VALUES (?, ?)", (name, kind))
                connection.executemany(
                    "INSERT OR IGNORE INTO symbol_parts VALUES (?, ?)",
                    ((name, part) for part in _parts(name)),
                )

            for name, relations in parser_result.get("xref", {}).items():
                for relationship in ("definitions", "modified", "referenced"):
                    for entry in relations.get(relationship, []):
                        if relationship == "definitions":
                            item = data_items.get(entry, {})
                            entity_id = str(entry)
                            start = item.get("start_line")
                            end = item.get("end_line", start)
                        else:
                            item = statements.get(entry.get("statement"), entry)
                            entity_id = str(entry.get("statement", ""))
                            start = item.get("start_line", item.get("line"))
                            end = item.get("end_line", start)
                        connection.execute(
                            """INSERT INTO xref_entries
                            (name, relationship, entity_id, file, start_line, end_line, paragraph, verb, via)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (name, relationship, entity_id, item.get("file", file), start, end, item.get("paragraph"), item.get("verb"), entry.get("via") if isinstance(entry, dict) else None),
                        )

            record_id = 0
            collections = (
                ("statement", parser_result.get("statements", [])),
                ("paragraph", parser_result.get("paragraphs", [])),
                ("data_item", parser_result.get("data_items", [])),
                ("file_control", parser_result.get("file_control", [])),
                ("file_description", parser_result.get("file_descriptions", [])),
            )
            for item_type, items in collections:
                for item in items:
                    record_id += 1
                    payload = _limited_payload(item)
                    search_text = _search_text(item).upper()
                    terms = sorted(set(_parts(search_text) + re.findall(r"[A-Z0-9][A-Z0-9-]*", search_text)))
                    connection.execute(
                        "INSERT INTO spans VALUES (?, ?, ?, ?, ?, ?)",
                        (record_id, item_type, item.get("file", file), item.get("start_line", item.get("line")), item.get("end_line", item.get("start_line", item.get("line"))), json.dumps(payload, sort_keys=True)),
                    )
                    connection.executemany(
                        "INSERT OR IGNORE INTO span_terms VALUES (?, ?)",
                        ((record_id, term) for term in terms),
                    )

            for item in parser_result.get("copy_statements", []):
                connection.execute(
                    """INSERT INTO copy_links
                    (source_file, copy_name, library, status, target_path, start_line, end_line, replacing)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (item.get("file", file), item.get("name", ""), item.get("library"), item.get("status", "unknown"), item.get("resolved_path"), item.get("start_line"), item.get("end_line"), json.dumps(item.get("replacing", []), sort_keys=True)),
                )

    def match_xref_names(
        self,
        query_tokens: set[str],
        stopwords: set[str],
        aliases: dict[str, str],
    ) -> dict[str, set[str]]:
        if not query_tokens:
            return {}
        with self._connect() as connection:
            exact = {
                row["name"]: {row["name"]}
                for row in connection.execute(
                    "SELECT DISTINCT name FROM xref_entries WHERE name IN (%s)" % ",".join("?" for _ in query_tokens),
                    tuple(query_tokens),
                )
            }
            if exact:
                return exact

            terms = {aliases.get(token, token) for token in query_tokens if token not in stopwords and len(token) > 1}
            if len(terms) < 2:
                return {}
            placeholders = ",".join("?" for _ in terms)
            rows = connection.execute(
                f"""SELECT p.name, COUNT(DISTINCT p.part) AS matched_count
                    FROM symbol_parts p JOIN xref_entries x ON x.name = p.name
                    WHERE p.part IN ({placeholders})
                    GROUP BY p.name HAVING matched_count = ?""",
                (*terms, len(terms)),
            ).fetchall()
        return {row["name"]: set(terms) for row in rows}

    def search_spans(self, query_tokens: set[str]) -> list[tuple[dict[str, Any], set[str]]]:
        if not query_tokens:
            return []
        placeholders = ",".join("?" for _ in query_tokens)
        with self._connect() as connection:
            rows = connection.execute(
                f"""SELECT s.payload, s.item_type, s.file, s.start_line, s.end_line,
                           GROUP_CONCAT(t.term) AS matched_terms
                    FROM spans s JOIN span_terms t ON t.span_id = s.id
                    WHERE t.term IN ({placeholders})
                    GROUP BY s.id ORDER BY s.start_line""",
                tuple(query_tokens),
            ).fetchall()
        results = []
        for row in rows:
            item = json.loads(row["payload"])
            item.update({"_item_type": row["item_type"], "file": row["file"], "start_line": row["start_line"], "end_line": row["end_line"]})
            results.append((item, set((row["matched_terms"] or "").split(","))))
        return results

    def copy_links(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM copy_links ORDER BY id").fetchall()
        return [
            {
                "file": row["source_file"], "name": row["copy_name"], "library": row["library"],
                "status": row["status"], "resolved_path": row["target_path"],
                "start_line": row["start_line"], "end_line": row["end_line"],
                "replacing": json.loads(row["replacing"]),
            }
            for row in rows
        ]

    def counts(self) -> dict[str, int]:
        with self._connect() as connection:
            return {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in ("files", "symbols", "xref_entries", "spans", "copy_links")
            }
