const isLocalBrowser =
  typeof window !== "undefined" &&
  (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");

function resolveBackendUrl(envValue: string | undefined, localDefault: string): string {
  const cleaned = (envValue ?? "").trim().replace(/\/+$/, "");
  if (cleaned) return cleaned;
  return isLocalBrowser ? localDefault : "";
}

export const TASK1_URL = resolveBackendUrl(import.meta.env.VITE_TASK1_URL, "http://localhost:8001");
export const TASK2_URL = resolveBackendUrl(import.meta.env.VITE_TASK2_URL, "http://localhost:8002");
export const TASK3_URL = resolveBackendUrl(import.meta.env.VITE_TASK3_URL, "http://localhost:8003");
export const BACKENDS_CONFIGURED = Boolean(TASK1_URL && TASK2_URL && TASK3_URL);

export async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  if (!url || url.startsWith("/")) {
    throw new Error(
      "Backend service URL is not configured. Set VITE_TASK1_URL, VITE_TASK2_URL, and VITE_TASK3_URL or run locally via npm run dev."
    );
  }
  const resp = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  const contentType = resp.headers.get("content-type") ?? "";
  const text = await resp.text();
  if (!contentType.includes("application/json") && !contentType.includes("+json")) {
    throw new Error(`Expected JSON from backend (${url}) but received ${contentType || "non-JSON"} (HTTP ${resp.status}).`);
  }
  let data: unknown = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    const errObj = data as { detail?: string; error?: string };
    throw new Error(errObj.detail || errObj.error || `HTTP ${resp.status}`);
  }
  return data as T;
}
