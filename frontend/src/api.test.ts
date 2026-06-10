import { describe, expect, it, vi } from "vitest";
import { getMarketDataScreen, getMarkdownReportUrl, getSavedMarkdownReportDownloadUrl, parseJobEvent } from "./api";

describe("parseJobEvent", () => {
  it("parses SSE message data", () => {
    const event = parseJobEvent({
      data: JSON.stringify({
        seq: 1,
        type: "completed",
        created_at: "2026-01-01T00:00:00Z",
        data: { decision: "Hold" },
      }),
    } as MessageEvent<string>);

    expect(event.type).toBe("completed");
    expect(event.data.decision).toBe("Hold");
  });
});

describe("getMarkdownReportUrl", () => {
  it("builds the markdown download endpoint", () => {
    expect(getMarkdownReportUrl("job-123")).toBe("http://127.0.0.1:8000/api/analyses/job-123/report.md");
  });
});

describe("getSavedMarkdownReportDownloadUrl", () => {
  it("builds the saved markdown report download endpoint", () => {
    expect(getSavedMarkdownReportDownloadUrl("report-id")).toBe(
      "http://127.0.0.1:8000/api/reports/report-id/download",
    );
  });
});

describe("getMarketDataScreen", () => {
  it("encodes the selected group", async () => {
    const fetchSpy = vi.fn(async () => ({
      ok: true,
      json: async () => ({ status: "ok", base_url: "http://127.0.0.1:8010", group: "ai watch", items: [] }),
    }));
    vi.stubGlobal("fetch", fetchSpy);

    await getMarketDataScreen("ai watch");

    const firstCall = fetchSpy.mock.calls[0] as unknown as [RequestInfo | URL, RequestInit | undefined];
    expect(String(firstCall[0])).toBe("http://127.0.0.1:8000/api/market-data/screen?group=ai%20watch");
    vi.unstubAllGlobals();
  });
});
