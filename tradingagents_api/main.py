from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from collections.abc import Callable
from threading import Thread
from typing import Any
from uuid import UUID

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from tradingagents.graph.analyst_execution import ANALYST_NODE_SPECS
from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.llm_clients.api_key_env import get_api_key_env
from tradingagents.llm_clients.model_catalog import MODEL_OPTIONS
from tradingagents_api.job_store import JobEvent, JobStore
from tradingagents_api.market_data_lab import (
    MarketDataLabClient,
    MarketDataLabUnavailable,
    unavailable_screen,
    unavailable_universes,
)
from tradingagents_api.models import (
    AnalysisCreated,
    AnalysisRequest,
    AnalysisResultResponse,
    JobStatusResponse,
    MarkdownReportContentResponse,
    MarkdownReportListResponse,
    MarketDataScreenResponse,
    MarketDataUniverseResponse,
)
from tradingagents_api.report_registry import list_markdown_reports, read_markdown_report, resolve_report_path
from tradingagents_api.runner import WebAnalysisRunner
from tradingagents_api.ticker_preflight import (
    TickerPreflightNotFound,
    TickerPreflightUnavailable,
    validate_ticker_has_recent_market_data,
)


store = JobStore()
runner = WebAnalysisRunner(store)


def create_app(
    job_store: JobStore | None = None,
    job_runner: WebAnalysisRunner | None = None,
    ticker_preflight: Callable[[str], None] | None = None,
    market_data_client_factory: Callable[[], MarketDataLabClient] | None = None,
) -> FastAPI:
    active_store = job_store or store
    active_runner = job_runner or runner
    active_ticker_preflight = ticker_preflight or validate_ticker_has_recent_market_data
    active_market_data_client_factory = market_data_client_factory or MarketDataLabClient

    app = FastAPI(
        title="TradingAgents API",
        description="Low-coupling HTTP/SSE adapter for TradingAgents.",
        version="0.1.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/config/options")
    def config_options() -> dict[str, Any]:
        providers = []
        for provider, modes in MODEL_OPTIONS.items():
            key_env = get_api_key_env(provider)
            providers.append(
                {
                    "id": provider,
                    "label": provider,
                    "requires_api_key": key_env is not None,
                    "api_key_configured": bool(os.environ.get(key_env)) if key_env else True,
                    "models": {
                        "quick": [{"label": label, "value": value} for label, value in modes["quick"]],
                        "deep": [{"label": label, "value": value} for label, value in modes["deep"]],
                    },
                }
            )
        return {
            "analysts": [
                {
                    "id": key,
                    "label": spec.agent_node,
                    "report_key": spec.report_key,
                }
                for key, spec in ANALYST_NODE_SPECS.items()
            ],
            "providers": providers,
            "research_depths": [
                {"label": "Shallow", "value": 1},
                {"label": "Medium", "value": 3},
                {"label": "Deep", "value": 5},
            ],
            "languages": ["English", "Chinese", "Spanish", "French", "German", "Japanese", "Korean"],
            "asset_types": ["auto", "stock", "crypto"],
        }

    @app.get("/api/market-data/universes", response_model=MarketDataUniverseResponse)
    def market_data_universes() -> dict[str, Any]:
        client = active_market_data_client_factory()
        try:
            return client.get_universes()
        except MarketDataLabUnavailable as exc:
            return unavailable_universes(client.base_url, str(exc))

    @app.get("/api/market-data/screen", response_model=MarketDataScreenResponse)
    def market_data_screen(group: str | None = None) -> dict[str, Any]:
        client = active_market_data_client_factory()
        try:
            return client.get_screen(group=group)
        except MarketDataLabUnavailable as exc:
            return unavailable_screen(client.base_url, group, str(exc))

    @app.post("/api/analyses", response_model=AnalysisCreated, status_code=202)
    def create_analysis(request: AnalysisRequest) -> AnalysisCreated:
        key_env = get_api_key_env(request.llm_provider)
        if key_env and not os.environ.get(key_env):
            raise HTTPException(
                status_code=400,
                detail=f"API key is not configured for provider '{request.llm_provider}'.",
            )
        try:
            active_ticker_preflight(request.ticker)
        except TickerPreflightNotFound as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except TickerPreflightUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        job = active_store.create(request)
        thread = Thread(target=active_runner.run_job, args=(job.job_id,), daemon=True)
        thread.start()
        return AnalysisCreated(job_id=job.job_id, status=job.status)

    @app.get("/api/analyses/{job_id}", response_model=JobStatusResponse)
    def get_analysis(job_id: UUID) -> dict[str, Any]:
        job = active_store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="analysis job not found")
        return job.to_status_dict()

    @app.get("/api/analyses/{job_id}/result", response_model=AnalysisResultResponse)
    def get_result(job_id: UUID) -> dict[str, Any]:
        job = active_store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="analysis job not found")
        if job.status != "completed" or job.result is None:
            raise HTTPException(status_code=409, detail="analysis job is not completed")
        return {
            "job_id": job.job_id,
            "status": "completed",
            **job.result,
        }

    @app.get("/api/analyses/{job_id}/report.md")
    def download_markdown_report(job_id: UUID) -> FileResponse:
        job = active_store.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="analysis job not found")
        if job.status != "completed" or job.result is None:
            raise HTTPException(status_code=409, detail="analysis job is not completed")
        report_path = job.result.get("markdown_report_path")
        if not report_path:
            raise HTTPException(status_code=404, detail="markdown report is not available")
        path = Path(report_path)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="markdown report file not found")
        request = job.request
        filename = f"TradingAgents_{request.ticker}_{request.trade_date.isoformat()}_report.md"
        return FileResponse(path, media_type="text/markdown; charset=utf-8", filename=filename)

    @app.get("/api/reports", response_model=MarkdownReportListResponse)
    def list_reports() -> dict[str, Any]:
        return {"reports": list_markdown_reports(DEFAULT_CONFIG["results_dir"])}

    @app.get("/api/reports/{report_id}", response_model=MarkdownReportContentResponse)
    def get_report(report_id: str) -> dict[str, Any]:
        try:
            return read_markdown_report(DEFAULT_CONFIG["results_dir"], report_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="markdown report not found") from None
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid report id") from None

    @app.get("/api/reports/{report_id}/download")
    def download_report(report_id: str) -> FileResponse:
        base_dir = Path(DEFAULT_CONFIG["results_dir"]).expanduser().resolve()
        try:
            path = resolve_report_path(base_dir, report_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="markdown report not found") from None
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid report id") from None
        return FileResponse(path, media_type="text/markdown; charset=utf-8", filename=path.name)

    @app.get("/api/analyses/{job_id}/events")
    async def stream_events(job_id: UUID) -> StreamingResponse:
        if active_store.get(job_id) is None:
            raise HTTPException(status_code=404, detail="analysis job not found")
        return StreamingResponse(
            _event_stream(active_store, job_id),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


async def _event_stream(job_store: JobStore, job_id: UUID):
    seq = 0
    while True:
        events = job_store.events_after(job_id, seq)
        for event in events:
            seq = event.seq
            yield _format_sse(event)

        job = job_store.get(job_id)
        if job is None:
            yield "event: failed\ndata: {\"error\": \"analysis job not found\"}\n\n"
            break
        if job.status in ("completed", "failed") and not events:
            break
        await asyncio.sleep(0.3)


def _format_sse(event: JobEvent) -> str:
    payload = json.dumps(event.to_dict(), ensure_ascii=False)
    return f"id: {event.seq}\nevent: {event.type}\ndata: {payload}\n\n"


app = create_app()


def run() -> None:
    uvicorn.run(
        "tradingagents_api.main:app",
        host=os.environ.get("TRADINGAGENTS_API_HOST", "127.0.0.1"),
        port=int(os.environ.get("TRADINGAGENTS_API_PORT", "8000")),
        reload=os.environ.get("TRADINGAGENTS_API_RELOAD", "").lower() in {"1", "true", "yes"},
    )


if __name__ == "__main__":
    run()
