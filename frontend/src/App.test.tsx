import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const options = {
  analysts: [
    { id: "market", label: "Market Analyst", report_key: "market_report" },
    { id: "news", label: "News Analyst", report_key: "news_report" },
  ],
  providers: [
    {
      id: "ollama",
      label: "ollama",
      requires_api_key: false,
      api_key_configured: true,
      models: {
        quick: [{ label: "Qwen3", value: "qwen3:latest" }],
        deep: [{ label: "Qwen3", value: "qwen3:latest" }],
      },
    },
  ],
  research_depths: [{ label: "Shallow", value: 1 }],
  languages: ["English"],
  asset_types: ["auto", "stock", "crypto"],
};

describe("App", () => {
  let eventSourceSpy: ReturnType<typeof vi.fn>;

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  beforeEach(() => {
    window.history.replaceState(null, "", "/");
    eventSourceSpy = vi.fn(() => ({
      addEventListener: vi.fn(),
      close: vi.fn(),
    }));
    vi.stubGlobal("EventSource", eventSourceSpy);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/config/options")) {
          return {
            ok: true,
            json: async () => options,
          };
        }
        if (url.endsWith("/api/market-data/universes")) {
          return {
            ok: true,
            json: async () => ({
              status: "ok",
              base_url: "http://127.0.0.1:8010",
              groups: {
                core: ["SPY", "NVDA"],
                hk: ["0700.HK"],
              },
              editable: true,
              message: null,
            }),
          };
        }
        if (url.endsWith("/api/analyses") && init?.method === "POST") {
          return {
            ok: false,
            status: 400,
            statusText: "Bad Request",
            json: async () => ({ detail: "Ticker 'NOTREAL' was not found or has no recent market data." }),
          };
        }
        if (url.endsWith("/api/reports/report-1")) {
          return {
            ok: true,
            json: async () => ({
              id: "report-1",
              ticker: "MUU",
              trade_date: "2026-06-07",
              name: "complete_report.md",
              relative_path: "MUU/2026-06-07/reports/complete_report.md",
              modified_at: "2026-06-07T00:00:00Z",
              size_bytes: 2048,
              content: "# MUU Report\n\nReport body",
            }),
          };
        }
        if (url.endsWith("/api/reports")) {
          return {
            ok: true,
            json: async () => ({
              reports: [
                {
                  id: "report-1",
                  ticker: "MUU",
                  trade_date: "2026-06-07",
                  name: "complete_report.md",
                  relative_path: "MUU/2026-06-07/reports/complete_report.md",
                  modified_at: "2026-06-07T00:00:00Z",
                  size_bytes: 2048,
                },
                {
                  id: "report-2",
                  ticker: "MUU",
                  trade_date: "2026-06-07",
                  name: "market.md",
                  relative_path: "MUU/2026-06-07/reports/1_analysts/market.md",
                  modified_at: "2026-06-07T00:00:00Z",
                  size_bytes: 1024,
                },
              ],
            }),
          };
        }
        return {
          ok: false,
          status: 404,
          statusText: "Not Found",
          json: async () => ({ detail: "not found" }),
        };
      }),
    );
  });

  it("renders the analysis setup form from API options", async () => {
    render(<App />);

    expect(await screen.findByText("Analysis Setup")).toBeInTheDocument();
    expect(screen.getByLabelText("Ticker")).toHaveValue("SPY");
    expect(await screen.findByLabelText("Universe Group")).toHaveValue("core");
    expect(screen.getByText("Market Analyst")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /run analysis/i })).toBeInTheDocument();
  });

  it("fills the ticker from the Market Data Lab universe selector", async () => {
    render(<App />);

    expect(await screen.findByLabelText("Universe Group")).toHaveValue("core");
    fireEvent.change(screen.getByLabelText("Universe Ticker"), { target: { value: "NVDA" } });

    expect(screen.getByLabelText("Ticker")).toHaveValue("NVDA");
  });

  it("opens saved markdown reports in a separate report library view", async () => {
    render(<App />);

    expect(await screen.findByText("Saved MD Reports")).toBeInTheDocument();
    expect(screen.getByText("1 analysis")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /MUU .* complete_report.md/i })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /open saved markdown reports/i }));

    const folderButton = (await screen.findByText("MUU · 2026-06-07")).closest("button");
    expect(folderButton).toBeInTheDocument();
    expect(screen.getByText(/2 reports/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /complete_report.md/i })).not.toBeInTheDocument();
    fireEvent.click(folderButton as HTMLButtonElement);
    fireEvent.click(await screen.findByRole("button", { name: /complete_report.md/i }));

    expect(await screen.findByRole("heading", { name: "MUU Report" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /download complete_report.md/i })).toHaveAttribute(
      "href",
      "http://127.0.0.1:8000/api/reports/report-1/download",
    );
    fireEvent.click(screen.getByRole("button", { name: /back to folders/i }));
    expect(screen.getByText("MUU · 2026-06-07")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /back to analysis/i }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /open saved markdown reports/i })).toBeInTheDocument(),
    );
  });

  it("maps browser back gestures to report library navigation", async () => {
    render(<App />);

    expect(await screen.findByText("Saved MD Reports")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /open saved markdown reports/i }));

    const folderButton = (await screen.findByText("MUU · 2026-06-07")).closest("button") as HTMLButtonElement;
    fireEvent.click(folderButton);
    expect(await screen.findByRole("button", { name: /complete_report.md/i })).toBeInTheDocument();

    window.history.back();
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /complete_report.md/i })).not.toBeInTheDocument(),
    );
    expect(screen.getByText("MUU · 2026-06-07")).toBeInTheDocument();

    window.history.back();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /open saved markdown reports/i })).toBeInTheDocument(),
    );
  });

  it("shows ticker preflight errors without opening an event stream", async () => {
    render(<App />);

    expect(await screen.findByText("Analysis Setup")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Ticker"), { target: { value: "notreal" } });
    fireEvent.click(screen.getByRole("button", { name: /run analysis/i }));

    expect(
      await screen.findByText("Ticker 'NOTREAL' was not found or has no recent market data."),
    ).toBeInTheDocument();
    expect(eventSourceSpy).not.toHaveBeenCalled();
    expect(screen.getByText("queued")).toBeInTheDocument();
  });
});
