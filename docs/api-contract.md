# CodeAtlas API Contract

## Parser result

- file path
- parsed divisions, sections, paragraphs, and data items
- source line spans
- COPY statements
- resolved COPYBOOK links
- unresolved names and parser warnings

## Explanation response

- answer
- evidence: file, start line, end line, symbol, parser status, and relationship
  (`definitions`, `modified`, or `referenced`) when returned by cross-reference retrieval
- warnings or uncertainty

## Proposed edit response

- target file and source span
- original source hash
- proposed replacement
- unified diff
- evidence references
- generated test fixture: setup/input, expected behavior, assertions or steps
- validation status and any unavailable checks

### Diff and validation module contract

The `backend.app.validation` module owns patch mechanics and never writes a
source file. A proposal contains:

```json
{
  "target_file": "sample-cobol/account.cob",
  "target_span": {"start_line": 10, "end_line": 12},
  "original_hash": "<sha256 of exact UTF-8 source text>",
  "proposed_replacement": "...",
  "evidence_references": [],
  "test_fixture": {
    "setup_input": {},
    "expected_behavior": "...",
    "assertions": [],
    "validation_steps": []
  }
}
```

Line spans are one-based and inclusive. A caller must pass an explicit accept
decision. Rejected proposals, stale source hashes, and out-of-range spans return
without candidate source. For an accepted, current proposal the module returns
the unified diff and candidate text; the caller controls persistence. The
caller may supply a re-parse callback and configured-check callback. Missing
callbacks are reported as unavailable, never as successful checks.

The validation result includes `status`, `parse_status`, `checks_status`,
`checks_run`, `unavailable_checks`, and `messages`. Patch results distinguish
`accepted`, `rejected`, `stale`, and `invalid_span` outcomes and include both
the proposal hash and the current source hash.


### Local SQLite parser index

The API refreshes `.codeatlas/index.sqlite3` from each current parse snapshot and uses it for symbol, cross-reference, source-span, and keyword lookup. It records file hashes and COPY/COPY REPLACING relationships. It does not store source text. Set `CODEATLAS_INDEX_PATH` to select another database location.

### Language parser registry

The API selects a parser by file extension through `backend.app.parser.base`. Adapters return the shared parser result shape. COBOL is the only bundled implementation. A Fortran adapter can register through the same contract, but no Fortran parser ships with this prototype.
