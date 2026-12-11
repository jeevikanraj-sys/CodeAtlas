import { useState } from "react";
import { SAMPLE_FILES, MOCK_CHAT_RESPONSE, MOCK_PATCH_PROPOSAL } from "./mockData";
import "./App.css";

export default function App() {
  const [files, setFiles] = useState(SAMPLE_FILES);
  const [activeFile, setActiveFile] = useState("sample-cobol/account.cob");
  const [spanStart, setSpanStart] = useState(8);
  const [spanEnd, setSpanEnd] = useState(10);

  const [chatInput, setChatInput] = useState("Where is account status set?");
  const [messages, setMessages] = useState([]);
  const [proposal, setProposal] = useState(null);
  const [patchStatus, setPatchStatus] = useState(null);
  const [isStale, setIsStale] = useState(false);

  const lines = (files[activeFile] || "").split("\n");

  const handleFileUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      const name = `uploaded/${file.name}`;
      setFiles((prev) => ({ ...prev, [name]: String(ev.target.result) }));
      setActiveFile(name);
    };
    reader.readAsText(file);
  };

  const handleLineClick = (lineNum) => {
    if (lineNum < spanStart) {
      setSpanStart(lineNum);
    } else if (lineNum === spanStart && lineNum === spanEnd) {
      return;
    } else if (lineNum >= spanStart && spanStart === spanEnd) {
      setSpanEnd(lineNum);
    } else {
      setSpanStart(lineNum);
      setSpanEnd(lineNum);
    }
  };

  const handleAskAI = (e) => {
    e.preventDefault();
    if (!chatInput.trim()) return;
    setMessages((prev) => [
      ...prev,
      { role: "user", text: chatInput },
      { role: "assistant", ...MOCK_CHAT_RESPONSE },
    ]);
    setChatInput("");
  };

  const handleProposeChange = () => {
    setProposal(MOCK_PATCH_PROPOSAL);
    setPatchStatus(null);
    setIsStale(false);
  };

  const handleDecision = (decision) => {
    if (decision === "reject") {
      setPatchStatus({
        type: "rejected",
        text: "Patch rejected by developer. Source file unchanged.",
      });
      return;
    }

    if (isStale) {
      setPatchStatus({
        type: "blocked",
        text: "BLOCKED (Stale Source): File hash changed since proposal was created. Re-generate patch.",
      });
      return;
    }

    const updated = files["sample-cobol/account.cob"].replace(
      "MOVE 'INACTIVE' TO WS-ACCT-STATUS",
      "MOVE 'CLOSED' TO WS-ACCT-STATUS"
    );
    setFiles((prev) => ({ ...prev, "sample-cobol/account.cob": updated }));
    setPatchStatus({
      type: "applied",
      text: "Patch applied after hash & span verification. Re-parse passed; COBOL compiler unavailable.",
    });
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>CodeAtlas</h1>
          <span className="badge">COBOL-First AI Workbench (Fixture Mode)</span>
        </div>
        <label className="upload-btn">
          + Upload .cob / .cpy
          <input type="file" accept=".cob,.cbl,.cpy,.txt" onChange={handleFileUpload} hidden />
        </label>
      </header>

      <div className="workspace">
        {/* Left: Repository Files */}
        <aside className="panel sidebar">
          <h3>Repository</h3>
          {Object.keys(files).map((fname) => (
            <button
              key={fname}
              className={`file-item ${fname === activeFile ? "active" : ""}`}
              onClick={() => setActiveFile(fname)}
            >
              {fname}
            </button>
          ))}
          <div className="span-box">
            <strong>Selected Span:</strong> Lines {spanStart}–{spanEnd}
            <p className="hint">Click lines in the editor to change selection.</p>
            <button className="primary-btn" onClick={handleProposeChange}>
              Propose Edit: Mark Inactive CLOSED
            </button>
          </div>
        </aside>

        {/* Center: Source Code Viewer */}
        <main className="panel editor">
          <div className="panel-header">
            <h3>{activeFile}</h3>
            <span className="hint">Click start & end lines to select span</span>
          </div>
          <div className="code-view">
            {lines.map((line, idx) => {
              const lineNum = idx + 1;
              const selected = lineNum >= spanStart && lineNum <= spanEnd;
              return (
                <div
                  key={lineNum}
                  className={`code-line ${selected ? "selected" : ""}`}
                  onClick={() => handleLineClick(lineNum)}
                >
                  <span className="line-num">{lineNum}</span>
                  <pre>{line || " "}</pre>
                </div>
              );
            })}
          </div>
        </main>

        {/* Right: Chat, Diff, Test Fixture & Validation */}
        <section className="panel right-pane">
          <div className="section">
            <h3>AI Explorer (Cited)</h3>
            <div className="chat-log">
              {messages.length === 0 && (
                <p className="hint">Ask a question like "Where is account status set?"</p>
              )}
              {messages.map((m, i) => (
                <div key={i} className={`msg ${m.role}`}>
                  <p>{m.role === "user" ? m.text : m.answer}</p>
                  {m.evidence && (
                    <ul className="evidence-list">
                      {m.evidence.map((ev, j) => (
                        <li key={j}>
                          <code>
                            {ev.file}:{ev.start_line}-{ev.end_line}
                          </code>{" "}
                          — {ev.symbol} ({ev.parser_status})
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
            <form onSubmit={handleAskAI} className="chat-form">
              <input
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="Ask about COBOL logic..."
              />
              <button type="submit" className="primary-btn">Ask</button>
            </form>
          </div>

          {proposal && (
            <div className="section">
              <h3>Proposed Unified Diff</h3>
              <pre className="diff-box">{proposal.unified_diff}</pre>

              <div className="actions">
                <button className="accept-btn" onClick={() => handleDecision("accept")}>
                  Accept Patch
                </button>
                <button className="reject-btn" onClick={() => handleDecision("reject")}>
                  Reject
                </button>
                <label className="stale-toggle">
                  <input
                    type="checkbox"
                    checked={isStale}
                    onChange={(e) => setIsStale(e.target.checked)}
                  />
                  Simulate Stale File
                </label>
              </div>

              {patchStatus && (
                <div className={`status-banner ${patchStatus.type}`}>{patchStatus.text}</div>
              )}

              <h4>Generated Test Fixture</h4>
              <div className="fixture-box">
                <p><strong>Setup:</strong> {proposal.test_fixture.input_setup}</p>
                <p><strong>Expected:</strong> {proposal.test_fixture.expected_behavior}</p>
                <ul>
                  {proposal.test_fixture.assertions_or_steps.map((step, i) => (
                    <li key={i}>{step}</li>
                  ))}
                </ul>
              </div>

              <h4>Validation & Compiler Status</h4>
              <div className="fixture-box">
                <p>
                  <strong>Re-parse:</strong> {proposal.validation.reparse_status} |{" "}
                  <strong>Compiler:</strong> {proposal.validation.check_status}
                </p>
                <ul>
                  {proposal.validation.messages.map((msg, i) => (
                    <li key={i}>{msg}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}