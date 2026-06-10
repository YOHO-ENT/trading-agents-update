from datetime import date
from uuid import UUID

from fastapi.testclient import TestClient

import tradingagents_api.main as api_main
from tradingagents_api.job_store import JobStore
from tradingagents_api.main import create_app
from tradingagents_api.ticker_preflight import TickerPreflightNotFound, TickerPreflightUnavailable


class FakeRunner:
    def __init__(self, store: JobStore, report_path: str | None = None) -> None:
        self.store = store
        self.report_path = report_path
        self.calls = 0

    def run_job(self, job_id: UUID) -> None:
        self.calls += 1
        self.store.set_status(job_id, "running")
        self.store.append_event(job_id, "job_started", {"ticker": "SPY"})
        self.store.append_event(
            job_id,
            "report_section",
            {"key": "market", "content": "Market report"},
        )
        self.store.update_stats(job_id, {"llm_calls": 1, "tool_calls": 1, "tokens_in": 10, "tokens_out": 20})
        self.store.set_result(
            job_id,
            {
                "decision": "Hold",
                "final_trade_decision": "**Rating**: Hold",
                "sections": {"market": "Market report", "portfolio": "**Rating**: Hold"},
                "stats": {"llm_calls": 1, "tool_calls": 1, "tokens_in": 10, "tokens_out": 20},
                "log_path": None,
                "markdown_report_path": self.report_path,
            },
        )
        self.store.set_status(job_id, "completed")
        self.store.append_event(job_id, "completed", {"decision": "Hold"})


def payload():
    return {
        "ticker": "SPY",
        "trade_date": date.today().isoformat(),
        "asset_type": "auto",
        "analysts": ["market"],
        "llm_provider": "ollama",
        "quick_think_llm": "qwen3:latest",
        "deep_think_llm": "qwen3:latest",
        "research_depth": 1,
        "output_language": "English",
        "checkpoint_enabled": False,
    }


def allow_preflight(_ticker: str) -> None:
    return None


class FakeMarketDataClient:
    base_url = "http://market-data.test"

    def __init__(self, *, fail: bool = False, empty: bool = False) -> None:
        self.fail = fail
        self.empty = empty

    def get_universes(self):
        if self.fail:
            from tradingagents_api.market_data_lab import MarketDataLabUnavailable

            raise MarketDataLabUnavailable("market data down")
        return {
            "status": "ok",
            "base_url": self.base_url,
            "groups": {} if self.empty else {"core": ["SPY", "NVDA"], "hk": ["0700.HK"]},
            "editable": True,
            "message": None,
        }

    def get_screen(self, *, group=None):
        if self.fail:
            from tradingagents_api.market_data_lab import MarketDataLabUnavailable

            raise MarketDataLabUnavailable("market data down")
        return {
            "status": "ok",
            "base_url": self.base_url,
            "group": group,
            "items": [] if self.empty else [{"ticker": "NVDA", "trend_score": 82}],
            "message": None,
        }


def test_api_creates_job_and_returns_result():
    store = JobStore()
    client = TestClient(create_app(store, FakeRunner(store), ticker_preflight=allow_preflight))

    created = client.post("/api/analyses", json=payload())
    assert created.status_code == 202
    job_id = created.json()["job_id"]

    status = client.get(f"/api/analyses/{job_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "completed"

    result = client.get(f"/api/analyses/{job_id}/result")
    assert result.status_code == 200
    assert result.json()["decision"] == "Hold"
    assert result.json()["sections"]["market"] == "Market report"


def test_api_streams_sse_events():
    store = JobStore()
    client = TestClient(create_app(store, FakeRunner(store), ticker_preflight=allow_preflight))
    job_id = client.post("/api/analyses", json=payload()).json()["job_id"]

    with client.stream("GET", f"/api/analyses/{job_id}/events") as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    assert "event: job_started" in body
    assert "event: report_section" in body
    assert "event: completed" in body


def test_api_downloads_markdown_report(tmp_path):
    report_path = tmp_path / "complete_report.md"
    report_path.write_text("# Trading Analysis Report: SPY\n\nHold.", encoding="utf-8")
    store = JobStore()
    client = TestClient(create_app(store, FakeRunner(store, str(report_path)), ticker_preflight=allow_preflight))
    job_id = client.post("/api/analyses", json=payload()).json()["job_id"]

    response = client.get(f"/api/analyses/{job_id}/report.md")

    assert response.status_code == 200
    assert response.text.startswith("# Trading Analysis Report: SPY")
    assert "TradingAgents_SPY_" in response.headers["content-disposition"]


def test_api_lists_views_and_downloads_saved_markdown_reports(tmp_path, monkeypatch):
    report_dir = tmp_path / "MUU" / "2026-06-07" / "reports"
    report_dir.mkdir(parents=True)
    report_path = report_dir / "complete_report.md"
    report_path.write_text("# MUU Report\n\nSaved report body.", encoding="utf-8")
    monkeypatch.setitem(api_main.DEFAULT_CONFIG, "results_dir", str(tmp_path))

    client = TestClient(create_app(JobStore(), FakeRunner(JobStore()), ticker_preflight=allow_preflight))

    listed = client.get("/api/reports")
    assert listed.status_code == 200
    reports = listed.json()["reports"]
    assert reports[0]["ticker"] == "MUU"
    assert reports[0]["trade_date"] == "2026-06-07"
    report_id = reports[0]["id"]

    viewed = client.get(f"/api/reports/{report_id}")
    assert viewed.status_code == 200
    assert viewed.json()["content"].startswith("# MUU Report")

    downloaded = client.get(f"/api/reports/{report_id}/download")
    assert downloaded.status_code == 200
    assert downloaded.text.startswith("# MUU Report")


def test_api_rejects_unknown_ticker_before_creating_job():
    store = JobStore()
    runner = FakeRunner(store)

    def reject_preflight(ticker: str) -> None:
        raise TickerPreflightNotFound(f"Ticker '{ticker}' was not found or has no recent market data.")

    client = TestClient(create_app(store, runner, ticker_preflight=reject_preflight))

    response = client.post("/api/analyses", json={**payload(), "ticker": "NOTREAL"})

    assert response.status_code == 400
    assert response.json()["detail"] == "Ticker 'NOTREAL' was not found or has no recent market data."
    assert runner.calls == 0
    assert store._jobs == {}


def test_api_returns_market_data_universes_for_ticker_selection():
    client = TestClient(
        create_app(
            JobStore(),
            FakeRunner(JobStore()),
            ticker_preflight=allow_preflight,
            market_data_client_factory=FakeMarketDataClient,
        )
    )

    response = client.get("/api/market-data/universes")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["groups"]["core"] == ["SPY", "NVDA"]


def test_api_keeps_manual_ticker_available_when_market_data_unavailable():
    client = TestClient(
        create_app(
            JobStore(),
            FakeRunner(JobStore()),
            ticker_preflight=allow_preflight,
            market_data_client_factory=lambda: FakeMarketDataClient(fail=True),
        )
    )

    response = client.get("/api/market-data/universes")

    assert response.status_code == 200
    assert response.json()["status"] == "unavailable"
    assert response.json()["groups"] == {}
    assert "market data down" in response.json()["message"]


def test_api_returns_market_data_screen_for_selected_group():
    client = TestClient(
        create_app(
            JobStore(),
            FakeRunner(JobStore()),
            ticker_preflight=allow_preflight,
            market_data_client_factory=FakeMarketDataClient,
        )
    )

    response = client.get("/api/market-data/screen?group=core")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["group"] == "core"
    assert response.json()["items"][0]["ticker"] == "NVDA"


def test_api_returns_503_when_ticker_preflight_source_is_unavailable():
    store = JobStore()
    runner = FakeRunner(store)

    def unavailable_preflight(_ticker: str) -> None:
        raise TickerPreflightUnavailable("Ticker preflight is temporarily unavailable. Please try again later.")

    client = TestClient(create_app(store, runner, ticker_preflight=unavailable_preflight))

    response = client.post("/api/analyses", json=payload())

    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"]
    assert runner.calls == 0
    assert store._jobs == {}
