from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import RLock
from typing import Any
from uuid import UUID, uuid4

from tradingagents_api.models import AnalysisRequest, JobStatus


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class JobEvent:
    seq: int
    type: str
    data: dict[str, Any]
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "type": self.type,
            "created_at": self.created_at,
            "data": self.data,
        }


@dataclass
class AnalysisJob:
    job_id: UUID
    request: AnalysisRequest
    status: JobStatus = "queued"
    events: list[JobEvent] = field(default_factory=list)
    stats: dict[str, int] = field(
        default_factory=lambda: {
            "llm_calls": 0,
            "tool_calls": 0,
            "tokens_in": 0,
            "tokens_out": 0,
        }
    )
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_status_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "request": self.request.model_dump(mode="json"),
            "stats": self.stats,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class JobStore:
    """Thread-safe in-memory job and event store."""

    def __init__(self) -> None:
        self._jobs: dict[UUID, AnalysisJob] = {}
        self._lock = RLock()

    def create(self, request: AnalysisRequest) -> AnalysisJob:
        with self._lock:
            job = AnalysisJob(job_id=uuid4(), request=request)
            self._jobs[job.job_id] = job
            return self.snapshot(job.job_id)

    def get(self, job_id: UUID) -> AnalysisJob | None:
        with self._lock:
            if job_id not in self._jobs:
                return None
            return self.snapshot(job_id)

    def require(self, job_id: UUID) -> AnalysisJob:
        job = self.get(job_id)
        if job is None:
            raise KeyError(str(job_id))
        return job

    def set_status(self, job_id: UUID, status: JobStatus, error: str | None = None) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.status = status
            job.error = error
            job.updated_at = utc_now_iso()

    def update_stats(self, job_id: UUID, stats: dict[str, int]) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.stats = dict(stats)
            job.updated_at = utc_now_iso()

    def set_result(self, job_id: UUID, result: dict[str, Any]) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.result = result
            job.updated_at = utc_now_iso()

    def append_event(self, job_id: UUID, event_type: str, data: dict[str, Any]) -> JobEvent:
        with self._lock:
            job = self._jobs[job_id]
            event = JobEvent(seq=len(job.events) + 1, type=event_type, data=data)
            job.events.append(event)
            job.updated_at = utc_now_iso()
            return event

    def events_after(self, job_id: UUID, seq: int) -> list[JobEvent]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return []
            return [event for event in job.events if event.seq > seq]

    def snapshot(self, job_id: UUID) -> AnalysisJob:
        job = self._jobs[job_id]
        return AnalysisJob(
            job_id=job.job_id,
            request=job.request,
            status=job.status,
            events=list(job.events),
            stats=dict(job.stats),
            result=dict(job.result) if job.result is not None else None,
            error=job.error,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )

