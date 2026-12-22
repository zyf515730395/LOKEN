"""Structured canonical archive format (v2) with seamless v1 legacy compatibility."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import re
from typing import Any, Mapping

from papers.candidate_ledger import atomic_write_json, normalize_arxiv_id


ARCHIVE_SCHEMA_VERSION = 2
LEGACY_ENTRY_PATTERN = re.compile(
    r"^\|\*\*(?P<date>[^*]+)\*\*\|\*\*(?P<title>.*?)\*\*\|"
    r"(?P<authors>.*?)\|\[(?P<pdf_label>[^]]+)]\((?P<pdf_url>[^)]+)\)\|"
    r"(?P<code>.*?)\|$"
)


def parse_legacy_pipe_entry(paper_id: str, entry: str) -> dict[str, Any]:
    match = LEGACY_ENTRY_PATTERN.match(entry.strip())
    if match is None:
        raise ValueError(f"Unexpected paper entry for {paper_id}: {entry[:100]}")
    values = match.groupdict()
    published = dt.date.fromisoformat(values["date"])
    code_match = re.search(r"\[[^]]*]\(([^)]+)\)", values["code"])
    paper_url = values["pdf_url"].replace("http://arxiv.org/", "https://arxiv.org/")
    return {
        "id": paper_id,
        "date": published.isoformat(),
        "title": " ".join(values["title"].replace("&#124;", "|").split()),
        "authors": " ".join(values["authors"].replace("&#124;", "|").split()),
        "paper_url": paper_url,
        "code_url": code_match.group(1) if code_match else None,
    }


def format_legacy_pipe_entry(record: Mapping[str, Any]) -> str:
    paper_id = str(record["id"])
    date_str = (
        record["date"].isoformat()
        if isinstance(record["date"], dt.date)
        else str(record["date"])
    )
    title = str(record["title"]).replace("|", "&#124;")
    authors = str(record.get("authors") or "-").replace("|", "&#124;")
    paper_url = str(record["paper_url"])
    code_url = record.get("code_url")
    code_cell = f"[link]({code_url})" if code_url else "null"
    return f"|**{date_str}**|**{title}**|{authors}|[{paper_id}]({paper_url})|{code_cell}|\n"


def normalize_archive_dict(
    raw_archive: Mapping[str, Any],
    topic_alias_map: Mapping[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Normalize either v1 (topic -> id -> pipe_str) or v2 ({version:2, papers:{...}}) into id -> record."""
    papers: dict[str, dict[str, Any]] = {}
    if raw_archive.get("version") == ARCHIVE_SCHEMA_VERSION and isinstance(
        raw_archive.get("papers"), Mapping
    ):
        for raw_id, item in raw_archive["papers"].items():
            if not isinstance(item, Mapping):
                raise ValueError(f"Invalid v2 archive paper: {raw_id}")
            paper_id = normalize_arxiv_id(str(raw_id))
            dt.date.fromisoformat(str(item["date"]))
            raw_topics = item.get("topics", [])
            if not isinstance(raw_topics, (list, tuple)):
                raise ValueError(f"Invalid archive topics for {paper_id}")
            topics = list(
                dict.fromkeys(
                    topic_alias_map.get(t, t) if topic_alias_map else t
                    for t in raw_topics
                    if not topic_alias_map or t in topic_alias_map
                )
            )
            papers[paper_id] = {
                "id": paper_id,
                "date": str(item["date"]),
                "title": " ".join(str(item["title"]).split()),
                "authors": " ".join(str(item.get("authors", "")).split()),
                "paper_url": str(item["paper_url"]).replace(
                    "http://arxiv.org/", "https://arxiv.org/"
                ),
                "code_url": item.get("code_url") or None,
                "topics": topics,
            }
        return papers

    for topic, entries in raw_archive.items():
        if not isinstance(entries, Mapping):
            raise ValueError(f"Invalid legacy archive topic bucket: {topic}")
        mapped_topic = topic_alias_map.get(topic, topic) if topic_alias_map else topic
        if topic_alias_map and topic not in topic_alias_map:
            continue
        for raw_id, entry_value in entries.items():
            paper_id = normalize_arxiv_id(str(raw_id))
            if isinstance(entry_value, str):
                parsed = parse_legacy_pipe_entry(paper_id, entry_value)
            elif isinstance(entry_value, Mapping):
                parsed = {
                    "id": paper_id,
                    "date": str(entry_value["date"]),
                    "title": " ".join(str(entry_value["title"]).split()),
                    "authors": " ".join(str(entry_value.get("authors", "")).split()),
                    "paper_url": str(entry_value["paper_url"]),
                    "code_url": entry_value.get("code_url") or None,
                }
            else:
                raise ValueError(f"Invalid archive entry: {paper_id}")
            existing = papers.get(paper_id)
            if existing is None:
                papers[paper_id] = {**parsed, "topics": [mapped_topic]}
            else:
                if mapped_topic not in existing["topics"]:
                    existing["topics"].append(mapped_topic)
    return papers


def build_v2_archive_payload(papers: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    serialized: dict[str, dict[str, Any]] = {}
    for paper_id in sorted(papers):
        item = papers[paper_id]
        entry: dict[str, Any] = {
            "date": (
                item["date"].isoformat()
                if isinstance(item["date"], dt.date)
                else str(item["date"])
            ),
            "title": " ".join(str(item["title"]).split()),
            "authors": " ".join(str(item.get("authors", "")).split()),
            "paper_url": str(item["paper_url"]).replace(
                "http://arxiv.org/", "https://arxiv.org/"
            ),
            "topics": list(dict.fromkeys(item.get("topics", ()))),
        }
        if item.get("code_url"):
            entry["code_url"] = str(item["code_url"])
        serialized[paper_id] = entry
    return {
        "version": ARCHIVE_SCHEMA_VERSION,
        "papers": serialized,
    }


def export_legacy_topic_map(
    raw_archive: Mapping[str, Any], *, publication_dates: Mapping[str, dt.date] | None = None,
) -> dict[str, dict[str, str]]:
    """Export legacy topic -> id -> pipe_str view for togos-papers.json backward compatibility."""
    papers = normalize_archive_dict(raw_archive)
    by_topic: dict[str, dict[str, str]] = {}
    for paper_id, record in papers.items():
        if publication_dates and paper_id in publication_dates:
            record["date"] = publication_dates[paper_id]
        pipe_row = format_legacy_pipe_entry(record)
        for topic in record.get("topics", ()):
            by_topic.setdefault(topic, {})[paper_id] = pipe_row
    return by_topic


def load_archive_file(path: str | Path) -> dict[str, Any]:
    archive_path = Path(path)
    if not archive_path.is_file():
        return {"version": ARCHIVE_SCHEMA_VERSION, "papers": {}}
    return json.loads(archive_path.read_text(encoding="utf-8"))


def save_archive_file(
    path: str | Path,
    papers_or_payload: Mapping[str, Any],
    *,
    topic_alias_map: Mapping[str, str] | None = None,
) -> None:
    if papers_or_payload.get("version") == ARCHIVE_SCHEMA_VERSION and isinstance(
        papers_or_payload.get("papers"), Mapping
    ):
        normalized = normalize_archive_dict(papers_or_payload, topic_alias_map)
    else:
        normalized = normalize_archive_dict(papers_or_payload, topic_alias_map)
    atomic_write_json(path, build_v2_archive_payload(normalized), pretty=True)
