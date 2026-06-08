from __future__ import annotations

from typing import Any

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError


class TickerPreflightNotFound(ValueError):
    """Ticker has no usable recent market data."""


class TickerPreflightUnavailable(RuntimeError):
    """Ticker validation data source is temporarily unavailable."""


def validate_ticker_has_recent_market_data(ticker: str) -> None:
    """Raise when a ticker has no recent OHLCV data.

    This is intentionally a lightweight availability check. It confirms that
    the symbol has recent close prices before the expensive agent/LLM run starts.
    """

    try:
        data = yf.Ticker(ticker).history(period="1mo")
    except YFRateLimitError as exc:
        raise TickerPreflightUnavailable(
            "Ticker preflight is temporarily unavailable due to Yahoo Finance rate limiting. Please try again later."
        ) from exc
    except Exception as exc:
        raise TickerPreflightUnavailable(
            f"Ticker preflight could not check market data for '{ticker}'. Please try again later."
        ) from exc

    if not _has_recent_close_data(data):
        raise TickerPreflightNotFound(f"Ticker '{ticker}' was not found or has no recent market data.")


def _has_recent_close_data(data: Any) -> bool:
    if not isinstance(data, pd.DataFrame) or data.empty or "Close" not in data.columns:
        return False
    return not data["Close"].dropna().empty
