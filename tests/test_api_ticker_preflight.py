import pandas as pd
import pytest
from yfinance.exceptions import YFRateLimitError

from tradingagents_api.ticker_preflight import (
    TickerPreflightNotFound,
    TickerPreflightUnavailable,
    validate_ticker_has_recent_market_data,
)


def patch_history(monkeypatch, result_or_error):
    class FakeTicker:
        def history(self, period: str):
            assert period == "1mo"
            if isinstance(result_or_error, Exception):
                raise result_or_error
            return result_or_error

    monkeypatch.setattr("tradingagents_api.ticker_preflight.yf.Ticker", lambda _ticker: FakeTicker())


def test_ticker_preflight_accepts_recent_close_data(monkeypatch):
    patch_history(monkeypatch, pd.DataFrame({"Close": [101.25]}))

    validate_ticker_has_recent_market_data("SPY")


def test_ticker_preflight_rejects_empty_history(monkeypatch):
    patch_history(monkeypatch, pd.DataFrame())

    with pytest.raises(TickerPreflightNotFound, match="SPY"):
        validate_ticker_has_recent_market_data("SPY")


def test_ticker_preflight_rejects_history_without_close(monkeypatch):
    patch_history(monkeypatch, pd.DataFrame({"Open": [100.0]}))

    with pytest.raises(TickerPreflightNotFound, match="SPY"):
        validate_ticker_has_recent_market_data("SPY")


def test_ticker_preflight_rejects_history_with_empty_close(monkeypatch):
    patch_history(monkeypatch, pd.DataFrame({"Close": [None, float("nan")]}))

    with pytest.raises(TickerPreflightNotFound, match="SPY"):
        validate_ticker_has_recent_market_data("SPY")


def test_ticker_preflight_marks_rate_limit_as_unavailable(monkeypatch):
    patch_history(monkeypatch, YFRateLimitError())

    with pytest.raises(TickerPreflightUnavailable, match="rate limiting"):
        validate_ticker_has_recent_market_data("SPY")


def test_ticker_preflight_marks_network_errors_as_unavailable(monkeypatch):
    patch_history(monkeypatch, RuntimeError("network down"))

    with pytest.raises(TickerPreflightUnavailable, match="could not check market data"):
        validate_ticker_has_recent_market_data("SPY")
