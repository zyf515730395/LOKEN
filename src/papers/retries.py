"""Versioned exponential backoff and dormant quarantine for summary and annotation queues."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, TypeVar

from papers.candidate_ledger import atomic_write_json
from papers.summaries.paths import private_path


T = TypeVar("T")
RETRY_POLICY_VERSION = "retry-v2"

INFRASTRUCTURE_CODES = frozenset(
    {
        "model_unavailable",
        "model_runtime_environment",
        "model_peer_invalid",
        "invalid_model_url",
        "workflow_locked",
        "state_unavailable",
        "state_write_failed",
    }
)

MATERIAL_DEADEND_CODES = frozenset(
    {
        "introduction_unavailable",
        "paper_identity_mismatch",
        "paper_too_large",
        "source_too_large",
        "pdf_invalid",
        "annotation_evidence_invalid",
    }
)


def _utc_now(now: datetime | None = None) -> datetime:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _state_file(namespace: str, state_path: Path | None = None) -> Path:
    if namespace not in {"summary", "annotation"}:
        raise ValueError(f"unknown retry queue: {namespace}")
    if state_path is not None:
        return Path(state_path)
    return private_path(f"{namespace}-retry-state.json")


def _bootstrap_from_legacy(namespace: str, now: datetime) -> dict[str, dict[str, Any]]:
    """Seed dormant quarantine from legacy multi-attempt material failures."""
    legacy_attempts_path = private_path(f"{namespace}-attempts.json")
    report_name = "report.json" if namespace == "summary" else "annotation-report.json"
    report_path = private_path(report_name)
    if not legacy_attempts_path.is_file() or not report_path.is_file():
        return {}
    try:
        attempts_map = json.loads(legacy_attempts_path.read_text(encoding="utf-8"))
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(attempts_map, dict) or not isinstance(report, dict):
        return {}

    entries: dict[str, dict[str, Any]] = {}
    for rec in report.get("records", ()):
        if not isinstance(rec, dict) or rec.get("status") != "failed":
            continue
        paper_id = rec.get("arxiv_id") or rec.get("id")
        code = str(rec.get("error_code") or "failed")
        if not isinstance(paper_id, str) or code in INFRASTRUCTURE_CODES:
            continue
        # Let invalid_annotation retry once with the new guided JSON schema
        if namespace == "annotation" and code == "invalid_annotation":
            continue
        past_attempts = int(attempts_map.get(paper_id, 1))
        if past_attempts >= 2:
            entries[paper_id] = {
                "attempts": past_attempts,
                "dormant": True,
                "last_error": code,
                "next_retry_at": None,
                "policy": RETRY_POLICY_VERSION,
                "updated_at": now.isoformat(),
            }
    return entries


def load_retry_state(
    namespace: str, *, state_path: Path | None = None, now: datetime | None = None
) -> dict[str, dict[str, Any]]:
    current = _utc_now(now)
    path = _state_file(namespace, state_path)
    if not path.is_file():
        # Legacy test compatibility if a caller explicitly injected an old integer dict path
        seeded = _bootstrap_from_legacy(namespace, current) if state_path is None else {}
        if seeded:
            atomic_write_json(path, {"version": 2, "policy": RETRY_POLICY_VERSION, "papers": seeded})
        return seeded

    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and raw.get("version") == 2 and isinstance(raw.get("papers"), dict):
        if raw.get("policy") != RETRY_POLICY_VERSION:
            return {}
        return dict(raw["papers"])
    if isinstance(raw, dict) and all(isinstance(v, int) for v in raw.values()):
        return {
            k: {
                "attempts": v,
                "dormant": v >= 3,
                "last_error": "legacy_attempts",
                "next_retry_at": None,
                "policy": RETRY_POLICY_VERSION,
            }
            for k, v in raw.items()
            if v > 0
        }
    raise ValueError(f"invalid retry state: {path}")


def save_retry_state(
    namespace: str,
    entries: Mapping[str, Mapping[str, Any]],
    *,
    state_path: Path | None = None,
) -> None:
    path = _state_file(namespace, state_path)
    atomic_write_json(
        path,
        {
            "version": 2,
            "policy": RETRY_POLICY_VERSION,
            "papers": {k: dict(v) for k, v in sorted(entries.items())},
        },
    )


def _is_eligible(record: Mapping[str, Any] | None, now: datetime) -> bool:
    if not record or record.get("policy") != RETRY_POLICY_VERSION:
        return True
    if record.get("dormant"):
        return False
    next_retry = record.get("next_retry_at")
    if not next_retry:
        return True
    try:
        deadline = datetime.fromisoformat(str(next_retry))
    except ValueError:
        return True
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return deadline <= now


def select_attempts(
    items: Iterable[T],
    *,
    key: Callable[[T], str],
    namespace: str,
    limit: int | None = None,
    state_path: Path | None = None,
    now: datetime | None = None,
) -> list[T]:
    """Select unseen work first, then due non-dormant retries ordered by attempt count."""
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    current = _utc_now(now)
    state = load_retry_state(namespace, state_path=state_path, now=current)
    eligible = [item for item in items if _is_eligible(state.get(key(item)), current)]
    ordered = sorted(
        eligible,
        key=lambda item: int(state.get(key(item), {}).get("attempts", 0)),
    )
    if limit is not None:
        ordered = ordered[:limit]
    return ordered


def record_attempt_outcomes(
    outcomes: Mapping[str, str | None],
    *,
    namespace: str,
    state_path: Path | None = None,
    now: datetime | None = None,
) -> None:
    """Update backoff or dormant quarantine after attempting a batch."""
    if not outcomes:
        return
    current = _utc_now(now)
    state = load_retry_state(namespace, state_path=state_path, now=current)
    changed = False
    for paper_id, error_code in outcomes.items():
        if error_code is None:
            if paper_id in state:
                state.pop(paper_id, None)
                changed = True
            continue
        if error_code in INFRASTRUCTURE_CODES:
            continue
        prev = state.get(paper_id, {})
        attempts = int(prev.get("attempts", 0)) + 1
        max_attempts = 2 if error_code in MATERIAL_DEADEND_CODES else 3
        dormant = attempts >= max_attempts
        if dormant:
            next_retry_at = None
        else:
            backoff_days = 3 if error_code in MATERIAL_DEADEND_CODES else (1, 3, 7)[min(attempts - 1, 2)]
            next_retry_at = (current + timedelta(days=backoff_days)).isoformat()
        state[paper_id] = {
            "attempts": attempts,
            "dormant": dormant,
            "last_error": error_code,
            "next_retry_at": next_retry_at,
            "policy": RETRY_POLICY_VERSION,
            "updated_at": current.isoformat(),
        }
        changed = True
    if changed:
        save_retry_state(namespace, state, state_path=state_path)
