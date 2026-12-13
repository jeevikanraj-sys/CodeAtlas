const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, { status = 0, network = false } = {}) {
    super(message);
    this.status = status;
    this.network = network;
  }
}

async function request(endpoint, { method = "POST", payload } = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE}${endpoint}`, {
      method,
      headers: payload ? { "Content-Type": "application/json" } : undefined,
      body: payload ? JSON.stringify(payload) : undefined,
    });
  } catch {
    throw new ApiError("The CodeAtlas API could not be reached. Is the backend running on port 8000?", {
      network: true,
    });
  }

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    // A dev proxy with no backend behind it answers 5xx with an empty body.
    if (response.status >= 500 && !data.detail && !data.message) {
      throw new ApiError("The CodeAtlas API could not be reached. Is the backend running on port 8000?", {
        status: response.status,
        network: true,
      });
    }
    const detail = data.detail || data.message;
    throw new ApiError(
      typeof detail === "string"
        ? detail
        : detail
          ? JSON.stringify(detail)
          : `Request failed (${response.status})`,
      { status: response.status }
    );
  }

  return data;
}

export const getHealth = () => request("/health", { method: "GET" });
export const parseSource = (payload) => request("/api/parse", { payload });
export const askAI = (payload) => request("/api/ask", { payload });
export const proposeEdit = (payload) => request("/api/edit", { payload });
export const validateEdit = (payload) => request("/api/edit/validate", { payload });
