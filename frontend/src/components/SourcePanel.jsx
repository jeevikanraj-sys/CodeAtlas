import { useEffect, useState } from "react";
import { sourceLines } from "../utils/workbench.js";

const lineId = (file, n) => `src-${file.replace(/[^A-Za-z0-9]/g, "_")}-${n}`;

export default function SourcePanel({
  files,
  viewFile,
  program,
  selection,
  onSelect,
  pulse,
  markedLines,
  proposalSpan,
  editInput,
  onEditInput,
  includeSelection,
  onIncludeSelection,
  onPropose,
  proposing,
  editError,
  canEdit,
  className,
}) {
  const lines = sourceLines(files[viewFile]);
  const isProgramView = viewFile === program;
  const [focusLine, setFocusLine] = useState(1);
  const focusTarget = Math.min(focusLine, lines.length || 1);

  // Bring a cited span into view and focus its first line.
  useEffect(() => {
    if (!pulse || pulse.file !== viewFile) return;
    const el = document.getElementById(lineId(viewFile, pulse.start));
    if (el) {
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      el.focus({ preventScroll: true });
    }
  }, [pulse, viewFile]);

  const select = (n, extend) => {
    if (!isProgramView) return;
    if (extend && selection) {
      onSelect(Math.min(selection.start, n), Math.max(selection.end, n));
    } else {
      onSelect(n, n);
    }
  };

  const onRowKey = (event, n) => {
    const move = (to) => {
      event.preventDefault();
      const target = Math.max(1, Math.min(lines.length, to));
      document.getElementById(lineId(viewFile, target))?.focus();
    };
    if (event.key === "ArrowDown") move(n + 1);
    else if (event.key === "ArrowUp") move(n - 1);
    else if (event.key === "Home") move(1);
    else if (event.key === "End") move(lines.length);
    else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      select(n, event.shiftKey);
    }
  };

  const selected = (n) => isProgramView && selection && n >= selection.start && n <= selection.end;
  const inProposal = (n) => isProgramView && proposalSpan && n >= proposalSpan.start && n <= proposalSpan.end;
  const pulsed = (n) => pulse && pulse.file === viewFile && n >= pulse.start && n <= pulse.end;

  const selectionLabel = selection
    ? selection.start === selection.end
      ? `line ${selection.start}`
      : `lines ${selection.start}–${selection.end}`
    : null;

  return (
    <section className={`panel source-panel ${className}`} aria-labelledby="source-heading">
      <div className="panel-toolbar">
        <h2 id="source-heading" className="panel-title">
          <span className="mono">{viewFile}</span>
          {!isProgramView && <span className="muted small"> · COPYBOOK (read only)</span>}
        </h2>
        <span className="muted small">
          {isProgramView ? (
            selectionLabel ? (
              <>
                Selected: <strong className="mono">{selectionLabel}</strong>
                <button type="button" className="btn-link clear-selection" onClick={() => onSelect(null)}>
                  Clear
                </button>
              </>
            ) : (
              "Click a line to select it · Shift+click to extend"
            )
          ) : (
            <>Edits apply to <span className="mono">{program}</span></>
          )}
        </span>
      </div>

      <div
        className="code-surface"
        role="listbox"
        aria-label={`Source of ${viewFile}`}
        aria-multiselectable={isProgramView || undefined}
      >
        {lines.map((text, i) => {
          const n = i + 1;
          const mark = markedLines?.[n];
          return (
            <div
              key={n}
              id={lineId(viewFile, n)}
              role="option"
              aria-selected={selected(n) || false}
              tabIndex={n === focusTarget ? 0 : -1}
              onFocus={() => setFocusLine(n)}
              onClick={(e) => select(n, e.shiftKey)}
              onKeyDown={(e) => onRowKey(e, n)}
              className={[
                "code-row",
                selected(n) && "is-selected",
                inProposal(n) && "is-proposal",
                pulsed(n) && "is-pulsed",
              ]
                .filter(Boolean)
                .join(" ")}
            >
              <span className="line-num" aria-hidden="true">{n}</span>
              <span className={`line-mark ${mark ? `mark-${mark.tone}` : ""}`} title={mark?.label}>
                {mark ? <span className="visually-hidden">{mark.label}</span> : null}
              </span>
              <span className="line-text">{text || " "}</span>
            </div>
          );
        })}
      </div>

      <form
        className="edit-request"
        onSubmit={(e) => {
          e.preventDefault();
          onPropose();
        }}
      >
        <label htmlFor="edit-input" className="section-label">
          Request a change to <span className="mono">{program}</span>
        </label>
        <textarea
          id="edit-input"
          rows={2}
          value={editInput}
          onChange={(e) => onEditInput(e.target.value)}
          placeholder="Describe the change, e.g. mark inactive accounts CLOSED"
          disabled={proposing}
        />
        <div className="edit-actions">
          <label className={`checkbox ${!selection ? "is-disabled" : ""}`}>
            <input
              type="checkbox"
              checked={includeSelection && !!selection}
              disabled={!selection}
              onChange={(e) => onIncludeSelection(e.target.checked)}
            />
            Include selected {selectionLabel || "lines"} as context
          </label>
          <button type="submit" className="btn btn-primary" disabled={proposing || !canEdit || !editInput.trim()}>
            {proposing ? "Generating proposal…" : "Propose change"}
          </button>
        </div>
        {editError && (
          <div className="notice notice-bad" role="alert">
            <span aria-hidden="true">✕</span> {editError}
          </div>
        )}
      </form>
    </section>
  );
}
