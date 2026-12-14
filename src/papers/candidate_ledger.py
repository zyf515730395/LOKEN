"""Persist the sharded public candidate ledger used by cloud collection and local curation."""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping


LEDGER_VERSION = 1
SHARD_LEDGER_VERSION = 2
ARXIV_VERSION = re.compile(r"v\d+$")
ARXIV_NUMERIC_ID = re.compile(r"^(\d{2})(\d{2})\.\d{4,5}$")
YEAR_MONTH_PREFIX = re.compile(r"^(\d{4}-\d{2})")
SHARD_NAME_PATTERN = re.compile(r"^(?:\d{4}-\d{2}|legacy)$")
VALID_STATUSES = {"pending", "accepted", "rejected"}

ACCEPTED_KEEP_FIELDS = (
    "id",
    "title",
    "authors",
    "published",
    "updated",
    "paper_url",
    "pdf_url",
    "code_url",
    "display_id",
    "matched_topics",
    "subtopics",
    "sources",
    "hf_daily",
    "status",
    "selected_topic",
    "collected_at",
    "reviewed_at",
)

REJECTED_KEEP_FIELDS = (
    "id",
    "title",
    "published",
    "updated",
    "matched_topics",
    "sources",
    "hf_daily",
    "status",
    "selected_topic",
    "collected_at",
    "reviewed_at",
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def normalize_arxiv_id(paper_id: str) -> str:
    return ARXIV_VERSION.sub("", paper_id.strip())


def publication_date(entry: Mapping[str, Any]) -> dt.date | None:
    value = entry.get("published")
    if not isinstance(value, str):
        return None
    try:
        published = dt.date.fromisoformat(value)
    except ValueError:
        return None
    return published if published.isoformat() == value else None


def empty_ledger() -> dict[str, Any]:
    return {
        "version": LEDGER_VERSION,
        "updated_at": None,
        "papers": {},
        "collection_cursors": {},
    }


def atomic_write_json(
    path: str | Path, payload: Mapping[str, Any] | list[Any], *, pretty: bool = True
) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    content = serialize_json(payload, pretty=pretty)
    if destination.is_file():
        try:
            if destination.read_text(encoding="utf-8") == content:
                return
        except OSError:
            pass
    temporary = destination.with_name(f".{destination.name}.tmp-{os.getpid()}")
    temporary.write_text(content, encoding="utf-8", newline="\n")
    os.replace(temporary, destination)


def serialize_json(payload: Mapping[str, Any] | list[Any], *, pretty: bool = True) -> str:
    content = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2 if pretty else None,
        sort_keys=True,
        separators=None if pretty else (",", ":"),
    )
    return content + "\n"


def shard_key_for_entry(paper_id: str, entry: Mapping[str, Any]) -> str:
    for field in ("collected_at", "published", "updated"):
        value = entry.get(field)
        if isinstance(value, str):
            match = YEAR_MONTH_PREFIX.match(value)
            if match:
                return match.group(1)
    match = ARXIV_NUMERIC_ID.match(paper_id)
    if match:
        year = 2000 + int(match.group(1))
        month = int(match.group(2))
        if 1 <= month <= 12:
            return f"{year:04d}-{month:02d}"
    return "legacy"


def slim_public_entry(paper_id: str, entry: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split a ledger record into slim public metadata and optional cold audit fields."""
    status = entry.get("status")
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid candidate ledger entry status: {paper_id}")
    if status == "pending":
        return copy.deepcopy(dict(entry)), {}

    keep_keys = set(ACCEPTED_KEEP_FIELDS if status == "accepted" else REJECTED_KEEP_FIELDS)
    if status == "accepted" and paper_id.startswith("hf-"):
        keep_keys.add("abstract")
    migration = entry.get("topic_migration")
    if (
        status == "rejected"
        and isinstance(migration, dict)
        and "hf_reopened" not in migration
    ):
        keep_keys.add("topic_migration")
        if entry.get("decision_reason"):
            keep_keys.add("decision_reason")

    slim: dict[str, Any] = {}
    cold: dict[str, Any] = {}
    for key, value in entry.items():
        if key in keep_keys and value is not None and value != [] and value != {}:
            slim[key] = copy.deepcopy(value)
        elif key in keep_keys and key in {"selected_topic", "collected_at", "reviewed_at"}:
            slim[key] = None
        elif value not in (None, "", [], {}):
            cold[key] = copy.deepcopy(value)
    slim["id"] = paper_id
    slim["status"] = status
    return slim, cold


def _resolve_ledger_target(path: str | Path) -> Path:
    target = Path(path)
    if target.name == "arxiv-candidates.json" and not target.exists():
        sibling = target.with_name("ledger")
        if sibling.exists():
            return sibling
    return target


def ledger_digest(path: str | Path) -> str:
    """Order-independent content digest across either a sharded directory or flat JSON."""
    target = _resolve_ledger_target(path)
    hasher = hashlib.sha256()
    if target.is_dir():
        files = sorted(p for p in target.rglob("*.json") if p.is_file())
        for file_path in files:
            rel = file_path.relative_to(target).as_posix()
            hasher.update(rel.encode("utf-8") + b"\0")
            hasher.update(file_path.read_bytes() + b"\0")
        return hasher.hexdigest()
    if target.is_file():
        hasher.update(target.read_bytes())
        return hasher.hexdigest()
    return hasher.hexdigest()


def load_candidate_ledger(path: str | Path) -> dict[str, Any]:
    ledger_path = _resolve_ledger_target(path)
    if not ledger_path.exists():
        return empty_ledger()
    if ledger_path.is_dir():
        return _load_sharded_ledger(ledger_path)
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid candidate ledger: {ledger_path}") from error
    return _validate_loaded_ledger(ledger, ledger_path)


def _load_sharded_ledger(directory: Path) -> dict[str, Any]:
    state_path = directory / "state.json"
    if not state_path.is_file():
        return empty_ledger()
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid candidate ledger state: {state_path}") from error
    if not isinstance(state, dict) or state.get("version") != SHARD_LEDGER_VERSION:
        raise ValueError(f"Unsupported sharded ledger schema: {state_path}")
    papers: dict[str, dict[str, Any]] = {}
    shards_dir = directory / "shards"
    if shards_dir.is_dir():
        for shard_file in sorted(shards_dir.glob("*.json")):
            if not SHARD_NAME_PATTERN.match(shard_file.stem):
                raise ValueError(f"Unexpected candidate shard file: {shard_file}")
            try:
                shard_payload = json.loads(shard_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise ValueError(f"Invalid candidate shard: {shard_file}") from error
            if (
                not isinstance(shard_payload, dict)
                or shard_payload.get("version") != SHARD_LEDGER_VERSION
                or not isinstance(shard_payload.get("papers"), dict)
            ):
                raise ValueError(f"Invalid candidate shard schema: {shard_file}")
            for paper_id, entry in shard_payload["papers"].items():
                if paper_id in papers:
                    raise ValueError(f"Duplicate paper across candidate shards: {paper_id}")
                papers[paper_id] = entry

    assembled: dict[str, Any] = {
        key: value
        for key, value in state.items()
        if key != "version"
    }
    assembled["version"] = LEDGER_VERSION
    assembled["papers"] = papers
    assembled.setdefault("updated_at", None)
    assembled.setdefault("collection_cursors", {})
    return _validate_loaded_ledger(assembled, directory)


def _validate_loaded_ledger(ledger: Any, source: Path) -> dict[str, Any]:
    if (
        not isinstance(ledger, dict)
        or ledger.get("version") != LEDGER_VERSION
        or not isinstance(ledger.get("papers"), dict)
    ):
        raise ValueError(f"Unsupported candidate ledger schema: {source}")
    for paper_id, entry in ledger["papers"].items():
        if not isinstance(entry, dict) or entry.get("status") not in VALID_STATUSES:
            raise ValueError(f"Invalid candidate ledger entry: {paper_id}")
    if not isinstance(ledger.get("collection_cursors", {}), dict):
        raise ValueError(f"Invalid collection cursors: {source}")
    return ledger


def save_candidate_ledger(
    path: str | Path,
    ledger: Mapping[str, Any],
    *,
    cold_archive_dir: Path | None = None,
) -> None:
    """Persist the candidate ledger to sharded storage (or flat file if explicitly a .json file)."""
    target = Path(path)
    if target.suffix == ".json" and target.name != "arxiv-candidates.json":
        atomic_write_json(target, dict(ledger))
        return
    if target.name == "arxiv-candidates.json":
        if target.is_file() and not target.with_name("ledger").is_dir():
            atomic_write_json(target, dict(ledger))
            return
        target = target.with_name("ledger")

    shards_dir = target / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    offloaded: dict[str, dict[str, Any]] = {}

    papers = ledger.get("papers", {})
    if not isinstance(papers, dict):
        raise ValueError("Candidate ledger papers must be a mapping")
    for paper_id, entry in papers.items():
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid candidate entry: {paper_id}")
        slim, cold = slim_public_entry(paper_id, entry)
        shard = shard_key_for_entry(paper_id, slim)
        grouped.setdefault(shard, {})[paper_id] = slim
        if cold:
            offloaded[paper_id] = cold

    if offloaded and cold_archive_dir is not None:
        cold_archive_dir.mkdir(parents=True, exist_ok=True)
        cold_file = cold_archive_dir / "candidates-cold.json"
        existing_cold: dict[str, Any] = {}
        if cold_file.is_file():
            try:
                loaded = json.loads(cold_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing_cold = loaded
            except (OSError, json.JSONDecodeError):
                existing_cold = {}
        for paper_id, cold_fields in offloaded.items():
            merged_cold = dict(existing_cold.get(paper_id, {}))
            merged_cold.update(cold_fields)
            existing_cold[paper_id] = merged_cold
        atomic_write_json(cold_file, existing_cold, pretty=False)

    expected_files: set[str] = set()
    for shard, shard_papers in sorted(grouped.items()):
        filename = f"{shard}.json"
        expected_files.add(filename)
        atomic_write_json(
            shards_dir / filename,
            {
                "version": SHARD_LEDGER_VERSION,
                "shard": shard,
                "papers": shard_papers,
            },
            pretty=True,
        )

    for existing in shards_dir.glob("*.json"):
        if existing.name not in expected_files:
            existing.unlink(missing_ok=True)

    state_payload: dict[str, Any] = {
        key: copy.deepcopy(value)
        for key, value in ledger.items()
        if key not in {"papers", "version"}
    }
    state_payload["version"] = SHARD_LEDGER_VERSION
    state_payload.setdefault("updated_at", None)
    state_payload.setdefault("collection_cursors", {})
    atomic_write_json(target / "state.json", state_payload, pretty=True)


def archive_ids(archive: Mapping[str, Any]) -> set[str]:
    if archive.get("version") == 2 and isinstance(archive.get("papers"), Mapping):
        return {normalize_arxiv_id(paper_id) for paper_id in archive["papers"]}
    return {
        normalize_arxiv_id(paper_id)
        for entries in archive.values()
        if isinstance(entries, Mapping)
        for paper_id in entries
    }


def merge_sources(target: dict, record: dict) -> None:
    """Discovery provenance is a union, never a replacement of paper identity."""
    target["sources"] = sorted(
        set(target.get("sources", ["arxiv"])) | set(record.get("sources", ["arxiv"]))
    )
    if record.get("hf_daily"):
        old = target.get("hf_daily", {})
        merged_hf = {**record["hf_daily"]}
        for key, value in old.items():
            if key == "dates":
                continue
            if value not in (None, "", [], {}) and key not in merged_hf:
                merged_hf[key] = value
        # Preserve authoritative original evidence hash and url when already recorded.
        for pinned in ("url", "evidence_sha256"):
            if old.get(pinned):
                merged_hf[pinned] = old[pinned]
        merged_hf["dates"] = sorted(
            set(old.get("dates", [])) | set(record["hf_daily"].get("dates", []))
        )
        target["hf_daily"] = merged_hf


def reopen_depth_candidate(entry: dict, record: dict) -> dict:
    """Pure, one-time replay of the 2026-11-09 source exclusion becoming stale."""
    migration = entry.get("topic_migration", {})
    evidence = record.get("hf_daily", {})
    if (
        entry.get("status") != "rejected"
        or entry.get("selected_topic") is not None
        or migration.get("date") != "2026-11-09"
        or migration.get("reason")
        != "User removed depth-only papers without HF or tracked-conference provenance"
        or migration.get("previous_status") not in (None, "pending", "accepted")
        or "hf_reopened" in migration
        or entry.get("decision_reason")
        != "User scope change: depth-only, neither HF nor tracked conference"
        or "huggingface" not in record.get("sources", [])
        or entry.get("id") != record.get("id")
    ):
        return entry
    url = evidence.get("url", "")
    match = re.fullmatch(
        r"https://huggingface\.co/papers/(\d{4}\.\d{4,5}(?:v\d+)?)", url
    )
    title, abstract = record.get("title"), record.get("abstract")
    days = evidence.get("dates")
    if (
        not match
        or normalize_arxiv_id(match[1]) != entry["id"]
        or not isinstance(title, str)
        or not title.strip()
        or not isinstance(abstract, str)
        or not abstract.strip()
        or not isinstance(days, list)
        or not days
        or evidence.get("evidence_sha256")
        != hashlib.sha256(
            (" ".join(title.split()) + "\0" + abstract).encode()
        ).hexdigest()
    ):
        return entry
    try:
        if any(
            not isinstance(day, str) or dt.date.fromisoformat(day).isoformat() != day
            for day in days
        ):
            return entry
    except ValueError:
        return entry
    canonical = entry.get("recheck_decisions", {}).get("3D Gen&Recon")
    migration_rejection = (
        isinstance(canonical, dict)
        and canonical.get("accept") is False
        and canonical.get("reason")
        == "User excluded depth-only paper without HF or tracked conference"
    )
    if isinstance(canonical, dict) and canonical.get("accept") is False and not migration_rejection:
        return entry
    result = copy.deepcopy(entry)
    audit = {
        "source": copy.deepcopy(evidence),
        "previous_status": entry["status"],
        "previous_selected_topic": entry.get("selected_topic"),
        "previous_decision_reason": entry["decision_reason"],
    }
    if migration_rejection:
        audit["previous_canonical_decision"] = result["recheck_decisions"].pop(
            "3D Gen&Recon"
        )
    result["topic_migration"]["hf_reopened"] = audit
    result.update(
        status="pending",
        selected_topic=None,
        decision_reason="HF source verified after depth scope migration; pending review",
    )
    result["subtopics"] = list(
        dict.fromkeys([*result.get("subtopics", []), "Depth Estimation"])
    )
    for field in ("title", "abstract", "authors", "updated", "paper_url", "pdf_url"):
        if not result.get(field) and field in record:
            result[field] = record[field]
    return result


def merge_collected_candidates(
    archive: dict[str, Any],
    ledger: dict[str, Any],
    paper_records: list[dict[str, Any]],
    topics: list[str],
) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Merge public arXiv/HF records while preserving prior review decisions."""
    next_archive = copy.deepcopy(archive)
    if next_archive.get("version") != 2:
        for topic in topics:
            next_archive.setdefault(topic, {})
    next_ledger = copy.deepcopy(ledger)
    papers = next_ledger["papers"]
    existing_ids = archive_ids(archive)
    collected_at = utc_now()
    added = 0

    merged: dict[str, dict[str, Any]] = {}
    from papers.scope import excluded
    from papers.paths import CONFIG
    import yaml

    scope_config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    for record in paper_records:
        if excluded(scope_config, normalize_arxiv_id(record["id"]), record.get("title", "")):
            continue
        paper_id = normalize_arxiv_id(record["id"])
        item = merged.setdefault(
            paper_id,
            {
                **record,
                "id": paper_id,
                "matched_topics": [],
                "archive_rows": {},
            },
        )
        is_arxiv = "arxiv" in record.get("sources", ["arxiv"])
        if is_arxiv:
            for field in ("title", "abstract", "authors", "updated", "paper_url", "pdf_url"):
                item[field] = record[field]
        if record.get("published") and (is_arxiv or not item.get("published")):
            item["published"] = record["published"]
        merge_sources(item, record)
        topic = record["topic"]
        if topic not in item["matched_topics"]:
            item["matched_topics"].append(topic)
        if "archive_row" in record and (is_arxiv or topic not in item["archive_rows"]):
            item["archive_rows"][topic] = record["archive_row"]

    for paper_id, record in merged.items():
        entry = papers.get(paper_id)
        legacy = entry is None and paper_id in existing_ids
        if legacy and not (record.get("hf_daily") or publication_date(record)):
            continue
        if entry is None:
            entry = {
                "id": paper_id,
                "title": record["title"],
                "abstract": record["abstract"],
                "authors": record["authors"],
                "updated": record["updated"],
                "paper_url": record["paper_url"],
                "pdf_url": record["pdf_url"],
                "matched_topics": [],
                "archive_rows": {},
                "status": "pending",
                "selected_topic": None,
                "decision_reason": None,
                "collected_at": collected_at,
                "reviewed_at": None,
            }
            papers[paper_id] = entry
            entry["sources"] = list(record.get("sources", ["arxiv"]))
            if legacy:
                from papers.site import lookup_archive_paper

                old = lookup_archive_paper(archive, paper_id)
                entry.update(
                    title=old["title"],
                    authors=old["authors"],
                    updated=old["date"].isoformat(),
                    paper_url=old["paper_url"],
                    matched_topics=list(old["topics"]),
                    status="accepted",
                    selected_topic=old["topics"][0],
                    decision_reason="Preserved existing published archive membership",
                    collected_at=None,
                    sources=["arxiv"],
                )
            else:
                added += 1

        entry = reopen_depth_candidate(entry, record)
        papers[paper_id] = entry
        hf_only = record.get("sources") == ["huggingface"]
        if not hf_only:
            for field in ("title", "authors", "updated", "paper_url", "pdf_url"):
                if field in record:
                    entry[field] = record[field]
            if entry.get("status") == "pending" and "abstract" in record:
                entry["abstract"] = record["abstract"]
        if record.get("published") and (not hf_only or not entry.get("published")):
            entry["published"] = record["published"]
        if record.get("code_url") and not entry.get("code_url"):
            entry["code_url"] = record["code_url"]
        merge_sources(entry, record)
        if record.get("display_id"):
            entry.setdefault("display_id", record["display_id"])
        entry["matched_topics"] = sorted(
            set(entry.get("matched_topics", [])) | set(record["matched_topics"])
        )
        if entry.get("status") == "pending" and record.get("archive_rows"):
            entry["archive_rows"] = {
                **entry.get("archive_rows", {}),
                **(
                    {
                        k: v
                        for k, v in record["archive_rows"].items()
                        if k not in entry.get("archive_rows", {})
                    }
                    if hf_only
                    else record["archive_rows"]
                ),
            }

    next_ledger["updated_at"] = collected_at
    return next_archive, next_ledger, added
