
import { useState } from "react";
import { SAMPLE_FILES } from "./mockData";
import {
  parseSource,
  askAI,
  proposeEdit,
  validateEdit,
} from "./services/api";
import "./App.css";

const LOADING_STEPS = [
  "Loading files",
  "Parsing COBOL",
  "Resolving COPYBOOKs",
  "Preparing evidence",
];

function buildCopybooks(fileMap) {
  const copybooks = {};
  Object.entries(fileMap).forEach(([path, content]) => {
    const filename = path.split("/").pop();
    if (filename.toLowerCase().endsWith(".cpy")) {
      copybooks[filename] = content;
    }
  });
  return copybooks;
}

function buildRequestPayload(filename, source, fileMap) {
  return {
    filename: filename.split("/").pop(),
    source,
    source_format: "auto",
    copybooks: buildCopybooks(fileMap),
  };
}

function getDiffRows(unifiedDiff = "") {
  return String(unifiedDiff)
    .split("\n")
    .filter((line) => line.length > 0)
    .map((line, index) => ({
      num: index + 1,
      type:
        line.startsWith("+") && !line.startsWith("+++")
          ? "add"
          : line.startsWith("-") && !line.startsWith("---")
            ? "remove"
            : "context",
      text: line,
    }));
}

export default function App() {
  const [files, setFiles] = useState({});
  const [activeFile, setActiveFile] = useState("");
  const [spanStart, setSpanStart] = useState(8);
  const [spanEnd, setSpanEnd] = useState(9);
  const [pulsedLines, setPulsedLines] = useState(null);

  const [mode, setMode] = useState("live");
  const [loadingStep, setLoadingStep] = useState(-1);
  const [apiError, setApiError] = useState(null);
  const [mobileTab, setMobileTab] = useState("source");

  const [chatInput, setChatInput] = useState(
    "Where is account status set?"
  );
  const [messages, setMessages] = useState([]);
  const [isAsking, setIsAsking] = useState(false);
  const [askError, setAskError] = useState("");

  const [editInput, setEditInput] = useState(
    "Change the INACTIVE status to DORMANT when WS-ACTIVE-FLAG = 'N'. Keep the ELSE branch unchanged."
  );
  const [proposal, setProposal] = useState(null);
  const [isProposing, setIsProposing] = useState(false);
  const [editError, setEditError] = useState("");
  const [isValidating, setIsValidating] = useState(false);
  const [patchStatus, setPatchStatus] = useState(null);
  const [staleSimulated, setStaleSimulated] = useState(false);

  const [parseResult, setParseResult] = useState(null);
  const [isParsing, setIsParsing] = useState(false);
  const [parseError, setParseError] = useState("");

  const hasSource = Object.keys(files).length > 0;
  const lines = (files[activeFile] || "").split("\n");

  const runLoadingSequence = async (action) => {
    setApiError(null);

    for (let i = 0; i < LOADING_STEPS.length; i++) {
      setLoadingStep(i);
      await new Promise((resolve) => setTimeout(resolve, 120));
    }

    try {
      await action();
    } catch (error) {
      setApiError({
        step: "Backend request",
        message:
          error.message ||
          "Unexpected error while contacting CodeAtlas.",
      });
    } finally {
      setLoadingStep(-1);
    }
  };

  const runParse = async (filename, source, fileMap) => {
    setIsParsing(true);
    setParseError("");
    setParseResult(null);

    try {
      const result = await parseSource(
        buildRequestPayload(filename, source, fileMap)
      );
      setParseResult(result);
      return result;
    } catch (error) {
      setParseError(error.message || "Parsing failed.");
      throw error;
    } finally {
      setIsParsing(false);
    }
  };

  const handleOpenSample = () => {
    runLoadingSequence(async () => {
      const sampleFiles = { ...SAMPLE_FILES };

      const mainFile = Object.keys(sampleFiles).find((name) =>
        /\.(cob|cbl)$/i.test(name)
      );

      if (!mainFile) {
        throw new Error("The sample COBOL source file is missing.");
      }

      setFiles(sampleFiles);
      setActiveFile(mainFile);
      setSpanStart(8);
      setSpanEnd(9);
      setMessages([]);
      setProposal(null);
      setPatchStatus(null);
      setStaleSimulated(false);
      setMobileTab("source");

      await runParse(
        mainFile,
        sampleFiles[mainFile],
        sampleFiles
      );
    });
  };

  const handleFileUpload = (event) => {
    const selected = Array.from(event.target.files || []);
    if (!selected.length) return;

    runLoadingSequence(async () => {
      const entries = await Promise.all(
        selected.map(async (file) => [
          `uploaded/${file.name}`,
          await file.text(),
        ])
      );

      const nextFiles = {
        ...files,
        ...Object.fromEntries(entries),
      };

      setFiles(nextFiles);

      const mainFile = entries.find(([name]) =>
        /\.(cob|cbl)$/i.test(name)
      );

      if (mainFile) {
        const [filename, source] = mainFile;

        setActiveFile(filename);
        setSpanStart(1);
        setSpanEnd(
          Math.min(3, source.split("\n").length)
        );

        setProposal(null);
        setPatchStatus(null);
        setStaleSimulated(false);

        await runParse(filename, source, nextFiles);
      } else {
        const activeSource = nextFiles[activeFile];

        if (
          activeSource &&
          /\.(cob|cbl)$/i.test(activeFile)
        ) {
          await runParse(
            activeFile,
            activeSource,
            nextFiles
          );
        }
      }
    });

    event.target.value = "";
  };

  const handleSelectFile = async (filename) => {
    setActiveFile(filename);
    setParseResult(null);
    setParseError("");
    setAskError("");
    setEditError("");
    setProposal(null);
    setPatchStatus(null);
    setStaleSimulated(false);

    if (/\.(cob|cbl)$/i.test(filename)) {
      setSpanStart(1);
      setSpanEnd(
        Math.min(
          3,
          (files[filename] || "").split("\n").length
        )
      );

      await runParse(
        filename,
        files[filename],
        files
      ).catch(() => {});
    }
  };

  const handleLineClick = (lineNum) => {
    if (lineNum < spanStart) {
      setSpanStart(lineNum);
    } else if (spanStart === spanEnd) {
      setSpanEnd(lineNum);
    } else {
      setSpanStart(lineNum);
      setSpanEnd(lineNum);
    }
  };

  const handleViewEvidence = (evidence) => {
    if (files[evidence.file]) {
      setActiveFile(evidence.file);
    }

    setSpanStart(evidence.start_line);
    setSpanEnd(evidence.end_line);

    setPulsedLines({
      start: evidence.start_line,
      end: evidence.end_line,
    });

    setMobileTab("source");

    setTimeout(() => setPulsedLines(null), 1600);
  };

  const handleAskAI = async (event) => {
    event.preventDefault();

    const query = chatInput.trim();
    if (!query || isAsking) return;

    const source = files[activeFile];

    if (!source || !/\.(cob|cbl)$/i.test(activeFile)) {
      setAskError(
        "Select a COBOL source file before asking a question."
      );
      return;
    }

    setMessages((previous) => [
      ...previous,
      { role: "user", text: query },
    ]);

    setChatInput("");
    setAskError("");
    setIsAsking(true);

    try {
      const response = await askAI({
        ...buildRequestPayload(activeFile, source, files),
        query,
      });

      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          answer: response.answer || "No answer was returned.",
          inference_note: response.inference_note,
          evidence: response.evidence || [],
          warnings: response.warnings || [],
        },
      ]);

      setMode("live");
    } catch (error) {
      setAskError(error.message || "AI request failed.");
    } finally {
      setIsAsking(false);
    }
  };

  const handleProposeChange = async () => {
    const query = editInput.trim();
    const source = files[activeFile];

    if (!query) {
      setEditError("Enter an edit instruction first.");
      return;
    }

    if (!source || !/\.(cob|cbl)$/i.test(activeFile)) {
      setEditError("Select a COBOL source file first.");
      return;
    }

    setIsProposing(true);
    setEditError("");
    setProposal(null);
    setPatchStatus(null);
    setStaleSimulated(false);

    try {
      const result = await proposeEdit({
        ...buildRequestPayload(activeFile, source, files),
        query,
      });

      setProposal({
        ...result,
        original_source: source,
        request_filename: activeFile.split("/").pop(),
        diff_lines: getDiffRows(result.unified_diff),
      });

      setMobileTab("review");
      setMode("live");
    } catch (error) {
      setEditError(
        error.message || "Could not generate edit proposal."
      );
    } finally {
      setIsProposing(false);
    }
  };

  const handleSimulateStaleSource = () => {
    if (!proposal || staleSimulated) return;

    const currentSource = files[activeFile];

    const changedSource =
      currentSource +
      (currentSource.endsWith("\n") ? "" : "\n") +
      "      * STALE SOURCE SIMULATION";

    setFiles((previous) => ({
      ...previous,
      [activeFile]: changedSource,
    }));

    setStaleSimulated(true);

    setPatchStatus({
      type: "blocked",
      text:
        "Source changed after proposal generation. The original proposal is now stale. Accepting it should be blocked by the backend hash check.",
    });
  };

  const handleReject = () => {
    setProposal(null);

    setPatchStatus({
      type: "rejected",
      text: "Patch rejected. Current source remains unchanged.",
    });

    setEditError("");
    setStaleSimulated(false);
  };

  const handleAccept = async () => {
    if (!proposal || isValidating) return;

    const currentSource = files[activeFile];

    setIsValidating(true);
    setEditError("");
    setPatchStatus(null);

    try {
      const result = await validateEdit({
        filename:
          proposal.target_file ||
          activeFile.split("/").pop(),
        source: currentSource,
        source_format: "auto",
        copybooks: buildCopybooks(files),
        proposed_replacement: proposal.proposed_replacement,
        start_line: proposal.start_line,
        end_line: proposal.end_line,
        original_source_hash: proposal.original_source_hash,
        accepted: true,
        evidence_references:
          proposal.evidence_references || [],
        test_fixture: proposal.test_fixture || {},
      });

      const blocked =
        staleSimulated ||
        result.applied === false ||
        result.status === "stale_source" ||
        result.status === "blocked";

      setPatchStatus({
        type: blocked
          ? "blocked"
          : result.applied
            ? "applied"
            : "blocked",
        text: result.message || result.status || "Validation completed.",
        validation: result.validation,
      });

      if (
        result.applied &&
        typeof result.updated_source === "string"
      ) {
        const updatedFiles = {
          ...files,
          [activeFile]: result.updated_source,
        };

        setFiles(updatedFiles);

        await runParse(
          activeFile,
          result.updated_source,
          updatedFiles
        );

        setProposal(null);
        setStaleSimulated(false);
      }
    } catch (error) {
      setEditError(
        error.message || "Patch validation failed."
      );
    } finally {
      setIsValidating(false);
    }
  };

  const proposalStart =
    proposal?.start_line ??
    proposal?.target_span?.start_line;

  const proposalEnd =
    proposal?.end_line ??
    proposal?.target_span?.end_line;

  const fixture = proposal?.test_fixture || {};

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand-group">
          <span className="brand-mark">CodeAtlas</span>
          <span className="chip-demo">Day 2 demo</span>
          <span className={`chip-status ${mode}`}>
            Groq AI · Backend connected
          </span>
        </div>

        <div className="top-actions">
          <button
            className="btn-secondary-dark"
            onClick={handleOpenSample}
          >
            Open sample
          </button>

          <label className="btn-primary">
            Upload files
            <input
              type="file"
              multiple
              accept=".cob,.cbl,.cpy,.txt"
              onChange={handleFileUpload}
              hidden
            />
          </label>
        </div>
      </header>

      {apiError && (
        <div className="banner-red" role="alert">
          <span>
            <strong>{apiError.step}:</strong> {apiError.message}
          </span>
          <button
            className="btn-inline"
            onClick={handleOpenSample}
          >
            Retry
          </button>
        </div>
      )}

      {loadingStep >= 0 && (
        <div className="loading-bar" role="status">
          {LOADING_STEPS.map((step, index) => (
            <span
              key={step}
              className={index <= loadingStep ? "step active" : "step"}
            >
              {index < loadingStep
                ? "✓ "
                : index === loadingStep
                  ? "● "
                  : "○ "}
              {step}
            </span>
          ))}
        </div>
      )}

      {!hasSource ? (
        <main className="empty-state">
          <div className="empty-card">
            <h1>Understand and safely change legacy COBOL</h1>

            <p>
              Open the account-status sample or upload a COBOL
              file and COPYBOOK to inspect DATA DIVISION symbols,
              cited evidence, and guarded diffs.
            </p>

            <p className="muted-note">
              Accepted file types: .cob, .cbl, .cpy
            </p>

            <div className="empty-actions">
              <button
                className="btn-primary"
                onClick={handleOpenSample}
              >
                Open account-status sample
              </button>

              <label className="btn-secondary">
                Upload COBOL / COPYBOOK
                <input
                  type="file"
                  multiple
                  accept=".cob,.cbl,.cpy,.txt"
                  onChange={handleFileUpload}
                  hidden
                />
              </label>
            </div>
          </div>
        </main>
      ) : (
        <>
          <nav
            className="mobile-tabs"
            aria-label="Workbench sections"
          >
            <button
              className={mobileTab === "source" ? "active" : ""}
              onClick={() => setMobileTab("source")}
            >
              Source
            </button>

            <button
              className={mobileTab === "ask" ? "active" : ""}
              onClick={() => setMobileTab("ask")}
            >
              Ask
            </button>

            <button
              className={mobileTab === "review" ? "active" : ""}
              onClick={() => setMobileTab("review")}
            >
              Review {proposal ? "•" : ""}
            </button>
          </nav>

          <div className="workspace-header">
            <div className="file-tabs">
              {Object.keys(files).map((filename) => (
                <button
                  key={filename}
                  className={`file-tab ${
                    filename === activeFile ? "active" : ""
                  }`}
                  onClick={() => handleSelectFile(filename)}
                >
                  {filename}
                </button>
              ))}
            </div>

            <div className="meta-strip">
              <span className="meta-pill">
                {parseResult?.language || "COBOL"}
              </span>

              <span className="meta-pill mono">
                {parseResult?.source_format ||
                  "source format pending"}
              </span>

              {Object.keys(buildCopybooks(files)).map(
                (copybook) => (
                  <span
                    key={copybook}
                    className="meta-pill teal"
                  >
                    COPY {copybook}
                  </span>
                )
              )}
            </div>
          </div>

          <div className="main-grid">
            <section
              className={`panel editor-panel ${
                mobileTab === "source" ? "show" : ""
              }`}
            >
              <div className="panel-toolbar">
                <span>
                  Selected span:{" "}
                  <strong className="mono">
                    Lines {spanStart}–{spanEnd}
                  </strong>
                </span>

                <button
                  className="btn-primary"
                  onClick={handleProposeChange}
                  disabled={isProposing}
                >
                  {isProposing
                    ? "Generating proposal..."
                    : "Generate AI edit"}
                </button>
              </div>

              <div
                className="code-surface"
                role="region"
                aria-label="COBOL source code"
              >
                {lines.map((line, index) => {
                  const number = index + 1;
                  const selected =
                    number >= spanStart &&
                    number <= spanEnd;

                  const pulsed =
                    pulsedLines &&
                    number >= pulsedLines.start &&
                    number <= pulsedLines.end;

                  return (
                    <div
                      key={number}
                      tabIndex={0}
                      onClick={() => handleLineClick(number)}
                      onKeyDown={(event) =>
                        event.key === "Enter" &&
                        handleLineClick(number)
                      }
                      className={`code-row ${
                        selected ? "selected" : ""
                      } ${pulsed ? "pulsed" : ""}`}
                    >
                      <span className="line-num">{number}</span>
                      <pre>{line || " "}</pre>
                    </div>
                  );
                })}
              </div>
            </section>

            <aside
              className={`panel chat-panel ${
                mobileTab === "ask" ? "show" : ""
              }`}
            >
              <h2>Assistant &amp; Evidence</h2>

              <div className="chat-list">
                {messages.length === 0 && (
                  <p className="muted-note">
                    Ask a question such as “Where is account
                    status set?” to see parser-backed evidence.
                  </p>
                )}

                {messages.map((message, index) => (
                  <div
                    key={index}
                    className={`chat-card ${message.role}`}
                  >
                    {message.role === "user" ? (
                      <p>{message.text}</p>
                    ) : (
                      <>
                        <div className="section-label">
                          Answer
                        </div>

                        <p>{message.answer}</p>

                        {message.inference_note && (
                          <p className="inference-note">
                            {message.inference_note}
                          </p>
                        )}

                        {message.warnings?.map(
                          (warning, warningIndex) => (
                            <div
                              key={warningIndex}
                              className="inline-warning"
                            >
                              ⚠ {warning}
                            </div>
                          )
                        )}

                        <div className="section-label">
                          Evidence
                        </div>

                        {message.evidence?.length ? (
                          message.evidence.map(
                            (evidence, evidenceIndex) => (
                              <div
                                key={evidenceIndex}
                                className="evidence-card"
                              >
                                <div className="ev-top">
                                  <span className="badge-teal">
                                    Parser evidence
                                  </span>

                                  <span className="mono ev-file">
                                    {evidence.file}:
                                    {evidence.start_line}–
                                    {evidence.end_line}
                                  </span>
                                </div>

                                <div className="ev-symbol">
                                  {evidence.symbol ||
                                    "Source evidence"}{" "}
                                  (
                                  {evidence.parser_status ||
                                    "retrieved"}
                                  )
                                </div>

                                {evidence.excerpt && (
                                  <code className="ev-excerpt">
                                    {evidence.excerpt}
                                  </code>
                                )}

                                <button
                                  className="btn-link"
                                  onClick={() =>
                                    handleViewEvidence(evidence)
                                  }
                                >
                                  View lines{" "}
                                  {evidence.start_line}–
                                  {evidence.end_line}
                                </button>
                              </div>
                            )
                          )
                        ) : (
                          <p className="muted-note">
                            No matching source evidence was returned.
                          </p>
                        )}
                      </>
                    )}
                  </div>
                ))}
              </div>

              <form
                className="chat-form"
                onSubmit={handleAskAI}
              >
                <input
                  value={chatInput}
                  onChange={(event) =>
                    setChatInput(event.target.value)
                  }
                  placeholder="Ask about COBOL logic or COPYBOOKs..."
                  disabled={isAsking}
                />

                <button
                  type="submit"
                  className="btn-primary"
                  disabled={isAsking || !chatInput.trim()}
                >
                  {isAsking ? "Thinking..." : "Ask"}
                </button>
              </form>

              {askError && (
                <div className="inline-warning" role="alert">
                  {askError}
                </div>
              )}
            </aside>
          </div>

          <section
            className="panel"
            style={{ padding: 18, marginTop: 16 }}
          >
            <div className="section-label">
              Parser status
            </div>

            {isParsing && (
              <p className="muted-note">
                Parsing source with CodeAtlas...
              </p>
            )}

            {parseError && (
              <div className="inline-warning" role="alert">
                {parseError}
              </div>
            )}

            {parseResult && (
              <div className="meta-strip">
                <span className="meta-pill">
                  Status: {parseResult.status}
                </span>

                <span className="meta-pill">
                  Lines: {parseResult.line_count}
                </span>

                <span className="meta-pill">
                  Divisions:{" "}
                  {parseResult.divisions?.length ?? 0}
                </span>

                <span className="meta-pill">
                  Paragraphs:{" "}
                  {parseResult.paragraphs?.length ?? 0}
                </span>

                <span className="meta-pill">
                  Data items:{" "}
                  {parseResult.data_items?.length ?? 0}
                </span>

                <span className="meta-pill">
                  COPY statements:{" "}
                  {parseResult.copy_statements?.length ?? 0}
                </span>
              </div>
            )}

            {parseResult?.warnings?.length > 0 && (
              <ul>
                {parseResult.warnings.map(
                  (warning, index) => (
                    <li key={index}>
                      {typeof warning === "string"
                        ? warning
                        : JSON.stringify(warning)}
                    </li>
                  )
                )}
              </ul>
            )}

            {parseResult?.unresolved?.length > 0 && (
              <ul>
                {parseResult.unresolved.map(
                  (item, index) => (
                    <li key={index}>
                      {typeof item === "string"
                        ? item
                        : JSON.stringify(item)}
                    </li>
                  )
                )}
              </ul>
            )}
          </section>

          {proposal && (
            <section
              className={`review-drawer ${
                mobileTab === "review" ? "show" : ""
              }`}
            >
              <div className="review-header">
                <div>
                  <h2>Review proposed change</h2>

                  <span className="muted-note mono">
                    {proposal.target_file || activeFile}
                    {" "}(lines {proposalStart}–{proposalEnd})
                    {proposal.original_source_hash
                      ? ` · hash ${proposal.original_source_hash}`
                      : ""}
                  </span>
                </div>

                <div className="review-actions">
                  <button
                    className="btn-secondary"
                    onClick={handleSimulateStaleSource}
                    disabled={
                      staleSimulated || isValidating
                    }
                  >
                    {staleSimulated
                      ? "Stale source simulated"
                      : "Simulate stale source"}
                  </button>

                  <button
                    className="btn-primary"
                    onClick={handleAccept}
                    disabled={isValidating}
                  >
                    {isValidating
                      ? "Validating..."
                      : "Accept & validate"}
                  </button>

                  <button
                    className="btn-secondary"
                    onClick={handleReject}
                    disabled={isValidating}
                  >
                    Reject
                  </button>
                </div>
              </div>

              {staleSimulated && (
                <div className="banner-red">
                  Source changed since this proposal was
                  generated. The backend should block this
                  stale patch.
                </div>
              )}

              {patchStatus?.type === "applied" && (
                <div className="banner-teal">
                  Change accepted and returned by backend
                  validation. Source has been updated in this
                  session.
                </div>
              )}

              {patchStatus?.type === "rejected" && (
                <div className="banner-neutral">
                  Proposal rejected. Source was not changed.
                </div>
              )}

              {patchStatus?.type === "blocked" && (
                <div className="banner-red">
                  {patchStatus.text}
                </div>
              )}

              <div className="review-grid">
                <div className="diff-panel">
                  <div className="section-label">
                    Unified diff
                  </div>

                  <div className="diff-surface mono">
                    {(
                      proposal.diff_lines ||
                      getDiffRows(proposal.unified_diff)
                    ).map((diff, index) => (
                      <div
                        key={index}
                        className={`diff-row ${diff.type}`}
                      >
                        <span className="diff-num">
                          {diff.num}
                        </span>

                        <span className="diff-sign">
                          {diff.type === "add"
                            ? "+"
                            : diff.type === "remove"
                              ? "-"
                              : " "}
                        </span>

                        <pre>{diff.text}</pre>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="fixture-panel">
                  <div className="section-label">
                    Generated test fixture
                  </div>

                  <p>
                    <strong>Setup:</strong>{" "}
                    {JSON.stringify(
                      fixture.setup_input ??
                        fixture.input_setup ??
                        "Not provided"
                    )}
                  </p>

                  <p>
                    <strong>Expected:</strong>{" "}
                    {fixture.expected_behavior ||
                      "Not provided"}
                  </p>

                  <ul>
                    {(
                      fixture.assertions ||
                      fixture.assertions_or_steps ||
                      []
                    ).map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}

                    {(fixture.validation_steps || []).map(
                      (item, index) => (
                        <li key={`validation-${index}`}>
                          {item}
                        </li>
                      )
                    )}
                  </ul>

                  <div
                    className="section-label"
                    style={{ marginTop: 12 }}
                  >
                    Validation status
                  </div>

                  <p>
                    {proposal.validation_status ||
                      "Proposal ready for review"}
                  </p>

                  {(proposal.unavailable_checks || []).length >
                    0 && (
                    <div className="inline-warning">
                      Compiler/test runner checks unavailable:{" "}
                      {proposal.unavailable_checks.join(", ")}
                    </div>
                  )}

                  {patchStatus?.validation && (
                    <pre>
                      {JSON.stringify(
                        patchStatus.validation,
                        null,
                        2
                      )}
                    </pre>
                  )}
                </div>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
