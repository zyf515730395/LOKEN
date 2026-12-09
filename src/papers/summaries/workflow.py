"""Failure-isolated local paper summary workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from papers.retries import record_attempt_outcomes, select_attempts
from shared.loopback_chat import LoopbackChatError, validate_loopback_base_url

from .acquisition import ArxivSourceClient
from .catalog import PaperCandidate, load_candidates
from .models import PaperSummary, PaperSummaryError
from .paths import PROJECT_ROOT, private_path, run_lock
from .store import load_ready_summary_ids, save_summaries
from .summarizer import summarize_paper


DEFAULT_LEDGER = PROJECT_ROOT / "content" / "papers" / "ledger"
DEFAULT_SUMMARIES = PROJECT_ROOT / "content" / "papers" / "summaries"
DEFAULT_DOCS = PROJECT_ROOT / "docs"
DEFAULT_ARCHIVE = PROJECT_ROOT / "content" / "papers" / "archive.json"
DEFAULT_MILESTONES = PROJECT_ROOT / "config" / "milestone_models.yaml"
DEFAULT_SITE_CONFIG = PROJECT_ROOT / "config" / "site.yaml"
DEFAULT_ANNOTATIONS = PROJECT_ROOT / "content" / "papers" / "paper-annotations.json"
REPORT_VERSION = 1
# Completed states embed the full per-paper report, including full-archive runs.
MAX_STATE_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class PaperRunRecord:
    arxiv_id: str
    topic: str
    status: str
    source: str | None = None
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class RunResult:
    selected: int
    succeeded: int
    failed: int
    published: int
    records: tuple[PaperRunRecord, ...]

    @property
    def partial(self) -> bool:
        return self.failed > 0


def _atomic_private_json(name: str, payload: dict) -> Path:
    path = private_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
    return path


def _write_report(result: RunResult, *, model: str, workers: int | None) -> Path:
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    report = {
        "version": REPORT_VERSION,
        "status": "complete",
        "generated_at": generated_at,
        "model": model,
        "workers": workers,
        "selected": result.selected,
        "succeeded": result.succeeded,
        "failed": result.failed,
        "published": result.published,
        "records": [asdict(record) for record in result.records],
    }
    _atomic_private_json(
        "state.json",
        {
            "version": REPORT_VERSION,
            "status": "reporting",
            "report": report,
        },
    )
    path = _atomic_private_json("report.json", report)
    try:
        _atomic_private_json(
            "state.json",
            {
                "version": REPORT_VERSION,
                "status": "complete",
                "report": report,
            },
        )
    except OSError:
        # The durable report and the reporting WAL agree. Leaving the WAL in
        # reporting is safer than rolling back successful public output; the
        # next locked run completes this final marker idempotently.
        pass
    return path


def recover_publication_state(
    *,
    docs_root: Path = DEFAULT_DOCS,
    ledger_path: Path = DEFAULT_LEDGER,
    archive_path: Path = DEFAULT_ARCHIVE,
) -> None:
    del docs_root, ledger_path, archive_path
    state_path = private_path("state.json")
    if not state_path.exists():
        return
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        raise PaperSummaryError(
            "recovery_failed", "private state could not be read during recovery"
        ) from None
    if not isinstance(state, dict) or state.get("version") != REPORT_VERSION:
        raise PaperSummaryError(
            "recovery_failed", "private state version does not match this workflow"
        )
    if state.get("status") == "complete":
        report_path = private_path("report.json")
        try:
            report = state.get("report")
            if isinstance(report, dict) and not report_path.exists():
                _atomic_private_json("report.json", report)
                _atomic_private_json(
                    "state.json",
                    {
                        "version": REPORT_VERSION,
                        "status": "complete",
                        "report": report,
                    },
                )
        except OSError:
            raise PaperSummaryError(
                "recovery_failed", "private report could not be recovered"
            ) from None
        return
    if state.get("status") in {"running", "publishing"}:
        try:
            _atomic_private_json(
                "state.json",
                {
                    "version": REPORT_VERSION,
                    "status": "recovered",
                    "recovered_at": datetime.now(timezone.utc)
                    .replace(microsecond=0)
                    .isoformat(),
                },
            )
        except OSError:
            raise PaperSummaryError(
                "recovery_failed", "private run state could not be recovered"
            ) from None


def status_snapshot(
    *,
    ledger_path: str | Path = DEFAULT_LEDGER,
    docs_root: str | Path = DEFAULT_DOCS,
    summaries_dir: str | Path | None = None,
) -> dict[str, object]:
    del docs_root
    store_dir = Path(summaries_dir) if summaries_dir is not None else DEFAULT_SUMMARIES
    ready_ids = load_ready_summary_ids(store_dir) if store_dir.is_dir() else set()
    pending = load_candidates(ledger_path, ready_ids=ready_ids)
    all_accepted = load_candidates(ledger_path, refresh=True)
    ready_count = sum(item.arxiv_id in ready_ids for item in all_accepted)
    report_path = private_path("report.json")
    last_failed = 0
    last_model = None
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if isinstance(report, dict) and report.get("version") == REPORT_VERSION:
            if isinstance(report.get("failed"), int) and report["failed"] >= 0:
                last_failed = report["failed"]
            if isinstance(report.get("model"), str):
                last_model = report["model"]
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        pass
    processable = select_attempts(pending, key=lambda item: item.arxiv_id, namespace="summary")
    return {
        "accepted": len(all_accepted),
        "ready": ready_count,
        "pending": len(pending),
        "processable": len(processable),
        "dormant": len(pending) - len(processable),
        "last_failed": last_failed,
        "last_model": last_model,
        "report": "build/paper-summaries/report.json",
    }


def _validate_workers(workers: int) -> int:
    if type(workers) is not int or not 1 <= workers <= 8:
        raise PaperSummaryError(
            "invalid_workers", "workers must be an integer from 1 to 8"
        )
    return workers


def run_summaries(
    *,
    model: str,
    base_url: str,
    timeout: float,
    workers: int = 2,
    paper_ids: tuple[str, ...] = (),
    limit: int | None = None,
    refresh: bool = False,
    ledger_path: str | Path = DEFAULT_LEDGER,
    docs_root: str | Path = DEFAULT_DOCS,
    archive_path: str | Path = DEFAULT_ARCHIVE,
) -> RunResult:
    workers = _validate_workers(workers)
    if not isinstance(model, str) or not model.strip():
        raise PaperSummaryError("model_required", "local model name is required")
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        raise PaperSummaryError("invalid_timeout", "model timeout must be positive")
    if refresh and len(paper_ids) != 1:
        raise PaperSummaryError(
            "refresh_requires_one_paper", "refresh requires exactly one paper"
        )
    try:
        validate_loopback_base_url(base_url)
    except LoopbackChatError as error:
        raise PaperSummaryError(error.code, error.message) from None
    with run_lock():
        return _run_summaries_locked(
            model=model,
            base_url=base_url,
            timeout=timeout,
            workers=workers,
            paper_ids=paper_ids,
            limit=limit,
            refresh=refresh,
            ledger_path=Path(ledger_path),
            docs_root=Path(docs_root),
            archive_path=Path(archive_path),
        )


def _run_summaries_locked(
    *,
    model: str,
    base_url: str,
    timeout: float,
    workers: int,
    paper_ids: tuple[str, ...],
    limit: int | None,
    refresh: bool,
    ledger_path: Path,
    docs_root: Path,
    archive_path: Path,
) -> RunResult:
    del docs_root, archive_path
    workers = _validate_workers(workers)
    ledger = ledger_path
    store_dir = DEFAULT_SUMMARIES
    store_dir.mkdir(parents=True, exist_ok=True)
    ready = load_ready_summary_ids(store_dir)
    candidates = load_candidates(
        ledger,
        ready_ids=ready,
        paper_ids=paper_ids,
        limit=limit if paper_ids else None,
        refresh=refresh,
    )
    if not paper_ids:
        candidates = tuple(select_attempts(list(reversed(candidates)), key=lambda item: item.arxiv_id,
                                           namespace="summary", limit=limit))
    if not candidates:
        result = RunResult(0, 0, 0, 0, ())
        try:
            _write_report(result, model=model, workers=None)
        except OSError:
            raise PaperSummaryError(
                "state_write_failed", "private empty-run report could not be written safely"
            ) from None
        return result
    effective_workers = min(workers, len(candidates))
    try:
        _atomic_private_json(
            "state.json",
            {
                "version": REPORT_VERSION,
                "status": "running",
                "started_at": datetime.now(timezone.utc)
                .replace(microsecond=0)
                .isoformat(),
                "model": model,
                "workers": effective_workers,
                "selected": len(candidates),
            },
        )
    except OSError:
        raise PaperSummaryError(
            "state_unavailable", "private run state cannot be written safely"
        ) from None
    completed_with_order: list[tuple[int, PaperCandidate, PaperSummary, str]] = []
    records: list[PaperRunRecord] = []
    with ThreadPoolExecutor(max_workers=effective_workers) as executor:
        futures = {
            executor.submit(
                _summarize_candidate,
                candidate,
                model=model,
                base_url=base_url,
                timeout=timeout,
                refresh=refresh,
            ): (index, candidate)
            for index, candidate in enumerate(candidates)
        }
        for future in as_completed(futures):
            index, candidate = futures[future]
            try:
                summary, source_kind = future.result()
            except PaperSummaryError as error:
                records.append(
                    PaperRunRecord(
                        candidate.arxiv_id,
                        candidate.topic,
                        "failed",
                        error_code=error.code,
                        error_message=error.message,
                    )
                )
            except Exception:
                records.append(
                    PaperRunRecord(
                        candidate.arxiv_id,
                        candidate.topic,
                        "failed",
                        error_code="unexpected_failure",
                        error_message="paper failed without changing public output",
                    )
                )
            else:
                completed_with_order.append(
                    (index, candidate, summary, source_kind)
                )
    completed = [
        (candidate, summary, source_kind)
        for _, candidate, summary, source_kind in sorted(completed_with_order)
    ]
    published = 0
    grouped: dict[str, list[tuple[PaperCandidate, PaperSummary, str]]] = {}
    for item in completed:
        grouped.setdefault(item[0].topic, []).append(item)
    if grouped:
        try:
            _atomic_private_json(
                "state.json",
                {
                    "version": REPORT_VERSION,
                    "status": "publishing",
                    "started_at": datetime.now(timezone.utc)
                    .replace(microsecond=0)
                    .isoformat(),
                    "model": model,
                    "workers": effective_workers,
                    "selected": len(candidates),
                    "generated": len(completed),
                },
            )
        except OSError:
            raise PaperSummaryError(
                "state_unavailable",
                "publication transaction state cannot be written safely",
            ) from None
    if completed:
        try:
            save_summaries(
                store_dir,
                {candidate.arxiv_id: summary for candidate, summary, _ in completed},
                refresh=refresh,
            )
        except (PaperSummaryError, OSError) as error:
            code = error.code if isinstance(error, PaperSummaryError) else "publish_failed"
            message = error.message if isinstance(error, PaperSummaryError) else "summaries could not be persisted"
            records.extend(
                PaperRunRecord(candidate.arxiv_id, candidate.topic, "failed", source=source_kind, error_code=code, error_message=message)
                for candidate, _, source_kind in completed
            )
        else:
            published = len(completed)
            records.extend(
                PaperRunRecord(candidate.arxiv_id, candidate.topic, "succeeded", source_kind)
                for candidate, _, source_kind in completed
            )
    order = {candidate.arxiv_id: index for index, candidate in enumerate(candidates)}
    records.sort(key=lambda record: order[record.arxiv_id])
    result = RunResult(
        selected=len(candidates),
        succeeded=sum(record.status == "succeeded" for record in records),
        failed=sum(record.status == "failed" for record in records),
        published=published,
        records=tuple(records),
    )
    if not paper_ids:
        record_attempt_outcomes(
            {
                rec.arxiv_id: None if rec.status == "succeeded" else (rec.error_code or "failed")
                for rec in records
            },
            namespace="summary",
        )
    _write_report(result, model=model, workers=effective_workers)
    return result


def _summarize_candidate(
    candidate: PaperCandidate,
    *,
    model: str,
    base_url: str,
    timeout: float,
    refresh: bool,
) -> tuple[PaperSummary, str]:
    client = ArxivSourceClient()
    source = client.acquire(candidate.arxiv_id, candidate.title)
    summary = summarize_paper(
        source,
        model=model,
        base_url=base_url,
        timeout=timeout,
        refresh=refresh,
    )
    return summary, source.kind
