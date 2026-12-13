import { useEffect, useRef, useState } from "react";
import "./App.css";
import AssistantPanel from "./components/AssistantPanel.jsx";
import EmptyState from "./components/EmptyState.jsx";
import ReviewPanel from "./components/ReviewPanel.jsx";
import SourcePanel from "./components/SourcePanel.jsx";
import TopBar from "./components/TopBar.jsx";
import WorkspaceHeader from "./components/WorkspaceHeader.jsx";
import {
  askWasAnswered,
  basename,
  diffRows,
  isAiOutage,
  isProgram,
  readableWarning,
  requestPayload,
  sourceLines,
} from "./utils/workbench.js";
import { DEFAULT_EDIT_REQUEST, DEFAULT_QUESTION, SAMPLE } from "./sample.js";
import { askAI, getHealth, parseSource, proposeEdit, validateEdit } from "./services/api.js";

const STALE_LINE = "      * SOURCE CHANGED AFTER PROPOSAL (simulated stale state)";
const AI_DOWN_WARNING = /could not generate an explanation/i;

export default function App() {
  const [files, setFiles] = useState({});
  const [folder, setFolder] = useState("");
  const [program, setProgram] = useState("");
  const [viewFile, setViewFile] = useState("");
  const [modified, setModified] = useState(false);
  const [selection, setSelection] = useState(null);
  const [pulse, setPulse] = useState(null);
  const pulseTimer = useRef(null);

  const [health, setHealth] = useState("checking");
  const [ai, setAi] = useState({ state: "unknown", detail: "" });
  const [notice, setNotice] = useState("");
  const [parse, setParse] = useState({ state: "idle", result: null, error: "" });
  const [mobileTab, setMobileTab] = useState("source");

  const [messages, setMessages] = useState([]);
  const [chatInput, setChatInput] = useState(DEFAULT_QUESTION);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");

  const [editInput, setEditInput] = useState(DEFAULT_EDIT_REQUEST);
  const [includeSelection, setIncludeSelection] = useState(true);
  const [proposing, setProposing] = useState(false);
  const [editError, setEditError] = useState("");
  const [review, setReview] = useState(null);

  const hasFiles = Object.keys(files).length > 0;

  const applyHealth = (status) => {
    setHealth("up");
    setAi((current) => {
      if (current.state === "live") return current;
      return status.groq_configured
        ? { state: "configured", detail: "Groq is configured; no model request has been sent in this session yet." }
        : { state: "unavailable", detail: "The backend has no Groq API key configured." };
    });
  };

  const checkHealth = () => {
    setHealth("checking");
    getHealth()
      .then(applyHealth)
      .catch(() => setHealth("down"));
  };

  useEffect(() => {
    let alive = true;
    getHealth()
      .then((status) => alive && applyHealth(status))
      .catch(() => alive && setHealth("down"));
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => () => clearTimeout(pulseTimer.current), []);

  /** Run an API call and keep the connection status honest. */
  const track = async (promise) => {
    try {
      const value = await promise;
      setHealth("up");
      return value;
    } catch (error) {
      if (error.network) setHealth("down");
      throw error;
    }
  };

  const runParse = async (nextFiles, prog) => {
    setParse((p) => ({ state: "loading", result: p.result, error: "" }));
    try {
      const result = await track(parseSource(requestPayload(nextFiles, prog)));
      setParse({ state: "done", result, error: "" });
      return result;
    } catch (error) {
      setParse({ state: "error", result: null, error: error.message });
      return null;
    }
  };

  const startSession = (nextFiles, prog, nextFolder, firstSelection) => {
    setFiles(nextFiles);
    setProgram(prog);
    setViewFile(prog);
    setFolder(nextFolder);
    setModified(false);
    setSelection(firstSelection);
    setMessages([]);
    setAskError("");
    setEditError("");
    setReview(null);
    setNotice("");
    setMobileTab("source");
    runParse(nextFiles, prog);
  };

  const openSample = () => {
    setChatInput(DEFAULT_QUESTION);
    setEditInput(DEFAULT_EDIT_REQUEST);
    startSession({ ...SAMPLE.files }, SAMPLE.program, SAMPLE.folder, { start: 9, end: 9 });
  };

  const upload = async (event) => {
    const picked = Array.from(event.target.files || []);
    event.target.value = "";
    if (!picked.length) return;

    const entries = await Promise.all(picked.map(async (f) => [basename(f.name), await f.text()]));
    const uploaded = Object.fromEntries(entries);
    const newProgram = Object.keys(uploaded).find(isProgram);

    if (newProgram) {
      startSession(uploaded, newProgram, "uploads", null);
    } else if (program) {
      // COPYBOOKs added to the current program: re-parse to resolve them.
      const merged = { ...files, ...uploaded };
      setFiles(merged);
      setReview(null);
      runParse(merged, program);
    } else {
      setNotice("Upload at least one COBOL program (.cob or .cbl) together with its COPYBOOKs.");
    }
  };

  const view = (name, line) => {
    setViewFile(name);
    setMobileTab("source");
    if (line) flash(name, line, line);
  };

  const flash = (file, start, end) => {
    clearTimeout(pulseTimer.current);
    setPulse({ file, start, end, at: Date.now() });
    pulseTimer.current = setTimeout(() => setPulse(null), 1600);
  };

  const viewEvidence = (ev) => {
    const file = files[ev.file] != null ? ev.file : basename(ev.file);
    if (files[file] == null) {
      setNotice(`The cited file ${ev.file} is not loaded in this session.`);
      return;
    }
    setNotice("");
    setViewFile(file);
    if (file === program) setSelection({ start: ev.start_line, end: ev.end_line });
    setMobileTab("source");
    flash(file, ev.start_line, ev.end_line);
  };

  const select = (start, end) => setSelection(start == null ? null : { start, end });

  const ask = async () => {
    const query = chatInput.trim();
    if (!query || asking) return;
    setMessages((m) => [...m, { role: "user", text: query }]);
    setChatInput("");
    setAskError("");
    setAsking(true);
    try {
      const response = await track(askAI({ ...requestPayload(files, program), query }));
      const answered = askWasAnswered(response);
      setAi(
        answered
          ? { state: "live", detail: "Last request answered by Groq." }
          : { state: "unavailable", detail: "The last question was answered without the model." }
      );
      const warnings = [
        ...new Set((response.warnings || []).filter((w) => !AI_DOWN_WARNING.test(w)).map(readableWarning)),
      ];
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          answered,
          answer: response.answer,
          evidence: response.evidence || [],
          warnings,
        },
      ]);
    } catch (error) {
      setAskError(`Question failed: ${error.message}`);
    } finally {
      setAsking(false);
    }
  };

  const propose = async () => {
    const request = editInput.trim();
    if (!request || proposing) return;
    let query = request;
    if (includeSelection && selection) {
      const lines = sourceLines(files[program]).slice(selection.start - 1, selection.end);
      query += `\n\nFocus on ${program} lines ${selection.start}-${selection.end}:\n${lines.join("\n")}`;
    }
    setProposing(true);
    setEditError("");
    try {
      const proposal = await track(proposeEdit({ ...requestPayload(files, program), query }));
      setAi({ state: "live", detail: "Last proposal generated by Groq." });
      setReview({
        proposal,
        rows: diffRows(proposal.unified_diff),
        decision: null,
        result: null,
        busy: null,
        error: "",
        simulated: false,
        backup: null,
      });
      setMobileTab("review");
    } catch (error) {
      if (isAiOutage(error.message)) {
        setAi({ state: "unavailable", detail: error.message });
        setEditError(`Live AI unavailable, so no proposal was generated. ${error.message}`);
      } else {
        setEditError(`No proposal: ${error.message}`);
      }
    } finally {
      setProposing(false);
    }
  };

  const decide = async (accepted) => {
    if (!review || review.busy) return;
    const { proposal } = review;
    setReview((r) => ({ ...r, busy: accepted ? "accept" : "reject", error: "" }));
    try {
      const result = await track(
        validateEdit({
          ...requestPayload(files, program),
          filename: proposal.target_file,
          proposed_replacement: proposal.proposed_replacement,
          start_line: proposal.start_line,
          end_line: proposal.end_line,
          original_source_hash: proposal.original_source_hash,
          accepted,
          evidence_references: proposal.evidence_references || [],
          test_fixture: proposal.test_fixture || {},
        })
      );

      if (result.status === "accepted" && result.applied && typeof result.updated_source === "string") {
        const updated = { ...files, [program]: result.updated_source };
        setFiles(updated);
        setModified(true);
        setReview((r) => ({
          ...r,
          busy: null,
          decision: "accepted",
          result,
          rows: result.unified_diff ? diffRows(result.unified_diff) : r.rows,
        }));
        runParse(updated, program);
      } else if (["rejected", "stale", "invalid_span"].includes(result.status)) {
        setReview((r) => ({ ...r, busy: null, decision: result.status, result }));
      } else {
        setReview((r) => ({
          ...r,
          busy: null,
          error: `Unexpected validation result "${result.status}": ${result.message}`,
        }));
      }
    } catch (error) {
      setReview((r) => ({ ...r, busy: null, error: `Validation request failed: ${error.message}` }));
    }
  };

  const simulateStale = () => {
    const original = files[program];
    const changed = `${original}${original.endsWith("\n") ? "" : "\n"}${STALE_LINE}\n`;
    const next = { ...files, [program]: changed };
    setFiles(next);
    setReview((r) => ({ ...r, simulated: true, backup: original }));
    runParse(next, program);
  };

  const undoStale = () => {
    const next = { ...files, [program]: review.backup };
    setFiles(next);
    setReview((r) => ({ ...r, simulated: false, backup: null, decision: null, result: null }));
    runParse(next, program);
  };

  const markedLines = {};
  for (const copy of parse.result?.copy_statements || []) {
    if (copy.file === program) {
      markedLines[copy.start_line] =
        copy.status === "resolved"
          ? { tone: "ok", label: `COPY ${copy.name} resolved` }
          : { tone: "warn", label: `COPY ${copy.name} ${copy.status}` };
    }
  }

  const proposalSpan =
    review && review.decision === null
      ? { start: review.proposal.start_line, end: review.proposal.end_line }
      : null;

  const tabClass = (tab) => (mobileTab === tab ? "is-active" : "");

  return (
    <div className="app">
      <TopBar
        sessionName={hasFiles ? `${folder}/${program}` : ""}
        health={health}
        ai={ai}
        onRetryHealth={checkHealth}
        onOpenSample={openSample}
        onUpload={upload}
      />

      {notice && (
        <div className="notice notice-warn page-notice" role="alert">
          <span aria-hidden="true">!</span> {notice}
          <button type="button" className="btn-link" onClick={() => setNotice("")}>
            Dismiss
          </button>
        </div>
      )}

      {!hasFiles ? (
        <EmptyState onOpenSample={openSample} onUpload={upload} busy={parse.state === "loading"} />
      ) : (
        <main className="workspace">
          <WorkspaceHeader
            folder={folder}
            files={files}
            program={program}
            viewFile={viewFile}
            modified={modified}
            parse={parse}
            onView={view}
            onRetryParse={() => runParse(files, program)}
          />

          <nav className="mobile-tabs" aria-label="Workbench sections">
            {[
              ["source", "Source"],
              ["ask", "Ask"],
              ["review", review ? "Review •" : "Review"],
            ].map(([tab, label]) => (
              <button
                type="button"
                key={tab}
                className={tabClass(tab)}
                aria-pressed={mobileTab === tab}
                onClick={() => setMobileTab(tab)}
              >
                {label}
              </button>
            ))}
          </nav>

          <div className="workbench">
            <SourcePanel
              className={tabClass("source")}
              files={files}
              viewFile={viewFile}
              program={program}
              selection={selection}
              onSelect={select}
              pulse={pulse}
              markedLines={viewFile === program ? markedLines : null}
              proposalSpan={proposalSpan}
              editInput={editInput}
              onEditInput={setEditInput}
              includeSelection={includeSelection}
              onIncludeSelection={setIncludeSelection}
              onPropose={propose}
              proposing={proposing}
              editError={editError}
              canEdit={parse.state !== "loading" && parse.result?.status !== "failed"}
            />
            <AssistantPanel
              className={tabClass("ask")}
              messages={messages}
              chatInput={chatInput}
              onChatInput={setChatInput}
              onAsk={ask}
              asking={asking}
              askError={askError}
              files={files}
              program={program}
              parseResult={parse.result}
              onViewEvidence={viewEvidence}
            />
          </div>

          {review ? (
            <ReviewPanel
              className={tabClass("review")}
              review={review}
              program={program}
              onAccept={() => decide(true)}
              onReject={() => decide(false)}
              onSimulateStale={simulateStale}
              onUndoStale={undoStale}
              onRequestNew={propose}
              onViewEvidence={viewEvidence}
            />
          ) : (
            <section className={`review-panel review-empty ${tabClass("review")}`}>
              <p className="muted">
                No proposal yet. Describe a change under the source and press <strong>Propose change</strong>.
              </p>
            </section>
          )}
        </main>
      )}
    </div>
  );
}
