from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from tradingagents_api.models import AnalysisRequest


def valid_payload():
    return {
        "ticker": "spy",
        "trade_date": date.today().isoformat(),
        "asset_type": "auto",
        "analysts": ["market", "news"],
        "llm_provider": "ollama",
        "quick_think_llm": "qwen3:latest",
        "deep_think_llm": "qwen3:latest",
        "research_depth": 1,
        "output_language": "English",
        "checkpoint_enabled": False,
    }


def test_analysis_request_normalizes_ticker():
    request = AnalysisRequest.model_validate(valid_payload())
    assert request.ticker == "SPY"


def test_analysis_request_rejects_invalid_ticker():
    payload = valid_payload()
    payload["ticker"] = "../SPY"
    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(payload)


def test_analysis_request_rejects_future_date():
    payload = valid_payload()
    payload["trade_date"] = (date.today() + timedelta(days=1)).isoformat()
    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(payload)


def test_analysis_request_rejects_empty_analysts():
    payload = valid_payload()
    payload["analysts"] = []
    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(payload)


def test_analysis_request_rejects_unknown_provider():
    payload = valid_payload()
    payload["llm_provider"] = "unknown-provider"
    with pytest.raises(ValidationError):
        AnalysisRequest.model_validate(payload)

