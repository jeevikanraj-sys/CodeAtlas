"""Command line: python -m app.parser FILE [-I DIR ...] (run from backend/)."""

from __future__ import annotations

import argparse
import json
import sys

from .cobol import parse_file


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.parser",
                                 description="Parse a COBOL program or COPYBOOK and print the result as JSON.")
    ap.add_argument("file", help="COBOL source file")
    ap.add_argument("-I", "--copybook-dir", action="append", default=[], metavar="DIR",
                    help="directory to search for COPYBOOKs (repeatable); the program's own folder is always searched")
    ap.add_argument("--base-dir", help="paths in the output are relative to this folder (default: current folder)")
    ap.add_argument("--format", choices=["auto", "fixed", "free"], default="auto", help="source format")
    ap.add_argument("--compact", action="store_true", help="print JSON on one line")
    ap.add_argument("--summary", action="store_true", help="print a short human-readable summary instead of JSON")
    args = ap.parse_args(argv)

    try:
        result = parse_file(args.file, args.copybook_dir, args.base_dir, args.format)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.summary:
        print(_summary(result))
    else:
        json.dump(result, sys.stdout, indent=None if args.compact else 2)
        print()
    return 0


def _summary(r: dict) -> str:
    lines = [
        f"{r['file']}  [{r['status']}]  program={r['program_id']}  format={r['source_format']}  lines={r['line_count']}",
        "divisions:  " + ", ".join(f"{d['name']} {d['start_line']}-{d['end_line']}" for d in r["divisions"]),
        f"sections: {len(r['sections'])}  paragraphs: {len(r['paragraphs'])}  data items: {len(r['data_items'])}  "
        f"statements: {len(r['statements'])}",
    ]
    for c in r["copy_statements"]:
        lines.append(f"COPY {c['name']} at {c['file']}:{c['start_line']} -> {c['status']}"
                     + (f" ({c['resolved_path']})" if c["resolved_path"] else ""))
    for u in r["unresolved"]:
        locs = ", ".join(f"{l['file']}:{l['line']}" for l in u["locations"][:3])
        lines.append(f"UNRESOLVED {u['kind']} {u['name']} at {locs}")
    for u in r["unsupported"]:
        lines.append(f"UNSUPPORTED {u['construct']} at {u['file']}:{u['start_line']}")
    for w in r["warnings"]:
        lines.append(f"{w['severity'].upper()} {w['code']} at {w['file']}:{w['line']}: {w['message']}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
