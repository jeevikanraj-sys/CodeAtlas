"""COPY statement handling: finding, resolving and expanding COPYBOOKs."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from .source import (
    Diagnostic,
    SourceStream,
    Token,
    build_stream,
    decode_source,
    literal_spans,
    sha256_hex,
    tokenize,
)

# Copybook extensions are tried before program extensions.
COPYBOOK_EXTENSIONS = ("", ".cpy", ".copy", ".cpb", ".inc", ".cbl", ".cob")
MAX_COPY_DEPTH = 16
_WORD_CLASS = r"A-Za-z0-9_\-"


@dataclass
class Replacement:
    mode: str  # exact | leading | trailing
    pattern: str
    replacement: str

    def to_dict(self) -> dict:
        return {"mode": self.mode, "from": self.pattern, "to": self.replacement}


@dataclass
class CopyRecord:
    name: str
    library: str | None
    file: str  # file containing the COPY statement
    start_line: int
    end_line: int
    root_line: int
    status: str  # resolved | unresolved | cycle | depth-limit | unreadable
    resolved_path: str | None = None
    source_hash: str | None = None
    replacing: list[Replacement] = field(default_factory=list)
    depth: int = 0

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "library": self.library,
            "file": self.file,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "status": self.status,
            "resolved_path": self.resolved_path,
            "source_hash": self.source_hash,
            "replacing": [r.to_dict() for r in self.replacing],
            "depth": self.depth,
        }


@dataclass
class CopybookFile:
    name: str
    path: str  # display path
    abs_path: str
    source_hash: str
    line_count: int
    format: str


class CopybookResolver:
    """Finds COPYBOOK files: first beside the including file, then in the
    configured directories (and a LIBRARY subdirectory when COPY ... OF LIB
    is used). Matching is case-insensitive and tries the usual extensions."""

    def __init__(self, search_dirs: list[str] | None = None):
        self.search_dirs = [os.path.abspath(d) for d in (search_dirs or [])]
        self.exclude: set[str] = set()  # never resolve to these files (the program being parsed)
        self._listing: dict[str, dict[str, str]] = {}

    def _entries(self, directory: str) -> dict[str, str]:
        if directory not in self._listing:
            try:
                names = os.listdir(directory)
            except OSError:
                names = []
            self._listing[directory] = {
                n.upper(): os.path.join(directory, n)
                for n in names
                if os.path.isfile(os.path.join(directory, n))
            }
        return self._listing[directory]

    def candidates(self, including_file: str | None, library: str | None) -> list[str]:
        dirs: list[str] = []
        if including_file:
            dirs.append(os.path.dirname(os.path.abspath(including_file)))
        dirs.extend(self.search_dirs)
        if library:
            dirs = [os.path.join(d, library) for d in dirs] + dirs
        seen, ordered = set(), []
        for d in dirs:
            if d not in seen:
                seen.add(d)
                ordered.append(d)
        return ordered

    def resolve(self, name: str, library: str | None, including_file: str | None) -> str | None:
        if os.path.isabs(name) and os.path.isfile(name):
            return name
        for directory in self.candidates(including_file, library):
            if os.sep in name or "/" in name:
                path = os.path.join(directory, name)
                if os.path.isfile(path):
                    return path
                continue
            entries = self._entries(directory)
            for ext in COPYBOOK_EXTENSIONS:
                hit = entries.get((name + ext).upper())
                if hit and os.path.abspath(hit) not in self.exclude:
                    return hit
        return None


class CopyExpander:
    def __init__(self, resolver: CopybookResolver, display_path, source_format: str = "auto"):
        self.resolver = resolver
        self.display_path = display_path
        self.source_format = source_format
        self.records: list[CopyRecord] = []
        self.copybooks: dict[str, CopybookFile] = {}
        self.diagnostics: list[Diagnostic] = []

    # ------------------------------------------------------------------ COPY
    def expand(self, tokens: list[Token], stream: SourceStream, abs_file: str | None,
               depth: int = 0, chain: tuple[str, ...] = (), root_line: int | None = None) -> list[Token]:
        out: list[Token] = []
        i, n = 0, len(tokens)
        while i < n:
            tok = tokens[i]
            if root_line is not None:
                tok.root_line = root_line
            if tok.kind == "word" and tok.upper == "REPLACE":
                end = _find_period(tokens, i)
                self.diagnostics.append(Diagnostic(
                    "replace-unsupported",
                    "REPLACE statements are not applied; text after it is parsed unchanged.",
                    tok.file, tok.line,
                ))
                i = end + 1
                continue
            if not (tok.kind == "word" and tok.upper == "COPY"):
                out.append(tok)
                i += 1
                continue

            end = _find_period(tokens, i)
            stmt = tokens[i:end + 1]
            if end >= n or tokens[end].kind != "period":
                self.diagnostics.append(Diagnostic(
                    "copy-missing-period", "COPY statement is not ended by a period.",
                    tok.file, tok.line,
                ))
            record, replacing_ok = self._parse_copy(stmt, stream, depth)
            record.root_line = tok.root_line
            self.records.append(record)
            i = end + 1
            if record.name is None:
                continue
            if not replacing_ok:
                record.status = "unsupported"
                continue

            path = self.resolver.resolve(record.name, record.library, abs_file)
            if path is None:
                record.status = "unresolved"
                continue
            path = os.path.abspath(path)
            record.resolved_path = self.display_path(path)
            if path in chain or path == abs_file:
                record.status = "cycle"
                self.diagnostics.append(Diagnostic(
                    "copy-cycle",
                    f"COPY {record.name} would include itself; not expanded.",
                    tok.file, tok.line, "error",
                ))
                continue
            if depth + 1 > MAX_COPY_DEPTH:
                record.status = "depth-limit"
                self.diagnostics.append(Diagnostic(
                    "copy-depth-limit",
                    f"COPY nesting deeper than {MAX_COPY_DEPTH}; {record.name} not expanded.",
                    tok.file, tok.line, "error",
                ))
                continue
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
            except OSError as exc:
                record.status = "unreadable"
                self.diagnostics.append(Diagnostic(
                    "copy-unreadable", f"Cannot read {record.resolved_path}: {exc}",
                    tok.file, tok.line, "error",
                ))
                continue

            record.status = "resolved"
            record.source_hash = sha256_hex(data)
            shown = self.display_path(path)
            text = decode_source(data, shown, self.diagnostics)
            sub = build_stream(text, shown, self.source_format)
            self.diagnostics.extend(sub.diagnostics)
            sub.diagnostics = []
            if record.replacing:
                sub = apply_replacing(sub, record.replacing)
            self.copybooks.setdefault(path, CopybookFile(
                name=record.name, path=shown, abs_path=path,
                source_hash=record.source_hash, line_count=sub.line_count,
                format=sub.format,
            ))
            sub_tokens = tokenize(sub)
            self.diagnostics.extend(sub.diagnostics)
            sub.diagnostics = []
            anchor = tok.root_line
            for t in sub_tokens:
                t.root_line = anchor
            out.extend(self.expand(sub_tokens, sub, path, depth + 1,
                                   chain + ((abs_file,) if abs_file else ()) + (path,), anchor))
        return out

    def _parse_copy(self, stmt: list[Token], stream: SourceStream, depth: int) -> tuple[CopyRecord, bool]:
        first = stmt[0]
        last = stmt[-1]
        record = CopyRecord(
            name=None, library=None, file=first.file, start_line=first.line,
            end_line=last.end_line, root_line=first.root_line, status="unresolved",
            depth=depth,
        )
        body = [t for t in stmt[1:] if t.kind != "period"]
        if not body:
            self.diagnostics.append(Diagnostic(
                "copy-missing-name", "COPY statement has no copybook name.", first.file, first.line, "error",
            ))
            return record, False
        record.name = _unquote(body[0])
        j = 1
        if j < len(body) and body[j].kind == "word" and body[j].upper in ("OF", "IN"):
            if j + 1 < len(body):
                record.library = _unquote(body[j + 1])
            j += 2
        if j < len(body) and body[j].kind == "word" and body[j].upper == "SUPPRESS":
            j += 1
        ok = True
        if j < len(body) and body[j].kind == "word" and body[j].upper == "REPLACING":
            j += 1
            while j < len(body):
                mode = "exact"
                if body[j].kind == "word" and body[j].upper in ("LEADING", "TRAILING"):
                    mode = body[j].upper.lower()
                    j += 1
                pattern, j = _operand(body, j, stream)
                if j >= len(body) or body[j].upper != "BY":
                    ok = False
                    break
                replacement, j = _operand(body, j + 1, stream)
                if pattern is None or replacement is None:
                    ok = False
                    break
                if not pattern.strip():
                    ok = False
                    break
                record.replacing.append(Replacement(mode, pattern, replacement))
        elif j < len(body):
            ok = False
        if not ok:
            self.diagnostics.append(Diagnostic(
                "copy-syntax-unsupported",
                f"Could not read the COPY {record.name} statement's options; copybook not expanded.",
                first.file, first.line, "error",
            ))
        return record, ok


def _find_period(tokens: list[Token], i: int) -> int:
    n = len(tokens)
    in_pseudo = False
    while i < n:
        t = tokens[i]
        if t.kind == "pseudo":
            in_pseudo = not in_pseudo
        elif t.kind == "period" and not in_pseudo:
            return i
        elif not in_pseudo and i + 1 < n and tokens[i + 1].upper in ("DIVISION", "SECTION"):
            return i - 1  # missing period: do not swallow the next header
        i += 1
    return n - 1


def _unquote(tok: Token) -> str:
    if tok.kind == "literal" and len(tok.text) >= 2 and tok.text[0] in "'\"":
        return tok.text[1:-1]
    return tok.text.upper() if tok.kind == "word" else tok.text


def _operand(body: list[Token], j: int, stream: SourceStream) -> tuple[str | None, int]:
    if j >= len(body):
        return None, j
    if body[j].kind == "pseudo":
        k = j + 1
        while k < len(body) and body[k].kind != "pseudo":
            k += 1
        if k >= len(body):
            return None, k
        inner = stream.text[body[j].end:body[k].start]
        return " ".join(inner.split()), k + 1
    # single text-word (identifier or literal)
    return body[j].text, j + 1


def apply_replacing(stream: SourceStream, rules: list[Replacement]) -> SourceStream:
    """Apply COPY ... REPLACING to a copybook's code text.

    Text-words are matched case-insensitively and only as whole words, except
    for LEADING/TRAILING rules and IBM-style ``:TAG:`` patterns, which match
    part of a word. Text inside string literals is only matched by a literal
    pattern. Replacement characters keep the position of the text they replace.
    """
    parts = []
    for k, rule in enumerate(rules):
        pieces = [re.escape(p) for p in rule.pattern.split()]
        body = r"\s+".join(pieces)
        starts_word = rule.pattern[:1] and re.match(f"[{_WORD_CLASS}]", rule.pattern[:1])
        ends_word = rule.pattern[-1:] and re.match(f"[{_WORD_CLASS}]", rule.pattern[-1:])
        partial = ":" in rule.pattern
        pre = f"(?<![{_WORD_CLASS}])" if starts_word and not partial and rule.mode != "trailing" else ""
        post = f"(?![{_WORD_CLASS}])" if ends_word and not partial and rule.mode != "leading" else ""
        parts.append(f"(?P<r{k}>{pre}{body}{post})")
    regex = re.compile("|".join(parts), re.IGNORECASE)
    literals = literal_spans(stream.text)

    def in_literal(a: int, b: int) -> bool:
        return any(s < b and a < e for s, e in literals)

    out_text: list[str] = []
    out_pos: list[tuple[int, int]] = []
    cursor = 0
    for m in regex.finditer(stream.text):
        k = int(m.lastgroup[1:])
        if in_literal(m.start(), m.end()) and not rules[k].pattern[:1] in "'\"":
            continue
        out_text.append(stream.text[cursor:m.start()])
        out_pos.extend(stream.pos[cursor:m.start()])
        rep = rules[k].replacement
        out_text.append(rep)
        out_pos.extend([stream.pos[m.start()]] * len(rep))
        cursor = m.end()
    out_text.append(stream.text[cursor:])
    out_pos.extend(stream.pos[cursor:])
    return SourceStream(
        file=stream.file, format=stream.format, text="".join(out_text),
        pos=out_pos, first_col=stream.first_col, line_count=stream.line_count,
        diagnostics=stream.diagnostics,
    )
