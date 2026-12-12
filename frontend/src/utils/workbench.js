// Pure helpers for the workbench. Nothing here talks to the network.

const PROGRAM_RE = /\.(cob|cbl|cobol)$/i;

export const isProgram = (name) => PROGRAM_RE.test(name || "");

export const basename = (path) => String(path || "").split("/").pop();

export function sourceLines(text) {
  const lines = String(text ?? "").split("\n");
  if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
  return lines;
}

/** Every loaded file except the program is sent as a COPYBOOK candidate. */
export function copybooksFor(files, program) {
  return Object.fromEntries(
    Object.entries(files).filter(([name]) => name !== program && !isProgram(name))
  );
}

export function requestPayload(files, program) {
  return {
    filename: program,
    source: files[program],
    source_format: "auto",
    copybooks: copybooksFor(files, program),
  };
}

export const shortHash = (hash) => (hash ? String(hash).slice(0, 12) : "");

/** A short excerpt of the cited lines, taken from the source we sent. */
export function excerpt(files, file, start, end, maxLines = 4) {
  const text = files[file] ?? files[basename(file)];
  if (text == null) return null;
  const lines = sourceLines(text);
  if (start < 1 || start > lines.length) return null;
  const last = Math.min(end, lines.length, start + maxLines - 1);
  const picked = lines.slice(start - 1, last).map((l) => l.replace(/\s+$/, ""));
  // Drop the indentation the cited lines share (COBOL's fixed columns) so
  // the excerpt stays readable in a narrow card.
  const indent = Math.min(...picked.filter((l) => l.trim()).map((l) => l.match(/^ */)[0].length));
  return {
    text: picked.map((l) => l.slice(Number.isFinite(indent) ? indent : 0)).join("\n"),
    truncated: last < end,
  };
}

/**
 * Describe what the parser knows about a cited location, using the
 * /api/parse result (parser facts only, no inference).
 */
export function describeLocation(parseResult, program, file, line) {
  if (!parseResult) return null;
  const within = (rec) => rec.file === file && rec.start_line <= line && line <= (rec.end_line ?? rec.start_line);

  const item = (parseResult.data_items || []).find(within);
  if (item) {
    const pic = item.picture ? ` · PIC ${item.picture}` : "";
    const level = item.level === 88 ? "condition" : `level ${String(item.level).padStart(2, "0")}`;
    return `DATA DIVISION item ${item.name} (${level}${pic})`;
  }
  const stmt = (parseResult.statements || []).find(within);
  if (stmt) {
    return stmt.paragraph ? `${stmt.verb} statement in ${stmt.paragraph}` : `${stmt.verb} statement`;
  }
  if (file === program) {
    const para = (parseResult.paragraphs || []).find(
      (p) => p.division === "PROCEDURE" && p.start_line <= line && line <= p.end_line
    );
    if (para) return `Paragraph ${para.name}`;
  }
  return null;
}

/** Resolution status of a COPYBOOK file, when the cited file is one. */
export function copybookStatus(parseResult, program, file) {
  if (!parseResult || file === program) return null;
  const copy = (parseResult.copy_statements || []).find((c) => c.resolved_path === file);
  return copy ? { name: copy.name, status: copy.status } : null;
}

export function issueText(issue) {
  if (typeof issue === "string") return issue;
  const where = (issue.locations || [])
    .slice(0, 3)
    .map((l) => `${l.file}:${l.line}`)
    .join(", ");
  const at = where ? ` (${where})` : "";
  switch (issue.kind) {
    case "copybook":
      return `COPYBOOK ${issue.name} could not be resolved${at}. ${issue.reason || ""}`.trim();
    case "data-name":
      return `${issue.name} is used but not defined${at}.`;
    case "procedure":
      return `Paragraph or section ${issue.name} was not found${at}.`;
    default:
      if (issue.construct) return `${issue.construct}: ${issue.message || "not analysed"}${at}`;
      return issue.message || issue.name || JSON.stringify(issue);
  }
}

/**
 * /api/ask flattens parser issues into Python-repr strings. Turn the common
 * ones back into readable text; leave anything else unchanged.
 */
export function readableWarning(text) {
  const s = String(text);
  if (!s.startsWith("{'")) return s;
  const field = (key) => s.match(new RegExp(`'${key}': '([^']*)'`))?.[1];
  const kind = field("kind");
  const name = field("name");
  if (kind && name) {
    const line = s.match(/'line': (\d+)/)?.[1];
    const file = s.match(/'file': '([^']*)'/)?.[1];
    return issueText({ kind, name, locations: file && line ? [{ file, line }] : [] });
  }
  const construct = field("construct");
  if (construct) return `${construct}: ${field("message") || "not analysed"}`;
  return s;
}

const AI_DOWN_ANSWER = /^AI explanation is currently unavailable/i;
const AI_DOWN_WARNING = /could not generate an explanation/i;

export function askWasAnswered(response) {
  const answerDown = AI_DOWN_ANSWER.test(response?.answer || "");
  const warningDown = (response?.warnings || []).some((w) => AI_DOWN_WARNING.test(String(w)));
  return !(answerDown || warningDown);
}

export const isAiOutage = (message) => /groq|api[_ ]key|quota|rate limit|model/i.test(message || "");

/** Unified diff -> rows with real old/new line numbers. */
export function diffRows(unifiedDiff) {
  const rows = [];
  let oldNo = 0;
  let newNo = 0;
  for (const line of String(unifiedDiff || "").split("\n")) {
    if (line.startsWith("---") || line.startsWith("+++")) {
      rows.push({ kind: "file", text: line });
    } else if (line.startsWith("@@")) {
      const m = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
      if (m) {
        oldNo = Number(m[1]);
        newNo = Number(m[2]);
      }
      rows.push({ kind: "hunk", text: line });
    } else if (line.startsWith("+")) {
      rows.push({ kind: "add", newNo: newNo++, text: line.slice(1) });
    } else if (line.startsWith("-")) {
      rows.push({ kind: "del", oldNo: oldNo++, text: line.slice(1) });
    } else if (line.startsWith(" ")) {
      rows.push({ kind: "ctx", oldNo: oldNo++, newNo: newNo++, text: line.slice(1) });
    } else if (line.startsWith("\\")) {
      rows.push({ kind: "note", text: line });
    }
  }
  return rows;
}
