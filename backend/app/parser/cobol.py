"""Deterministic COBOL structure parser for CodeAtlas.

``parse_file`` returns a JSON-ready dict (see docs/parser-result.md). It
covers a useful subset of COBOL: program structure, DATA DIVISION entries,
COPY/COPYBOOK expansion, and PROCEDURE DIVISION statements with the data
names each statement reads and writes. Anything outside that subset is
reported in ``unsupported`` or ``warnings``; nothing is silently guessed.
"""

from __future__ import annotations

import os
from typing import Iterable

from .copybooks import CopybookResolver, CopyExpander
from .reserved import (
    DATA_CLAUSE_WORDS,
    DATA_SECTIONS,
    DIVISIONS,
    ENVIRONMENT_PARAGRAPHS,
    ENVIRONMENT_SECTIONS,
    FIGURATIVE_CONSTANTS,
    ID_PARAGRAPHS,
    RESERVED_WORDS,
    STATEMENT_VERBS,
    USAGE_WORDS,
)
from .source import Diagnostic, Token, build_stream, decode_source, sha256_hex, tokenize

SCHEMA_VERSION = "0.1.0"
VALID_LEVELS = set(range(1, 50)) | {66, 77, 88}
_STOP_WRITE_ZONE = {"ON", "SIZE", "ERROR", "NOT", "AT", "INVALID", "END", "EXCEPTION", "OVERFLOW"}
_KEY_LIST_STOP = DATA_CLAUSE_WORDS | {"ASCENDING", "DESCENDING", "INDEXED", "KEY", "BY", "DEPENDING", "ON"}


def parse_file(path: str, copybook_dirs: Iterable[str] | None = None,
               base_dir: str | None = None, source_format: str = "auto") -> dict:
    """Parse a COBOL program or COPYBOOK on disk."""
    with open(path, "rb") as fh:
        data = fh.read()
    return parse_bytes(data, path, copybook_dirs, base_dir, source_format)


def parse_text(text: str, path: str = "program.cob", copybook_dirs: Iterable[str] | None = None,
               base_dir: str | None = None, source_format: str = "auto") -> dict:
    """Parse source held in memory. ``path`` is used for display and to find
    COPYBOOKs that sit beside the program."""
    return parse_bytes(text.encode("utf-8"), path, copybook_dirs, base_dir, source_format)


def parse_bytes(data: bytes, path: str, copybook_dirs: Iterable[str] | None = None,
                base_dir: str | None = None, source_format: str = "auto") -> dict:
    abs_path = os.path.abspath(path)
    base = os.path.abspath(base_dir) if base_dir else _default_base(abs_path)

    def display(p: str) -> str:
        p = os.path.abspath(p)
        try:
            rel = os.path.relpath(p, base)
        except ValueError:
            return p.replace(os.sep, "/")
        if rel.startswith(".."):
            return p.replace(os.sep, "/")
        return rel.replace(os.sep, "/")

    shown = display(abs_path)
    diagnostics: list[Diagnostic] = []
    text = decode_source(data, shown, diagnostics)
    stream = build_stream(text, shown, source_format)
    tokens = tokenize(stream)
    diagnostics.extend(stream.diagnostics)

    resolver = CopybookResolver(list(copybook_dirs or []))
    resolver.exclude.add(abs_path)
    expander = CopyExpander(resolver, display, source_format)
    tokens = expander.expand(tokens, stream, abs_path)
    diagnostics.extend(expander.diagnostics)

    parser = _StructureParser(tokens, shown, diagnostics, root_is_fixed=stream.format == "fixed")
    parser.run()
    return parser.result(
        source_hash=sha256_hex(data),
        line_count=stream.line_count,
        source_format=stream.format,
        expander=expander,
        copybook_dirs=[display(d) for d in resolver.search_dirs],
    )


def _default_base(abs_path: str) -> str:
    cwd = os.getcwd()
    if abs_path.startswith(cwd + os.sep):
        return cwd
    return os.path.dirname(abs_path)


def _level(tok: Token) -> int | None:
    if tok.kind == "number" and tok.text.isdigit():
        return int(tok.text)
    return None


def _render(tokens: list[Token], limit: int = 240) -> str:
    out: list[str] = []
    prev: Token | None = None
    for t in tokens:
        if prev is not None and not (t.file == prev.file and t.start == prev.end):
            out.append(" ")
        out.append(t.text)
        prev = t
    text = "".join(out)
    return text if len(text) <= limit else text[: limit - 3] + "..."


class _StructureParser:
    def __init__(self, tokens: list[Token], root_file: str, diagnostics: list[Diagnostic],
                 root_is_fixed: bool = True):
        self.tokens = tokens
        self.root_is_fixed = root_is_fixed
        self._item_index: dict[str, dict] = {}
        self.root = root_file
        self.diagnostics = diagnostics
        self.program_id: str | None = None
        self.kind = "program"

        self.divisions: list[dict] = []
        self.sections: list[dict] = []
        self.paragraphs: list[dict] = []
        self.data_items: list[dict] = []
        self.file_descriptions: list[dict] = []
        self.file_control: list[dict] = []
        self.statements: list[dict] = []
        self.unsupported: list[dict] = []

        self.mnemonics: set[str] = set()
        self.index_names: dict[str, str] = {}  # index name -> owning item id
        self._open_div: dict | None = None
        self._open_sec: dict | None = None
        self._open_para: dict | None = None
        self._last_line = 0
        self._data_section: str | None = None
        self._fd: dict | None = None
        self._stack: list[dict] = []
        self._expect_program_id = False
        self._env_paragraph: str | None = None
        self._clause_refs: list[tuple[str, str, Token]] = []  # (name, role, token)
        self._seen_identification = False

    # ----------------------------------------------------------- utilities
    def _line(self, tok: Token) -> int:
        return tok.end_line if tok.file == self.root else tok.root_line

    def _start(self, tok: Token) -> int:
        return tok.line if tok.file == self.root else tok.root_line

    def _warn(self, code: str, message: str, tok: Token | None, severity: str = "warning") -> None:
        self.diagnostics.append(Diagnostic(code, message, tok.file if tok else self.root,
                                           tok.line if tok else None, severity))

    def _unsupported(self, construct: str, tokens: list[Token], message: str) -> None:
        first, last = tokens[0], tokens[-1]
        self.unsupported.append({
            "construct": construct,
            "file": first.file,
            "start_line": first.line,
            "end_line": last.end_line if last.file == first.file else first.line,
            "message": message,
        })

    def _close(self, what: str) -> None:
        order = ["para", "sec", "div"]
        for level in order[: order.index(what) + 1]:
            attr = f"_open_{level}"
            rec = getattr(self, attr)
            if rec is not None:
                rec["end_line"] = max(rec["start_line"], self._last_line)
                setattr(self, attr, None)

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        sentence: list[Token] = []
        for tok in self.tokens:
            if tok.kind == "period":
                if sentence:
                    self._sentence(sentence)
                self._last_line = max(self._last_line, self._line(tok))
                sentence = []
            else:
                sentence.append(tok)
        if sentence:
            last = sentence[-1]
            self._warn("missing-final-period", "Source ends without a closing period.", last)
            self._sentence(sentence)
            self._last_line = max(self._last_line, self._line(last))
        self._close("div")

    def _sentence(self, s: list[Token]) -> None:
        first = s[0]
        u0 = first.upper
        if first.kind == "word" and len(s) >= 2 and s[1].upper == "DIVISION" and u0 in DIVISIONS:
            self._division(DIVISIONS[u0], s)
        elif first.kind == "word" and u0 == "END" and len(s) >= 2 and s[1].upper == "PROGRAM":
            self._close("div")
        elif self._open_div is None:
            if _level(first) is not None:
                # COPYBOOK or data fragment parsed on its own
                self.kind = "copybook" if not self.divisions else self.kind
                self._data_entry(s)
            else:
                self._unsupported("text-outside-division", s, "Text found outside any DIVISION was not parsed.")
                self._last_line = max(self._last_line, self._line(s[-1]))
        else:
            name = self._open_div["name"]
            if name == "IDENTIFICATION":
                self._identification(s)
            elif name == "ENVIRONMENT":
                self._environment(s)
            elif name == "DATA":
                self._data(s)
            else:
                self._procedure(s)
        self._last_line = max(self._last_line, self._line(s[-1]))

    def _division(self, name: str, s: list[Token]) -> None:
        self._close("div")
        if name == "IDENTIFICATION":
            if self._seen_identification:
                self._unsupported("multiple-programs", s,
                                  "A second program (nested or batch) was found; its structure is merged into one result.")
            self._seen_identification = True
        rec = {"name": name, "start_line": self._start(s[0]), "end_line": None}
        if name == "PROCEDURE":
            using = [t.upper for t in s[2:] if t.kind == "word" and t.upper not in RESERVED_WORDS]
            rec["using"] = using
            for t in s[2:]:
                if t.kind == "word" and t.upper not in RESERVED_WORDS:
                    self._clause_refs.append((t.upper, "procedure-using", t))
        self.divisions.append(rec)
        self._open_div = rec
        self._data_section = None
        self._fd = None
        self._stack = []

    def _open_section(self, name: str, tok: Token) -> None:
        self._close("sec")
        rec = {"name": name, "division": self._open_div["name"], "start_line": self._start(tok), "end_line": None}
        self.sections.append(rec)
        self._open_sec = rec

    def _open_paragraph(self, name: str, tok: Token) -> None:
        self._close("para")
        rec = {
            "name": name,
            "division": self._open_div["name"],
            "section": self._open_sec["name"] if self._open_sec else None,
            "start_line": self._start(tok),
            "end_line": None,
        }
        self.paragraphs.append(rec)
        self._open_para = rec

    # --------------------------------------------------- IDENTIFICATION
    def _identification(self, s: list[Token]) -> None:
        u0 = s[0].upper
        if s[0].kind == "word" and u0 in ID_PARAGRAPHS:
            self._open_paragraph(u0, s[0])
            if u0 == "PROGRAM-ID":
                if len(s) > 1:
                    self.program_id = _name_of(s[1])
                else:
                    self._expect_program_id = True
            return
        if self._expect_program_id:
            self.program_id = _name_of(s[0])
            self._expect_program_id = False

    # ------------------------------------------------------ ENVIRONMENT
    def _environment(self, s: list[Token]) -> None:
        u0 = s[0].upper
        if len(s) >= 2 and s[1].upper == "SECTION" and u0 in ENVIRONMENT_SECTIONS:
            self._open_section(u0, s[0])
            self._env_paragraph = None
            return
        if len(s) == 1 and u0 in ENVIRONMENT_PARAGRAPHS:
            self._open_paragraph(u0, s[0])
            self._env_paragraph = u0
            return
        if u0 == "SELECT":
            self._select(s)
            return
        if self._env_paragraph == "SPECIAL-NAMES":
            words = [t.upper for t in s]
            for k, w in enumerate(words):
                if w == "IS" and k + 1 < len(s) and s[k + 1].kind == "word" and s[k + 1].upper not in RESERVED_WORDS:
                    self.mnemonics.add(s[k + 1].upper)
                if w in ("CLASS", "SYMBOLIC", "ALPHABET") and k + 1 < len(s) and s[k + 1].kind == "word":
                    self.mnemonics.add(s[k + 1].upper)
            if "DECIMAL-POINT" in words:
                self._unsupported("decimal-point-is-comma", s,
                                  "DECIMAL-POINT IS COMMA is not applied; numeric literals are read with '.' as the decimal point.")

    def _select(self, s: list[Token]) -> None:
        j = 1
        if j < len(s) and s[j].upper == "OPTIONAL":
            j += 1
        if j >= len(s):
            return
        rec = {"name": s[j].upper, "assign": None, "organization": None, "access": None,
               "file_status": None, "record_key": None, "file": s[0].file, "line": s[0].line}
        words = s[j + 1:]
        for k, t in enumerate(words):
            u = t.upper
            nxt = _skip_noise(words, k + 1)
            if u == "ASSIGN" and nxt is not None:
                rec["assign"] = _name_of(words[nxt]) if words[nxt].kind != "word" else words[nxt].text
            elif u == "ORGANIZATION" and nxt is not None:
                rec["organization"] = words[nxt].upper
                if rec["organization"] == "LINE" and nxt + 1 < len(words):
                    rec["organization"] = "LINE SEQUENTIAL"
            elif u == "ACCESS" and nxt is not None:
                rec["access"] = words[nxt].upper
            elif u == "STATUS" and nxt is not None and words[nxt].kind == "word":
                rec["file_status"] = words[nxt].upper
                self._clause_refs.append((words[nxt].upper, "file-status", words[nxt]))
            elif u == "KEY" and nxt is not None and words[nxt].kind == "word" and rec["record_key"] is None:
                rec["record_key"] = words[nxt].upper
                self._clause_refs.append((words[nxt].upper, "record-key", words[nxt]))
        self.file_control.append(rec)

    # ------------------------------------------------------------- DATA
    def _data(self, s: list[Token]) -> None:
        first = s[0]
        u0 = first.upper
        if len(s) >= 2 and s[1].upper == "SECTION" and u0 in DATA_SECTIONS:
            self._open_section(u0, first)
            self._data_section = f"{u0} SECTION"
            self._fd = None
            self._stack = []
            return
        if first.kind == "word" and u0 in ("FD", "SD", "RD", "CD"):
            name = s[1].upper if len(s) > 1 else None
            rec = {"name": name, "type": u0, "file": first.file, "start_line": first.line,
                   "end_line": s[-1].end_line, "records": []}
            self.file_descriptions.append(rec)
            self._fd = rec
            self._stack = []
            return
        if _level(first) is not None:
            self._data_entry(s)
            return
        if u0 == "EXEC":
            self._unsupported("exec-" + (s[1].upper.lower() if len(s) > 1 else "block"), s,
                              "Embedded EXEC block in the DATA DIVISION is not parsed.")
            return
        self._unsupported("data-entry", s, f"Unrecognized DATA DIVISION entry starting with {first.text!r}.")

    def _data_entry(self, s: list[Token]) -> None:
        first = s[0]
        level = _level(first)
        if level not in VALID_LEVELS:
            self._warn("invalid-level", f"Level number {first.text} is not valid; entry skipped.", first)
            self._unsupported("data-entry", s, f"Invalid level number {first.text}.")
            return
        idx = 1
        name = None
        if idx < len(s) and s[idx].kind == "word" and (s[idx].upper == "FILLER" or (
                s[idx].upper not in DATA_CLAUSE_WORDS and s[idx].upper not in RESERVED_WORDS)):
            name = s[idx].upper
            idx += 1
        item = {
            "id": f"data-{len(self.data_items) + 1}",
            "name": name or "FILLER",
            "level": level,
            "file": first.file,
            "start_line": first.line,
            "end_line": s[-1].end_line if s[-1].file == first.file else first.line,
            "extent_end_line": None,
            "section": self._data_section,
            "fd": self._fd["name"] if self._fd else None,
            "copybook": None if first.file == self.root else first.file,
            "parent": None,
            "path": [],
            "picture": None,
            "usage": None,
            "value": None,
            "values": [],
            "occurs": None,
            "redefines": None,
            "renames": None,
            "other_clauses": [],
            "unparsed": [],
        }
        self._clauses(item, s, idx)

        # hierarchy
        if level in (1, 77):
            self._stack = [item]
            if self._fd is not None and level == 1:
                self._fd["records"].append(item["name"])
        elif level == 88:
            owner = next((x for x in reversed(self._stack) if x["level"] != 88), None)
            if owner is None:
                self._warn("orphan-condition", f"88-level {item['name']} has no data item to belong to.", first)
            else:
                item["parent"] = owner["id"]
        elif level == 66:
            root = self._stack[0] if self._stack else None
            item["parent"] = root["id"] if root else None
        else:
            while self._stack and (self._stack[-1]["level"] >= level or self._stack[-1]["level"] == 77):
                self._stack.pop()
            if not self._stack:
                self._warn("orphan-data-item", f"Level {level:02d} item {item['name']} is not inside an 01 record.", first)
            else:
                parent = self._stack[-1]
                item["parent"] = parent["id"]
            self._stack.append(item)
        parent = self._by_id(item["parent"])
        item["path"] = (parent["path"] if parent else []) + [item["name"]]
        # extend group extents of ancestors
        anc = parent
        while anc is not None:
            if anc["file"] == item["file"]:
                anc["extent_end_line"] = max(anc["extent_end_line"] or anc["end_line"], item["end_line"])
            anc = self._by_id(anc["parent"])
        self.data_items.append(item)
        self._item_index[item["id"]] = item

    def _by_id(self, item_id: str | None) -> dict | None:
        return self._item_index.get(item_id) if item_id else None

    def _clauses(self, item: dict, s: list[Token], j: int) -> None:
        n = len(s)

        def skip(*words: str) -> None:
            nonlocal j
            while j < n and s[j].upper in words:
                j += 1

        while j < n:
            t = s[j]
            u = t.upper
            if u == "REDEFINES" and j + 1 < n:
                item["redefines"] = s[j + 1].upper
                self._clause_refs.append((s[j + 1].upper, "redefines", s[j + 1]))
                j += 2
            elif u in ("PIC", "PICTURE"):
                j += 1
                skip("IS")
                if j < n:
                    item["picture"] = s[j].text
                    j += 1
            elif u == "USAGE":
                j += 1
                skip("IS")
                if j < n:
                    item["usage"] = s[j].upper
                    j += 1
            elif u in USAGE_WORDS:
                item["usage"] = u
                j += 1
            elif u in ("VALUE", "VALUES"):
                j += 1
                skip("IS", "ARE")
                values: list[str] = []
                while j < n and not (s[j].kind == "word" and s[j].upper in DATA_CLAUSE_WORDS and s[j].upper != "IS"):
                    tok = s[j]
                    if tok.upper in ("THRU", "THROUGH") and values and j + 1 < n:
                        values[-1] = f"{values[-1]} THRU {s[j + 1].text}"
                        j += 2
                        continue
                    if tok.upper == "ALL" and j + 1 < n:
                        values.append(f"ALL {s[j + 1].text}")
                        j += 2
                        continue
                    values.append(tok.upper if tok.upper in FIGURATIVE_CONSTANTS else tok.text)
                    j += 1
                item["values"].extend(values)
                if item["level"] != 88:
                    item["value"] = " ".join(values) if values else None
            elif u == "OCCURS":
                j = self._occurs(item, s, j + 1)
            elif u == "RENAMES" and j + 1 < n:
                ren = {"from": s[j + 1].upper, "thru": None}
                self._clause_refs.append((s[j + 1].upper, "renames", s[j + 1]))
                j += 2
                if j + 1 < n and s[j].upper in ("THRU", "THROUGH"):
                    ren["thru"] = s[j + 1].upper
                    self._clause_refs.append((s[j + 1].upper, "renames", s[j + 1]))
                    j += 2
                item["renames"] = ren
            elif u in ("SIGN", "LEADING", "TRAILING"):
                start = j
                j += 1
                skip("IS", "LEADING", "TRAILING", "SEPARATE", "CHARACTER")
                item["other_clauses"].append(" ".join(x.upper for x in s[start:j]))
            elif u in ("JUST", "JUSTIFIED", "SYNC", "SYNCHRONIZED"):
                start = j
                j += 1
                skip("RIGHT", "LEFT")
                item["other_clauses"].append(" ".join(x.upper for x in s[start:j]))
            elif u == "BLANK":
                start = j
                j += 1
                skip("WHEN", "ZERO", "ZEROS", "ZEROES")
                item["other_clauses"].append(" ".join(x.upper for x in s[start:j]))
            elif u in ("EXTERNAL", "GLOBAL", "BASED"):
                item["other_clauses"].append(u)
                j += 1
            elif u == "IS":
                j += 1
            else:
                item["unparsed"].append(t.text)
                j += 1
        if item["unparsed"]:
            self._warn("unparsed-data-clause",
                       f"Could not read part of the entry for {item['name']}: {' '.join(item['unparsed'])}",
                       s[0])

    def _occurs(self, item: dict, s: list[Token], j: int) -> int:
        n = len(s)
        occ = {"min": None, "max": None, "depending_on": None, "keys": [], "indexed_by": []}
        if j < n and s[j].kind == "number":
            occ["min"] = occ["max"] = int(s[j].text)
            j += 1
        if j + 1 < n and s[j].upper == "TO" and s[j + 1].kind == "number":
            occ["max"] = int(s[j + 1].text)
            j += 2
        if j < n and s[j].upper == "TIMES":
            j += 1
        while j < n:
            u = s[j].upper
            if u == "DEPENDING":
                j += 1
                if j < n and s[j].upper == "ON":
                    j += 1
                if j < n:
                    occ["depending_on"] = s[j].upper
                    self._clause_refs.append((s[j].upper, "occurs-depending", s[j]))
                    j += 1
            elif u in ("ASCENDING", "DESCENDING"):
                j += 1
                while j < n and s[j].upper in ("KEY", "IS"):
                    j += 1
                while j < n and s[j].kind == "word" and s[j].upper not in _KEY_LIST_STOP:
                    occ["keys"].append({"order": u.lower(), "name": s[j].upper})
                    self._clause_refs.append((s[j].upper, "occurs-key", s[j]))
                    j += 1
            elif u == "INDEXED":
                j += 1
                if j < n and s[j].upper == "BY":
                    j += 1
                while j < n and s[j].kind == "word" and s[j].upper not in _KEY_LIST_STOP:
                    occ["indexed_by"].append(s[j].upper)
                    self.index_names[s[j].upper] = item["id"]
                    j += 1
            else:
                break
        item["occurs"] = occ
        return j

    # -------------------------------------------------------- PROCEDURE
    def _procedure(self, s: list[Token]) -> None:
        first = s[0]
        u0 = first.upper
        if len(s) in (2, 3) and s[1].upper == "SECTION" and first.kind in ("word", "number"):
            if u0 == "DECLARATIVES":
                return
            self._open_section(u0, first)
            return
        if len(s) == 1 and u0 == "DECLARATIVES":
            return
        if len(s) == 2 and u0 == "END" and s[1].upper == "DECLARATIVES":
            self._close("sec")
            return
        if len(s) == 1 and first.kind in ("word", "number") and u0 not in RESERVED_WORDS:
            if self._fixed_area_b(first):
                self._warn("paragraph-in-area-b", f"Paragraph name {first.text} starts in Area B.", first, "info")
            self._open_paragraph(u0, first)
            return
        for stmt in _split_statements(s):
            self._statement(stmt)

    def _fixed_area_b(self, tok: Token) -> bool:
        return not tok.area_a and tok.file == self.root and self.root_is_fixed

    def _statement(self, toks: list[Token]) -> None:
        verb = toks[0].upper
        first, last = toks[0], toks[-1]
        rec = {
            "id": f"stmt-{len(self.statements) + 1}",
            "verb": verb,
            "file": first.file,
            "start_line": first.line,
            "end_line": last.end_line if last.file == first.file else first.line,
            "paragraph": self._open_para["name"] if self._open_para else None,
            "section": self._open_sec["name"] if self._open_sec else None,
            "text": _render(toks),
            "reads": [],
            "writes": [],
            "targets": [],
            "calls": [],
            "files": [],
            "_tokens": toks,
        }
        if verb == "EXEC":
            kind = toks[1].upper if len(toks) > 1 else "BLOCK"
            rec["verb"] = f"EXEC {kind}"
            self._unsupported(f"exec-{kind.lower()}", toks,
                              f"EXEC {kind} block is recorded but its contents are not analysed.")
            self.statements.append(rec)
            return
        self.statements.append(rec)

    # ---------------------------------------------- resolution / output
    def result(self, source_hash: str, line_count: int, source_format: str,
               expander: CopyExpander, copybook_dirs: list[str]) -> dict:
        data_names: dict[str, list[dict]] = {}
        for item in self.data_items:
            if item["name"] != "FILLER":
                data_names.setdefault(item["name"], []).append(item)
        file_names = {f["name"] for f in self.file_descriptions if f["name"]} | {f["name"] for f in self.file_control}
        proc_names = {p["name"] for p in self.paragraphs if p["division"] == "PROCEDURE"} | {
            s["name"] for s in self.sections if s["division"] == "PROCEDURE"}

        unresolved_copybooks = [r for r in expander.records if r.status != "resolved"]
        missing_note = ""
        if unresolved_copybooks:
            names = ", ".join(sorted({r.name or "?" for r in unresolved_copybooks}))
            missing_note = f" It may be defined in unresolved COPYBOOK(s): {names}."

        unresolved: dict[tuple[str, str], dict] = {}

        def add_unresolved(kind: str, name: str, tok_file: str, line: int, reason: str) -> None:
            key = (kind, name)
            if key not in unresolved:
                unresolved[key] = {"kind": kind, "name": name, "reason": reason, "locations": []}
            loc = {"file": tok_file, "line": line}
            if loc not in unresolved[key]["locations"]:
                unresolved[key]["locations"].append(loc)

        for r in unresolved_copybooks:
            reason = {
                "unresolved": "COPYBOOK file not found in the search path.",
                "cycle": "COPYBOOK includes itself (directly or indirectly); not expanded.",
                "depth-limit": "COPY nesting too deep; not expanded.",
                "unreadable": "COPYBOOK file exists but could not be read.",
                "unsupported": "COPY statement options could not be read; not expanded.",
            }.get(r.status, r.status)
            add_unresolved("copybook", r.name or "?", r.file, r.start_line, reason)

        known_symbols = set(data_names) | set(self.index_names) | file_names | self.mnemonics | proc_names
        if self.program_id:
            known_symbols.add(self.program_id.upper())

        for name, role, tok in self._clause_refs:
            if name not in data_names and name not in self.index_names and name not in RESERVED_WORDS:
                add_unresolved("data-name", name, tok.file, tok.line,
                               f"Referenced by a {role} clause but not defined." + missing_note)

        xref: dict[str, dict] = {}

        def xref_entry(name: str) -> dict:
            if name not in xref:
                xref[name] = {
                    "definitions": [i["id"] for i in data_names.get(name, [])],
                    "modified": [],
                    "referenced": [],
                }
            return xref[name]

        for stmt in self.statements:
            toks = stmt.pop("_tokens")
            if stmt["verb"].startswith("EXEC"):
                continue
            analysis = _analyse_statement(toks, data_names, self.index_names, file_names, self.mnemonics)
            stmt["reads"] = analysis["reads"]
            stmt["writes"] = analysis["writes"]
            stmt["targets"] = analysis["targets"]
            stmt["calls"] = analysis["calls"]
            stmt["files"] = analysis["files"]
            for target, tok in analysis["target_tokens"]:
                if target not in proc_names:
                    add_unresolved("procedure", target, tok.file, tok.line,
                                   "PERFORM/GO TO target is not a paragraph or section in this program.")
            for name, tok in analysis["unknown"]:
                if name not in known_symbols:
                    add_unresolved("data-name", name, tok.file, tok.line,
                                   "Used in the PROCEDURE DIVISION but not defined." + missing_note)
            where = {"statement": stmt["id"], "file": stmt["file"], "line": stmt["start_line"],
                     "paragraph": stmt["paragraph"], "verb": stmt["verb"]}
            for name in stmt["writes"]:
                xref_entry(name)["modified"].append(dict(where))
                # a condition name (88) set TRUE modifies its parent field
                for item in data_names.get(name, []):
                    if item["level"] == 88 and item["parent"]:
                        parent = self._by_id(item["parent"])
                        if parent and parent["name"] != "FILLER":
                            xref_entry(parent["name"])["modified"].append(dict(where, via=name))
            for name in stmt["reads"]:
                xref_entry(name)["referenced"].append(dict(where))
                for item in data_names.get(name, []):
                    if item["level"] == 88 and item["parent"]:
                        parent = self._by_id(item["parent"])
                        if parent and parent["name"] != "FILLER":
                            xref_entry(parent["name"])["referenced"].append(dict(where, via=name))

        for name in data_names:
            xref_entry(name)
        xref = {k: xref[k] for k in sorted(xref)}

        copy_statements = [r.to_dict() for r in expander.records]
        copybooks = [
            {"name": c.name, "path": c.path, "source_hash": c.source_hash,
             "line_count": c.line_count, "format": c.format}
            for c in expander.copybooks.values()
        ]
        warnings = [d.to_dict() for d in self.diagnostics]
        unresolved_list = list(unresolved.values())
        has_errors = any(d.severity == "error" for d in self.diagnostics)

        if not self.divisions and not self.data_items:
            status = "failed"
        elif unresolved_list or self.unsupported or has_errors:
            status = "partial"
        else:
            status = "ok"

        return {
            "schema_version": SCHEMA_VERSION,
            "language": "cobol",
            "file": self.root,
            "kind": self.kind,
            "status": status,
            "source_hash": source_hash,
            "source_format": source_format,
            "line_count": line_count,
            "program_id": self.program_id,
            "divisions": self.divisions,
            "sections": self.sections,
            "paragraphs": self.paragraphs,
            "data_items": self.data_items,
            "file_control": self.file_control,
            "file_descriptions": self.file_descriptions,
            "copy_statements": copy_statements,
            "copybooks": copybooks,
            "copybook_search_path": copybook_dirs,
            "statements": self.statements,
            "xref": xref,
            "unresolved": unresolved_list,
            "unsupported": self.unsupported,
            "warnings": warnings,
        }


def _name_of(tok: Token) -> str:
    if tok.kind == "literal" and len(tok.text) >= 2 and tok.text[0] in "'\"":
        return tok.text[1:-1]
    return tok.upper


def _skip_noise(words: list[Token], k: int) -> int | None:
    while k < len(words) and words[k].upper in ("IS", "TO", "MODE", "ARE", "RECORD", "KEY", "FILE"):
        k += 1
    return k if k < len(words) else None


def _split_statements(s: list[Token]) -> list[list[Token]]:
    stmts: list[list[Token]] = []
    cur: list[Token] = []
    i = 0
    while i < len(s):
        t = s[i]
        if t.kind == "word" and t.upper == "EXEC":
            if cur:
                stmts.append(cur)
                cur = []
            k = i
            while k < len(s) and s[k].upper != "END-EXEC":
                k += 1
            stmts.append(s[i:k + 1])
            i = k + 1
            continue
        if t.kind == "word" and t.upper.startswith("END-"):
            # Scope terminators (END-IF, END-READ, ...) close the enclosing
            # construct; they are not part of the statement before them, so
            # they must not stretch that statement's line span.
            if cur:
                stmts.append(cur)
                cur = []
            i += 1
            continue
        is_verb = (t.kind == "word" and t.upper in STATEMENT_VERBS
                   and not (i > 0 and s[i - 1].upper == "EXIT"))
        if is_verb and cur:
            stmts.append(cur)
            cur = [t]
        else:
            cur.append(t)
        i += 1
    if cur:
        stmts.append(cur)
    return stmts


def _analyse_statement(toks, data_names, index_names, file_names, mnemonics) -> dict:
    verb = toks[0].upper
    n = len(toks)
    uppers = [t.upper for t in toks]
    skip: set[int] = set()
    targets: list[str] = []
    target_tokens: list[tuple[str, Token]] = []
    calls: list[dict] = []

    def ident_at(k: int) -> bool:
        t = toks[k]
        return t.kind == "word" and t.upper not in RESERVED_WORDS

    # procedure targets
    if verb == "PERFORM" and n > 1 and toks[1].kind in ("word", "number") and toks[1].upper not in RESERVED_WORDS:
        is_count = n > 2 and uppers[2] == "TIMES"
        is_data = toks[1].upper in data_names
        if not is_count and not is_data and not (toks[1].kind == "number" and n > 2 and uppers[2] == "TIMES"):
            targets.append(toks[1].upper)
            target_tokens.append((toks[1].upper, toks[1]))
            skip.add(1)
            if n > 3 and uppers[2] in ("THRU", "THROUGH"):
                targets.append(toks[3].upper)
                target_tokens.append((toks[3].upper, toks[3]))
                skip.add(3)
    elif verb == "GO":
        k = 1
        if k < n and uppers[k] == "TO":
            k += 1
        while k < n and uppers[k] != "DEPENDING":
            if ident_at(k) or toks[k].kind == "number":
                targets.append(toks[k].upper)
                target_tokens.append((toks[k].upper, toks[k]))
                skip.add(k)
            k += 1
    elif verb == "CALL" and n > 1:
        if toks[1].kind == "literal":
            calls.append({"program": _name_of(toks[1]), "dynamic": False})
        elif ident_at(1):
            calls.append({"program": toks[1].upper, "dynamic": True})

    # where the receiving (written) operands are
    write_range: tuple[int, int] | None = None
    single_writes: set[int] = set()

    def find(word_set, start=1) -> int | None:
        depth = 0
        for k in range(start, n):
            if toks[k].text == "(":
                depth += 1
            elif toks[k].text == ")":
                depth -= 1
            elif depth == 0 and uppers[k] in word_set:
                return k
        return None

    def zone_end(start: int) -> int:
        for k in range(start, n):
            if uppers[k] in _STOP_WRITE_ZONE or uppers[k].startswith("END-"):
                return k
        return n

    if verb == "MOVE":
        k = find({"TO"})
        if k is not None:
            write_range = (k + 1, zone_end(k + 1))
    elif verb == "SET":
        k = find({"TO", "UP", "DOWN"})
        if k is not None:
            write_range = (1, k)
    elif verb == "COMPUTE":
        k = find({"=", "EQUAL"})
        if k is not None:
            write_range = (1, k)
    elif verb in ("ADD", "SUBTRACT", "MULTIPLY", "DIVIDE"):
        k = find({"GIVING"})
        if k is None:
            k = find({"ADD": {"TO"}, "SUBTRACT": {"FROM"}, "MULTIPLY": {"BY"}, "DIVIDE": {"INTO"}}[verb])
        if k is not None:
            write_range = (k + 1, zone_end(k + 1))
    elif verb == "INITIALIZE":
        k = find({"REPLACING"})
        write_range = (1, k if k is not None else zone_end(1))
    elif verb == "ACCEPT":
        for k in range(1, n):
            if ident_at(k):
                single_writes.add(k)
                break
    elif verb in ("READ", "RETURN", "STRING", "UNSTRING"):
        k = find({"INTO"})
        if k is not None:
            write_range = (k + 1, zone_end(k + 1))
    elif verb == "INSPECT":
        if find({"REPLACING", "CONVERTING"}) is not None:
            for k in range(1, n):
                if ident_at(k):
                    single_writes.add(k)
                    break
        k = find({"TALLYING"})
        if k is not None and k + 1 < n and ident_at(k + 1):
            single_writes.add(k + 1)
    elif verb in ("PERFORM", "SEARCH"):
        for k in range(1, n - 1):
            if uppers[k] in ("VARYING", "AFTER") and ident_at(k + 1):
                single_writes.add(k + 1)

    reads: list[str] = []
    writes: list[str] = []
    files: list[str] = []
    unknown: list[tuple[str, Token]] = []
    depth = 0
    for k in range(1, n):
        t = toks[k]
        if t.text == "(":
            depth += 1
            continue
        if t.text == ")":
            depth -= 1
            continue
        if k in skip or not ident_at(k):
            continue
        if k > 1 and uppers[k - 1] == "OF" and uppers[k - 2] in ("LENGTH", "ADDRESS"):
            pass  # LENGTH OF x / ADDRESS OF x: x is read
        elif k > 0 and uppers[k - 1] in ("OF", "IN", "FUNCTION"):
            continue  # qualifier or intrinsic function name
        name = t.upper
        if name in file_names:
            if name not in files:
                files.append(name)
            continue
        if name in mnemonics:
            continue
        if name not in data_names and name not in index_names:
            unknown.append((name, t))
        is_write = depth == 0 and (k in single_writes or (write_range is not None and write_range[0] <= k < write_range[1]))
        bucket = writes if is_write else reads
        if name not in bucket:
            bucket.append(name)

    return {"reads": reads, "writes": writes, "targets": targets, "target_tokens": target_tokens,
            "calls": calls, "files": files, "unknown": unknown}
