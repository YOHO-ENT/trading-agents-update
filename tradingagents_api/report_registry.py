from __future__ import annotations

import base64
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def list_markdown_reports(results_dir: str, limit: int = 100) -> list[dict[str, Any]]:
    base_dir = Path(results_dir).expanduser().resolve()
    if not base_dir.exists():
        return []

    reports = []
    for path in base_dir.rglob("reports/**/*.md"):
        if not path.is_file():
            continue
        try:
            stat = path.stat()
            relative = path.resolve().relative_to(base_dir)
        except (OSError, ValueError):
            continue
        reports.append(_report_summary(base_dir, path, relative, stat.st_mtime, stat.st_size))

    reports.sort(key=lambda item: item["modified_at"], reverse=True)
    return reports[:limit]


def read_markdown_report(results_dir: str, report_id: str) -> dict[str, Any]:
    base_dir = Path(results_dir).expanduser().resolve()
    path = resolve_report_path(base_dir, report_id)
    content = path.read_text(encoding="utf-8")
    stat = path.stat()
    relative = path.relative_to(base_dir)
    return {
        **_report_summary(base_dir, path, relative, stat.st_mtime, stat.st_size),
        "content": content,
    }


def resolve_report_path(base_dir: Path, report_id: str) -> Path:
    try:
        padded = report_id + "=" * (-len(report_id) % 4)
        relative_text = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except Exception as exc:
        raise ValueError("invalid report id") from exc

    relative = Path(relative_text)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("invalid report id")
    path = (base_dir / relative).resolve()
    if base_dir != path and base_dir not in path.parents:
        raise ValueError("invalid report id")
    if not path.is_file() or path.suffix.lower() != ".md":
        raise FileNotFoundError(relative_text)
    if "reports" not in path.relative_to(base_dir).parts:
        raise ValueError("invalid report id")
    return path


def _report_summary(base_dir: Path, path: Path, relative: Path, modified_ts: float, size_bytes: int) -> dict[str, Any]:
    parts = relative.parts
    ticker = parts[0] if len(parts) >= 1 else ""
    trade_date = parts[1] if len(parts) >= 2 else ""
    relative_text = relative.as_posix()
    return {
        "id": _encode_report_id(relative_text),
        "ticker": ticker,
        "trade_date": trade_date,
        "name": path.name,
        "relative_path": relative_text,
        "modified_at": datetime.fromtimestamp(modified_ts, timezone.utc).isoformat(),
        "size_bytes": size_bytes,
    }


def _encode_report_id(relative_path: str) -> str:
    return base64.urlsafe_b64encode(relative_path.encode("utf-8")).decode("ascii").rstrip("=")
