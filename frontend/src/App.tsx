import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  BrainCircuit,
  Cpu,
  Database,
  Download,
  FileText,
  Folder,
  GitBranch,
  Play,
  Radio,
  Server,
} from "lucide-react";
import {
  createAnalysis,
  getAnalysisResult,
  getConfigOptions,
  getMarketDataUniverses,
  getMarkdownReport,
  getMarkdownReportUrl,
  getSavedMarkdownReportDownloadUrl,
  listMarkdownReports,
  openEventSource,
  parseJobEvent,
} from "./api";
import type {
  AnalysisRequest,
  AnalysisResult,
  AnalystKey,
  ConfigOptions,
  JobEvent,
  JobStatus,
  LogLine,
  MarkdownReportContent,
  MarkdownReportSummary,
  MarketDataUniverseResponse,
  ProviderOption,
  RunStats,
  ToolCall,
} from "./types";

interface ReportFolder {
  key: string;
  ticker: string;
  trade_date: string;
  reports: MarkdownReportSummary[];
  modified_at: string;
  size_bytes: number;
}

type ReportNavigationView = "analysis" | "reports" | "folder" | "report";

interface ReportNavigationState {
  view: ReportNavigationView;
  depth: number;
  folderKey?: string;
  reportId?: string;
}

const sectionLabels: Array<[string, string]> = [
  ["market", "Market"],
  ["sentiment", "Sentiment"],
  ["news", "News"],
  ["fundamentals", "Fundamentals"],
  ["research_bull", "Bull"],
  ["research_bear", "Bear"],
  ["research_manager", "Research Manager"],
  ["trader", "Trader"],
  ["risk_aggressive", "Aggressive Risk"],
  ["risk_conservative", "Conservative Risk"],
  ["risk_neutral", "Neutral Risk"],
  ["portfolio", "Portfolio"],
];

const emptyStats: RunStats = {
  llm_calls: 0,
  tool_calls: 0,
  tokens_in: 0,
  tokens_out: 0,
};

const eventTypes = [
  "job_started",
  "agent_status",
  "message",
  "tool_call",
  "report_section",
  "stats",
  "completed",
  "failed",
] as const;

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function firstRunnable(options: Array<{ value: string }>): string {
  return options.find((option) => option.value !== "custom")?.value ?? "";
}

function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}

function formatAnalysisCount(value: number): string {
  return `${value.toLocaleString()} ${value === 1 ? "analysis" : "analyses"}`;
}

function navigationDepth(view: ReportNavigationView): number {
  if (view === "reports") return 1;
  if (view === "folder") return 2;
  if (view === "report") return 3;
  return 0;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function readReportNavigationState(state: unknown): ReportNavigationState {
  if (!isRecord(state) || !isRecord(state.tradingAgentsNavigation)) {
    return { view: "analysis", depth: 0 };
  }

  const nav = state.tradingAgentsNavigation;
  const view = typeof nav.view === "string" ? nav.view : "analysis";
  if (view === "reports") {
    return { view, depth: navigationDepth(view) };
  }
  if (view === "folder") {
    const folderKey = typeof nav.folderKey === "string" ? nav.folderKey : undefined;
    return folderKey ? { view, folderKey, depth: navigationDepth(view) } : { view: "reports", depth: 1 };
  }
  if (view === "report") {
    const folderKey = typeof nav.folderKey === "string" ? nav.folderKey : undefined;
    const reportId = typeof nav.reportId === "string" ? nav.reportId : undefined;
    return folderKey && reportId
      ? { view, folderKey, reportId, depth: navigationDepth(view) }
      : { view: "reports", depth: 1 };
  }
  return { view: "analysis", depth: 0 };
}

function writeReportNavigationState(nav: ReportNavigationState, mode: "push" | "replace" = "push") {
  const currentState = isRecord(window.history.state) ? window.history.state : {};
  const nextState = { ...currentState, tradingAgentsNavigation: nav };
  if (mode === "replace") {
    window.history.replaceState(nextState, "", window.location.href);
  } else {
    window.history.pushState(nextState, "", window.location.href);
  }
}

function reportFolderKey(report: MarkdownReportSummary): string {
  return `${report.ticker}/${report.trade_date}`;
}

function sortReportsInFolder(reports: MarkdownReportSummary[]): MarkdownReportSummary[] {
  return [...reports].sort((first, second) => {
    if (first.name === "complete_report.md") return -1;
    if (second.name === "complete_report.md") return 1;
    return first.relative_path.localeCompare(second.relative_path);
  });
}

function buildReportFolders(reports: MarkdownReportSummary[]): ReportFolder[] {
  const grouped = new Map<string, ReportFolder>();
  for (const report of reports) {
    const key = reportFolderKey(report);
    const current =
      grouped.get(key) ??
      ({
        key,
        ticker: report.ticker,
        trade_date: report.trade_date,
        reports: [],
        modified_at: report.modified_at,
        size_bytes: 0,
      } satisfies ReportFolder);
    current.reports.push(report);
    current.size_bytes += report.size_bytes;
    if (new Date(report.modified_at).getTime() > new Date(current.modified_at).getTime()) {
      current.modified_at = report.modified_at;
    }
    grouped.set(key, current);
  }
  return [...grouped.values()]
    .map((folder) => ({ ...folder, reports: sortReportsInFolder(folder.reports) }))
    .sort((first, second) => new Date(second.modified_at).getTime() - new Date(first.modified_at).getTime());
}

function buildDefaultRequest(options: ConfigOptions): AnalysisRequest {
  const provider =
    options.providers.find((item) => item.id === "deepseek" && item.api_key_configured) ??
    options.providers.find((item) => item.api_key_configured) ??
    options.providers[0];
  return {
    ticker: "SPY",
    trade_date: todayIso(),
    asset_type: "auto",
    analysts: options.analysts.map((item) => item.id),
    llm_provider: provider.id,
    quick_think_llm: firstRunnable(provider.models.quick),
    deep_think_llm: firstRunnable(provider.models.deep),
    research_depth: 1,
    output_language: "English",
    checkpoint_enabled: false,
  };
}

export default function App() {
  const [options, setOptions] = useState<ConfigOptions | null>(null);
  const [form, setForm] = useState<AnalysisRequest | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [status, setStatus] = useState<JobStatus>("queued");
  const [agentStatus, setAgentStatus] = useState<Record<string, string>>({});
  const [stats, setStats] = useState<RunStats>(emptyStats);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [toolCalls, setToolCalls] = useState<ToolCall[]>([]);
  const [sections, setSections] = useState<Record<string, string>>({});
  const [activeSection, setActiveSection] = useState("portfolio");
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [savedReports, setSavedReports] = useState<MarkdownReportSummary[]>([]);
  const [selectedReport, setSelectedReport] = useState<MarkdownReportContent | null>(null);
  const [reportsLoading, setReportsLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);
  const [reportsViewOpen, setReportsViewOpen] = useState(false);
  const [selectedReportFolder, setSelectedReportFolder] = useState<string | null>(null);
  const [marketDataUniverses, setMarketDataUniverses] = useState<MarketDataUniverseResponse | null>(null);
  const [selectedUniverseGroup, setSelectedUniverseGroup] = useState("");
  const [marketDataLoading, setMarketDataLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const eventSourceRef = useRef<EventSource | null>(null);
  const navigationRef = useRef<ReportNavigationState>({ view: "analysis", depth: 0 });
  const reportLoadRef = useRef(0);

  useEffect(() => {
    getConfigOptions()
      .then((loaded) => {
        setOptions(loaded);
        setForm(buildDefaultRequest(loaded));
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    return () => eventSourceRef.current?.close();
  }, []);

  useEffect(() => {
    void refreshSavedReports();
    void refreshMarketDataUniverses();
  }, []);

  useEffect(() => {
    const initialNavigation = readReportNavigationState(window.history.state);
    navigationRef.current = initialNavigation;
    writeReportNavigationState(initialNavigation, "replace");
    applyReportNavigation(initialNavigation);

    function handlePopState(event: PopStateEvent) {
      applyReportNavigation(readReportNavigationState(event.state));
    }

    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const selectedProvider = useMemo<ProviderOption | null>(() => {
    if (!options || !form) return null;
    return options.providers.find((provider) => provider.id === form.llm_provider) ?? null;
  }, [options, form]);

  const visibleSections = useMemo(() => {
    return sectionLabels.filter(([key]) => Boolean(sections[key]?.trim()));
  }, [sections]);

  const reportFolders = useMemo(() => buildReportFolders(savedReports), [savedReports]);
  const activeReportFolder = useMemo(
    () => reportFolders.find((folder) => folder.key === selectedReportFolder) ?? null,
    [reportFolders, selectedReportFolder],
  );
  const universeGroups = useMemo(() => {
    return Object.entries(marketDataUniverses?.groups ?? {}).filter(([, tickers]) => tickers.length > 0);
  }, [marketDataUniverses]);
  const selectedUniverseTickers = useMemo(() => {
    return selectedUniverseGroup ? marketDataUniverses?.groups[selectedUniverseGroup] ?? [] : [];
  }, [marketDataUniverses, selectedUniverseGroup]);
  const selectedUniverseTickerValue = selectedUniverseTickers.includes(form?.ticker ?? "") ? form?.ticker ?? "" : "";

  function updateForm(update: Partial<AnalysisRequest>) {
    setForm((current) => (current ? { ...current, ...update } : current));
  }

  function changeProvider(providerId: string) {
    if (!options) return;
    const provider = options.providers.find((item) => item.id === providerId);
    if (!provider) return;
    updateForm({
      llm_provider: provider.id,
      quick_think_llm: firstRunnable(provider.models.quick),
      deep_think_llm: firstRunnable(provider.models.deep),
    });
  }

  function toggleAnalyst(analyst: AnalystKey) {
    if (!form) return;
    const exists = form.analysts.includes(analyst);
    const next = exists
      ? form.analysts.filter((item) => item !== analyst)
      : [...form.analysts, analyst];
    if (next.length > 0) {
      updateForm({ analysts: next });
    }
  }

  async function refreshMarketDataUniverses() {
    setMarketDataLoading(true);
    try {
      const payload = await getMarketDataUniverses();
      setMarketDataUniverses(payload);
      setSelectedUniverseGroup((current) => {
        if (current && payload.groups[current]?.length) return current;
        const firstGroup = Object.entries(payload.groups).find(([, tickers]) => tickers.length > 0);
        return firstGroup?.[0] ?? "";
      });
    } catch (err) {
      setMarketDataUniverses({
        status: "unavailable",
        base_url: "",
        groups: {},
        message: err instanceof Error ? err.message : String(err),
      });
      setSelectedUniverseGroup("");
    } finally {
      setMarketDataLoading(false);
    }
  }

  function changeUniverseGroup(group: string) {
    setSelectedUniverseGroup(group);
    const firstTicker = marketDataUniverses?.groups[group]?.[0];
    if (firstTicker) {
      updateForm({ ticker: firstTicker });
    }
  }

  async function refreshSavedReports() {
    setReportsLoading(true);
    setReportError(null);
    try {
      const reports = await listMarkdownReports();
      setSavedReports(reports);
      setSelectedReportFolder((current) => {
        if (!current) return current;
        return reports.some((report) => reportFolderKey(report) === current) ? current : null;
      });
      setSelectedReport((current) => {
        if (!current) return current;
        return reports.some((report) => report.id === current.id) ? current : null;
      });
    } catch (err) {
      setReportError(err instanceof Error ? err.message : String(err));
    } finally {
      setReportsLoading(false);
    }
  }

  async function loadSavedReport(reportId: string) {
    const loadId = reportLoadRef.current + 1;
    reportLoadRef.current = loadId;
    setReportError(null);
    try {
      const report = await getMarkdownReport(reportId);
      if (reportLoadRef.current === loadId) {
        setSelectedReport(report);
      }
    } catch (err) {
      if (reportLoadRef.current === loadId) {
        setReportError(err instanceof Error ? err.message : String(err));
      }
    }
  }

  function clearSelectedReport() {
    reportLoadRef.current += 1;
    setSelectedReport(null);
  }

  function applyReportNavigation(nav: ReportNavigationState) {
    navigationRef.current = nav;
    setReportsViewOpen(nav.view !== "analysis");

    if (nav.view === "folder" || nav.view === "report") {
      setSelectedReportFolder(nav.folderKey ?? null);
    } else {
      setSelectedReportFolder(null);
    }

    if (nav.view === "report" && nav.reportId) {
      void loadSavedReport(nav.reportId);
    } else {
      clearSelectedReport();
    }
  }

  function navigateReports(nav: Omit<ReportNavigationState, "depth">, mode: "push" | "replace" = "push") {
    const nextNavigation = { ...nav, depth: navigationDepth(nav.view) };
    navigationRef.current = nextNavigation;
    writeReportNavigationState(nextNavigation, mode);
    applyReportNavigation(nextNavigation);
  }

  function openReportsView() {
    navigateReports({ view: "reports" });
    void refreshSavedReports();
  }

  function openReportFolder(folder: ReportFolder) {
    navigateReports({ view: "folder", folderKey: folder.key });
  }

  function openSavedReport(report: MarkdownReportSummary) {
    navigateReports(
      { view: "report", folderKey: reportFolderKey(report), reportId: report.id },
      navigationRef.current.view === "report" ? "replace" : "push",
    );
  }

  function backToReportFolders() {
    const depth = navigationRef.current.depth;
    if (depth > 1) {
      window.history.go(1 - depth);
    } else {
      navigateReports({ view: "reports" }, "replace");
    }
  }

  function backToAnalysis() {
    const depth = navigationRef.current.depth;
    if (depth > 0) {
      window.history.go(-depth);
    } else {
      navigateReports({ view: "analysis" }, "replace");
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    setSubmitting(true);
    setError(null);
    setResult(null);
    setSections({});
    setLogs([]);
    setToolCalls([]);
    setAgentStatus({});
    setStats(emptyStats);
    eventSourceRef.current?.close();

    try {
      const created = await createAnalysis({ ...form, ticker: form.ticker.trim().toUpperCase() });
      setJobId(created.job_id);
      setStatus(created.status);
      connectEvents(created.job_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  function connectEvents(nextJobId: string) {
    const source = openEventSource(nextJobId);
    eventSourceRef.current = source;
    eventTypes.forEach((eventType) => {
      source.addEventListener(eventType, (raw) => {
        void handleJobEvent(parseJobEvent(raw as MessageEvent<string>), nextJobId, source);
      });
    });
    source.onerror = () => {
      setLogs((current) => [
        ...current,
        {
          seq: current.length + 1,
          kind: "System",
          content: "Event stream disconnected. The analysis may still be running.",
        },
      ]);
    };
  }

  async function handleJobEvent(event: JobEvent, nextJobId: string, source: EventSource) {
    if (event.type === "job_started") {
      setStatus("running");
    }
    if (event.type === "agent_status") {
      const agents = event.data.agents;
      if (agents && typeof agents === "object") {
        setAgentStatus(agents as Record<string, string>);
      }
    }
    if (event.type === "message") {
      setLogs((current) => [
        ...current.slice(-199),
        {
          seq: event.seq,
          kind: String(event.data.message_type ?? "Message"),
          content: String(event.data.content ?? ""),
        },
      ]);
    }
    if (event.type === "tool_call") {
      setToolCalls((current) => [
        ...current.slice(-49),
        {
          name: String(event.data.name ?? "tool"),
          args: event.data.args,
        },
      ]);
    }
    if (event.type === "report_section") {
      const key = String(event.data.key ?? "");
      const content = String(event.data.content ?? "");
      setSections((current) => ({ ...current, [key]: content }));
      setActiveSection(key);
    }
    if (event.type === "stats") {
      const nextStats = event.data.stats;
      if (nextStats && typeof nextStats === "object") {
        setStats(nextStats as RunStats);
      }
    }
    if (event.type === "completed") {
      setStatus("completed");
      source.close();
      const completed = await getAnalysisResult(nextJobId);
      setResult(completed);
      setStats(completed.stats);
      setSections(completed.sections);
      setActiveSection("portfolio");
      void refreshSavedReports();
    }
    if (event.type === "failed") {
      setStatus("failed");
      source.close();
      setError(String(event.data.error ?? "Analysis failed"));
    }
  }

  if (!options || !form) {
    return (
      <main className="shell">
        <div className="loading">Loading console configuration...</div>
      </main>
    );
  }

  const canStart = !submitting && status !== "running" && form.analysts.length > 0;

  if (reportsViewOpen) {
    return (
      <main className="shell">
        <section className="main-stage">
          <header className="topbar">
            <div>
              <span className="eyebrow">Markdown Archive</span>
              <h1>Saved MD Reports</h1>
              <p>Review existing markdown reports and download source files from the local report archive.</p>
            </div>
            <button className="ghost-button back-button" type="button" onClick={backToAnalysis}>
              <ArrowLeft size={16} />
              <span>Back to Analysis</span>
            </button>
          </header>

          <section className="panel saved-reports-panel report-library">
            <div className="panel-title reports-title">
              <div>
                {activeReportFolder ? <FileText size={18} /> : <Folder size={18} />}
                <h2>{activeReportFolder ? `${activeReportFolder.ticker} · ${activeReportFolder.trade_date}` : "Saved MD Reports"}</h2>
              </div>
              <div className="report-library-actions">
                {activeReportFolder && (
                  <button className="ghost-button" type="button" onClick={backToReportFolders}>
                    <ArrowLeft size={16} />
                    <span>Back to Folders</span>
                  </button>
                )}
                <button className="ghost-button" type="button" onClick={() => void refreshSavedReports()}>
                  {reportsLoading ? "Loading" : "Refresh"}
                </button>
              </div>
            </div>
            {reportError && <p className="report-error">{reportError}</p>}
            {!activeReportFolder ? (
              <div className="report-folder-list">
                {reportFolders.map((folder) => (
                  <button className="report-folder-row" key={folder.key} type="button" onClick={() => openReportFolder(folder)}>
                    <span className="folder-mark">
                      <Folder size={19} />
                    </span>
                    <span>
                      <strong>
                        {folder.ticker} · {folder.trade_date}
                      </strong>
                      <em>
                        {folder.reports.length.toLocaleString()} reports · {formatBytes(folder.size_bytes)} · latest{" "}
                        {new Date(folder.modified_at).toLocaleString()}
                      </em>
                    </span>
                  </button>
                ))}
                {reportFolders.length === 0 && <p className="muted">No saved report folders yet.</p>}
              </div>
            ) : (
              <div className="saved-reports-layout">
                <div className="saved-report-list">
                  {activeReportFolder.reports.map((report) => (
                    <div className={`saved-report-row ${selectedReport?.id === report.id ? "active" : ""}`} key={report.id}>
                      <button type="button" onClick={() => void openSavedReport(report)}>
                        <strong>{report.name}</strong>
                        <span>{report.relative_path}</span>
                      </button>
                      <a
                        className="report-row-download"
                        href={getSavedMarkdownReportDownloadUrl(report.id)}
                        download
                        aria-label={`Download ${report.name}`}
                      >
                        <Download size={15} />
                        <span>Download</span>
                      </a>
                    </div>
                  ))}
                  {activeReportFolder.reports.length === 0 && <p className="muted">No markdown reports in this folder.</p>}
                </div>

                <article className="saved-report-preview markdown-body">
                  {selectedReport ? (
                    <>
                      <div className="preview-meta">
                        <span>{formatBytes(selectedReport.size_bytes)}</span>
                        <span>{new Date(selectedReport.modified_at).toLocaleString()}</span>
                      </div>
                      <ReactMarkdown>{selectedReport.content}</ReactMarkdown>
                    </>
                  ) : (
                    <p className="muted">Click a markdown report to preview it here.</p>
                  )}
                </article>
              </div>
            )}
          </section>
        </section>
      </main>
    );
  }

  return (
    <main className="shell">
      <section className="main-stage" id="analysis">
        <header className="topbar">
          <div>
            <span className="eyebrow">Financial Intelligence Console</span>
            <h1>Analysis Control Room</h1>
            <p>Multi-agent research flow, tool telemetry, and final portfolio decision.</p>
          </div>
          <div className={`status-pill ${status}`}>
            <Radio size={16} />
            <span>{status}</span>
          </div>
        </header>

        {error && (
          <section className="alert">
            <AlertTriangle size={18} />
            <span>{error}</span>
          </section>
        )}

        <div className="layout">
          <form className="panel control-panel" onSubmit={handleSubmit}>
            <div className="panel-title">
              <Server size={18} />
              <h2>Analysis Setup</h2>
            </div>

            <label>
              Ticker
              <input
                value={form.ticker}
                onChange={(event) => updateForm({ ticker: event.target.value.toUpperCase() })}
                placeholder="SPY"
                maxLength={32}
              />
            </label>

            <div className="universe-selector">
              <div className="selector-header">
                <span>Market Data Lab</span>
                <button className="mini-button" type="button" onClick={() => void refreshMarketDataUniverses()}>
                  {marketDataLoading ? "Loading" : "Refresh"}
                </button>
              </div>
              {marketDataUniverses?.status === "unavailable" ? (
                <p className="selector-note">{marketDataUniverses.message ?? "Market Data Lab unavailable."}</p>
              ) : (
                <>
                  <label>
                    Universe Group
                    <select value={selectedUniverseGroup} onChange={(event) => changeUniverseGroup(event.target.value)}>
                      <option value="">Manual ticker</option>
                      {universeGroups.map(([group, tickers]) => (
                        <option key={group} value={group}>
                          {group} ({tickers.length})
                        </option>
                      ))}
                    </select>
                  </label>
                  {selectedUniverseTickers.length > 0 && (
                    <label>
                      Universe Ticker
                      <select
                        value={selectedUniverseTickerValue}
                        onChange={(event) => updateForm({ ticker: event.target.value })}
                      >
                        {!selectedUniverseTickerValue && <option value="">Choose ticker</option>}
                        {selectedUniverseTickers.map((ticker) => (
                          <option key={ticker} value={ticker}>
                            {ticker}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </>
              )}
            </div>

            <label>
              Analysis Date
              <input
                type="date"
                value={form.trade_date}
                onChange={(event) => updateForm({ trade_date: event.target.value })}
              />
            </label>

            <label>
              Asset Type
              <select
                value={form.asset_type}
                onChange={(event) => updateForm({ asset_type: event.target.value as AnalysisRequest["asset_type"] })}
              >
                {options.asset_types.map((assetType) => (
                  <option key={assetType} value={assetType}>
                    {assetType}
                  </option>
                ))}
              </select>
            </label>

            <fieldset>
              <legend>Analysts</legend>
              <div className="checks">
                {options.analysts.map((analyst) => (
                  <label className="check" key={analyst.id}>
                    <input
                      type="checkbox"
                      checked={form.analysts.includes(analyst.id)}
                      onChange={() => toggleAnalyst(analyst.id)}
                    />
                    <span>{analyst.label}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <label>
              Provider
              <select value={form.llm_provider} onChange={(event) => changeProvider(event.target.value)}>
                {options.providers.map((provider) => (
                  <option key={provider.id} value={provider.id}>
                    {provider.label}
                    {provider.requires_api_key && !provider.api_key_configured ? " (missing key)" : ""}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Quick Model
              <select
                value={form.quick_think_llm}
                onChange={(event) => updateForm({ quick_think_llm: event.target.value })}
              >
                {selectedProvider?.models.quick
                  .filter((model) => model.value !== "custom")
                  .map((model) => (
                    <option key={model.value} value={model.value}>
                      {model.label}
                    </option>
                  ))}
              </select>
            </label>

            <label>
              Deep Model
              <select
                value={form.deep_think_llm}
                onChange={(event) => updateForm({ deep_think_llm: event.target.value })}
              >
                {selectedProvider?.models.deep
                  .filter((model) => model.value !== "custom")
                  .map((model) => (
                    <option key={model.value} value={model.value}>
                      {model.label}
                    </option>
                  ))}
              </select>
            </label>

            <label>
              Research Depth
              <select
                value={form.research_depth}
                onChange={(event) => updateForm({ research_depth: Number(event.target.value) as 1 | 3 | 5 })}
              >
                {options.research_depths.map((depth) => (
                  <option key={depth.value} value={depth.value}>
                    {depth.label}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Output Language
              <select
                value={form.output_language}
                onChange={(event) => updateForm({ output_language: event.target.value })}
              >
                {options.languages.map((language) => (
                  <option key={language} value={language}>
                    {language}
                  </option>
                ))}
              </select>
            </label>

            <label className="check inline">
              <input
                type="checkbox"
                checked={form.checkpoint_enabled}
                onChange={(event) => updateForm({ checkpoint_enabled: event.target.checked })}
              />
              <span>Enable checkpoint resume</span>
            </label>

            <button className="primary" type="submit" disabled={!canStart}>
              <Play size={17} />
              <span>{submitting ? "Starting..." : "Run analysis"}</span>
            </button>
          </form>

          <section className="workspace">
            <div className="metrics-grid">
              <Metric label="LLM Calls" value={stats.llm_calls} />
              <Metric label="Tool Calls" value={stats.tool_calls} />
              <Metric label="Input Tokens" value={stats.tokens_in} />
              <Metric label="Output Tokens" value={stats.tokens_out} />
            </div>

            {result && (
              <section className="decision panel">
                <div className="panel-title core-title">
                  <BrainCircuit size={18} />
                  <h2>Core Mind Decision</h2>
                </div>
                <div className="decision-row">
                  <strong>{result.decision}</strong>
                  <div className="decision-actions">
                    {jobId && <span>Job {jobId.slice(0, 8)}</span>}
                    {jobId && result.markdown_report_path && (
                      <a className="report-download" href={getMarkdownReportUrl(jobId)} download>
                        <Download size={15} />
                        <span>Download MD</span>
                      </a>
                    )}
                  </div>
                </div>
                <ReactMarkdown>{result.final_trade_decision}</ReactMarkdown>
                {result.log_path && <p className="path-text">{result.log_path}</p>}
                {result.markdown_report_path && <p className="path-text">{result.markdown_report_path}</p>}
              </section>
            )}

            <section className="panel">
              <div className="panel-title">
                <GitBranch size={18} />
                <h2>Agent Pipeline</h2>
              </div>
              <div className="agent-grid">
                {Object.entries(agentStatus).map(([agent, agentState]) => (
                  <div className={`agent ${agentState}`} key={agent}>
                    <span>{agent}</span>
                    <strong>{agentState}</strong>
                  </div>
                ))}
                {Object.keys(agentStatus).length === 0 && <p className="muted">Start an analysis to see agent status.</p>}
              </div>
            </section>

            <section className="panel report-panel">
              <div className="panel-title">
                <BarChart3 size={18} />
                <h2>Data Flow Theater</h2>
              </div>
              <div className="tabs">
                {visibleSections.length === 0 ? (
                  <span className="muted">Reports will appear as agents finish.</span>
                ) : (
                  visibleSections.map(([key, label]) => (
                    <button
                      className={activeSection === key ? "tab active" : "tab"}
                      key={key}
                      type="button"
                      onClick={() => setActiveSection(key)}
                    >
                      {label}
                    </button>
                  ))
                )}
              </div>
              <article className="markdown-body">
                {sections[activeSection] ? (
                  <ReactMarkdown>{sections[activeSection]}</ReactMarkdown>
                ) : (
                  <p className="muted">No report section selected.</p>
                )}
              </article>
            </section>

            <div className="lower-grid">
              <section className="panel log-panel">
                <div className="panel-title">
                  <Database size={18} />
                  <h2>Event Log</h2>
                </div>
                <div className="scroll">
                  {logs.map((line) => (
                    <div className="log-line" key={`${line.seq}-${line.kind}`}>
                      <span>{line.kind}</span>
                      <p>{line.content}</p>
                    </div>
                  ))}
                  {logs.length === 0 && <p className="muted">No events yet.</p>}
                </div>
              </section>

              <section className="panel log-panel">
                <div className="panel-title">
                  <Cpu size={18} />
                  <h2>Tool Calls</h2>
                </div>
                <div className="scroll">
                  {toolCalls.map((toolCall, index) => (
                    <div className="tool-line" key={`${toolCall.name}-${index}`}>
                      <strong>{toolCall.name}</strong>
                      <code>{JSON.stringify(toolCall.args)}</code>
                    </div>
                  ))}
                  {toolCalls.length === 0 && <p className="muted">No tool calls yet.</p>}
                </div>
              </section>
            </div>

            <section className="panel report-entry-panel">
              <div className="panel-title">
                <FileText size={18} />
                <h2>Saved MD Reports</h2>
              </div>
              <button className="report-entry-link" type="button" onClick={openReportsView}>
                <span>Open saved markdown reports</span>
                <strong>{formatAnalysisCount(reportFolders.length)}</strong>
              </button>
            </section>
          </section>
        </div>
      </section>
    </main>
  );
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong>{value.toLocaleString()}</strong>
    </div>
  );
}
