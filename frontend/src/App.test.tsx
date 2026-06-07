import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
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
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        json: async () => options,
      })),
    );
  });

  it("renders the analysis setup form from API options", async () => {
    render(<App />);

    expect(await screen.findByText("Analysis Setup")).toBeInTheDocument();
    expect(screen.getByLabelText("Ticker")).toHaveValue("SPY");
    expect(screen.getByText("Market Analyst")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /run analysis/i })).toBeInTheDocument();
  });
});

