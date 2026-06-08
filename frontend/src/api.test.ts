import { describe, expect, it } from "vitest";
import { getMarkdownReportUrl, getSavedMarkdownReportDownloadUrl, parseJobEvent } from "./api";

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
