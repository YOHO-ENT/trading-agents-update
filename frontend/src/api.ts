import type {
  AnalysisRequest,
  AnalysisResult,
  ConfigOptions,
  CreatedAnalysis,
  JobEvent,
  JobStatusResponse,
} from "./types";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "http://127.0.0.1:8000";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      // Keep HTTP fallback text.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export function getConfigOptions(): Promise<ConfigOptions> {
  return requestJson<ConfigOptions>("/api/config/options");
}

export function createAnalysis(payload: AnalysisRequest): Promise<CreatedAnalysis> {
  return requestJson<CreatedAnalysis>("/api/analyses", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getAnalysis(jobId: string): Promise<JobStatusResponse> {
  return requestJson<JobStatusResponse>(`/api/analyses/${jobId}`);
}

export function getAnalysisResult(jobId: string): Promise<AnalysisResult> {
  return requestJson<AnalysisResult>(`/api/analyses/${jobId}/result`);
}

export function openEventSource(jobId: string): EventSource {
  return new EventSource(`${API_BASE_URL}/api/analyses/${jobId}/events`);
}

export function parseJobEvent(raw: MessageEvent<string>): JobEvent {
  return JSON.parse(raw.data) as JobEvent;
}

