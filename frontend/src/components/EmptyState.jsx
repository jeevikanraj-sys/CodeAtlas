import { UploadButton } from "./TopBar.jsx";

export default function EmptyState({ onOpenSample, onUpload, busy }) {
  return (
    <main className="empty-state">
      <div className="empty-card">
        <h1>Understand and safely change legacy COBOL</h1>
        <p>
          Open the account-status sample or upload a COBOL file and COPYBOOK. CodeAtlas cites the
          source behind every answer, shows exactly what a change will do, and reports which checks
          actually ran.
        </p>
        <p className="muted small">
          Accepted files: <span className="mono">.cob .cbl</span> programs and{" "}
          <span className="mono">.cpy</span> COPYBOOKs. Edits stay in this browser session.
        </p>
        <div className="empty-actions">
          <button type="button" className="btn btn-primary" onClick={onOpenSample} disabled={busy}>
            Open account-status sample
          </button>
          <UploadButton onUpload={onUpload}>Upload COBOL / COPYBOOK</UploadButton>
        </div>
      </div>
    </main>
  );
}
