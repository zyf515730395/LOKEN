"""Zero-GPU, single-pass unified daily pipeline reusing alphaXiv, HF, arXiv, and OpenAlex."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from papers import paths
from papers.annotations.catalog import (
    annotation_from_value,
    annotation_labels_for_topics,
    annotation_value,
    archive_titles,
    filter_annotation_for_topics,
    load_annotation_catalog,
    load_annotation_definitions,
    load_label_definitions,
    load_topic_tag_allowlists,
    load_topic_tag_dimensions,
    write_annotation_catalog,
)
from papers.annotations.models import PaperAnnotation, PaperAnnotationError
from papers.archive_store import normalize_archive_dict
from papers.candidate_ledger import (
    atomic_write_json,
    ledger_digest,
    load_candidate_ledger,
    normalize_arxiv_id,
    save_candidate_ledger,
    utc_now,
)
from papers.curation import _digest, _record_hold_state, _review_eligible, apply_decisions
from papers.digest_writer import (
    apply_digest_packet,
    prepare_digest_packet,
    sync_recent_digests_deterministic,
)
from papers.external_sources import acquire_unified_evidence, fetch_openalex_institutions_batch
from papers.retries import select_attempts
from papers.scope import excluded
from papers.site import load_candidate_statuses
from papers.summaries.models import PaperSummary, PaperSummaryError
from papers.summaries.paths import private_path, run_lock
from papers.summaries.store import load_all_summaries, load_ready_summary_ids, save_summaries
from shared.terminology import STYLE, research_text


ZONE = ZoneInfo("Asia/Shanghai")
ARXIV_ID_RE = re.compile(r"^\d{4}\.\d{4,5}$")
DEFAULT_BATCH_SIZE = 30
DEFAULT_MODEL_LABEL = "alphaxiv-unified-v1"


def compact_taxonomy(config_path: Path = paths.CONFIG) -> dict[str, Any]:
    """Build a minimal, token-efficient taxonomy shared once per batch packet."""
    labels = load_annotation_definitions(config_path)
    dimensions = load_topic_tag_dimensions(config_path, labels)
    return {
        "topics": [
            {"name": label.name, "description": label.description}
            for label in labels
            if label.group == "topic"
        ],
        "tag_allowlists": {
            topic: {dim: list(tags) for dim, tags in topic_dims.items()}
            for topic, topic_dims in dimensions.items()
        },
        "rules": (
            "Single-pass 4-in-1 contract: "
            "(1) mode=review_and_enrich -> output action ('accept'|'reject'|'uncertain'), "
            "topic (exact topic name if accept else null), reason (concise Chinese). "
            "If action=='accept', ALSO output summary and annotation. "
            "(2) mode=enrich_only / conference_enrich -> output summary (if needs_summary) and annotation (if needs_annotation). "
            "Chinese summary: one_sentence (<=600 chars), problem (<=1600 chars), contributions (3..6 strings, each <=1000 chars); "
            f"{STYLE} "
            "NO ASCII double quotes '\"', NO backslashes '\\', NO '<' or '>'. "
            "Annotation: topics (list of exact topic names; for conference_enrich keep given accepted_topics), "
            "tags (ONLY from paper's accepted topic allowlists; max 5 technical tags, max 2 per dimension; "
            "if paper_type=='survey', technical tags MUST be empty and only subtopic tags are allowed), "
            "paper_type ('paper'|'survey')."
        ),
    }


def _clean_summary_payload(raw: Any) -> PaperSummary:
    if not isinstance(raw, dict):
        raise PaperSummaryError("invalid_summary", "summary must be an object")
    one = raw.get("one_sentence")
    prob = raw.get("problem")
    contribs = raw.get("contributions")
    if not isinstance(one, str) or not isinstance(prob, str) or not isinstance(contribs, list):
        raise PaperSummaryError("invalid_summary", "summary fields must be strings and list")
    cleaned = PaperSummary(
        one_sentence=research_text(" ".join(one.split())),
        problem=research_text(" ".join(prob.split())),
        contributions=tuple(research_text(" ".join(str(c).split())) for c in contribs),
    )
    for field_val in (cleaned.one_sentence, cleaned.problem, *cleaned.contributions):
        if '"' in field_val or "\\" in field_val:
            raise PaperSummaryError("invalid_summary", "summary contains forbidden ASCII quote or backslash")
    return cleaned


def unified_status(
    *,
    config_path: Path = paths.CONFIG,
    archive_path: Path = paths.ARCHIVE,
    ledger_path: Path = paths.LEDGER,
    annotation_path: Path = paths.ANNOTATIONS,
    summaries_dir: Path = paths.SUMMARIES,
    conference_library_path: Path = paths.CONTENT / "conference-library.json",
    analysis_root: Path = paths.CONTENT / "digests",
    days: int = 8,
) -> dict[str, Any]:
    """Return a single compact status snapshot across curation, summaries, annotations, conferences, and digests."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    scope_config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    ledger = load_candidate_ledger(ledger_path)
    all_pending = [
        p for k, p in ledger.get("papers", {}).items()
        if isinstance(p, dict) and p.get("status") == "pending"
        and not excluded(scope_config, k, p.get("title", ""), p.get("subtopics", []))
    ]
    eligible_pending = [p for p in all_pending if _review_eligible(p, now)]

    archive = json.loads(Path(archive_path).read_text(encoding="utf-8"))
    normalized_archive = normalize_archive_dict(archive)
    labels = load_annotation_definitions(config_path)
    annotations = load_annotation_catalog(annotation_path, labels)
    ready_ids = load_ready_summary_ids(summaries_dir) if Path(summaries_dir).is_dir() else set()
    cutoff = scope_config.get("collection", {}).get("review_required_since")
    statuses = load_candidate_statuses(ledger_path, review_required_since=str(cutoff)) if cutoff is not None else {}

    accepted_arxiv = [
        pid for pid in normalized_archive
        if not excluded(scope_config, pid, normalized_archive[pid].get("title", ""))
        and (not statuses or statuses.get(pid) == "accepted")
    ]
    missing_summaries = [pid for pid in accepted_arxiv if pid not in ready_ids]
    missing_annotations = [pid for pid in accepted_arxiv if pid not in annotations]

    conf_remaining = {"summary_remaining": 0, "annotation_remaining": 0, "remaining": 0}
    if Path(conference_library_path).is_file():
        from papers.conference_intake import conference_remaining
        from papers.conference_library import library_rows, load_library

        lib = load_library(conference_library_path)
        visible = {r["id"] for r in library_rows(lib, archive, ledger, require_verified_month=False)}
        conf_remaining = conference_remaining(lib["papers"].values(), visible)

    return {
        "curation": {
            "pending": len(all_pending),
            "eligible": len(eligible_pending),
        },
        "summaries": {
            "accepted": len(accepted_arxiv),
            "ready": len(accepted_arxiv) - len(missing_summaries),
            "missing": len(missing_summaries),
        },
        "annotations": {
            "annotated": len(accepted_arxiv) - len(missing_annotations),
            "missing": len(missing_annotations),
        },
        "conferences": conf_remaining,
    }


def prepare_batches(
    *,
    limit: int | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    modes: tuple[str, ...] | None = None,
    include_conferences: bool = False,
    include_arxiv_conferences: bool = False,
    conf_limit: int | None = 20,
    workers: int = 6,
    fetch_remote: bool = True,
    days: int = 8,
    today=None,
    config_path: Path = paths.CONFIG,
    archive_path: Path = paths.ARCHIVE,
    ledger_path: Path = paths.LEDGER,
    annotation_path: Path = paths.ANNOTATIONS,
    summaries_dir: Path = paths.SUMMARIES,
    conference_library_path: Path = paths.CONTENT / "conference-library.json",
    analysis_root: Path = paths.CONTENT / "digests",
    out_dir: Path | None = None,
    cache_root: Path | None = None,
) -> dict[str, Any]:
    """Sync deterministic digests and emit compact external-evidence batch packets for single-pass processing."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if workers < 1:
        raise ValueError("workers must be positive")
    active_modes = set(modes) if modes is not None else (
        {"review_and_enrich", "enrich_only", "conference_enrich"}
        if include_conferences
        else {"review_and_enrich", "enrich_only"}
    )
    if "conference_enrich" in active_modes:
        include_conferences = True

    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    stamp = datetime.now(ZONE).strftime("%Y%m%d-%H%M%S")
    run_dir = Path(out_dir) if out_dir is not None else private_path("unified-batches", stamp)
    run_dir.mkdir(parents=True, exist_ok=True)

    digest_packet_info = prepare_digest_packet(
        days=days,
        today=today,
        out_path=run_dir / "digest-packet.json",
        config_path=config_path,
        archive_path=archive_path,
        ledger_path=ledger_path,
        annotation_path=annotation_path,
        summaries_dir=summaries_dir,
        conference_library_path=conference_library_path,
        analysis_root=analysis_root,
    )

    scope_config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    ledger = load_candidate_ledger(ledger_path)
    archive = json.loads(Path(archive_path).read_text(encoding="utf-8"))
    normalized_archive = normalize_archive_dict(archive)
    labels = load_annotation_definitions(config_path)
    annotations = load_annotation_catalog(annotation_path, labels)
    all_summaries = load_all_summaries(summaries_dir) if Path(summaries_dir).is_dir() else {}
    ready_ids = set(all_summaries)
    cutoff = scope_config.get("collection", {}).get("review_required_since")
    statuses = load_candidate_statuses(ledger_path, review_required_since=str(cutoff)) if cutoff is not None else {}

    pending_items: list[tuple[str, dict[str, Any]]] = []
    if "review_and_enrich" in active_modes:
        pending_items = sorted(
            (
                (key, entry)
                for key, entry in ledger.get("papers", {}).items()
                if isinstance(entry, dict)
                and entry.get("status") == "pending"
                and not excluded(scope_config, key, entry.get("title", ""), entry.get("subtopics", []))
                and _review_eligible(entry, now_utc)
            ),
            key=lambda pair: (pair[1].get("updated", ""), pair[0]),
            reverse=True,
        )

    missing_arxiv_ids: list[str] = []
    if "enrich_only" in active_modes:
        for pid in sorted(normalized_archive, reverse=True):
            if excluded(scope_config, pid, normalized_archive[pid].get("title", "")):
                continue
            if statuses and statuses.get(pid) != "accepted":
                continue
            if pid not in ready_ids or pid not in annotations:
                missing_arxiv_ids.append(pid)

    pending_ids_set = {pid for pid, _ in pending_items}
    work_queue: list[dict[str, Any]] = []
    for pid, entry in pending_items:
        is_arxiv = bool(ARXIV_ID_RE.fullmatch(pid))
        work_queue.append({
            "id": pid,
            "mode": "review_and_enrich",
            "title": entry.get("title", ""),
            "authors": entry.get("authors", ""),
            "matched_topics": entry.get("matched_topics", []),
            "needs_summary": is_arxiv,
            "needs_annotation": is_arxiv,
            "ledger_entry": entry,
        })

    for pid in missing_arxiv_ids:
        if pid in pending_ids_set:
            continue
        rec = normalized_archive[pid]
        work_queue.append({
            "id": pid,
            "mode": "enrich_only",
            "title": rec.get("title", ""),
            "authors": rec.get("authors", ""),
            "accepted_topics": list(rec.get("topics", ())),
            "needs_summary": pid not in ready_ids,
            "needs_annotation": pid not in annotations,
            "ledger_entry": ledger.get("papers", {}).get(pid),
        })

    if limit is not None:
        work_queue = work_queue[:limit]

    if include_conferences and Path(conference_library_path).is_file():
        from papers.conference_intake import PRIVATE as CONF_PRIVATE, conference_work_records
        from papers.conference_library import library_rows, load_library
        from papers.conference_retry import queue_for

        lib = load_library(conference_library_path)
        visible = {r["id"] for r in library_rows(lib, archive, ledger, require_verified_month=False)}
        conf_state_path = CONF_PRIVATE / "summary-state.json"
        conf_state = json.loads(conf_state_path.read_text(encoding="utf-8")) if conf_state_path.is_file() else {}
        conf_records = conference_work_records(
            lib["papers"].values(), visible, conf_state, attempted=set(), skip_failed=False
        )
        seen_conf = {r["id"] for r in conf_records}
        if include_arxiv_conferences:
            for rec in lib["papers"].values():
                cid = rec["id"]
                if cid in seen_conf or cid not in visible:
                    continue
                if excluded(scope_config, cid, rec.get("title", ""), rec.get("subtopics", [])):
                    continue
                if not rec.get("arxiv_id"):
                    continue
                if rec.get("summary") and rec.get("annotation"):
                    continue
                err = str(conf_state.get(cid, {}).get("error") or "")
                if err and queue_for(err) == "identity":
                    continue
                conf_records.append(rec)
                seen_conf.add(cid)
        if conf_limit is not None and conf_limit > 0:
            conf_records = conf_records[:conf_limit]
        for rec in conf_records:
            work_queue.append({
                "id": rec["id"],
                "mode": "conference_enrich",
                "title": rec.get("title", ""),
                "authors": "",
                "accepted_topics": list(rec.get("topics", ())),
                "needs_summary": not rec.get("summary"),
                "needs_annotation": not rec.get("annotation"),
                "conf_record": rec,
            })

    # Batch-fetch OpenAlex institutions for all arXiv-backed items
    arxiv_ids_for_openalex: list[str] = []
    for item in work_queue:
        pid = item["id"]
        if ARXIV_ID_RE.fullmatch(pid):
            arxiv_ids_for_openalex.append(pid)
        elif isinstance(item.get("conf_record"), dict) and item["conf_record"].get("arxiv_id"):
            raw_ax = str(item["conf_record"]["arxiv_id"]).strip()
            if re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", raw_ax):
                arxiv_ids_for_openalex.append(normalize_arxiv_id(raw_ax))

    inst_map = fetch_openalex_institutions_batch(
        arxiv_ids_for_openalex, cache_root=cache_root, fetch_remote=fetch_remote
    )

    def _acquire_item(item: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        pid = item["id"]
        ax_id = pid if ARXIV_ID_RE.fullmatch(pid) else (
            normalize_arxiv_id(str(item["conf_record"]["arxiv_id"]))
            if isinstance(item.get("conf_record"), dict)
            and re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", str(item["conf_record"].get("arxiv_id") or ""))
            else None
        )
        pub_summary = None
        item_fetch = fetch_remote
        if item["mode"] == "enrich_only" and not item["needs_summary"] and pid in all_summaries:
            pub_summary = all_summaries[pid]
            item_fetch = False
        ev = acquire_unified_evidence(
            pid,
            item["title"],
            authors=item.get("authors", ""),
            ledger_entry=item.get("ledger_entry"),
            conf_record=item.get("conf_record"),
            published_summary=pub_summary,
            institutions=inst_map.get(ax_id or "", []),
            fetch_remote=item_fetch,
            cache_root=cache_root,
        )
        return item, ev

    prepared_items: list[dict[str, Any]] = []
    source_counts: Counter = Counter()
    max_workers = max(1, min(workers, len(work_queue))) if work_queue else 1
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        acquired_pairs = list(pool.map(_acquire_item, work_queue))

    for item, ev in acquired_pairs:
        pid = item["id"]
        source_counts[ev["evidence_source"]] += 1
        compact_item: dict[str, Any] = {
            "id": pid,
            "mode": item["mode"],
            "title": ev["title"],
            "needs_summary": item["needs_summary"],
            "needs_annotation": item["needs_annotation"],
            "evidence_source": ev["evidence_source"],
            "evidence_text": ev["evidence_text"],
            "evidence_sha256": ev["evidence_sha256"],
        }
        if item.get("matched_topics"):
            compact_item["matched_topics"] = item["matched_topics"]
        if item.get("accepted_topics"):
            compact_item["accepted_topics"] = item["accepted_topics"]
        if ev.get("ai_keywords"):
            compact_item["ai_keywords"] = ev["ai_keywords"]
        if ev.get("github_repo"):
            compact_item["github_repo"] = ev["github_repo"]
        if ev.get("upvotes") is not None:
            compact_item["upvotes"] = ev["upvotes"]
        if ev.get("institutions"):
            compact_item["institutions"] = ev["institutions"]
        prepared_items.append(compact_item)

    taxonomy = compact_taxonomy(config_path)
    batch_files: list[str] = []
    for index in range(0, len(prepared_items), batch_size):
        chunk = prepared_items[index : index + batch_size]
        batch_path = run_dir / f"batch-{index // batch_size + 1:03d}.json"
        atomic_write_json(
            batch_path,
            {
                "schema": "loken-unified-batch-v1",
                "batch_index": index // batch_size + 1,
                "taxonomy": taxonomy,
                "items": chunk,
                "output_contract": {
                    "results": [
                        {
                            "id": "paper_id",
                            "mode": "review_and_enrich | enrich_only | conference_enrich",
                            "action": "accept | reject | uncertain (required for review_and_enrich)",
                            "topic": "exact topic name or null (required for review_and_enrich)",
                            "reason": "concise Chinese reason (required for review_and_enrich)",
                            "summary": {"one_sentence": "...", "problem": "...", "contributions": ["...", "...", "..."]},
                            "annotation": {"topics": ["..."], "tags": ["..."], "paper_type": "paper | survey"},
                        }
                    ]
                },
            },
            pretty=True,
        )
        batch_files.append(str(batch_path))

    manifest = {
        "schema": "loken-unified-manifest-v1",
        "created_at": utc_now(),
        "run_dir": str(run_dir),
        "total_items": len(prepared_items),
        "counts_by_mode": dict(Counter(item["mode"] for item in prepared_items)),
        "counts_by_source": dict(source_counts),
        "batch_files": batch_files,
        "digest_sync": digest_packet_info["sync"],
        "digest_packet": digest_packet_info["packet_path"],
        "action_needed": bool(batch_files or digest_packet_info["needed"]),
    }
    atomic_write_json(run_dir / "manifest.json", manifest, pretty=True)
    return manifest


def _extract_result_list(path: Path) -> list[dict[str, Any]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict) and isinstance(raw.get("results"), list):
        return [x for x in raw["results"] if isinstance(x, dict)]
    raise ValueError(f"Invalid unified result payload: {path}")


def _resolve_institutions(
    pid: str,
    item: dict[str, Any],
    ledger_entry: dict[str, Any] | None,
    *,
    cache_root: Path | None = None,
) -> tuple[str, ...]:
    raw_insts = item.get("institutions")
    if isinstance(raw_insts, list) and raw_insts:
        cleaned = [
            " ".join(str(x).split())
            for x in raw_insts
            if isinstance(x, str) and 1 <= len(x.strip()) <= 200 and "<" not in x and ">" not in x
        ]
        if cleaned:
            return tuple(dict.fromkeys(cleaned))[:5]
    root = cache_root if cache_root is not None else private_path("external-cache")
    oa_path = root / pid / "openalex.json"
    if oa_path.is_file():
        try:
            oa = json.loads(oa_path.read_text(encoding="utf-8"))
            if isinstance(oa.get("institutions"), list) and oa["institutions"]:
                return tuple(str(x) for x in oa["institutions"][:5] if isinstance(x, str) and x.strip())
        except (OSError, json.JSONDecodeError):
            pass
    hf_org = ((ledger_entry or {}).get("hf_daily") or {}).get("organization")
    if isinstance(hf_org, str) and hf_org.strip():
        return (" ".join(hf_org.split()),)
    return ()


def apply_results(
    results_paths: list[Path],
    *,
    editorial_path: Path | None = None,
    model_label: str = DEFAULT_MODEL_LABEL,
    sync_digests: bool = True,
    days: int = 8,
    today=None,
    config_path: Path = paths.CONFIG,
    archive_path: Path = paths.ARCHIVE,
    ledger_path: Path = paths.LEDGER,
    annotation_path: Path = paths.ANNOTATIONS,
    summaries_dir: Path = paths.SUMMARIES,
    conference_library_path: Path = paths.CONTENT / "conference-library.json",
    conference_state_path: Path | None = None,
    analysis_root: Path = paths.CONTENT / "digests",
    cache_root: Path | None = None,
    use_lock: bool = True,
) -> dict[str, Any]:
    """Atomically apply single-pass unified results (curation + summaries + annotations + conferences + digests)."""
    items: list[dict[str, Any]] = []
    for rpath in results_paths:
        items.extend(_extract_result_list(Path(rpath)))

    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    labels = load_annotation_definitions(config_path)
    topic_names = [label.name for label in load_label_definitions(config_path)]
    allowlists = load_topic_tag_allowlists(config_path, labels)

    with (run_lock() if use_lock else nullcontext()):
        ledger = load_candidate_ledger(ledger_path)
        archive = json.loads(Path(archive_path).read_text(encoding="utf-8"))
        annotations = load_annotation_catalog(annotation_path, labels)

        curation_decisions: list[dict[str, Any]] = []
        hold_updates: dict[str, dict[str, Any]] = {}
        summary_updates: dict[str, PaperSummary] = {}
        annotation_updates: dict[str, PaperAnnotation] = {}
        conference_updates: dict[str, dict[str, Any]] = {}

        is_default_store = (
            Path(archive_path).resolve() == paths.ARCHIVE.resolve()
            and Path(ledger_path).resolve() == paths.LEDGER.resolve()
        )

        # Pass 1: collect curation decisions
        accepted_topics_map: dict[str, list[str]] = {}
        normalized_archive = normalize_archive_dict(archive)
        for pid, rec in normalized_archive.items():
            accepted_topics_map[pid] = list(rec.get("topics", ()))

        seen_ids: set[str] = set()
        for item in items:
            pid = str(item.get("id") or "").strip()
            mode = str(item.get("mode") or "").strip()
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)

            if mode == "review_and_enrich":
                entry = ledger.get("papers", {}).get(pid)
                if not entry or entry.get("status") != "pending":
                    continue
                action = item.get("action")
                topic = item.get("topic")
                reason = str(item.get("reason") or "").strip()
                if action == "accept" and topic in topic_names and reason:
                    curation_decisions.append({
                        "id": pid,
                        "action": "accept",
                        "topic": topic,
                        "reason": reason[:500],
                    })
                    accepted_topics_map[pid] = list(dict.fromkeys([*accepted_topics_map.get(pid, []), topic]))
                elif action == "reject" and reason:
                    curation_decisions.append({
                        "id": pid,
                        "action": "reject",
                        "topic": None,
                        "reason": reason[:500],
                    })
                    continue
                elif action == "uncertain":
                    hold_updates[pid] = _record_hold_state(entry, "uncertain", now_utc)
                    continue
                else:
                    hold_updates[pid] = _record_hold_state(entry, "invalid_review", now_utc)
                    continue

            if mode in {"review_and_enrich", "enrich_only"}:
                if not ARXIV_ID_RE.fullmatch(pid):
                    continue
                active_topics = accepted_topics_map.get(pid, [])
                if not active_topics:
                    continue
                if item.get("summary") is not None:
                    summary_updates[pid] = _clean_summary_payload(item["summary"])
                if item.get("annotation") is not None:
                    raw_ann = item["annotation"]
                    if not isinstance(raw_ann, dict):
                        raise PaperAnnotationError("invalid_annotation", f"annotation must be object: {pid}")
                    ann_topics = list(dict.fromkeys(raw_ann.get("topics") or active_topics))
                    ann_topics = [t for t in ann_topics if t in topic_names] or active_topics
                    insts = _resolve_institutions(pid, item, ledger.get("papers", {}).get(pid), cache_root=cache_root)
                    ann_val = annotation_from_value(
                        pid,
                        {
                            "topics": ann_topics,
                            "tags": list(raw_ann.get("tags") or []),
                            "paper_type": raw_ann.get("paper_type") or "paper",
                            "institutions": list(insts),
                        },
                        labels,
                    )
                    allowed_labels = annotation_labels_for_topics(labels, allowlists, active_topics)
                    allowed_names = {lbl.name for lbl in allowed_labels if lbl.group != "topic"}
                    filtered_tags = tuple(t for t in ann_val.tags if t in allowed_names)
                    ann_val = filter_annotation_for_topics(
                        replace(ann_val, tags=filtered_tags), labels, allowlists, active_topics
                    )
                    annotation_updates[pid] = replace(ann_val, topics=tuple(ann_topics))

            elif mode == "conference_enrich":
                if not pid.startswith("conf-"):
                    continue
                conference_updates[pid] = item

        # Apply curation decisions atomically
        if curation_decisions or hold_updates:
            before = {"archive": _digest(archive_path), "ledger": _digest(ledger_path)}
            next_archive, next_ledger = apply_decisions(archive, ledger, curation_decisions, topic_names)
            for held_id, review_state in hold_updates.items():
                if held_id in next_ledger["papers"] and next_ledger["papers"][held_id]["status"] == "pending":
                    next_ledger["papers"][held_id]["review_state"] = review_state
            if hold_updates and not curation_decisions:
                next_ledger["updated_at"] = utc_now()
            if before != {"archive": _digest(archive_path), "ledger": _digest(ledger_path)}:
                raise ValueError("public state changed during unified apply; preserve latest state and retry")
            cold_dir = (paths.ROOT / "build/archive-cold") if is_default_store else (Path(ledger_path).parent / "cold-archive")
            if is_default_store:
                atomic_write_json(
                    private_path("curation-transaction.json"),
                    {"before": before, "after": {"archive": next_archive, "ledger": next_ledger}},
                )
            atomic_write_json(archive_path, next_archive)
            save_candidate_ledger(ledger_path, next_ledger, cold_archive_dir=cold_dir)
            if is_default_store:
                private_path("curation-transaction.json").unlink(missing_ok=True)

        # Apply summaries
        saved_summary_shards: tuple[Path, ...] = ()
        if summary_updates:
            saved_summary_shards = save_summaries(summaries_dir, summary_updates, refresh=True)

        # Apply annotations
        if annotation_updates:
            write_annotation_catalog(annotation_path, {**annotations, **annotation_updates})

        # Apply conference enrichments
        conf_updated = 0
        if conference_updates and Path(conference_library_path).is_file():
            from papers.conference_intake import PRIVATE as CONF_PRIVATE
            from papers.conference_retry import RECOVERY_VERSION, source_signature

            lib = json.loads(Path(conference_library_path).read_text(encoding="utf-8"))
            state_path = conference_state_path or (CONF_PRIVATE / "summary-state.json")
            state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
            for cid, item in conference_updates.items():
                record = lib.get("papers", {}).get(cid)
                if not isinstance(record, dict):
                    continue
                if item.get("status") == "insufficient_evidence":
                    continue
                if item.get("summary") is None and item.get("annotation") is None:
                    continue
                if item.get("summary") is not None:
                    cleaned_sum = _clean_summary_payload(item["summary"])
                    record["summary"] = asdict(cleaned_sum)
                    if record.get("source_refresh"):
                        pending = [s for s in record["source_refresh"].get("pending", ()) if s != "summary"]
                        if pending:
                            record["source_refresh"]["pending"] = pending
                        else:
                            record.pop("source_refresh", None)
                if item.get("annotation") is not None:
                    raw_ann = item["annotation"]
                    fixed_topics = list(record.get("topics") or ())
                    insts = _resolve_institutions(
                        str(record.get("arxiv_id") or cid), item, None, cache_root=cache_root
                    )
                    ann_val = annotation_from_value(
                        cid,
                        {
                            "topics": fixed_topics,
                            "tags": list(raw_ann.get("tags") or []),
                            "paper_type": raw_ann.get("paper_type") or "paper",
                            "institutions": list(insts),
                        },
                        labels,
                    )
                    ann_val = filter_annotation_for_topics(ann_val, labels, allowlists, fixed_topics)
                    val_dict = annotation_value(ann_val)
                    val_dict["topics"] = fixed_topics
                    record["annotation"] = annotation_value(annotation_from_value(cid, val_dict, labels))
                    if record.get("source_refresh"):
                        pending = [s for s in record["source_refresh"].get("pending", ()) if s != "annotation"]
                        if pending:
                            record["source_refresh"]["pending"] = pending
                        else:
                            record.pop("source_refresh", None)
                prev = state.get(cid, {})
                state[cid] = {
                    "attempts": int(prev.get("attempts", 0)) + 1,
                    "attempted_at": utc_now(),
                    "status": "ready",
                    "retry_policy": RECOVERY_VERSION,
                    "source_signature": source_signature(record),
                }
                conf_updated += 1
            if conf_updated:
                atomic_write_json(conference_library_path, lib)
                atomic_write_json(state_path, state)

    # Sync deterministic digests immediately after writing new summaries
    digest_sync = (
        sync_recent_digests_deterministic(
            days=days,
            today=today,
            config_path=config_path,
            archive_path=archive_path,
            ledger_path=ledger_path,
            annotation_path=annotation_path,
            summaries_dir=summaries_dir,
            conference_library_path=conference_library_path,
            analysis_root=analysis_root,
        )
        if sync_digests
        else None
    )

    editorial_applied = None
    if editorial_path is not None:
        editorial_applied = apply_digest_packet(
            Path(editorial_path),
            model_label=model_label,
            config_path=config_path,
            archive_path=archive_path,
            ledger_path=ledger_path,
            annotation_path=annotation_path,
            summaries_dir=summaries_dir,
            conference_library_path=conference_library_path,
            analysis_root=analysis_root,
        )

    return {
        "accepted": sum(d["action"] == "accept" for d in curation_decisions),
        "rejected": sum(d["action"] == "reject" for d in curation_decisions),
        "held": len(hold_updates),
        "summaries_saved": len(summary_updates),
        "summary_shards": [p.name for p in saved_summary_shards],
        "annotations_saved": len(annotation_updates),
        "conferences_updated": conf_updated,
        "digest_sync": digest_sync,
        "editorial": editorial_applied,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")

    prep = sub.add_parser("prepare")
    prep.add_argument("--limit", type=int, default=None)
    prep.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    prep.add_argument("--modes", default=None, help="comma-separated subset of review_and_enrich,enrich_only,conference_enrich")
    prep.add_argument("--include-conferences", action="store_true")
    prep.add_argument("--include-arxiv-conferences", action="store_true")
    prep.add_argument("--conf-limit", type=int, default=20)
    prep.add_argument("--workers", type=int, default=6)
    prep.add_argument("--no-fetch", action="store_true")
    prep.add_argument("--days", type=int, default=8)

    app = sub.add_parser("apply")
    app.add_argument("--results", type=Path, action="append", default=[])
    app.add_argument("--editorial", type=Path, default=None)
    app.add_argument("--model-label", default=DEFAULT_MODEL_LABEL)
    app.add_argument("--days", type=int, default=8)

    sync_p = sub.add_parser("sync-digests")
    sync_p.add_argument("--days", type=int, default=8)

    args = parser.parse_args(argv)
    if args.command == "status":
        print(json.dumps(unified_status(), ensure_ascii=False, indent=2))
    elif args.command == "prepare":
        parsed_modes = tuple(m.strip() for m in args.modes.split(",") if m.strip()) if args.modes else None
        res = prepare_batches(
            limit=args.limit,
            batch_size=args.batch_size,
            modes=parsed_modes,
            include_conferences=args.include_conferences,
            include_arxiv_conferences=args.include_arxiv_conferences,
            conf_limit=None if args.conf_limit == 0 else args.conf_limit,
            workers=args.workers,
            fetch_remote=not args.no_fetch,
            days=args.days,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.command == "apply":
        if not args.results and args.editorial is None:
            parser.error("apply requires at least one --results or --editorial file")
        res = apply_results(
            args.results,
            editorial_path=args.editorial,
            model_label=args.model_label,
            days=args.days,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        res = sync_recent_digests_deterministic(days=args.days)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
