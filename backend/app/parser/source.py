"""Reading COBOL source text and turning it into positioned tokens.

Fixed format (the default for mainframe code):
    columns 1-6   sequence area (ignored)
    column 7      indicator: '*' or '/' comment, '-' continuation, 'D' debug
    columns 8-11  area A (division/section/paragraph names, 01/77 levels)
    columns 12-72 area B
    columns 73-   identification area (ignored)

Free format: the whole line is code; '*>' starts a comment.

Every character kept from the source remembers its physical line and column,
so every token can be traced back to the exact place it came from.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from .reserved import COMMENT_ENTRY_PARAGRAPHS

FIXED_CODE_START = 7   # 0-based index of column 8
FIXED_CODE_END = 72    # exclusive index: column 72 is the last code column
AREA_A_LAST_COL = 11

_WORD_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
_LITERAL_PREFIXES = {"X", "N", "Z", "G", "B", "NX", "BX", "U"}
_LISTING_DIRECTIVES = re.compile(r"^\s*(EJECT|SKIP1|SKIP2|SKIP3)\s*\.?\s*$", re.I)


@dataclass
class Diagnostic:
    code: str
    message: str
    file: str
    line: int | None
    severity: str = "warning"  # info | warning | error

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "file": self.file,
            "line": self.line,
        }


@dataclass
class Token:
    text: str
    kind: str  # word | number | literal | pic | period | punct | pseudo
    file: str
    line: int
    col: int
    end_line: int
    area_a: bool
    start: int = 0  # offsets into the owning stream's text
    end: int = 0
    root_line: int = 0  # line in the top-level program (COPY line for copied tokens)

    @property
    def upper(self) -> str:
        return self.text.upper() if self.kind in ("word", "pic") else self.text


@dataclass
class SourceStream:
    """Code text with comments and sequence areas removed.

    ``pos[i]`` is the (line, col) the i-th character of ``text`` came from.
    """

    file: str
    format: str
    text: str
    pos: list[tuple[int, int]]
    first_col: dict[int, int]  # line -> column of its first code character
    line_count: int
    diagnostics: list[Diagnostic] = field(default_factory=list)


def decode_source(data: bytes, file: str, diagnostics: list[Diagnostic]) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        diagnostics.append(Diagnostic(
            "encoding-fallback",
            "File is not valid UTF-8; decoded as Latin-1.",
            file, None, "info",
        ))
        return data.decode("latin-1")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect_format(lines: list[str]) -> str:
    """Guess fixed or free format from the shape of the lines."""
    fixed_votes = free_votes = 0
    for raw in lines[:400]:
        line = raw.rstrip("\r\n")
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.upper().startswith(">>SOURCE") and "FREE" in stripped.upper():
            return "free"
        if stripped.startswith("*>") and line.index("*>") < 6:
            free_votes += 1
            continue
        seq_ok = line[:6].strip() == "" or line[:6].strip().isdigit()
        if len(line) > 6 and line[6] in "*/-" and seq_ok:
            fixed_votes += 1
            continue
        first = len(line) - len(line.lstrip())
        seq = line[:6]
        if first >= 7 and (seq.strip() == "" or seq.strip().isdigit()):
            fixed_votes += 1
        elif len(line) > 7 and seq.strip().isdigit() and line[6] == " ":
            fixed_votes += 1
        elif first < 6:
            free_votes += 1
    return "free" if free_votes > fixed_votes else "fixed"


def build_stream(text: str, file: str, source_format: str = "auto") -> SourceStream:
    lines = text.splitlines()
    fmt = detect_format(lines) if source_format == "auto" else source_format
    diagnostics: list[Diagnostic] = []

    # Logical lines: each is a list of (char, line, col). Continuation lines
    # are appended to the previous logical line.
    logical: list[list[tuple[str, int, int]]] = []
    first_col: dict[int, int] = {}
    in_literal: str | None = None  # quote character still open at end of last line
    warned_tabs = warned_debug = False

    for lineno, raw in enumerate(lines, start=1):
        line = raw.rstrip("\r\n")
        if "\t" in line:
            line = line.expandtabs(8)
            if not warned_tabs:
                diagnostics.append(Diagnostic(
                    "tab-expanded",
                    "Tab characters were expanded to 8-column stops; column positions may differ from your editor.",
                    file, lineno, "info",
                ))
                warned_tabs = True

        if fmt == "fixed":
            if len(line) < 7:
                indicator, code, code_start = " ", "", FIXED_CODE_START
            else:
                indicator = line[6]
                code = line[FIXED_CODE_START:FIXED_CODE_END]
                code_start = FIXED_CODE_START
            if indicator in "*/":
                continue
            if indicator in "Dd":
                if not warned_debug:
                    diagnostics.append(Diagnostic(
                        "debug-lines-skipped",
                        "Debugging lines (D in column 7) are treated as comments.",
                        file, lineno, "info",
                    ))
                    warned_debug = True
                continue
            if indicator not in " -":
                diagnostics.append(Diagnostic(
                    "unknown-indicator",
                    f"Unknown indicator {indicator!r} in column 7; line treated as code.",
                    file, lineno,
                ))
                indicator = " "
        else:
            indicator, code, code_start = " ", line, 0

        stripped = code.strip()
        if not stripped:
            continue
        if stripped.startswith(">>") or _LISTING_DIRECTIVES.match(code):
            continue  # compiler directive or listing control
        if fmt == "free" and stripped.startswith("*>"):
            continue

        chars = [(ch, lineno, code_start + i + 1) for i, ch in enumerate(code)]

        if indicator == "-" and logical:
            prev = logical[-1]
            body = chars
            while body and body[0][0] == " ":
                body = body[1:]
            if in_literal:
                # The literal runs to column 72 on the previous line; it
                # resumes after the quote that opens the continuation line.
                last_line, last_col = prev[-1][1], prev[-1][2]
                while last_col < FIXED_CODE_END:
                    last_col += 1
                    prev.append((" ", last_line, last_col))
                if body and body[0][0] == in_literal:
                    body = body[1:]
                else:
                    diagnostics.append(Diagnostic(
                        "bad-continuation",
                        "Continued literal should resume with a quote on the continuation line.",
                        file, lineno,
                    ))
            else:
                while prev and prev[-1][0] == " ":
                    prev.pop()
            prev.extend(body)
            in_literal = _open_quote(prev, in_literal=None)
            first_col.setdefault(lineno, body[0][2] if body else code_start + 1)
            continue
        if indicator == "-":
            diagnostics.append(Diagnostic(
                "orphan-continuation",
                "Continuation line has no line to continue.",
                file, lineno,
            ))

        trimmed = chars
        while trimmed and trimmed[-1][0] == " " and fmt == "free":
            trimmed = trimmed[:-1]
        # keep trailing spaces in fixed format only while a literal is open
        logical.append(trimmed)
        lead = len(code) - len(code.lstrip())
        first_col[lineno] = code_start + lead + 1
        in_literal = _open_quote(trimmed, in_literal=None)

    text_chars: list[str] = []
    pos: list[tuple[int, int]] = []
    for ll in logical:
        # drop trailing blanks (they only matter inside open literals, which
        # were already handled when the continuation was joined)
        end = len(ll)
        while end and ll[end - 1][0] == " ":
            end -= 1
        for ch, ln, col in ll[:end]:
            text_chars.append(ch)
            pos.append((ln, col))
        if end:
            ln, col = ll[end - 1][1], ll[end - 1][2] + 1
        elif ll:
            ln, col = ll[0][1], ll[0][2]
        else:
            continue
        text_chars.append("\n")
        pos.append((ln, col))

    return SourceStream(
        file=file,
        format=fmt,
        text="".join(text_chars),
        pos=pos,
        first_col=first_col,
        line_count=len(lines),
        diagnostics=diagnostics,
    )


def _open_quote(chars: list[tuple[str, int, int]], in_literal: str | None) -> str | None:
    """Return the quote character left open at the end of ``chars``."""
    quote = in_literal
    i = 0
    n = len(chars)
    while i < n:
        ch = chars[i][0]
        if quote:
            if ch == quote:
                if i + 1 < n and chars[i + 1][0] == quote:
                    i += 2
                    continue
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "*" and i + 1 < n and chars[i + 1][0] == ">":
            break  # floating comment
        i += 1
    return quote


def literal_spans(text: str) -> list[tuple[int, int]]:
    """Character ranges of string literals in stream text."""
    spans = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "'\"":
            start = i
            i += 1
            while i < n and text[i] != "\n":
                if text[i] == ch:
                    if i + 1 < n and text[i + 1] == ch:
                        i += 2
                        continue
                    break
                i += 1
            spans.append((start, i + 1))
        i += 1
    return spans


def tokenize(stream: SourceStream) -> list[Token]:
    text, pos = stream.text, stream.pos
    n = len(text)
    tokens: list[Token] = []
    pic_pending = False
    i = 0

    def make(kind: str, start: int, end: int, value: str | None = None) -> Token:
        line, col = pos[start]
        end_line = pos[end - 1][0] if end > start else line
        if stream.format == "fixed":
            area_a = col <= AREA_A_LAST_COL
        else:
            area_a = stream.first_col.get(line) == col
        return Token(
            text=text[start:end] if value is None else value,
            kind=kind, file=stream.file, line=line, col=col,
            end_line=end_line, area_a=area_a, start=start, end=end,
            root_line=line,
        )

    while i < n:
        ch = text[i]

        if ch.isspace():
            i += 1
            continue
        if ch in ",;" and (i + 1 >= n or text[i + 1].isspace()):
            i += 1
            continue
        if ch == "*" and i + 1 < n and text[i + 1] == ">":
            while i < n and text[i] != "\n":
                i += 1
            continue

        if pic_pending and not (ch == "." and (i + 1 >= n or text[i + 1].isspace())):
            if text[i:i + 2].upper() == "IS" and (i + 2 >= n or text[i + 2].isspace()):
                tokens.append(make("word", i, i + 2))
                i += 2
                continue
            start = i
            while i < n and not text[i].isspace():
                i += 1
            end = i
            # a trailing period or comma followed by a space is a separator
            while end - 1 > start and text[end - 1] in ".,;":
                end -= 1
            tokens.append(make("pic", start, end))
            i = end
            pic_pending = False
            continue

        if ch in "'\"":
            i = _scan_literal(text, i, stream, tokens, make)
            continue

        if text.startswith("==", i):
            tokens.append(make("pseudo", i, i + 2))
            i += 2
            continue

        if ch == ".":
            if i + 1 >= n or text[i + 1].isspace():
                tokens.append(make("period", i, i + 1))
                i += 1
                pic_pending = False
                prev = tokens[-2] if len(tokens) > 1 else None
                if (prev is not None and prev.kind == "word" and prev.area_a
                        and prev.upper in COMMENT_ENTRY_PARAGRAPHS):
                    i = _skip_comment_entry(stream, i)
                continue
            if text[i + 1].isdigit():
                start = i
                i += 1
                while i < n and text[i].isdigit():
                    i += 1
                tokens.append(make("number", start, i))
                continue
            tokens.append(make("punct", i, i + 1))
            i += 1
            continue

        if ch in "+-" and i + 1 < n and (text[i + 1].isdigit() or text[i + 1] == "."):
            prev = tokens[-1] if tokens else None
            if prev is None or prev.kind in ("punct", "period", "pseudo") and prev.text != ")" or (
                prev.kind == "word" and prev.upper in _VALUE_INTRODUCERS
            ):
                start = i
                i += 1
                i = _scan_number(text, i)
                tokens.append(make("number", start, i))
                continue

        if ch in _WORD_CHARS:
            start = i
            while i < n and text[i] in _WORD_CHARS:
                i += 1
            # decimal point inside a numeric literal: 12.50
            word = text[start:i]
            if word.isdigit() and i + 1 < n and text[i] == "." and text[i + 1].isdigit():
                i = _scan_number(text, i)
                tokens.append(make("number", start, i))
                continue
            # hex / national literal prefixes: X'FF', N"..."
            if i < n and text[i] in "'\"" and word.upper() in _LITERAL_PREFIXES:
                i = _scan_literal(text, i, stream, tokens, make, start=start)
                continue
            kind = "number" if word.isdigit() else "word"
            tok = make(kind, start, i)
            tokens.append(tok)
            if kind == "word":
                u = word.upper()
                pic_pending = u in ("PIC", "PICTURE")
            continue

        if text.startswith("**", i) or text.startswith("<=", i) or text.startswith(">=", i):
            tokens.append(make("punct", i, i + 2))
            i += 2
            continue

        tokens.append(make("punct", i, i + 1))
        i += 1

    return tokens


_VALUE_INTRODUCERS = {
    "VALUE", "VALUES", "IS", "ARE", "THRU", "THROUGH", "TO", "BY", "FROM",
    "GIVING", "INTO", "OCCURS", "UNTIL", "THAN", "EQUAL", "AND", "OR", "NOT",
    "WHEN", "ALSO", "RETURN-CODE", "MOVE", "ADD", "SUBTRACT", "MULTIPLY",
    "DIVIDE", "COMPUTE", "IF", "DISPLAY",
}


def _skip_comment_entry(stream: SourceStream, i: int) -> int:
    """Skip the free text after AUTHOR. / REMARKS. etc. It runs to the end of
    the line and, in fixed format, over following lines whose Area A is blank."""
    text, n = stream.text, len(stream.text)
    while True:
        nl = text.find("\n", i)
        if nl == -1:
            return n
        k = nl + 1
        while k < n and text[k] == " ":
            k += 1
        if k >= n:
            return n
        if stream.format != "fixed" or stream.pos[k][1] <= AREA_A_LAST_COL:
            return nl + 1
        i = k


def _scan_number(text: str, i: int) -> int:
    n = len(text)
    while i < n and text[i].isdigit():
        i += 1
    if i + 1 < n and text[i] == "." and text[i + 1].isdigit():
        i += 1
        while i < n and text[i].isdigit():
            i += 1
    return i


def _scan_literal(text, i, stream, tokens, make, start=None) -> int:
    quote = text[i]
    begin = i if start is None else start
    i += 1
    n = len(text)
    while i < n:
        if text[i] == quote:
            if i + 1 < n and text[i + 1] == quote:
                i += 2
                continue
            i += 1
            tokens.append(make("literal", begin, i))
            return i
        if text[i] == "\n":
            break
        i += 1
    tok = make("literal", begin, i)
    tokens.append(tok)
    stream.diagnostics.append(Diagnostic(
        "unterminated-literal",
        "String literal is not closed on this line.",
        stream.file, tok.line,
    ))
    return i
