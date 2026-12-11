import {
  MOCK_CHAT_RESPONSE,
  MOCK_PATCH_PROPOSAL,
  SAMPLE_FILES,
  SAMPLE_METADATA,
} from "./mockData";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function safeFetch(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    throw new Error(`API ${res.status}: ${res.statusText}`);
  }
  return res.json();
}

export async function loadSampleOrParse(filesPayload = null) {
  try {
    const data = await safeFetch("/api/parse", {
      method: "POST",
      body: JSON.stringify({ files: filesPayload || SAMPLE_FILES }),
    });
    return { mode: "live", data };
  } catch {
    return {
      mode: "fixture",
      data: {
        files: filesPayload || SAMPLE_FILES,
        metadata: SAMPLE_METADATA,
      },
    };
  }
}

export async function askAssistant(question, activeFile, span) {
  try {
    const data = await safeFetch("/api/chat", {
      method: "POST",
      body: JSON.stringify({ question, file: activeFile, span }),
    });
    return { mode: data.fixture ? "fixture" : "live", data };
  } catch {
    return { mode: "fixture", data: MOCK_CHAT_RESPONSE };
  }
}

export async function requestPatchProposal(activeFile, span, instruction, sourceHash) {
  try {
    const data = await safeFetch("/api/propose", {
      method: "POST",
      body: JSON.stringify({
        target_file: activeFile,
        target_span: span,
        instruction,
        original_hash: sourceHash,
      }),
    });
    return { mode: data.fixture ? "fixture" : "live", data };
  } catch {
    return { mode: "fixture", data: MOCK_PATCH_PROPOSAL };
  }
}