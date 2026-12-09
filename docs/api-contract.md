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
- evidence: file, start line, end line, symbol, parser status
- warnings or uncertainty

## Proposed edit response

- target file and source span
- original source hash
- proposed replacement
- unified diff
- evidence references
- generated test fixture: setup/input, expected behavior, assertions or steps
- validation status and any unavailable checks
