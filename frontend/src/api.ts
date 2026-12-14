export const TASK1_URL = import.meta.env.VITE_TASK1_URL ?? "http://localhost:8001";
export const TASK2_URL = import.meta.env.VITE_TASK2_URL ?? "http://localhost:8002";
export const TASK3_URL = import.meta.env.VITE_TASK3_URL ?? "http://localhost:8003";

export async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  const text = await resp.text();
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
