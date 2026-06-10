export type AnalystKey = "market" | "social" | "news" | "fundamentals";
export type AssetType = "auto" | "stock" | "crypto";
export type JobStatus = "queued" | "running" | "completed" | "failed";

export interface ModelOption {
  label: string;
  value: string;
}

export interface ProviderOption {
  id: string;
  label: string;
  requires_api_key: boolean;
  api_key_configured: boolean;
  models: {
    quick: ModelOption[];
    deep: ModelOption[];
  };
}

export interface ConfigOptions {
  analysts: Array<{ id: AnalystKey; label: string; report_key: string }>;
  providers: ProviderOption[];
  research_depths: Array<{ label: string; value: 1 | 3 | 5 }>;
  languages: string[];
  asset_types: AssetType[];
}

export interface AnalysisRequest {
  ticker: string;
  trade_date: string;
  asset_type: AssetType;
  analysts: AnalystKey[];
  llm_provider: string;
  quick_think_llm: string;
  deep_think_llm: string;
  research_depth: 1 | 3 | 5;
  output_language: string;
  checkpoint_enabled: boolean;
}

export interface CreatedAnalysis {
  job_id: string;
  status: JobStatus;
}

export interface JobStatusResponse {
  job_id: string;
  status: JobStatus;
  request: AnalysisRequest;
  stats: RunStats;
  error?: string | null;
  created_at: string;
  updated_at: string;
}

export interface RunStats {
  llm_calls: number;
  tool_calls: number;
  tokens_in: number;
  tokens_out: number;
}

export interface JobEvent {
  seq: number;
  type:
    | "job_started"
    | "agent_status"
    | "message"
    | "tool_call"
    | "report_section"
    | "stats"
    | "completed"
    | "failed";
  created_at: string;
  data: Record<string, unknown>;
}

export interface AnalysisResult {
  job_id: string;
  status: "completed";
  decision: string;
  final_trade_decision: string;
  sections: Record<string, string>;
  stats: RunStats;
  log_path?: string | null;
  markdown_report_path?: string | null;
}

export interface ToolCall {
  name: string;
  args: unknown;
}

export interface LogLine {
  seq: number;
  kind: string;
  content: string;
}

export interface MarkdownReportSummary {
  id: string;
  ticker: string;
  trade_date: string;
  name: string;
  relative_path: string;
  modified_at: string;
  size_bytes: number;
}

export interface MarkdownReportContent extends MarkdownReportSummary {
  content: string;
}

export interface MarketDataUniverseResponse {
  status: "ok" | "unavailable";
  base_url: string;
  groups: Record<string, string[]>;
  editable?: boolean | null;
  message?: string | null;
}

export interface MarketDataScreenResponse {
  status: "ok" | "unavailable";
  base_url: string;
  group?: string | null;
  items: Array<Record<string, unknown>>;
  message?: string | null;
}
