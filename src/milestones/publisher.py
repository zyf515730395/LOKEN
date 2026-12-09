"""Render Milestone Models pages from the tracked catalog and local Markdown."""

from __future__ import annotations

import datetime as dt
import html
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
    render_milestone_navigation,
)
from papers.candidate_ledger import atomic_write_json
from shared.rendering import atomic_write_text, render_note_content
from shared.search_index import SearchDocument
from shared.site_shell import render_section_intro, render_site_page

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
STATUS_LABELS = {
    "released": "已发布",
    "early-access": "Early Access",
    "announced": "已宣布",
}


def build_milestone_search_documents(catalog: dict[str, Any]) -> list[SearchDocument]:
    documents = []
    for _, family in iter_families(catalog):
        if family["page_status"] != "ready":
            continue
        release_dates = [release["release_date"] for release in family.get("releases", [])]
        documents.append(
            SearchDocument(
                id=f"model:{family['slug']}",
                title=family["name"],
                url=f"milestone-models/{family['slug']}.html",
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
    """Persist public-safe rendered milestone readings for deterministic CI builds."""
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


def _theme_bootstrap() -> str:
    return """  <script>
    (() => {
      document.documentElement.classList.add("js");
      const storageKey = "arxiv-theme";
      let theme = null;
      try { theme = window.localStorage.getItem(storageKey); } catch (error) { /* unavailable */ }
      if (theme !== "light" && theme !== "dark") {
        theme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      }
      document.documentElement.dataset.theme = theme;
    })();
  </script>"""


def _status_badge(status: str) -> str:
    return (
        f'<span class="release-status status-{html.escape(status, quote=True)}">'
        f'{html.escape(STATUS_LABELS[status])}</span>'
    )


def render_family_navigation(catalog: dict[str, Any], active_family: str) -> str:
    """Group model families by the paper taxonomy and VLM/LLM."""
    import yaml
    config = yaml.safe_load((Path(__file__).resolve().parents[2] / 'config/site.yaml').read_text(encoding='utf-8'))
    groups = {label['name']: [] for label in config['paper_labels']}
    groups['VLM/LLM'] = []
    for topic, family in iter_families(catalog):
        category = topic['navigation_topic']
        if category not in groups:
            raise ValueError(f'Unknown model navigation topic: {category}')
        groups[category].append(family)
    items = []
    for category, families in groups.items():
        if not families:
            continue
        items.append(f'<details class="secondary-nav-group" open><summary>{html.escape(category)}</summary><div class="secondary-nav-links">')
        for family in sorted(families, key=lambda family: family['name'].casefold()):
            label = html.escape(family['name'])
            if family['page_status'] == 'ready':
                active_class = ' is-active' if family['slug'] == active_family else ''
                current = ' aria-current="page"' if family['slug'] == active_family else ''
                items.append(f'<a class="context-strip-link{active_class}" href="{html.escape(family["slug"], quote=True)}.html"{current}>{label}</a>')
            else:
                items.append(f'<span class="context-strip-link is-disabled" aria-disabled="true">{label}</span>')
        items.append('</div></details>')
    return (
        '<nav class="context-strip" aria-label="模型系列">\n'
        + "\n".join(items)
        + "\n  </nav>"
    )


def render_timeline(family: dict[str, Any]) -> str:
    output = [
        '<section class="milestone-panel timeline-panel" aria-labelledby="timeline-heading">',
        '  <div class="milestone-panel-heading">',
        '    <div><p>ROADMAP</p><h2 id="timeline-heading">时间线</h2></div>',
        '    <span>可横向拖动</span>',
        '  </div>',
        '  <div class="milestone-timeline-viewport" data-drag-scroll tabindex="0" '
        f'aria-label="{html.escape(family["name"], quote=True)} 时间线，使用左右方向键或拖动浏览">',
        '    <ol class="milestone-timeline">',
    ]
    for release in family["releases"]:
        variants = "".join(
            f'<li>{html.escape(variant)}</li>' for variant in release["variants"]
        )
        output.extend([
            f'      <li class="timeline-release status-{html.escape(release["status"], quote=True)}">',
            '        <span class="timeline-dot" aria-hidden="true"></span>',
            f'        <time datetime="{release["release_date"]}">{release["release_date"]}</time>',
            f'        <h3>{html.escape(release["name"])}</h3>',
            f'        {_status_badge(release["status"])}',
            f'        <ul>{variants}</ul>',
            '      </li>',
        ])
    output.extend(["    </ol>", "  </div>", "</section>"])
    return "\n".join(output)


def render_model_specimen(
    family: dict[str, Any], notes: dict[str, Any]
) -> str:
    """Render selectable official releases, initially showing the latest node."""
    tabs = []
    panels = []
    for index, release in enumerate(family["releases"]):
        selected = index == len(family["releases"]) - 1
        node_id = f'model-release-{index}'
        tabs.append(
            f'<button type="button" role="tab" id="{node_id}-tab" '
            f'aria-controls="{node_id}" aria-selected="{str(selected).lower()}" '
            f'tabindex="{0 if selected else -1}">{html.escape(release["name"])}</button>'
        )
        note = notes.get(release["slug"])
        reading = (
            f'<a href="{html.escape(family["slug"], quote=True)}-notes.html'
            f'#milestone-{html.escape(release["slug"], quote=True)}">查看精读</a>'
            if note and note.get("ready") else "精读待补充"
        )
        sources = " · ".join(
            f'<a href="{html.escape(source["url"], quote=True)}" '
            f'target="_blank" rel="noopener">官方资料 {number}</a>'
            for number, source in enumerate(release["sources"], start=1)
        )
        variants = " / ".join(html.escape(variant) for variant in release["variants"]) or "/"
        hidden = "" if selected else " hidden"
        panels.append(f"""  <div role="tabpanel" id="{node_id}" aria-labelledby="{node_id}-tab" tabindex="0"{hidden}>
    <dl class="model-specimen-data">
      <div><dt>模型</dt><dd>{html.escape(release["name"])}</dd></div>
      <div><dt>发布日期</dt><dd><time datetime="{html.escape(release["release_date"], quote=True)}">{html.escape(release["release_date"])}</time></dd></div>
      <div><dt>机构</dt><dd>{html.escape(family["organization"])}</dd></div>
      <div><dt>状态</dt><dd>{_status_badge(release["status"])}</dd></div>
      <div><dt>变体</dt><dd>{variants}</dd></div>
      <div><dt>官方来源</dt><dd>{sources}</dd></div>
      <div><dt>精读</dt><dd>{reading}</dd></div>
    </dl>
  </div>""")
    return f"""<section class="model-specimen" aria-labelledby="model-specimen-heading" data-release-selector>
  <div class="model-specimen-heading">
    <p>RELEASE NODES</p>
    <h2 id="model-specimen-heading">发布节点</h2>
  </div>
  <div class="model-release-tabs" role="tablist" aria-label="选择发布节点" hidden>
    {''.join(tabs)}
  </div>
{''.join(panels)}
</section>"""


def render_comparison_table(
    family: dict[str, Any], notes: dict[str, dict[str, Any] | None]
) -> str:
    releases_by_slug = {release["slug"]: release for release in family["releases"]}
    grouped_releases = {
        group["slug"]: [
            release
            for release in family["releases"]
            if release["comparison_group"] == group["slug"]
        ]
        for group in family["comparison_groups"]
    }
    output = [
        '<section class="milestone-panel comparison-panel" aria-labelledby="comparison-heading">',
        '  <div class="milestone-panel-heading">',
        '    <div><p>COMPARISON</p><h2 id="comparison-heading">模型对比</h2></div>',
        '    <span>内容来自本地 Markdown 精读</span>',
        '  </div>',
        '  <div class="milestone-table-scroll">',
        '    <table class="milestone-comparison-table">',
        '      <thead><tr><th scope="col">对比项</th>',
    ]
    for group in family["comparison_groups"]:
        releases = grouped_releases[group["slug"]]
        baseline = releases_by_slug[group["baseline_release"]]
        baseline_note = notes[baseline["slug"]]
        start_date = releases[0]["release_date"]
        end_date = releases[-1]["release_date"]
        date_label = start_date if start_date == end_date else f"{start_date} — {end_date}"
        source_links = " · ".join(
            f'<a href="{html.escape(source["url"], quote=True)}" target="_blank" '
            f'rel="noopener">官方资料 {index}</a>'
            for index, source in enumerate(baseline["sources"], start=1)
        )
        note_link = (
            f'<a class="milestone-note-link" href="{family["slug"]}-notes.html#milestone-{baseline["slug"]}">查看代际精读</a>'
            if baseline_note and baseline_note["ready"]
            else '<span class="milestone-note-pending">待精读</span>'
        )
        output.extend([
            '        <th scope="col" class="milestone-version-heading">',
            f'          <time datetime="{start_date}">{date_label}</time>',
            f'          <strong>{html.escape(group["name"])}</strong>',
            f'          {_status_badge(baseline["status"])}',
            f'          <span class="milestone-release-count">{len(releases)} 个官方发布节点</span>',
            f'          <div class="milestone-source-links">{source_links}</div>',
            f'          {note_link}',
            '        </th>',
        ])
    output.append("      </tr></thead>")
    output.append("      <tbody>")
    for heading, label in DEEP_READING_FIELDS:
        output.append(f'        <tr><th scope="row">{html.escape(label)}</th>')
        for group in family["comparison_groups"]:
            releases = grouped_releases[group["slug"]]
            if heading == "版本":
                version_entries = []
                for release in releases:
                    note = notes[release["slug"]]
                    if not note or not note["ready"]:
                        content = '<span class="milestone-value is-pending">待精读</span>'
                    elif "fields_html" in note:
                        content = note["fields_html"].get(heading, '<span class="milestone-value is-undisclosed">/</span>')
                    else:
                        content = render_cell(note["deep_reading"].get(heading, ""))
                    note_link = (
                        f'<a href="{family["slug"]}-notes.html#milestone-{release["slug"]}">精读</a>'
                        if note and note["ready"]
                        else ""
                    )
                    version_entries.append(
                        '<section class="milestone-minor-release">'
                        f'<header><strong>{html.escape(release["name"])}</strong>{note_link}</header>'
                        f'{content}</section>'
                    )
                cell = "".join(version_entries)
            else:
                baseline_slug = group["baseline_release"]
                baseline_note = notes[baseline_slug]
                if not baseline_note or not baseline_note["ready"]:
                    cell = '<span class="milestone-value is-pending">待精读</span>'
                elif "fields_html" in baseline_note:
                    cell = baseline_note["fields_html"].get(heading, '<span class="milestone-value is-undisclosed">/</span>')
                else:
                    cell = render_cell(baseline_note["deep_reading"].get(heading, ""))
            output.append(f"          <td>{cell}</td>")
        output.append("        </tr>")
    output.extend(["      </tbody>", "    </table>", "  </div>", "</section>"])
    return "\n".join(output)


def render_family_page(
    catalog: dict[str, Any],
    topic: dict[str, Any],
    family: dict[str, Any],
    notes: dict,
    *,
    output_file: Path,
    output_root: Path,
) -> str:
    updated = dt.date.today().isoformat()
    statuses = "".join(
        f'<li>{_status_badge(status)}<span>{label}</span></li>'
        for status, label in STATUS_LABELS.items()
    )
    main_content = f"""    <div class="section-sticky-header">
    <header class="milestone-hero section-header">
{render_section_intro("milestones")}
    </header>
{render_family_navigation(catalog, family["slug"])}
    </div>
    <div class="milestone-workspace">
      <header class="milestone-family-header">
      <div class="milestone-title-block">
        <p>{html.escape(topic['name'])} · {html.escape(family['organization'])}</p>
        <h2>{html.escape(family['name'])}</h2>
        <span>官方模型版本演进与核心技术对比</span>
      </div>
      <div class="milestone-hero-meta">
        <ul class="status-legend" aria-label="发布状态图例">{statuses}</ul>
        <p>Updated {updated}</p>
      </div>
      </header>
      <div class="milestone-overview">
{render_timeline(family)}
{render_model_specimen(family, notes)}
      </div>
{render_comparison_table(family, notes)}
    </div>
    <footer>仅收录官方发布 · 未披露的技术信息以 / 表示</footer>
"""
    return render_site_page(
        output_file=output_file,
        output_root=output_root,
        active_section="milestones",
        page_title=f"{family['name']} · 身经百战",
        meta_description=f"{family['name']} 官方模型版本时间线与技术对比。",
        main_content=main_content,
        body_class="milestone-page",
    )


def render_notes_page(
    catalog: dict[str, Any],
    family: dict[str, Any],
    notes: dict,
    *,
    output_file: Path,
    output_root: Path,
) -> str:
    articles = []
    for release in family["releases"]:
        note = notes[release["slug"]]
        if not note or not note["ready"]:
            continue
        article_body = note["article_html"] if "article_html" in note else render_note_content(note["content"])
        articles.append(
            f'    <article class="summary-article summary-topic-entry" '
            f'id="milestone-{html.escape(release["slug"], quote=True)}">\n'
            f'{article_body}\n'
            "    </article>"
        )
    article_markup = "\n".join(articles) or '    <p class="muted">暂无已完成的文章精读。</p>'
    release_navigation = "\n".join(
        (
            f'<a class="context-filter" href="#milestone-{html.escape(release["slug"], quote=True)}">'
            f'{html.escape(release["name"])}</a>'
        )
        for release in family["releases"]
        if notes.get(release["slug"]) and notes[release["slug"]]["ready"]
    )
    inline_navigation = ""
    if release_navigation:
        inline_navigation = f'''      <details class="content-tools" open>
        <summary>版本精读目录</summary>
        <nav class="content-tools-navigation" aria-label="版本精读目录">
{release_navigation}
        </nav>
      </details>'''
    main_content = f"""
    <section class="summary-page-shell" aria-labelledby="notes-page-title">
      <header class="summary-topic-header">
        <a class="summary-back" href="{html.escape(family['slug'], quote=True)}.html">← 返回版本对比</a>
        <h1 id="notes-page-title">{html.escape(family['name'])} · 文章精读</h1>
      </header>
{render_family_navigation(catalog, family["slug"])}
{inline_navigation}
      <div class="summary-topic-list">
{article_markup}
      </div>
    </section>
    """.strip()
    return render_site_page(
        output_file=output_file,
        output_root=output_root,
        active_section="milestones",
        page_title=f"{family['name']} · 文章精读",
        meta_description=f"{family['name']} 版本文章精读。",
        main_content=main_content,
        body_class="summary-page milestone-notes-page",
    )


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
    destination = Path(output_root)
    destination.mkdir(parents=True, exist_ok=True)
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
        atomic_write_text(
            destination / f"{family['slug']}.html",
            render_family_page(
                catalog,
                topic,
                family,
                notes,
                output_file=destination / f"{family['slug']}.html",
                output_root=destination.parent,
            ),
        )
        notes_output = destination / f"{family['slug']}-notes.html"
        atomic_write_text(
            notes_output,
            render_notes_page(
                catalog,
                family,
                notes,
                output_file=notes_output,
                output_root=destination.parent,
            ),
        )
        published += 1
    return {"published_families": published, "ready_release_notes": ready_notes}
