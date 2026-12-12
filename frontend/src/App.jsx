
import { useState } from "react";
import { SAMPLE_FILES } from "./mockData";
import {
  parseSource,
  askAI,
  proposeEdit,
  validateEdit,
} from "./services/api";
import "./App.css";

export default function App() {
  const [files, setFiles] = useState(SAMPLE_FILES);
  const [activeFile, setActiveFile] = useState("sample-cobol/account.cob");
  const [spanStart, setSpanStart] = useState(8);
  const [spanEnd, setSpanEnd] = useState(9);

  const [chatInput, setChatInput] = useState("");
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

  const lines = (files[activeFile] || "").split("\n");

  const readFile = (file) =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();

      reader.onload = (event) => resolve(String(event.target.result));
      reader.onerror = () => reject(new Error(`Could not read ${file.name}`));
      reader.readAsText(file);
    });

  const buildCopybooks = (fileMap) => {
    const copybooks = {};

    Object.entries(fileMap).forEach(([path, content]) => {
      const filename = path.split("/").pop();

      if (filename.toLowerCase().endsWith(".cpy")) {
        copybooks[filename] = content;
      }
    });

    return copybooks;
  };

  const buildRequestPayload = (filename, source, fileMap) => ({
    filename: filename.split("/").pop(),
    source,
    source_format: "auto",
    copybooks: buildCopybooks(fileMap),
  });

  const runParse = async (filename, source, fileMap) => {
    setIsParsing(true);
    setParseError("");
    setParseResult(null);

    try {
      const result = await parseSource(
        buildRequestPayload(filename, source, fileMap)
      );
      setParseResult(result);
    } catch (error) {
      setParseError(error.message || "Parsing failed.");
    } finally {
      setIsParsing(false);
    }
  };

  const handleFileUpload = async (event) => {
    const selectedFiles = Array.from(event.target.files || []);
    if (!selectedFiles.length) return;

    try {
      setParseError("");
      setParseResult(null);

      const uploadedEntries = await Promise.all(
        selectedFiles.map(async (file) => {
          const content = await readFile(file);
          return [`uploaded/${file.name}`, content];
        })
      );

      const updatedFiles = {
        ...files,
        ...Object.fromEntries(uploadedEntries),
      };

      setFiles(updatedFiles);

      const mainFile = uploadedEntries.find(([path]) =>
        /\.(cob|cbl)$/i.test(path)
      );

      if (mainFile) {
        const [filename, source] = mainFile;
        setActiveFile(filename);
        setSpanStart(1);
        setSpanEnd(Math.min(3, source.split("\n").length));
        setProposal(null);
        setPatchStatus(null);
        setStaleSimulated(false);
        await runParse(filename, source, updatedFiles);
      } else {
        const activeSource = updatedFiles[activeFile];

        if (activeSource && /\.(cob|cbl)$/i.test(activeFile)) {
          await runParse(activeFile, activeSource, updatedFiles);
        }
      }
    } catch (error) {
      setParseError(error.message || "File upload failed.");
    } finally {
      event.target.value = "";
    }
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
      setSpanEnd(Math.min(3, (files[filename] || "").split("\n").length));
      await runParse(filename, files[filename], files);
    }
  };

  const handleLineClick = (lineNum) => {
    if (lineNum < spanStart) {
      setSpanStart(lineNum);
    } else if (lineNum === spanStart && lineNum === spanEnd) {
      return;
    } else if (spanStart === spanEnd) {
      setSpanEnd(lineNum);
    } else {
      setSpanStart(lineNum);
      setSpanEnd(lineNum);
    }
  };

  const handleAskAI = async (event) => {
    event.preventDefault();

    const query = chatInput.trim();
    if (!query || isAsking) return;

    const source = files[activeFile];

    if (!source || !/\.(cob|cbl)$/i.test(activeFile)) {
      setAskError("Select a COBOL source file before asking a question.");
      return;
    }

    setMessages((prev) => [...prev, { role: "user", text: query }]);
    setChatInput("");
    setAskError("");
    setIsAsking(true);

    try {
      const response = await askAI({
        ...buildRequestPayload(activeFile, source, files),
        query,
      });

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          answer: response.answer,
          evidence: response.evidence || [],
          warnings: response.warnings || [],
        },
      ]);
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
      });
    } catch (error) {
      setEditError(error.message || "Could not generate edit proposal.");
    } finally {
      setIsProposing(false);
    }
  };

  // Simulate an external change AFTER proposal generation.
  // The comment changes the source hash without changing program logic.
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
      text: "Source changed after proposal generation. The original proposal is now stale. Try accepting it to verify backend hash protection.",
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
        filename: proposal.target_file,
        source: currentSource,
        source_format: "auto",
        copybooks: buildCopybooks(files),
        proposed_replacement: proposal.proposed_replacement,
        start_line: proposal.start_line,
        end_line: proposal.end_line,
        original_source_hash: proposal.original_source_hash,
        accepted: true,
        evidence_references: proposal.evidence_references || [],
        test_fixture: proposal.test_fixture || {},
      });

      const blockedByStaleSource =
        staleSimulated ||
        result.applied === false ||
        result.status === "stale_source";

      setPatchStatus({
        type: blockedByStaleSource ? "blocked" : result.applied ? "applied" : "blocked",
        text: result.message || result.status,
        validation: result.validation,
      });

      // Never replace the source if validation rejects the proposal.
      if (result.applied && typeof result.updated_source === "string") {
        setFiles((previous) => ({
          ...previous,
          [activeFile]: result.updated_source,
        }));

        await runParse(activeFile, result.updated_source, {
          ...files,
          [activeFile]: result.updated_source,
        });

        setProposal(null);
        setStaleSimulated(false);
      }
    } catch (error) {
      setEditError(error.message || "Patch validation failed.");
    } finally {
      setIsValidating(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>CodeAtlas</h1>
          <span className="badge">COBOL-First AI Workbench</span>
        </div>

        <label className="upload-btn">
          + Upload .cob / .cpy
          <input
            type="file"
            accept=".cob,.cbl,.cpy,.txt"
            onChange={handleFileUpload}
            multiple
            hidden
          />
        </label>
      </header>

      <div className="workspace">
        <aside className="panel sidebar">
          <h3>Repository</h3>

          {Object.keys(files).map((filename) => (
            <button
              key={filename}
              className={`file-item ${filename === activeFile ? "active" : ""}`}
              onClick={() => handleSelectFile(filename)}
            >
              {filename}
            </button>
          ))}

          <div className="span-box">
            <strong>Selected Span:</strong> Lines {spanStart}–{spanEnd}
            <p className="hint">
              Click lines in the editor to change selection.
            </p>
          </div>

          <div className="section">
            <h3>AI Edit Instruction</h3>
            <textarea
              value={editInput}
              onChange={(event) => setEditInput(event.target.value)}
              rows={5}
              placeholder="Describe the COBOL change you want..."
            />

            <button
              className="primary-btn"
              onClick={handleProposeChange}
              disabled={isProposing || !editInput.trim()}
            >
              {isProposing ? "Generating proposal..." : "Generate AI Edit"}
            </button>

            {editError && (
              <div className="status-banner blocked">
                <strong>Edit Error</strong>
                <p>{editError}</p>
              </div>
            )}
          </div>
        </aside>

        <main className="panel editor">
          <div className="panel-header">
            <h3>{activeFile}</h3>
            <span className="hint">Click start & end lines to select span</span>
          </div>

          <div className="code-view">
            {lines.map((line, index) => {
              const lineNum = index + 1;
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

        <section className="panel right-pane">
          <div className="section">
            <h3>Parser Status</h3>

            {isParsing && <p className="hint">Parsing source with CodeAtlas...</p>}

            {parseError && (
              <div className="status-banner blocked">
                <strong>Parser Error</strong>
                <p>{parseError}</p>
              </div>
            )}

            {parseResult && (
              <div className="fixture-box">
                <p><strong>Status:</strong> {parseResult.status}</p>
                <p><strong>Language:</strong> {parseResult.language}</p>
                <p><strong>File:</strong> {parseResult.file}</p>
                <p><strong>Source format:</strong> {parseResult.source_format}</p>
                <p><strong>Lines:</strong> {parseResult.line_count}</p>
                <p><strong>Divisions:</strong> {parseResult.divisions?.length ?? 0}</p>
                <p><strong>Paragraphs:</strong> {parseResult.paragraphs?.length ?? 0}</p>
                <p><strong>Data items:</strong> {parseResult.data_items?.length ?? 0}</p>
                <p><strong>COPY statements:</strong> {parseResult.copy_statements?.length ?? 0}</p>

                {parseResult.warnings?.length > 0 && (
                  <>
                    <strong>Warnings</strong>
                    <ul>
                      {parseResult.warnings.map((warning, index) => (
                        <li key={index}>
                          {typeof warning === "string" ? warning : JSON.stringify(warning)}
                        </li>
                      ))}
                    </ul>
                  </>
                )}

                {parseResult.unresolved?.length > 0 && (
                  <>
                    <strong>Unresolved references</strong>
                    <ul>
                      {parseResult.unresolved.map((item, index) => (
                        <li key={index}>
                          {typeof item === "string" ? item : JSON.stringify(item)}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}

            {!isParsing && !parseResult && !parseError && (
              <p className="hint">Upload a COBOL source file to run the backend parser.</p>
            )}
          </div>

          <div className="section">
            <h3>AI Explorer (Groq)</h3>

            <div className="chat-log">
              {messages.length === 0 && (
                <p className="hint">Ask a question like "Where is account status set?"</p>
              )}

              {messages.map((message, index) => (
                <div key={index} className={`msg ${message.role}`}>
                  <p>{message.role === "user" ? message.text : message.answer}</p>

                  {message.evidence?.length > 0 && (
                    <ul className="evidence-list">
                      {message.evidence.map((evidence, evidenceIndex) => (
                        <li key={evidenceIndex}>
                          <code>
                            {evidence.file}:{evidence.start_line}-{evidence.end_line}
                          </code>{" "}
                          — {evidence.symbol || "Code evidence"} ({evidence.parser_status})
                        </li>
                      ))}
                    </ul>
                  )}

                  {message.warnings?.length > 0 && (
                    <ul className="warning-list">
                      {message.warnings.map((warning, warningIndex) => (
                        <li key={warningIndex}>{warning}</li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>

            <form onSubmit={handleAskAI} className="chat-form">
              <input
                value={chatInput}
                onChange={(event) => setChatInput(event.target.value)}
                placeholder="Ask about COBOL logic..."
                disabled={isAsking}
              />

              <button
                type="submit"
                className="primary-btn"
                disabled={isAsking || !chatInput.trim()}
              >
                {isAsking ? "Thinking..." : "Ask"}
              </button>
            </form>

            {isAsking && <p className="hint">Groq is analysing your COBOL code...</p>}

            {askError && (
              <div className="status-banner blocked">
                <strong>AI Request Error</strong>
                <p>{askError}</p>
              </div>
            )}
          </div>

          {proposal && (
            <div className="section">
              <h3>Proposed Unified Diff (Groq)</h3>

              <div className="fixture-box">
                <p><strong>Target:</strong> {proposal.target_file}</p>
                <p><strong>Lines:</strong> {proposal.start_line}–{proposal.end_line}</p>
                <p><strong>Proposal status:</strong> {proposal.validation_status}</p>
              </div>

              <pre className="diff-box">{proposal.unified_diff}</pre>

              <div className="actions">
                <button
                  className="accept-btn"
                  onClick={handleAccept}
                  disabled={isValidating}
                >
                  {isValidating ? "Validating..." : "Accept & Validate"}
                </button>

                <button
                  className="reject-btn"
                  onClick={handleReject}
                  disabled={isValidating}
                >
                  Reject
                </button>
              </div>

              <div className="fixture-box">
                <strong>Stale-source protection test</strong>
                <p className="hint">
                  Generate a proposal first, then simulate an external source
                  change. Accepting the old proposal should be rejected.
                </p>

                <button
                  className="reject-btn"
                  onClick={handleSimulateStaleSource}
                  disabled={staleSimulated || isValidating}
                >
                  {staleSimulated ? "Stale Source Simulated" : "Simulate Stale Source"}
                </button>

                {staleSimulated && (
                  <p className="warning-list">
                    Source changed after proposal generation. The old proposal
                    should now fail the backend hash check.
                  </p>
                )}
              </div>

              <h4>Generated Test Fixture</h4>

              <div className="fixture-box">
                <p>
                  <strong>Setup:</strong>{" "}
                  {JSON.stringify(proposal.test_fixture?.setup_input ?? "Not provided")}
                </p>

                <p>
                  <strong>Expected:</strong>{" "}
                  {proposal.test_fixture?.expected_behavior || "Not provided"}
                </p>

                <ul>
                  {(proposal.test_fixture?.assertions || []).map((step, index) => (
                    <li key={index}>{step}</li>
                  ))}
                  {(proposal.test_fixture?.validation_steps || []).map((step, index) => (
                    <li key={`validation-${index}`}>{step}</li>
                  ))}
                </ul>
              </div>

              <h4>Validation & Compiler Status</h4>

              <div className="fixture-box">
                <p><strong>Validation:</strong> {proposal.validation_status}</p>
                {(proposal.unavailable_checks || []).length > 0 && (
                  <ul>
                    {proposal.unavailable_checks.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

          {patchStatus && (
            <div className={`status-banner ${patchStatus.type}`}>
              <strong>Patch status</strong>
              <p>{patchStatus.text}</p>
              {patchStatus.validation && (
                <pre>{JSON.stringify(patchStatus.validation, null, 2)}</pre>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
