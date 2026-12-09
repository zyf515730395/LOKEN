"""Month-sharded structured truth store for published arXiv paper summaries."""

from __future__ import annotations

import html
import json
from pathlib import Path
import re
from typing import Any, Mapping

from papers import paths
from papers.candidate_ledger import atomic_write_json, normalize_arxiv_id
from .models import PaperSummary, PaperSummaryError


SUMMARY_STORE_VERSION = 1
ARXIV_ID_PARTS = re.compile(r"^(\d{2})(\d{2})\.\d{4,5}$")
SHARD_NAME = re.compile(r"^(?:\d{4}-\d{2}|legacy)$")


def shard_for_arxiv_id(paper_id: str) -> str:
    normalized = normalize_arxiv_id(paper_id)
    match = ARXIV_ID_PARTS.match(normalized)
    if match:
        year = 2000 + int(match.group(1))
        month = int(match.group(2))
        if 1 <= month <= 12:
            return f"{year:04d}-{month:02d}"
    return "legacy"


def validate_summary_dict(paper_id: str, value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise PaperSummaryError("invalid_summary_store", f"invalid summary entry: {paper_id}")
    one_sentence = value.get("one_sentence")
    problem = value.get("problem")
    contributions = value.get("contributions")
    if (
        not isinstance(one_sentence, str)
        or not one_sentence.strip()
        or not isinstance(problem, str)
        or not problem.strip()
        or not isinstance(contributions, (list, tuple))
        or not contributions
        or any(not isinstance(item, str) or not item.strip() for item in contributions)
    ):
        raise PaperSummaryError("invalid_summary_store", f"malformed summary fields: {paper_id}")
    return {
        "one_sentence": " ".join(one_sentence.split()),
        "problem": " ".join(problem.split()),
        "contributions": [" ".join(item.split()) for item in contributions],
    }


def load_all_summaries(summaries_dir: str | Path = paths.SUMMARIES) -> dict[str, dict[str, Any]]:
    directory = Path(summaries_dir)
    if not directory.is_dir():
        return {}
    all_items: dict[str, dict[str, Any]] = {}
    for shard_file in sorted(directory.glob("*.json")):
        if not SHARD_NAME.match(shard_file.stem):
            continue
        try:
            payload = json.loads(shard_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise PaperSummaryError(
                "invalid_summary_store", f"cannot read summary shard: {shard_file.name}"
            ) from error
        if (
            not isinstance(payload, dict)
            or payload.get("version") != SUMMARY_STORE_VERSION
            or not isinstance(payload.get("papers"), dict)
        ):
            raise PaperSummaryError(
                "invalid_summary_store", f"invalid summary shard schema: {shard_file.name}"
            )
        for paper_id, raw in payload["papers"].items():
            all_items[paper_id] = validate_summary_dict(paper_id, raw)
    return all_items


def load_ready_summary_ids(summaries_dir: str | Path = paths.SUMMARIES) -> set[str]:
    return set(load_all_summaries(summaries_dir))


def save_summaries(
    summaries_dir: str | Path,
    items: Mapping[str, PaperSummary | Mapping[str, Any]],
    *,
    refresh: bool = False,
) -> tuple[Path, ...]:
    """Atomically insert or update summaries in their deterministic monthly shards."""
    directory = Path(summaries_dir)
    directory.mkdir(parents=True, exist_ok=True)
    by_shard: dict[str, dict[str, dict[str, Any]]] = {}
    for raw_id, summary in items.items():
        paper_id = normalize_arxiv_id(raw_id)
        if isinstance(summary, PaperSummary):
            record = {
                "one_sentence": " ".join(summary.one_sentence.split()),
                "problem": " ".join(summary.problem.split()),
                "contributions": [" ".join(c.split()) for c in summary.contributions],
            }
        else:
            record = validate_summary_dict(paper_id, summary)
        by_shard.setdefault(shard_for_arxiv_id(paper_id), {})[paper_id] = record

    touched: list[Path] = []
    for shard, updates in sorted(by_shard.items()):
        shard_path = directory / f"{shard}.json"
        existing_papers: dict[str, dict[str, Any]] = {}
        if shard_path.is_file():
            payload = json.loads(shard_path.read_text(encoding="utf-8"))
            if payload.get("version") != SUMMARY_STORE_VERSION or not isinstance(
                payload.get("papers"), dict
            ):
                raise PaperSummaryError(
                    "invalid_summary_store", f"invalid summary shard: {shard_path.name}"
                )
            existing_papers = dict(payload["papers"])
        for paper_id, record in updates.items():
            if paper_id in existing_papers and not refresh:
                existing_papers[paper_id] = record
            else:
                existing_papers[paper_id] = record
        atomic_write_json(
            shard_path,
            {
                "version": SUMMARY_STORE_VERSION,
                "shard": shard,
                "papers": existing_papers,
            },
            pretty=True,
        )
        touched.append(shard_path)
    return tuple(touched)


def render_summary_digest_html(summary: Mapping[str, Any], *, paper_id: str | None = None) -> str:
    """Render sanitized HTML matching digests.py / digest_writer.py expectations."""
    one_sentence = html.escape(str(summary["one_sentence"]))
    problem = html.escape(str(summary["problem"]))
    if paper_id and not paper_id.startswith("conf-"):
        items = "".join(f"\n<li>{html.escape(str(c))}</li>" for c in summary["contributions"])
        url = html.escape(f"https://arxiv.org/abs/{paper_id}", quote=True)
        return (
            f'\n\n<p><a href="{url}">arXiv 原文</a></p>'
            f"\n<h4>一句话结论</h4>\n<p>{one_sentence}</p>"
            f"\n<h4>解决的问题</h4>\n<p>{problem}</p>"
            f"\n<h4>创新点</h4>\n<ul>{items}\n</ul>\n"
        )
    items = "".join(f"<li>{html.escape(str(c))}</li>" for c in summary["contributions"])
    return (
        f"<h4>一句话结论</h4><p>{one_sentence}</p>"
        f"<h4>解决的问题</h4><p>{problem}</p>"
        f"<h4>创新点</h4><ul>{items}</ul>"
    )


def render_conference_summary_digest_html(summary: Mapping[str, Any]) -> str:
    """Render conference summary HTML matching legacy digest evidence hashes."""
    one_sentence = html.escape(str(summary["one_sentence"]))
    problem = html.escape(str(summary["problem"]))
    items = "".join(f"<li>{html.escape(str(c))}</li>" for c in summary["contributions"])
    return (
        f"<p>{one_sentence}</p>"
        f"<h4>解决的问题</h4><p>{problem}</p>"
        f"<h4>主要贡献</h4><ul>{items}</ul>"
    )
