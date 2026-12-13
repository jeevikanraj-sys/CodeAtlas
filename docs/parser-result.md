# Parser result (COBOL)

Owner: Sanjeev Bhat (`backend/app/parser/`). Schema version `0.1.0`.
This expands the "Parser result" section of `api-contract.md`. Tell the
parser owner before depending on a field not listed here, and expect a
version bump if a listed field changes.

## Running it

Pure Python 3.10+, standard library only.

```bash
cd backend
python -m app.parser ../sample-cobol/account.cob -I ../sample-cobol --base-dir ..           # JSON
python -m app.parser ../sample-cobol/account.cob -I ../sample-cobol --base-dir .. --summary # readable
```

```python
from app.parser import parse_file, parse_text
result = parse_file("sample-cobol/account.cob", copybook_dirs=["sample-cobol"], base_dir=".")
result = parse_text(uploaded_text, path="uploads/account.cob", copybook_dirs=["uploads"])
```

Tests: `python -m unittest discover -s tests -v` from the repository root.

## Conventions

- Lines are 1-based physical lines in the file named by the record's `file`.
- Every path is relative to `base_dir`, with `/` separators. Pass the same `base_dir`
  everywhere so evidence paths match what the UI shows.
- Names (data items, paragraphs, files) are upper-case. Literals keep their quotes:
  `'I'`, `X'FF'`.
- Items that come from a COPYBOOK carry **the COPYBOOK's file and lines**, not the
  line of the COPY statement.
- `source_hash` is the SHA-256 of the raw file bytes. Patch guards can compare against it.
- A statement's span covers the statement only. Scope terminators such as `END-IF`
  and `END-READ` close the enclosing block and do not extend the statement before them.
- `copybook_search_path` depends on the machine's folders. Leave it out when comparing results.

## Top-level fields

| Field | Meaning |
|---|---|
| `schema_version`, `language` | `"0.1.0"`, `"cobol"` |
| `file`, `kind` | parsed file; `program`, or `copybook` when the file only holds data entries |
| `status` | `ok`: everything resolved and supported. `partial`: see `unresolved` / `unsupported` / error warnings. `failed`: no COBOL structure found |
| `source_hash`, `source_format`, `line_count` | SHA-256 of the bytes; `fixed` or `free` (auto-detected); physical line count |
| `program_id` | from `PROGRAM-ID` |
| `divisions[]` | `{name, start_line, end_line}`; PROCEDURE also has `using[]` |
| `sections[]` | `{name, division, start_line, end_line}`. Data sections are `FILE`, `WORKING-STORAGE`, … |
| `paragraphs[]` | `{name, division, section, start_line, end_line}`. Includes ID/ENVIRONMENT paragraphs such as `PROGRAM-ID`; filter on `division == "PROCEDURE"` for code |
| `data_items[]` | see below |
| `file_control[]` | `SELECT` entries: `{name, assign, organization, access, file_status, record_key, file, line}` |
| `file_descriptions[]` | `FD`/`SD`: `{name, type, file, start_line, end_line, records[]}` |
| `copy_statements[]` | every COPY: `{name, library, file, start_line, end_line, status, resolved_path, source_hash, replacing[], depth}`. `status`: `resolved`, `unresolved`, `cycle`, `depth-limit`, `unreadable`, `unsupported` |
| `copybooks[]` | distinct resolved COPYBOOK files: `{name, path, source_hash, line_count, format}` |
| `copybook_search_path[]` | directories searched after the including file's own folder |
| `statements[]` | see below |
| `xref` | `{NAME: {definitions[], modified[], referenced[]}}` for every data name |
| `unresolved[]` | `{kind, name, reason, locations[{file, line}]}`. `kind`: `copybook`, `data-name`, `procedure` |
| `unsupported[]` | `{construct, file, start_line, end_line, message}`: text seen but not analysed |
| `warnings[]` | `{code, severity, message, file, line}`; `severity` is `info`, `warning` or `error` |

### `data_items[]`

`id` (stable within one parse, for example `data-6`), `name` (`FILLER` if unnamed), `level`,
`file`, `start_line`, `end_line` (this entry), `extent_end_line` (last line of the
group's children in the same file), `section`, `fd`, `copybook` (path or null),
`parent` (id), `path` (record → item names), `picture`, `usage`, `value` (text as
written, non-88), `values[]` (88 condition values, `'A' THRU 'M'` for ranges),
`occurs {min, max, depending_on, keys[], indexed_by[]}`, `redefines`,
`renames {from, thru}`, `other_clauses[]`, `unparsed[]` (clause text the parser could not read).

### `statements[]`

`id`, `verb` (`MOVE`, `SET`, `EXEC SQL`, …; `WHEN`/`ELSE` are listed as their own
entries), `file`, `start_line`, `end_line`, `paragraph`, `section`, `text`
(normalised source), `reads[]`, `writes[]` (receiving operands), `targets[]`
(PERFORM / GO TO procedure names), `calls[{program, dynamic}]`, `files[]`.

### `xref` and condition names

`modified` / `referenced` entries are `{statement, file, line, paragraph, verb}`.
Setting an 88-level condition (for example `SET ACCT-INACTIVE TO TRUE`) also records a
`modified` entry on its parent field with `via: "<condition>"`. That is how the parser
answers "where is account status set?".

## Shared-sample examples

Full parser output for the shared sample, with paths as `/api/parse` returns them:

- `docs/examples/parser-result-account.json`: `account.cob` with `account-copy.cpy`, `status: ok`
- `docs/examples/parser-result-account-unresolved-copybook.json`: the same program
  without its COPYBOOK, `status: partial`, with the COPYBOOK and both missing fields in `unresolved`

`tests/test_parser_integration.py` checks that these files stay current, that every span
points at the right source text, and that `/api/parse` returns them unchanged.

## Example (from `tests/fixtures/cobol/acctstat.cob`, trimmed)

```json
{
  "schema_version": "0.1.0",
  "language": "cobol",
  "file": "tests/fixtures/cobol/acctstat.cob",
  "kind": "program",
  "status": "ok",
  "source_hash": "7f01ff44d646ec9b00e078a3227764f70926fa3929098089fe2dab25467bdff2",
  "source_format": "fixed",
  "line_count": 54,
  "program_id": "ACCTSTAT",
  "divisions": [
    {
      "name": "PROCEDURE",
      "start_line": 27,
      "end_line": 54,
      "using": []
    }
  ],
  "sections": [
    {
      "name": "WORKING-STORAGE",
      "division": "DATA",
      "start_line": 18,
      "end_line": 26
    }
  ],
  "paragraphs": [
    {
      "name": "9000-FINALIZE",
      "division": "PROCEDURE",
      "section": null,
      "start_line": 51,
      "end_line": 54
    }
  ],
  "data_items": [
    {
      "id": "data-6",
      "name": "ACCT-STATUS",
      "level": 5,
      "file": "tests/fixtures/cobol/ACCTREC.cpy",
      "start_line": 7,
      "end_line": 7,
      "extent_end_line": 10,
      "section": "FILE SECTION",
      "fd": "ACCOUNT-FILE",
      "copybook": "tests/fixtures/cobol/ACCTREC.cpy",
      "parent": "data-1",
      "path": [
        "ACCOUNT-RECORD",
        "ACCT-STATUS"
      ],
      "picture": "X",
      "usage": null,
      "value": null,
      "values": [],
      "occurs": null,
      "redefines": null,
      "renames": null,
      "other_clauses": [],
      "unparsed": []
    }
  ],
  "copy_statements": [
    {
      "name": "ACCTREC",
      "library": null,
      "file": "tests/fixtures/cobol/acctstat.cob",
      "start_line": 17,
      "end_line": 17,
      "status": "resolved",
      "resolved_path": "tests/fixtures/cobol/ACCTREC.cpy",
      "source_hash": "e105ec6e2e356e65f7d4709c30e3e8ddb496c1dcdd7f0b080b9b8bfc1034183d",
      "replacing": [],
      "depth": 0
    }
  ],
  "copybooks": [
    {
      "name": "ACCTREC",
      "path": "tests/fixtures/cobol/ACCTREC.cpy",
      "source_hash": "e105ec6e2e356e65f7d4709c30e3e8ddb496c1dcdd7f0b080b9b8bfc1034183d",
      "line_count": 11,
      "format": "fixed"
    }
  ],
  "statements": [
    {
      "id": "stmt-10",
      "verb": "SET",
      "file": "tests/fixtures/cobol/acctstat.cob",
      "start_line": 40,
      "end_line": 40,
      "paragraph": "2000-PROCESS-ACCOUNT",
      "section": null,
      "text": "SET ACCT-INACTIVE TO TRUE",
      "reads": [],
      "writes": [
        "ACCT-INACTIVE"
      ],
      "targets": [],
      "calls": [],
      "files": []
    }
  ],
  "xref": {
    "ACCT-STATUS": {
      "definitions": [
        "data-6"
      ],
      "modified": [
        {
          "statement": "stmt-10",
          "file": "tests/fixtures/cobol/acctstat.cob",
          "line": 40,
          "paragraph": "2000-PROCESS-ACCOUNT",
          "verb": "SET",
          "via": "ACCT-INACTIVE"
        },
        {
          "statement": "stmt-13",
          "file": "tests/fixtures/cobol/acctstat.cob",
          "line": 43,
          "paragraph": "2000-PROCESS-ACCOUNT",
          "verb": "SET",
          "via": "ACCT-ACTIVE"
        }
      ],
      "referenced": [
        {
          "statement": "stmt-14",
          "file": "tests/fixtures/cobol/acctstat.cob",
          "line": 45,
          "paragraph": "2000-PROCESS-ACCOUNT",
          "verb": "MOVE"
        }
      ]
    }
  },
  "unresolved": [],
  "unsupported": [],
  "warnings": []
}
```

## What the parser supports

- Fixed format (sequence area, column 7 indicators, columns 73+ ignored, continued
  literals and words) and free format (`*>` comments, `>>SOURCE FORMAT FREE`).
- COPY with `OF/IN library`, nested COPY, cycle detection, and `REPLACING` with pseudo-text,
  whole words, IBM `:TAG:` partial words, and `LEADING`/`TRAILING`.
- DATA DIVISION levels 01–49, 66, 77 and 88 with PIC, USAGE, VALUE(S)/THRU, OCCURS (DEPENDING,
  KEY, INDEXED BY), REDEFINES, RENAMES, SIGN, JUSTIFIED, SYNC, BLANK WHEN ZERO.
- PROCEDURE DIVISION sections, paragraphs, DECLARATIVES, statement splitting, and
  read/write analysis for MOVE, SET, COMPUTE, ADD/SUBTRACT/MULTIPLY/DIVIDE (incl. GIVING,
  REMAINDER), INITIALIZE, ACCEPT, READ/RETURN INTO, STRING/UNSTRING INTO, INSPECT,
  PERFORM VARYING; subscripts count as reads.

## Known limitations (reported, not hidden)

- `REPLACE` statements and `DECIMAL-POINT IS COMMA` are not applied. They appear in
  `warnings` and `unsupported`.
- `EXEC SQL` / `EXEC CICS` blocks are recorded as statements and `unsupported` entries.
  Host variables inside them are not cross-referenced.
- Writing to a group item (`MOVE … TO ACCOUNT-RECORD`) is not propagated to its children.
- `CALL … USING BY REFERENCE` arguments are listed as reads; the callee may change them.
- Nested or concatenated programs are merged into one result and flagged as `multiple-programs`.
- This is not a compiler. Code that is syntactically wrong can still parse, and no
  semantic checks such as type compatibility are made.

## Adding another language

`app.parser.base` defines the `LanguageParser` adapter and registry
(`parser_for_path`), and the API dispatches requests through that registry. A
Fortran adapter would return the same top-level keys, using empty lists for
concepts it lacks. The registry supports extension, but no Fortran parser ships
with this prototype. Parsed metadata is indexed in SQLite without storing source text.
