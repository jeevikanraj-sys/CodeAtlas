const API_LABEL = {
  checking: { text: "API: checking…", tone: "muted", icon: "○" },
  up: { text: "API: connected", tone: "ok", icon: "✓" },
  down: { text: "API: unreachable", tone: "bad", icon: "✕" },
};

const AI_LABEL = {
  unknown: { text: "Groq: checking", tone: "muted", icon: "○" },
  configured: { text: "Groq: ready", tone: "ok", icon: "✓" },
  live: { text: "Groq: live", tone: "ok", icon: "✓" },
  unavailable: { text: "Groq: unavailable", tone: "warn", icon: "!" },
};

export function UploadButton({ onUpload, className = "btn btn-secondary", children }) {
  return (
    <label className={className}>
      {children}
      <input
        type="file"
        multiple
        accept=".cob,.cbl,.cobol,.cpy,.copy"
        onChange={onUpload}
        className="visually-hidden"
      />
    </label>
  );
}

export default function TopBar({ sessionName, health, ai, onRetryHealth, onOpenSample, onUpload }) {
  const api = API_LABEL[health];
  const model = AI_LABEL[ai.state];

  return (
    <header className="topbar">
      <div className="topbar-left">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">◆</span>
          CodeAtlas
        </span>
        {sessionName && <span className="topbar-session mono">{sessionName}</span>}
        <span className="chip chip-context">Local session · changes stay in browser</span>
      </div>

      <div className="topbar-right">
        <span className={`chip chip-${api.tone}`} role="status">
          <span aria-hidden="true">{api.icon}</span> {api.text}
        </span>
        {health === "down" && (
          <button type="button" className="btn btn-ghost-dark btn-small" onClick={onRetryHealth}>
            Retry
          </button>
        )}
        <span className={`chip chip-${model.tone}`} title={ai.detail || undefined}>
          <span aria-hidden="true">{model.icon}</span> {model.text}
        </span>
        <button type="button" className="btn btn-ghost-dark" onClick={onOpenSample}>
          Open sample
        </button>
        <UploadButton onUpload={onUpload} className="btn btn-ghost-dark">
          Upload files
        </UploadButton>
      </div>
    </header>
  );
}
