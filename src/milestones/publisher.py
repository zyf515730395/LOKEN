"""Maintain legacy snapshots and build the unified model search index."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import bleach
import markdown
import yaml

from .catalog import (
    find_family,
    iter_families,
    load_milestone_catalog,
)
from papers.candidate_ledger import atomic_write_json
from shared.rendering import render_note_content
from shared.search_index import SearchDocument

DEFAULT_READINGS_DIR = Path(__file__).resolve().parents[2] / "content" / "milestones" / "readings"


DEEP_READING_FIELDS = (
    ("版本", "版本"),
    ("训练数据", "训练数据"),
    ("VAE 结构", "VAE 结构"),
    ("Text Encoder", "Text Encoder"),
    ("生成主体网络", "生成主体网络"),
    ("训练 Trick", "训练 Trick"),
    ("新提出的创新点", "新提出的创新点"),
    ("局限性", "局限性"),
)
FRONT_MATTER_PATTERN = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
H2_PATTERN = re.compile(r"^##\s+(.+?)\s*$")
H3_PATTERN = re.compile(r"^###\s+(.+?)\s*$")
CELL_TAGS = {"a", "br", "code", "em", "li", "ol", "p", "strong", "ul"}
CELL_ATTRIBUTES = {"a": ["href", "title", "target", "rel"]}


def build_milestone_search_documents(catalog: dict[str, Any]) -> list[SearchDocument]:
    documents = []
    for topic, family in iter_families(catalog):
        if family["page_status"] != "ready":
            continue
        release_dates = [release["release_date"] for release in family.get("releases", [])]
        documents.append(
            SearchDocument(
                id=f"model:{family['slug']}",
                title=family["name"],
                url=f"milestone-models/{family['slug']}.html",
                topics=(topic["navigation_topic"],),
                tags=tuple(name for release in family["releases"] for name in release["variants"]),
                section="milestones",
                kind="model",
                published_at=max(release_dates) if release_dates else None,
            )
        )
    return documents


class MilestoneNoteError(ValueError):
    """Raised when a local milestone Markdown document is ambiguous or invalid."""


def split_markdown_document(content: str) -> tuple[dict[str, Any], str]:
    match = FRONT_MATTER_PATTERN.match(content)
    if match is None:
        return {}, content
    try:
        metadata = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as error:
        raise MilestoneNoteError(f"Invalid Markdown front matter: {error}") from error
    if not isinstance(metadata, dict):
        raise MilestoneNoteError("Markdown front matter must be a mapping")
    return metadata, content[match.end() :]


def extract_deep_reading(body: str) -> dict[str, str] | None:
    """Extract fixed third-level sections from the 文章精读 block."""
    lines = body.splitlines()
    in_deep_reading = False
    current_heading: str | None = None
    sections: dict[str, list[str]] = {}
    for line in lines:
        h2_match = H2_PATTERN.match(line)
        if h2_match:
            heading = h2_match.group(1).strip()
            if heading == "文章精读":
                in_deep_reading = True
                current_heading = None
                continue
            if in_deep_reading:
                break
        if not in_deep_reading:
            continue
        h3_match = H3_PATTERN.match(line)
        if h3_match:
            heading = h3_match.group(1).strip()
            current_heading = heading if heading in dict(DEEP_READING_FIELDS) else None
            if current_heading:
                sections.setdefault(current_heading, [])
            continue
        if current_heading:
            sections[current_heading].append(line)
    if not in_deep_reading:
        return None
    return {
        heading: "\n".join(sections.get(heading, [])).strip()
        for heading, _ in DEEP_READING_FIELDS
    }


def render_cell(markdown_content: str) -> str:
    if not markdown_content.strip():
        return '<span class="milestone-value is-undisclosed">/</span>'
    rendered = markdown.markdown(markdown_content, extensions=["extra", "sane_lists"])
    cleaned = bleach.clean(
        rendered,
        tags=CELL_TAGS,
        attributes=CELL_ATTRIBUTES,
        protocols={"http", "https", "mailto"},
        strip=True,
    )
    return bleach.linkify(cleaned)


def _release_note_candidates(
    notes_root: Path, topic_name: str, note_id: str
) -> list[Path]:
    topic_directory = notes_root / topic_name
    if not topic_directory.is_dir():
        return []
    prefix = f"[{note_id}] "
    return sorted(
        path for path in topic_directory.glob("*.md") if path.name.startswith(prefix)
    )


def load_release_note(
    notes_root: Path,
    topic_name: str,
    family_slug: str,
    release: dict[str, Any],
) -> dict[str, Any] | None:
    """Load a release note, preferring explicit family/release front matter."""
    candidates = _release_note_candidates(notes_root, topic_name, release["note_id"])
    explicit: list[tuple[Path, str, dict[str, Any], str]] = []
    fallback: list[tuple[Path, str, dict[str, Any], str]] = []
    for path in candidates:
        content = path.read_text(encoding="utf-8")
        metadata, body = split_markdown_document(content)
        item = (path, content, metadata, body)
        if (
            metadata.get("milestone_family") == family_slug
            and metadata.get("milestone_release") == release["slug"]
        ):
            explicit.append(item)
        elif not metadata.get('milestone_family') and not metadata.get('milestone_release'):
            fallback.append(item)
    selected = explicit or fallback
    if len(selected) > 1:
        names = ", ".join(item[0].name for item in selected)
        raise MilestoneNoteError(
            f"Multiple notes match {family_slug}/{release['slug']}: {names}"
        )
    if not selected:
        return None
    path, content, metadata, body = selected[0]
    deep_reading = extract_deep_reading(body)
    return {
        "path": path,
        "content": content,
        "metadata": metadata,
        "body": body,
        "deep_reading": deep_reading,
        "ready": deep_reading is not None,
    }


def release_notes(
    notes_root: Path, topic: dict[str, Any], family: dict[str, Any]
) -> dict[str, dict[str, Any] | None]:
    return {
        release["slug"]: load_release_note(
            notes_root,
            topic["name"],
            family["slug"],
            release,
        )
        for release in family["releases"]
    }


def sync_family_reading_snapshot(
    family: dict[str, Any],
    notes: dict[str, dict[str, Any] | None],
    readings_dir: Path = DEFAULT_READINGS_DIR,
) -> Path:
    """Archive approved editorial material separately from the published data."""
    readings_dir.mkdir(parents=True, exist_ok=True)
    releases_payload: dict[str, dict[str, Any]] = {}
    for release in family["releases"]:
        slug = release["slug"]
        note = notes.get(slug)
        if not note or not note.get("ready"):
            continue
        if "article_html" in note and "fields_html" in note:
            releases_payload[slug] = {
                "ready": True,
                "article_html": note["article_html"],
                "fields_html": note["fields_html"],
            }
        else:
            deep = note.get("deep_reading") or {}
            releases_payload[slug] = {
                "ready": True,
                "article_html": render_note_content(note["content"]),
                "fields_html": {
                    heading: render_cell(deep.get(heading, ""))
                    for heading, _ in DEEP_READING_FIELDS
                },
            }
    snapshot_path = readings_dir / f"{family['slug']}.json"
    atomic_write_json(
        snapshot_path,
        {
            "version": 1,
            "family": family["slug"],
            "releases": releases_payload,
        },
        pretty=True,
    )
    return snapshot_path


def load_snapshot_release_notes(
    family: dict[str, Any], readings_dir: Path = DEFAULT_READINGS_DIR
) -> dict[str, dict[str, Any] | None]:
    snapshot_path = readings_dir / f"{family['slug']}.json"
    if not snapshot_path.is_file():
        return {release["slug"]: None for release in family["releases"]}
    payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    saved = payload.get("releases", {}) if isinstance(payload, dict) else {}
    result: dict[str, dict[str, Any] | None] = {}
    for release in family["releases"]:
        slug = release["slug"]
        item = saved.get(slug)
        if isinstance(item, dict) and item.get("ready"):
            result[slug] = {
                "ready": True,
                "article_html": item["article_html"],
                "fields_html": item.get("fields_html", {}),
                "deep_reading": {},
            }
        else:
            result[slug] = None
    return result


def publish_milestone_models(
    catalog_path: str | Path,
    notes_root: str | Path | None,
    output_root: str | Path,
    only_family: str | None = None,
    *,
    readings_dir: Path = DEFAULT_READINGS_DIR,
) -> dict[str, int]:
    """Render every ready family, syncing public reading snapshots when local notes are supplied."""
    catalog = load_milestone_catalog(catalog_path)
    notes_path = Path(notes_root) if notes_root else None
    destination = Path(output_root).resolve()
    site = destination.parent if destination.name == "milestone-models" else destination
    if (site / ".git").exists() or site == site.parent:
        raise MilestoneNoteError("Choose a build directory for the shared site, e.g. dist/milestone-models")
    published = 0
    ready_notes = 0
    families = (
        [find_family(catalog, only_family)]
        if only_family
        else list(iter_families(catalog))
    )
    for topic, family in families:
        if family["page_status"] != "ready":
            continue
        if notes_path is not None and notes_path.is_dir():
            notes = release_notes(notes_path, topic, family)
            sync_family_reading_snapshot(family, notes, readings_dir=readings_dir)
        else:
            notes = load_snapshot_release_notes(family, readings_dir=readings_dir)
        ready_notes += sum(bool(note and note["ready"]) for note in notes.values())
        published += 1
    # One renderer for all routes, including the legacy manual refresh command.
    from papers.__main__ import build
    build(site, milestone_catalog_path=catalog_path, readings_dir=readings_dir)
    return {"published_families": published, "ready_release_notes": ready_notes}
