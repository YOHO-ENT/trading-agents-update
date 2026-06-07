from __future__ import annotations

import asyncio
import json
import os
from threading import Thread
from typing import Any
from uuid import UUID

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from tradingagents.graph.analyst_execution import ANALYST_NODE_SPECS
from tradingagents.llm_clients.api_key_env import get_api_key_env
from tradingagents.llm_clients.model_catalog import MODEL_OPTIONS
from tradingagents_api.job_store import JobEvent, JobStore
from tradingagents_api.models import (
    AnalysisCreated,
    AnalysisRequest,
    AnalysisResultResponse,
    JobStatusResponse,
)
from tradingagents_api.runner import WebAnalysisRunner


store = JobStore()
runner = WebAnalysisRunner(store)


def create_app(job_store: JobStore | None = None, job_runner: WebAnalysisRunner | None = None) -> FastAPI:
    active_store = job_store or store
    active_runner = job_runner or runner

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

    @app.post("/api/analyses", response_model=AnalysisCreated, status_code=202)
    def create_analysis(request: AnalysisRequest) -> AnalysisCreated:
        key_env = get_api_key_env(request.llm_provider)
        if key_env and not os.environ.get(key_env):
            raise HTTPException(
                status_code=400,
                detail=f"API key is not configured for provider '{request.llm_provider}'.",
            )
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

