import type {
  AnalysisRequest,
  AnalysisResult,
  ConfigOptions,
  CreatedAnalysis,
  JobEvent,
  JobStatusResponse,
  MarkdownReportContent,
  MarkdownReportSummary,
  MarketDataScreenResponse,
  MarketDataUniverseResponse,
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

export function getMarketDataUniverses(): Promise<MarketDataUniverseResponse> {
  return requestJson<MarketDataUniverseResponse>("/api/market-data/universes");
}

export function getMarketDataScreen(group?: string): Promise<MarketDataScreenResponse> {
  const query = group ? `?group=${encodeURIComponent(group)}` : "";
  return requestJson<MarketDataScreenResponse>(`/api/market-data/screen${query}`);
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

export async function listMarkdownReports(): Promise<MarkdownReportSummary[]> {
  const body = await requestJson<{ reports: MarkdownReportSummary[] }>("/api/reports");
  return body.reports;
}

export function getMarkdownReport(reportId: string): Promise<MarkdownReportContent> {
  return requestJson<MarkdownReportContent>(`/api/reports/${encodeURIComponent(reportId)}`);
}

export function openEventSource(jobId: string): EventSource {
  return new EventSource(`${API_BASE_URL}/api/analyses/${jobId}/events`);
}

export function getMarkdownReportUrl(jobId: string): string {
  return `${API_BASE_URL}/api/analyses/${jobId}/report.md`;
}

export function getSavedMarkdownReportDownloadUrl(reportId: string): string {
  return `${API_BASE_URL}/api/reports/${encodeURIComponent(reportId)}/download`;
}

export function parseJobEvent(raw: MessageEvent<string>): JobEvent {
  return JSON.parse(raw.data) as JobEvent;
}
