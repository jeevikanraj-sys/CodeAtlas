
const API_BASE = "";

async function request(endpoint, payload) {
  const response = await fetch(`${API_BASE}${endpoint}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const detail = data.detail || data.message;
    throw new Error(
      typeof detail === "string"
        ? detail
        : detail
          ? JSON.stringify(detail)
          : `Request failed (${response.status})`
    );
  }

  return data;
}

export function parseSource(payload) {
  return request("/api/parse", payload);
}

export function askAI(payload) {
  return request("/api/ask", payload);
}

export function proposeEdit(payload) {
  return request("/api/edit", payload);
}

export function validateEdit(payload) {
  return request("/api/edit/validate", payload);
}
