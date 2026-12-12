import { issueText, shortHash } from "../utils/workbench.js";

const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

const STATUS_TEXT = {
  ok: "Parsed: all COPYBOOKs and names resolved",
  partial: "Parsed with gaps: see the warnings below",
  failed: "Parser could not read this file",
};

export default function WorkspaceHeader({
  folder,
  files,
  program,
  viewFile,
  modified,
  parse,
  onView,
  onRetryParse,
}) {
  const result = parse.result;
  const copies = result?.copy_statements || [];
  const issues = [...(result?.unresolved || []), ...(result?.unsupported || [])];
  const errorWarnings = (result?.warnings || []).filter((w) => w.severity !== "info");

  return (
    <div className="workspace-header">
      <div className="workspace-row">
        <nav className="file-nav" aria-label="Files">
          <span className="breadcrumb mono">{folder} /</span>
          {Object.keys(files).map((name) => (
            <button
              type="button"
              key={name}
              className={`file-tab ${name === viewFile ? "active" : ""}`}
              aria-current={name === viewFile ? "page" : undefined}
              onClick={() => onView(name)}
            >
              <span className="mono">{name}</span>
              {name === program && <span className="file-role">program</span>}
              {name === program && modified && (
                <span className="file-modified" title="Changed in this session (not saved to disk)">
                  modified
                </span>
              )}
            </button>
          ))}
        </nav>

        <div className="meta-strip">
          <span className="pill pill-secondary">COBOL subset</span>
          {result?.source_format && <span className="pill pill-secondary mono">{result.source_format} format</span>}
          {result?.source_hash && (
            <span className="pill mono" title={`SHA-256 ${result.source_hash}`}>
              {program} · {shortHash(result.source_hash)}
            </span>
          )}
          {copies.map((copy, i) => (
            <button
              type="button"
              key={`${copy.name}-${i}`}
              className={`pill pill-button ${copy.status === "resolved" ? "pill-ok" : "pill-warn"}`}
              onClick={() => (copy.resolved_path ? onView(copy.resolved_path) : onView(program, copy.start_line))}
              title={copy.resolved_path ? `Open ${copy.resolved_path}` : `Show the COPY statement (line ${copy.start_line})`}
            >
              <span aria-hidden="true">{copy.status === "resolved" ? "✓" : "!"}</span> COPY {copy.name}
              {copy.status === "resolved" ? ` → ${copy.resolved_path}` : ` · ${copy.status}`}
            </button>
          ))}
        </div>
      </div>

      <div className="parser-strip" role="status" aria-live="polite">
        {parse.state === "loading" && (
          <span className="muted">
            Reading files ✓ · Parsing {program} and resolving{" "}
            {Object.keys(files).length - 1} COPYBOOK file(s)…
          </span>
        )}

        {parse.state === "error" && (
          <div className="notice notice-bad" role="alert">
            <span>
              <strong>Parse request failed:</strong> {parse.error} Your files are still loaded.
            </span>
            <button type="button" className="btn btn-small btn-secondary" onClick={onRetryParse}>
              Retry parse
            </button>
          </div>
        )}

        {parse.state === "done" && result && (
          <>
            <span className={`status-tag status-${result.status}`}>
              <span aria-hidden="true">{result.status === "ok" ? "✓" : result.status === "partial" ? "!" : "✕"}</span>{" "}
              {STATUS_TEXT[result.status] || result.status}
            </span>
            <span className="muted small">
              {[
                count(result.line_count, "line"),
                count((result.paragraphs || []).filter((p) => p.division === "PROCEDURE").length, "paragraph"),
                count((result.data_items || []).length, "data item"),
                count(copies.length, "COPY statement"),
              ].join(" · ")}
            </span>
          </>
        )}
      </div>

      {parse.state === "done" && (issues.length > 0 || errorWarnings.length > 0) && (
        <ul className="issue-list" aria-label="Parser warnings">
          {issues.map((issue, i) => (
            <li key={`i${i}`} className="notice notice-warn">
              <span aria-hidden="true">!</span> {issueText(issue)}
            </li>
          ))}
          {errorWarnings.map((w, i) => (
            <li key={`w${i}`} className="notice notice-warn">
              <span aria-hidden="true">!</span> {w.message}
              {w.line ? <span className="mono muted"> ({w.file}:{w.line})</span> : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
