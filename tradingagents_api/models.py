from __future__ import annotations

from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tradingagents.graph.analyst_execution import ANALYST_NODE_SPECS
from tradingagents.llm_clients.model_catalog import MODEL_OPTIONS


AnalystKey = Literal["market", "social", "news", "fundamentals"]
AssetType = Literal["auto", "stock", "crypto"]
JobStatus = Literal["queued", "running", "completed", "failed"]


class AnalysisRequest(BaseModel):
    """Request body for a web-triggered TradingAgents analysis."""

    model_config = ConfigDict(extra="forbid")

    ticker: str = Field(min_length=1, max_length=32)
    trade_date: date
    asset_type: AssetType = "auto"
    analysts: list[AnalystKey] = Field(min_length=1)
    llm_provider: str = Field(min_length=1)
    quick_think_llm: str = Field(min_length=1)
    deep_think_llm: str = Field(min_length=1)
    research_depth: Literal[1, 3, 5] = 1
    output_language: str = Field(default="English", min_length=1, max_length=64)
    checkpoint_enabled: bool = False

    @field_validator("ticker")
    @classmethod
    def validate_ticker(cls, value: str) -> str:
        ticker = value.strip().upper()
        if not ticker:
            raise ValueError("ticker is required")
        if not all(ch.isalnum() or ch in "._-^" for ch in ticker):
            raise ValueError("ticker may only contain letters, numbers, dot, underscore, dash, and caret")
        return ticker

    @field_validator("trade_date")
    @classmethod
    def validate_trade_date(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("trade_date cannot be in the future")
        return value

    @field_validator("llm_provider")
    @classmethod
    def validate_provider(cls, value: str) -> str:
        provider = value.strip().lower()
        if provider not in MODEL_OPTIONS:
            raise ValueError(f"unsupported llm_provider: {provider}")
        return provider

    @field_validator("analysts")
    @classmethod
    def validate_analysts(cls, value: list[AnalystKey]) -> list[AnalystKey]:
        seen: set[str] = set()
        analysts: list[AnalystKey] = []
        for analyst in value:
            if analyst not in ANALYST_NODE_SPECS:
                raise ValueError(f"unsupported analyst: {analyst}")
            if analyst not in seen:
                seen.add(analyst)
                analysts.append(analyst)
        if not analysts:
            raise ValueError("at least one analyst must be selected")
        return analysts

    @model_validator(mode="after")
    def validate_models_for_provider(self) -> "AnalysisRequest":
        provider_options = MODEL_OPTIONS[self.llm_provider]
        known_quick = {model for _, model in provider_options["quick"]}
        known_deep = {model for _, model in provider_options["deep"]}
        # Catalogs intentionally include "custom"; the API accepts any non-empty
        # model id so users can still type provider-specific custom models.
        if self.quick_think_llm == "custom" or self.deep_think_llm == "custom":
            raise ValueError("custom placeholder is not a runnable model id")
        if self.quick_think_llm not in known_quick and not self.quick_think_llm.strip():
            raise ValueError("quick_think_llm is required")
        if self.deep_think_llm not in known_deep and not self.deep_think_llm.strip():
            raise ValueError("deep_think_llm is required")
        return self


class AnalysisCreated(BaseModel):
    job_id: UUID
    status: JobStatus


class JobEventPayload(BaseModel):
    seq: int
    type: str
    created_at: str
    data: dict[str, Any]


class JobStatusResponse(BaseModel):
    job_id: UUID
    status: JobStatus
    request: dict[str, Any]
    stats: dict[str, int]
    error: str | None = None
    created_at: str
    updated_at: str


class AnalysisResultResponse(BaseModel):
    job_id: UUID
    status: Literal["completed"]
    decision: str
    final_trade_decision: str
    sections: dict[str, str]
    stats: dict[str, int]
    log_path: str | None = None
    markdown_report_path: str | None = None


class MarkdownReportSummary(BaseModel):
    id: str
    ticker: str
    trade_date: str
    name: str
    relative_path: str
    modified_at: str
    size_bytes: int


class MarkdownReportListResponse(BaseModel):
    reports: list[MarkdownReportSummary]


class MarkdownReportContentResponse(MarkdownReportSummary):
    content: str


class MarketDataUniverseResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    base_url: str
    groups: dict[str, list[str]] = Field(default_factory=dict)
    editable: bool | None = None
    message: str | None = None


class MarketDataScreenResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    base_url: str
    group: str | None = None
    items: list[dict[str, Any]] = Field(default_factory=list)
    message: str | None = None
