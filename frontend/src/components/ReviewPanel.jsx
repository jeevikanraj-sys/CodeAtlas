import { shortHash } from "../utils/workbench.js";

const STATE_WORD = {
  passed: { icon: "✓", tone: "ok", text: "passed" },
  partial: { icon: "!", tone: "warn", text: "completed with parser warnings" },
  failed: { icon: "✕", tone: "bad", text: "failed" },
  unavailable: { icon: "!", tone: "warn", text: "unavailable" },
  not_run: { icon: "○", tone: "muted", text: "not run" },
};

function Check({ label, state, children }) {
  const s = STATE_WORD[state] || { icon: "○", tone: "muted", text: state };
  return (
    <li className={`check check-${s.tone}`}>
      <span className="check-icon" aria-hidden="true">{s.icon}</span>
      <span>
        <strong>{label}:</strong> {s.text}
        {children ? <span className="muted"> · {children}</span> : null}
      </span>
    </li>
  );
}

function Hash({ label, value }) {
  return (
    <span className="mono small" title={value}>
      {label} {shortHash(value)}
    </span>
  );
}

function DiffView({ rows }) {
  if (!rows.length) return <p className="muted small">The proposal returned no diff.</p>;
  return (
    <div className="diff-surface" role="table" aria-label="Unified diff">
      {rows.map((row, i) => {
        if (row.kind === "file" || row.kind === "hunk" || row.kind === "note") {
          return (
            <div key={i} className={`diff-row diff-${row.kind}`} role="row">
              <span className="diff-text" role="cell">{row.text}</span>
            </div>
          );
        }
        const sign = row.kind === "add" ? "+" : row.kind === "del" ? "−" : " ";
        const label = row.kind === "add" ? "added" : row.kind === "del" ? "removed" : "unchanged";
        return (
          <div key={i} className={`diff-row diff-${row.kind}`} role="row" aria-label={`${label} line`}>
            <span className="diff-num" role="cell">{row.oldNo ?? ""}</span>
            <span className="diff-num" role="cell">{row.newNo ?? ""}</span>
            <span className="diff-sign" role="cell" aria-hidden="true">{sign}</span>
            <span className="diff-text" role="cell">{row.text || " "}</span>
          </div>
        );
      })}
    </div>
  );
}

function Fixture({ fixture }) {
  const setup = fixture?.setup_input;
  const steps = [...(fixture?.assertions || []), ...(fixture?.validation_steps || [])];
  return (
    <div className="review-block">
      <div className="section-label">Generated test fixture</div>
      <dl className="fixture">
        <dt>Setup / input</dt>
        <dd>
          {setup == null || setup === "" ? (
            <span className="muted">Not provided</span>
          ) : typeof setup === "string" ? (
            setup
          ) : (
            <pre className="mono small">{JSON.stringify(setup, null, 2)}</pre>
          )}
        </dd>
        <dt>Expected behavior</dt>
        <dd>{fixture?.expected_behavior || <span className="muted">Not provided</span>}</dd>
        <dt>Assertions / steps</dt>
        <dd>
          {steps.length ? (
            <ol>
              {steps.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ol>
          ) : (
            <span className="muted">None provided</span>
          )}
        </dd>
      </dl>
      <p className="muted small">The fixture is generated with the proposal. It has not been executed.</p>
    </div>
  );
}

function Validation({ review }) {
  const { proposal, decision, result } = review;

  if (decision === "accepted" && result?.validation) {
    const v = result.validation;
    const checksUnavailable = v.checks_status === "unavailable";
    return (
      <div className="review-block">
        <div className="section-label">Validation after apply</div>
        <ul className="checks">
          <Check label="Source hash and span guard" state="passed">
            hash matched {shortHash(result.original_hash)}
          </Check>
          <Check label="Re-parse of the changed program" state={v.parse_status} />
          <Check label="Compiler / test runner" state={v.checks_status}>
            {(v.checks_run || []).length ? `ran ${v.checks_run.join(", ")}` : null}
          </Check>
        </ul>
        {checksUnavailable && (
          <div className="notice notice-warn small">
            <span aria-hidden="true">!</span> Compiler/test runner unavailable. Re-parse completed; external
            checks were not run.
          </div>
        )}
        {(v.messages || []).length > 0 && (
          <ul className="plain-list muted small">
            {v.messages.map((m, i) => (
              <li key={i}>{m}</li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  return (
    <div className="review-block">
      <div className="section-label">Validation</div>
      <ul className="checks">
        <Check label="Proposal" state="not_run">
          {proposal.validation_status === "proposal_only"
            ? "not applied yet; checks run after you accept"
            : proposal.validation_status}
        </Check>
      </ul>
      {(proposal.unavailable_checks || []).length > 0 && (
        <div className="notice notice-warn small unavailable-detail">
          <span aria-hidden="true">!</span>
          <div>
            <strong>External checks have not run.</strong>
            <p>No COBOL compiler or automated test runner is configured here, so the proposed change has not been compiled or executed.</p>
            <details>
              <summary>Check details</summary>
              <ul className="plain-list muted small">
                {proposal.unavailable_checks.map((check) => <li key={check}>{check}</li>)}
              </ul>
            </details>
          </div>
        </div>
      )}
    </div>
  );
}

function DecisionBanner({ review, program }) {
  const { decision, result, simulated } = review;
  if (decision === "accepted") {
    return (
      <div className="notice notice-ok" role="status">
        <span aria-hidden="true">✓</span>
        <span>
          <strong>Change accepted.</strong> {result.target_file} was updated in this browser session only.
          It has not been saved to disk. The diff is kept below for review.
        </span>
      </div>
    );
  }
  if (decision === "rejected") {
    return (
      <div className="notice notice-neutral" role="status">
        <span aria-hidden="true">○</span>
        <span>
          <strong>Proposal rejected. Source was not changed.</strong>{" "}
          <Hash label="Hash before" value={result.original_hash} /> ·{" "}
          <Hash label="now" value={result.current_hash} />
        </span>
      </div>
    );
  }
  if (decision === "stale") {
    return (
      <div className="notice notice-bad" role="alert">
        <span aria-hidden="true">✕</span>
        <span>
          <strong>Source changed since this proposal was generated.</strong> Refresh and request a new
          proposal. The backend blocked the patch:{" "}
          <Hash label="expected" value={result.original_hash} /> ·{" "}
          <Hash label="current" value={result.current_hash} />
        </span>
      </div>
    );
  }
  if (decision === "invalid_span") {
    return (
      <div className="notice notice-bad" role="alert">
        <span aria-hidden="true">✕</span>
        <span>
          <strong>Patch blocked:</strong> {result.message}
        </span>
      </div>
    );
  }
  if (simulated) {
    return (
      <div className="notice notice-warn" role="status">
        <span aria-hidden="true">!</span>
        <span>
          <strong>Stale-source check:</strong> a comment line was appended to {program} after this proposal
          was generated. Press Accept to see whether the backend blocks it.
        </span>
      </div>
    );
  }
  return null;
}

export default function ReviewPanel({
  review,
  program,
  onAccept,
  onReject,
  onSimulateStale,
  onUndoStale,
  onRequestNew,
  onViewEvidence,
  className,
}) {
  const { proposal, rows, decision, busy, error, simulated } = review;
  const decided = decision !== null;
  const span =
    proposal.start_line === proposal.end_line
      ? `line ${proposal.start_line}`
      : `lines ${proposal.start_line}–${proposal.end_line}`;

  return (
    <section className={`review-panel ${className}`} aria-labelledby="review-heading">
      <div className="review-header">
        <div>
          <h2 id="review-heading">Review proposed change</h2>
          <div className="review-meta">
            <span className="mono">
              {proposal.target_file} · {span}
            </span>
            <Hash label="original hash" value={proposal.original_source_hash} />
            <span className="badge badge-neutral">Generated by Groq</span>
          </div>
        </div>

        <div className="review-actions">
          {!decided && (
            <>
              <button type="button" className="btn btn-primary" onClick={onAccept} disabled={!!busy}>
                {busy === "accept" ? "Checking and applying…" : "Accept change"}
              </button>
              <button type="button" className="btn btn-secondary" onClick={onReject} disabled={!!busy}>
                {busy === "reject" ? "Rejecting…" : "Reject"}
              </button>
              {!simulated && (
                <button type="button" className="btn btn-tertiary" onClick={onSimulateStale} disabled={!!busy}>
                  Simulate stale source
                </button>
              )}
            </>
          )}
          {simulated && (decision === null || decision === "stale") && (
            <button type="button" className="btn btn-secondary" onClick={onUndoStale} disabled={!!busy}>
              Undo simulated change
            </button>
          )}
          {decided && (
            <button type="button" className="btn btn-secondary" onClick={onRequestNew} disabled={!!busy}>
              Request a new proposal
            </button>
          )}
        </div>
      </div>

      <DecisionBanner review={review} program={program} />
      {error && (
        <div className="notice notice-bad" role="alert">
          <span aria-hidden="true">✕</span> {error}
        </div>
      )}

      <div className="review-grid">
        <div className="review-block">
          <div className="section-label">Unified diff</div>
          <DiffView rows={rows} />
        </div>

        <div className="review-side">
          <div className="review-block">
            <div className="section-label">Evidence used</div>
            {(proposal.evidence_references || []).length ? (
              <ul className="plain-list">
                {proposal.evidence_references.map((ev, i) => (
                  <li key={i} className="trace-reference">
                    <span className="small text-ok">{ev.relationship || "Supporting evidence"}</span>
                    <button type="button" className="btn-link mono" onClick={() => onViewEvidence(ev)}>
                      {ev.symbol || ev.file}:{ev.start_line}
                      {ev.end_line !== ev.start_line ? `–${ev.end_line}` : ""}
                    </button>
                    <span className="muted small">{ev.file}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted small">No evidence references were returned.</p>
            )}
          </div>
          <Fixture fixture={proposal.test_fixture} />
          <Validation review={review} />
        </div>
      </div>
    </section>
  );
}
