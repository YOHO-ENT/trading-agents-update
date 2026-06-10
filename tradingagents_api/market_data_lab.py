from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


DEFAULT_MARKET_DATA_LAB_BASE_URL = "http://127.0.0.1:8010"


class MarketDataLabUnavailable(RuntimeError):
    """Raised when Market Data Lab cannot serve ticker-selection data."""


class MarketDataLabClient:
    def __init__(self, base_url: str | None = None, timeout: float | None = None) -> None:
        self.base_url = (base_url or os.environ.get("MARKET_DATA_LAB_BASE_URL") or DEFAULT_MARKET_DATA_LAB_BASE_URL).rstrip("/")
        self.timeout = timeout if timeout is not None else float(os.environ.get("MARKET_DATA_LAB_TIMEOUT_SECONDS", "5"))

    def get_universes(self) -> dict[str, Any]:
        payload = self._get_json("/universes")
        groups = payload.get("groups") if isinstance(payload, dict) else None
        if not isinstance(groups, dict):
            raise MarketDataLabUnavailable("Market Data Lab /universes response is missing groups")
        return {
            "status": "ok",
            "base_url": self.base_url,
            "groups": _normalize_groups(groups),
            "editable": payload.get("editable") if isinstance(payload.get("editable"), bool) else None,
            "message": None,
        }

    def get_screen(self, *, group: str | None = None) -> dict[str, Any]:
        query = f"?{urllib.parse.urlencode({'group': group})}" if group else ""
        payload = self._get_json(f"/screen{query}")
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise MarketDataLabUnavailable("Market Data Lab /screen response is missing items")
        return {
            "status": "ok",
            "base_url": self.base_url,
            "group": group,
            "items": [item for item in items if isinstance(item, dict)],
            "message": None,
        }

    def _get_json(self, path: str) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            headers={
                "Accept": "application/json",
                "User-Agent": "tradingagents/market-data-lab-selector",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                charset = response.headers.get_content_charset("utf-8")
                body = response.read().decode(charset)
        except urllib.error.HTTPError as exc:
            raise MarketDataLabUnavailable(f"Market Data Lab returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            raise MarketDataLabUnavailable(f"Market Data Lab is unavailable: {exc}") from None
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            raise MarketDataLabUnavailable(f"Market Data Lab returned invalid JSON: {exc}") from None
        if not isinstance(payload, dict):
            raise MarketDataLabUnavailable("Market Data Lab response must be a JSON object")
        return payload


def unavailable_universes(base_url: str, message: str) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "base_url": base_url,
        "groups": {},
        "editable": None,
        "message": message,
    }


def unavailable_screen(base_url: str, group: str | None, message: str) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "base_url": base_url,
        "group": group,
        "items": [],
        "message": message,
    }


def _normalize_groups(groups: dict[str, Any]) -> dict[str, list[str]]:
    normalized: dict[str, list[str]] = {}
    for key, value in groups.items():
        try:
            tickers = list(value)
        except TypeError:
            tickers = []
        normalized[str(key)] = [str(ticker).strip().upper() for ticker in tickers if str(ticker).strip()]
    return normalized
