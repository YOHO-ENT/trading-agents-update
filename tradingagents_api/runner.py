from __future__ import annotations

import traceback
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from tradingagents.agents.utils.rating import parse_rating
from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.graph.analyst_execution import ANALYST_NODE_SPECS
from tradingagents.graph.checkpointer import clear_checkpoint, get_checkpointer, thread_id
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents_api.callbacks import StatsCallbackHandler
from tradingagents_api.job_store import JobStore
from tradingagents_api.models import AnalysisRequest
from tradingagents_api.report_export import save_markdown_report


ANALYST_ORDER = ["market", "social", "news", "fundamentals"]
CRYPTO_SUFFIXES = ("-USD", "-USDT", "-USDC", "-BTC", "-ETH")

FIXED_AGENT_NAMES = (
    "Bull Researcher",
    "Bear Researcher",
    "Research Manager",
    "Trader",
    "Aggressive Analyst",
    "Conservative Analyst",
    "Neutral Analyst",
    "Portfolio Manager",
)


def detect_asset_type(ticker: str) -> str:
    return "crypto" if ticker.upper().endswith(CRYPTO_SUFFIXES) else "stock"


def extract_content_string(content: Any) -> str | None:
    if content is None or content == "":
        return None
    if isinstance(content, str):
        text = content.strip()
        return text or None
    if isinstance(content, dict):
        text = content.get("text")
        return text.strip() if isinstance(text, str) and text.strip() else None
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict) and item.get("type") == "text":
                text = item.get("text", "")
                if isinstance(text, str) and text.strip():
                    parts.append(text.strip())
        return " ".join(parts) if parts else None
    text = str(content).strip()
    return text or None


def classify_message(message: Any) -> tuple[str, str | None]:
    content = extract_content_string(getattr(message, "content", None))
    if isinstance(message, HumanMessage):
        if content == "Continue":
            return "Control", content
        return "User", content
    if isinstance(message, ToolMessage):
        return "Data", content
    if isinstance(message, AIMessage):
        return "Agent", content
    return "System", content


def json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return str(value)


def build_sections(final_state: dict[str, Any]) -> dict[str, str]:
    investment = final_state.get("investment_debate_state") or {}
    risk = final_state.get("risk_debate_state") or {}
    return {
        "market": final_state.get("market_report") or "",
        "sentiment": final_state.get("sentiment_report") or "",
        "news": final_state.get("news_report") or "",
        "fundamentals": final_state.get("fundamentals_report") or "",
        "research_bull": investment.get("bull_history") or "",
        "research_bear": investment.get("bear_history") or "",
        "research_manager": investment.get("judge_decision") or final_state.get("investment_plan") or "",
        "trader": final_state.get("trader_investment_plan") or "",
        "risk_aggressive": risk.get("aggressive_history") or "",
        "risk_conservative": risk.get("conservative_history") or "",
        "risk_neutral": risk.get("neutral_history") or "",
        "portfolio": risk.get("judge_decision") or final_state.get("final_trade_decision") or "",
    }


class WebAnalysisRunner:
    """Run TradingAgentsGraph and translate graph chunks into web events."""

    def __init__(self, store: JobStore) -> None:
        self.store = store

    def run_job(self, job_id: UUID) -> None:
        job = self.store.require(job_id)
        request = job.request
        try:
            self.store.set_status(job_id, "running")
            self.store.append_event(
                job_id,
                "job_started",
                {
                    "job_id": str(job_id),
                    "ticker": request.ticker,
                    "trade_date": request.trade_date.isoformat(),
                },
            )
            self._run_graph(job_id, request)
        except Exception as exc:  # pragma: no cover - exercised via API smoke tests
            message = f"{type(exc).__name__}: {exc}"
            self.store.set_status(job_id, "failed", error=message)
            self.store.append_event(
                job_id,
                "failed",
                {
                    "error": message,
                    "traceback": traceback.format_exc(limit=8),
                },
            )

    def _run_graph(self, job_id: UUID, request: AnalysisRequest) -> None:
        asset_type = detect_asset_type(request.ticker) if request.asset_type == "auto" else request.asset_type
        selected_analysts = self._selected_analysts(request, asset_type)
        config = self._build_config(request)
        stats_handler = StatsCallbackHandler()

        graph = TradingAgentsGraph(
            selected_analysts=selected_analysts,
            config=config,
            debug=False,
            callbacks=[stats_handler],
        )

        checkpointer_ctx = None
        try:
            graph.ticker = request.ticker
            graph._resolve_pending_entries(request.ticker)

            if config.get("checkpoint_enabled"):
                checkpointer_ctx = get_checkpointer(config["data_cache_dir"], request.ticker)
                saver = checkpointer_ctx.__enter__()
                graph.graph = graph.workflow.compile(checkpointer=saver)

            past_context = graph.memory_log.get_past_context(request.ticker)
            init_state = graph.propagator.create_initial_state(
                request.ticker,
                request.trade_date.isoformat(),
                asset_type=asset_type,
                past_context=past_context,
            )
            args = graph.propagator.get_graph_args(callbacks=[stats_handler])
            if config.get("checkpoint_enabled"):
                args.setdefault("config", {}).setdefault("configurable", {})["thread_id"] = thread_id(
                    request.ticker,
                    request.trade_date.isoformat(),
                )

            run_state = _WebRunState(self.store, job_id, selected_analysts)
            run_state.emit_initial(asset_type)

            trace: list[dict[str, Any]] = []
            for chunk in graph.graph.stream(init_state, **args):
                trace.append(chunk)
                run_state.consume_chunk(chunk, stats_handler.get_stats())

            final_state: dict[str, Any] = {}
            for chunk in trace:
                final_state.update(chunk)

            graph.curr_state = final_state
            graph._log_state(request.trade_date.isoformat(), final_state)
            final_decision = final_state["final_trade_decision"]
            graph.memory_log.store_decision(
                ticker=request.ticker,
                trade_date=request.trade_date.isoformat(),
                final_trade_decision=final_decision,
            )
            if config.get("checkpoint_enabled"):
                clear_checkpoint(config["data_cache_dir"], request.ticker, request.trade_date.isoformat())

            decision = graph.process_signal(final_decision)
            markdown_report_path = save_markdown_report(
                final_state,
                request.ticker,
                request.trade_date.isoformat(),
                config["results_dir"],
            )
            result = {
                "decision": decision,
                "final_trade_decision": final_decision,
                "sections": build_sections(final_state),
                "stats": stats_handler.get_stats(),
                "log_path": str(
                    Path(config["results_dir"])
                    / request.ticker
                    / "TradingAgentsStrategy_logs"
                    / f"full_states_log_{request.trade_date.isoformat()}.json"
                ),
                "markdown_report_path": str(markdown_report_path),
            }
            self.store.update_stats(job_id, stats_handler.get_stats())
            self.store.set_result(job_id, result)
            self.store.set_status(job_id, "completed")
            run_state.emit_all_completed()
            self.store.append_event(
                job_id,
                "completed",
                {
                    "decision": decision,
                    "rating": parse_rating(final_decision),
                    "log_path": result["log_path"],
                    "markdown_report_path": result["markdown_report_path"],
                },
            )
        finally:
            if checkpointer_ctx is not None:
                checkpointer_ctx.__exit__(None, None, None)

    def _build_config(self, request: AnalysisRequest) -> dict[str, Any]:
        config = DEFAULT_CONFIG.copy()
        config.update(
            {
                "llm_provider": request.llm_provider,
                "quick_think_llm": request.quick_think_llm,
                "deep_think_llm": request.deep_think_llm,
                "max_debate_rounds": request.research_depth,
                "max_risk_discuss_rounds": request.research_depth,
                "output_language": request.output_language,
                "checkpoint_enabled": request.checkpoint_enabled,
            }
        )
        return config

    def _selected_analysts(self, request: AnalysisRequest, asset_type: str) -> list[str]:
        analysts = [analyst for analyst in ANALYST_ORDER if analyst in request.analysts]
        if asset_type == "crypto":
            analysts = [analyst for analyst in analysts if analyst != "fundamentals"]
        if not analysts:
            raise ValueError("at least one non-fundamentals analyst is required for crypto assets")
        return analysts


class _WebRunState:
    def __init__(self, store: JobStore, job_id: UUID, selected_analysts: list[str]) -> None:
        self.store = store
        self.job_id = job_id
        self.selected_analysts = selected_analysts
        self.processed_message_ids: set[str] = set()
        self.agent_status: dict[str, str] = {}
        self.report_sections: dict[str, str] = {}

        for analyst in selected_analysts:
            self.agent_status[ANALYST_NODE_SPECS[analyst].agent_node] = "pending"
        for agent in FIXED_AGENT_NAMES:
            self.agent_status[agent] = "pending"

    def emit_initial(self, asset_type: str) -> None:
        self.store.append_event(
            self.job_id,
            "agent_status",
            {
                "asset_type": asset_type,
                "agents": dict(self.agent_status),
            },
        )
        first = ANALYST_NODE_SPECS[self.selected_analysts[0]].agent_node
        self._set_agent(first, "in_progress")

    def consume_chunk(self, chunk: dict[str, Any], stats: dict[str, int]) -> None:
        self._consume_messages(chunk)
        self._consume_analyst_reports(chunk)
        self._consume_investment_debate(chunk)
        self._consume_trader(chunk)
        self._consume_risk_debate(chunk)
        self.store.update_stats(self.job_id, stats)
        self.store.append_event(self.job_id, "stats", {"stats": stats})

    def emit_all_completed(self) -> None:
        changed = False
        for agent in list(self.agent_status):
            if self.agent_status[agent] != "completed":
                self.agent_status[agent] = "completed"
                changed = True
        if changed:
            self.store.append_event(
                self.job_id,
                "agent_status",
                {"agents": dict(self.agent_status)},
            )

    def _consume_messages(self, chunk: dict[str, Any]) -> None:
        for message in chunk.get("messages", []):
            message_id = getattr(message, "id", None)
            if message_id is not None:
                if message_id in self.processed_message_ids:
                    continue
                self.processed_message_ids.add(message_id)

            message_type, content = classify_message(message)
            if content:
                self.store.append_event(
                    self.job_id,
                    "message",
                    {
                        "message_type": message_type,
                        "content": content,
                    },
                )

            for tool_call in getattr(message, "tool_calls", []) or []:
                if isinstance(tool_call, dict):
                    name = tool_call.get("name", "tool")
                    args = tool_call.get("args", {})
                else:
                    name = getattr(tool_call, "name", "tool")
                    args = getattr(tool_call, "args", {})
                self.store.append_event(
                    self.job_id,
                    "tool_call",
                    {
                        "name": str(name),
                        "args": json_safe(args),
                    },
                )

    def _consume_analyst_reports(self, chunk: dict[str, Any]) -> None:
        active_found = False
        for analyst in ANALYST_ORDER:
            if analyst not in self.selected_analysts:
                continue
            spec = ANALYST_NODE_SPECS[analyst]
            report = chunk.get(spec.report_key)
            if report:
                self._emit_report(spec.report_key, report)

            if self.report_sections.get(spec.report_key):
                self._set_agent(spec.agent_node, "completed")
            elif not active_found:
                self._set_agent(spec.agent_node, "in_progress")
                active_found = True
            else:
                self._set_agent(spec.agent_node, "pending")

        if not active_found and self.selected_analysts:
            self._set_agent("Bull Researcher", "in_progress")

    def _consume_investment_debate(self, chunk: dict[str, Any]) -> None:
        debate = chunk.get("investment_debate_state") or {}
        bull = (debate.get("bull_history") or "").strip()
        bear = (debate.get("bear_history") or "").strip()
        judge = (debate.get("judge_decision") or "").strip()
        if bull:
            self._set_agent("Bull Researcher", "completed")
            self._set_agent("Bear Researcher", "in_progress")
            self._emit_report("research_bull", bull)
        if bear:
            self._set_agent("Bear Researcher", "completed")
            self._set_agent("Research Manager", "in_progress")
            self._emit_report("research_bear", bear)
        if judge:
            self._set_agent("Research Manager", "completed")
            self._set_agent("Trader", "in_progress")
            self._emit_report("research_manager", judge)

    def _consume_trader(self, chunk: dict[str, Any]) -> None:
        trader_plan = chunk.get("trader_investment_plan")
        if trader_plan:
            self._emit_report("trader", trader_plan)
            self._set_agent("Trader", "completed")
            self._set_agent("Aggressive Analyst", "in_progress")

    def _consume_risk_debate(self, chunk: dict[str, Any]) -> None:
        risk = chunk.get("risk_debate_state") or {}
        aggressive = (risk.get("aggressive_history") or "").strip()
        conservative = (risk.get("conservative_history") or "").strip()
        neutral = (risk.get("neutral_history") or "").strip()
        judge = (risk.get("judge_decision") or "").strip()
        if aggressive:
            self._emit_report("risk_aggressive", aggressive)
            self._set_agent("Aggressive Analyst", "completed")
            self._set_agent("Conservative Analyst", "in_progress")
        if conservative:
            self._emit_report("risk_conservative", conservative)
            self._set_agent("Conservative Analyst", "completed")
            self._set_agent("Neutral Analyst", "in_progress")
        if neutral:
            self._emit_report("risk_neutral", neutral)
            self._set_agent("Neutral Analyst", "completed")
            self._set_agent("Portfolio Manager", "in_progress")
        if judge:
            self._emit_report("portfolio", judge)
            self._set_agent("Aggressive Analyst", "completed")
            self._set_agent("Conservative Analyst", "completed")
            self._set_agent("Neutral Analyst", "completed")
            self._set_agent("Portfolio Manager", "completed")

    def _emit_report(self, key: str, content: str) -> None:
        if self.report_sections.get(key) == content:
            return
        self.report_sections[key] = content
        self.store.append_event(
            self.job_id,
            "report_section",
            {
                "key": key,
                "content": content,
            },
        )

    def _set_agent(self, agent: str, status: str) -> None:
        if self.agent_status.get(agent) == status:
            return
        self.agent_status[agent] = status
        self.store.append_event(
            self.job_id,
            "agent_status",
            {
                "agent": agent,
                "status": status,
                "agents": dict(self.agent_status),
            },
        )
