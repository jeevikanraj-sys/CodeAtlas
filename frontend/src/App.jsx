import { useState } from "react";
import { askAssistant, loadSampleOrParse, requestPatchProposal } from "./api";
import "./App.css";

const LOADING_STEPS = [
  "Loading files",
  "Parsing COBOL",
  "Resolving COPYBOOKs",
  "Preparing evidence",
];

export default function App() {
  const [files, setFiles] = useState({});
  const [metadata, setMetadata] = useState({});
  const [activeFile, setActiveFile] = useState("");
  const [spanStart, setSpanStart] = useState(9);
  const [spanEnd, setSpanEnd] = useState(11);
  const [pulsedLines, setPulsedLines] = useState(null);

  const [mode, setMode] = useState("fixture"); // "live" | "fixture"
  const [loadingStep, setLoadingStep] = useState(-1);
  const [apiError, setApiError] = useState(null);
  const [mobileTab, setMobileTab] = useState("source"); // "source" | "ask" | "review"

  const [chatInput, setChatInput] = useState("Where is account status set?");
  const [messages, setMessages] = useState([]);
  const [proposal, setProposal] = useState(null);
  const [patchState, setPatchState] = useState(null); // "accepted" | "rejected" | null
  const [isStale, setIsStale] = useState(false);

  const hasSource = Object.keys(files).length > 0;
  const activeMeta = metadata[activeFile] || {
    language: "COBOL (subset)",
    hash: "local-draft",
    copybooks: [],
  };
  const lines = (files[activeFile] || "").split("\n");

  const runLoadingSequence = async (action) => {
    setApiError(null);
    for (let i = 0; i < LOADING_STEPS.length; i++) {
      setLoadingStep(i);
      await new Promise((r) => setTimeout(r, 140));
    }
    try {
      await action();
    } catch (err) {
      setApiError({
        step: "Parsing / API request",
        message: err.message || "Unexpected error while contacting backend.",
      });
    } finally {
      setLoadingStep(-1);
    }
  };

  const handleOpenSample = () => {
    runLoadingSequence(async () => {
      const res = await loadSampleOrParse(null);
      setMode(res.mode);
      setFiles(res.data.files);
      setMetadata(res.data.metadata || {});
      setActiveFile(Object.keys(res.data.files)[0]);
      setSpanStart(9);
      setSpanEnd(11);
      setProposal(null);
      setPatchState(null);
    });
  };

  const handleFileUpload = (e) => {
    const uploaded = Array.from(e.target.files || []);
    if (!uploaded.length) return;
    runLoadingSequence(async () => {
      const nextFiles = { ...files };
      for (const file of uploaded) {
        nextFiles[`uploaded/${file.name}`] = await file.text();
      }
      const res = await loadSampleOrParse(nextFiles);
      setMode(res.mode);
      setFiles(res.data.files);
      setMetadata((prev) => ({ ...prev, ...(res.data.metadata || {}) }));
      setActiveFile(`uploaded/${uploaded[0].name}`);
    });
  };

  const handleLineClick = (lineNum) => {
    if (lineNum < spanStart) {
      setSpanStart(lineNum);
    } else if (lineNum >= spanStart && spanStart === spanEnd) {
      setSpanEnd(lineNum);
    } else {
      setSpanStart(lineNum);
      setSpanEnd(lineNum);
    }
  };

  const handleViewEvidence = (ev) => {
    if (files[ev.file]) {
      setActiveFile(ev.file);
    }
    setSpanStart(ev.start_line);
    setSpanEnd(ev.end_line);
    setPulsedLines({ start: ev.start_line, end: ev.end_line });
    setMobileTab("source");
    setTimeout(() => setPulsedLines(null), 1600);
  };

  const handleAsk = async (e) => {
    e.preventDefault();
    if (!chatInput.trim()) return;
    const q = chatInput.trim();
    setChatInput("");
    setMessages((prev) => [...prev, { role: "user", text: q }]);
    const res = await askAssistant(q, activeFile, { start_line: spanStart, end_line: spanEnd });
    setMode(res.mode);
    setMessages((prev) => [...prev, { role: "assistant", ...res.data }]);
  };

  const handlePropose = async () => {
    const res = await requestPatchProposal(
      activeFile,
      { start_line: spanStart, end_line: spanEnd },
      "Mark inactive accounts CLOSED",
      activeMeta.hash
    );
    setMode(res.mode);
    setProposal(res.data);
    setPatchState(null);
    setIsStale(false);
    setMobileTab("review");
  };

  const handleAccept = () => {
    if (isStale || !proposal) return;
    const target = proposal.target_file;
    if (files[target]) {
      const updated = files[target].replace(
        "MOVE 'INACTIVE' TO WS-ACCT-STATUS",
        "MOVE 'CLOSED' TO WS-ACCT-STATUS"
      );
      setFiles((prev) => ({ ...prev, [target]: updated }));
    }
    setPatchState("accepted");
  };

  const handleReject = () => {
    setPatchState("rejected");
  };

  return (
    <div className="shell">
      {/* Top Application Bar */}
      <header className="topbar">
        <div className="brand-group">
          <span className="brand-mark">CodeAtlas</span>
          <span className="chip-demo">Day 2 demo</span>
          <span className={`chip-status ${mode}`}>
            {mode === "live" ? "Live AI connected" : "Fixture mode"}
          </span>
        </div>
        <div className="top-actions">
          <button className="btn-secondary-dark" onClick={handleOpenSample}>
            Open sample
          </button>
          <label className="btn-primary">
            Upload files
            <input type="file" multiple accept=".cob,.cbl,.cpy,.txt" onChange={handleFileUpload} hidden />
          </label>
        </div>
      </header>

      {/* Persistent Calm Gemini-Unavailable Notice */}
      {mode === "fixture" && hasSource && (
        <div className="banner-amber" role="status">
          <strong>Live AI unavailable.</strong> Showing labeled demo fixture. Connect FastAPI + Gemini to switch to live responses.
        </div>
      )}

      {/* API / Parse Error Banner */}
      {apiError && (
        <div className="banner-red" role="alert">
          <span>
            <strong>{apiError.step}:</strong> {apiError.message}
          </span>
          <button className="btn-inline" onClick={handleOpenSample}>Retry</button>
        </div>
      )}

      {/* Loading Progress Bar */}
      {loadingStep >= 0 && (
        <div className="loading-bar" role="status">
          {LOADING_STEPS.map((step, idx) => (
            <span key={step} className={idx <= loadingStep ? "step active" : "step"}>
              {idx < loadingStep ? "✓ " : idx === loadingStep ? "● " : "○ "}
              {step}
            </span>
          ))}
        </div>
      )}

      {/* Empty State */}
      {!hasSource ? (
        <main className="empty-state">
          <div className="empty-card">
            <h1>Understand and safely change legacy COBOL</h1>
            <p>
              Open the account-status sample or upload a COBOL file and COPYBOOK to inspect
              DATA DIVISION symbols, cited evidence, and guarded diffs.
            </p>
            <p className="muted-note">Accepted file types: .cob, .cbl, .cpy</p>
            <div className="empty-actions">
              <button className="btn-primary" onClick={handleOpenSample}>
                Open account-status sample
              </button>
              <label className="btn-secondary">
                Upload COBOL / COPYBOOK
                <input type="file" multiple accept=".cob,.cbl,.cpy,.txt" onChange={handleFileUpload} hidden />
              </label>
            </div>
          </div>
        </main>
      ) : (
        <>
          {/* Mobile / Narrow Viewport Tabs */}
          <nav className="mobile-tabs" aria-label="Workbench sections">
            <button className={mobileTab === "source" ? "active" : ""} onClick={() => setMobileTab("source")}>
              Source
            </button>
            <button className={mobileTab === "ask" ? "active" : ""} onClick={() => setMobileTab("ask")}>
              Ask
            </button>
            <button className={mobileTab === "review" ? "active" : ""} onClick={() => setMobileTab("review")}>
              Review {proposal ? "•" : ""}
            </button>
          </nav>

          {/* Workspace Header */}
          <div className="workspace-header">
            <div className="file-tabs">
              {Object.keys(files).map((fname) => (
                <button
                  key={fname}
                  className={`file-tab ${fname === activeFile ? "active" : ""}`}
                  onClick={() => setActiveFile(fname)}
                >
                  {fname}
                </button>
              ))}
            </div>
            <div className="meta-strip">
              <span className="meta-pill">{activeMeta.language}</span>
              <span className="meta-pill mono">hash: {activeMeta.hash}</span>
              {activeMeta.copybooks.map((cb) => (
                <span
                  key={cb.name}
                  className={`meta-pill ${cb.status === "resolved" ? "teal" : "amber"}`}
                >
                  COPY {cb.name}: {cb.status}
                </span>
              ))}
            </div>
          </div>

          {/* Main Split Work Area */}
          <div className="main-grid">
            {/* Source Editor (55-60% width on desktop) */}
            <section className={`panel editor-panel ${mobileTab === "source" ? "show" : ""}`}>
              <div className="panel-toolbar">
                <span>
                  Selected span: <strong className="mono">Lines {spanStart}–{spanEnd}</strong>
                </span>
                <button className="btn-primary" onClick={handlePropose}>
                  Propose edit: Mark inactive CLOSED
                </button>
              </div>
              <div className="code-surface" role="region" aria-label="COBOL source code">
                {lines.map((line, i) => {
                  const num = i + 1;
                  const isSelected = num >= spanStart && num <= spanEnd;
                  const isPulsed = pulsedLines && num >= pulsedLines.start && num <= pulsedLines.end;
                  return (
                    <div
                      key={num}
                      tabIndex={0}
                      onClick={() => handleLineClick(num)}
                      onKeyDown={(e) => e.key === "Enter" && handleLineClick(num)}
                      className={`code-row ${isSelected ? "selected" : ""} ${isPulsed ? "pulsed" : ""}`}
                    >
                      <span className="line-num">{num}</span>
                      <pre>{line || " "}</pre>
                    </div>
                  );
                })}
              </div>
            </section>

            {/* Assistant & Evidence Panel (35-40% width on desktop) */}
            <aside className={`panel chat-panel ${mobileTab === "ask" ? "show" : ""}`}>
              <h2>Assistant &amp; Evidence</h2>
              <div className="chat-list">
                {messages.length === 0 && (
                  <p className="muted-note">
                    Ask a question such as “Where is account status set?” to see parser-backed evidence.
                  </p>
                )}
                {messages.map((m, idx) => (
                  <div key={idx} className={`chat-card ${m.role}`}>
                    {m.role === "user" ? (
                      <p>{m.text}</p>
                    ) : (
                      <>
                        <div className="section-label">Answer</div>
                        <p>{m.answer}</p>
                        {m.inference_note && <p className="inference-note">{m.inference_note}</p>}

                        {m.warnings?.map((w, wi) => (
                          <div key={wi} className="inline-warning">⚠ {w}</div>
                        ))}

                        <div className="section-label">Evidence</div>
                        {m.evidence?.length ? (
                          m.evidence.map((ev, ei) => (
                            <div key={ei} className="evidence-card">
                              <div className="ev-top">
                                <span className="badge-teal">Parser evidence</span>
                                <span className="mono ev-file">
                                  {ev.file}:{ev.start_line}–{ev.end_line}
                                </span>
                              </div>
                              <div className="ev-symbol">{ev.symbol} ({ev.parser_status})</div>
                              <code className="ev-excerpt">{ev.excerpt}</code>
                              <button className="btn-link" onClick={() => handleViewEvidence(ev)}>
                                View lines {ev.start_line}–{ev.end_line}
                              </button>
                            </div>
                          ))
                        ) : (
                          <p className="muted-note">No matching source evidence was found.</p>
                        )}
                      </>
                    )}
                  </div>
                ))}
              </div>
              <form className="chat-form" onSubmit={handleAsk}>
                <input
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  placeholder="Ask about COBOL logic or COPYBOOKs..."
                />
                <button type="submit" className="btn-primary">Ask</button>
              </form>
            </aside>
          </div>

          {/* Lower Review Drawer: Diff, Fixture & Validation */}
          {proposal && (
            <section className={`review-drawer ${mobileTab === "review" ? "show" : ""}`}>
              <div className="review-header">
                <div>
                  <h2>Review proposed change</h2>
                  <span className="muted-note mono">
                    {proposal.target_file} (lines {proposal.target_span.start_line}–{proposal.target_span.end_line}) · hash {proposal.original_hash}
                  </span>
                </div>
                <div className="review-actions">
                  <label className="stale-check">
                    <input
                      type="checkbox"
                      checked={isStale}
                      onChange={(e) => setIsStale(e.target.checked)}
                    />
                    Simulate stale source
                  </label>
                  <button
                    className="btn-primary"
                    disabled={isStale || patchState === "accepted"}
                    onClick={handleAccept}
                  >
                    Accept change
                  </button>
                  <button
                    className="btn-secondary"
                    disabled={patchState === "accepted"}
                    onClick={handleReject}
                  >
                    Reject
                  </button>
                </div>
              </div>

              {isStale && (
                <div className="banner-red">
                  Source changed since this proposal was generated. Refresh and request a new proposal. (Expected hash: {proposal.original_hash})
                </div>
              )}
              {patchState === "accepted" && (
                <div className="banner-teal">
                  Change accepted and applied to {proposal.target_file}. Diff retained below for auditability.
                </div>
              )}
              {patchState === "rejected" && (
                <div className="banner-neutral">
                  Proposal rejected. Source was not changed.
                </div>
              )}

              <div className="review-grid">
                {/* Unified Diff */}
                <div className="diff-panel">
                  <div className="section-label">Unified diff</div>
                  <div className="diff-surface mono">
                    {proposal.diff_lines.map((d, i) => (
                      <div key={i} className={`diff-row ${d.type}`}>
                        <span className="diff-num">{d.num}</span>
                        <span className="diff-sign">
                          {d.type === "add" ? "+" : d.type === "remove" ? "-" : " "}
                        </span>
                        <pre>{d.text}</pre>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Test Fixture & Validation */}
                <div className="fixture-panel">
                  <div className="section-label">Generated test fixture</div>
                  <p><strong>Setup:</strong> {proposal.test_fixture.input_setup}</p>
                  <p><strong>Expected:</strong> {proposal.test_fixture.expected_behavior}</p>
                  <ul>
                    {proposal.test_fixture.assertions_or_steps.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>

                  <div className="section-label" style={{ marginTop: 12 }}>Validation status</div>
                  <div className="inline-warning">
                    <strong>{proposal.validation.check_status.toUpperCase()}:</strong>{" "}
                    Compiler/test runner unavailable. Re-parse completed; external checks were not run.
                  </div>
                </div>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}