from datetime import date

from tradingagents_api.job_store import JobStore
from tradingagents_api.models import AnalysisRequest


def make_request() -> AnalysisRequest:
    return AnalysisRequest(
        ticker="SPY",
        trade_date=date.today(),
        asset_type="auto",
        analysts=["market"],
        llm_provider="ollama",
        quick_think_llm="qwen3:latest",
        deep_think_llm="qwen3:latest",
        research_depth=1,
        output_language="English",
        checkpoint_enabled=False,
    )


def test_job_store_status_events_and_result():
    store = JobStore()
    job = store.create(make_request())

    assert job.status == "queued"

    store.set_status(job.job_id, "running")
    store.append_event(job.job_id, "job_started", {"ticker": "SPY"})
    store.update_stats(job.job_id, {"llm_calls": 1, "tool_calls": 2, "tokens_in": 3, "tokens_out": 4})
    store.set_result(job.job_id, {"decision": "Hold"})
    store.set_status(job.job_id, "completed")

    updated = store.require(job.job_id)
    assert updated.status == "completed"
    assert updated.stats["tool_calls"] == 2
    assert updated.result == {"decision": "Hold"}
    assert [event.type for event in updated.events] == ["job_started"]
    assert store.events_after(job.job_id, 0)[0].data == {"ticker": "SPY"}

