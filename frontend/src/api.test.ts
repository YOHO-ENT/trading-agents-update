import { describe, expect, it } from "vitest";
import { parseJobEvent } from "./api";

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

