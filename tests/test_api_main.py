from datetime import date
from uuid import UUID

from fastapi.testclient import TestClient

from tradingagents_api.job_store import JobStore
from tradingagents_api.main import create_app


class FakeRunner:
    def __init__(self, store: JobStore) -> None:
        self.store = store

    def run_job(self, job_id: UUID) -> None:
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


def test_api_creates_job_and_returns_result():
    store = JobStore()
    client = TestClient(create_app(store, FakeRunner(store)))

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
    client = TestClient(create_app(store, FakeRunner(store)))
    job_id = client.post("/api/analyses", json=payload()).json()["job_id"]

    with client.stream("GET", f"/api/analyses/{job_id}/events") as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    assert "event: job_started" in body
    assert "event: report_section" in body
    assert "event: completed" in body

