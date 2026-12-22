"""Generate the standalone GitHub Pages paper archive."""

import calendar
from collections import OrderedDict
import datetime
import html
import json
from pathlib import Path
import re
import unicodedata

import yaml

from milestones.catalog import load_milestone_catalog
from papers.annotations.catalog import (
    load_annotation_catalog,
    load_annotation_definitions,
    load_label_definitions,
)
from papers.annotations.models import LabelDefinition, PaperAnnotation
from papers.candidate_ledger import load_candidate_ledger, publication_date
from papers.conferences import load_conferences, render_conference_section
from shared.rendering import atomic_write_text
from shared.search_index import SearchDocument, serialize_search_index
from shared.site_shell import (
    SITE_NAME,
    render_context_strip,
    render_section_intro,
    render_site_page,
)


ENTRY_PATTERN = re.compile(
    r"^\|\*\*(?P<date>[^*]+)\*\*\|\*\*(?P<title>.*?)\*\*\|"
    r"(?P<authors>.*?)\|\[(?P<pdf_label>[^]]+)]\((?P<pdf_url>[^)]+)\)\|"
    r"(?P<code>.*?)\|$"
)
RECENT_YEAR_COUNT = 3
NOTES_DIRECTORY_NAME = "notes"
SHOW_BOOK_NOTES_NAV = False
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MILESTONE_CATALOG = PROJECT_ROOT / "config" / "milestone_models.yaml"
DEFAULT_SITE_CONFIG = PROJECT_ROOT / "config" / "site.yaml"
DEFAULT_CONFERENCE_CONFIG = PROJECT_ROOT / "config" / "conferences.yaml"
DEFAULT_ANNOTATION_CATALOG = PROJECT_ROOT / "content" / "papers" / "paper-annotations.json"


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")


def parse_entry(paper_id: str, entry: str) -> dict:
    match = ENTRY_PATTERN.match(entry.strip())
    if match is None:
        raise ValueError(f"Unexpected paper entry for {paper_id}: {entry[:100]}")

    values = match.groupdict()
    published = datetime.date.fromisoformat(values["date"])
    code_match = re.search(r"\[[^]]*]\(([^)]+)\)", values["code"])
    paper_url = values["pdf_url"].replace("http://arxiv.org/", "https://arxiv.org/")
    return {
        "id": paper_id,
        "date": published,
        "title": values["title"],
        "authors": values["authors"],
        "paper_url": paper_url,
        "code_url": code_match.group(1) if code_match else None,
    }


def _annotation_values(value: PaperAnnotation | dict) -> tuple:
    if isinstance(value, PaperAnnotation):
        return value.topics, value.tags, value.paper_type, value.institutions
    return (
        tuple(value.get("topics", ())), tuple(value.get("tags", ())),
        value["paper_type"], tuple(value.get("institutions", ())),
    )


def build_archive(
    data: dict,
    labels: tuple[LabelDefinition, ...] | None = None,
    annotations: dict[str, PaperAnnotation | dict] | None = None,
    candidate_statuses: dict[str, str] | None = None,
    extra_rows: list[dict] | None = None,
    *,
    publication_ledger: dict | None = None,
    conference_publications: dict | None = None,
    excluded_years: set[int] | None = None,
) -> tuple[list[dict], OrderedDict]:
    categories = []
    themes = OrderedDict()

    if labels is None:
        labels = load_label_definitions(DEFAULT_SITE_CONFIG)
    annotations = annotations or {}
    excluded_years = excluded_years or set()
    paper_rows: dict[str, dict] = {}
    legacy_topics: dict[str, list[str]] = {}
    topic_names = {
        name: label.name
        for label in labels
        for name in (label.name, *getattr(label, "aliases", ()))
    }
    from papers.archive_store import normalize_archive_dict
    normalized_archive = normalize_archive_dict(data, topic_names)
    for paper_id, record in normalized_archive.items():
        if (candidate_statuses or {}).get(paper_id) in {"pending", "rejected"}:
            continue
        row = {
            "id": paper_id,
            "date": datetime.date.fromisoformat(record["date"]),
            "title": record["title"],
            "authors": record["authors"],
            "paper_url": record["paper_url"],
            "code_url": record.get("code_url"),
        }
        if publication_ledger is not None:
            ledger_entry = publication_ledger.get(paper_id, {})
            published = publication_date(ledger_entry)
            if published is None:
                continue
            row["date"] = published
            if ledger_entry.get("status") == "accepted" and not row["code_url"]:
                # A later collection can enrich a paper that is already public.
                hf_daily = ledger_entry.get("hf_daily")
                hf_repo = hf_daily.get("github_repo") if isinstance(hf_daily, dict) else None
                row["code_url"] = ledger_entry.get("code_url") or hf_repo
        if row["date"].year in excluded_years:
            continue
        paper_rows[paper_id] = row
        legacy_topics[paper_id] = list(record.get("topics", ()))
    for paper_id, row in paper_rows.items():
        fallback_topics = tuple(dict.fromkeys(
            topic_names[topic] for topic in legacy_topics[paper_id] if topic in topic_names
        ))
        annotation = annotations.get(paper_id)
        if annotation is None:
            topics = fallback_topics
            tags = ()
            institutions = ()
            paper_type = "paper"
            annotation_status = "pending"
        else:
            topics, tags, paper_type, institutions = _annotation_values(annotation)
            topics = topics or fallback_topics
            annotation_status = "ready"
        row.update(topics=topics, tags=tags, institutions=institutions,
                   paper_type=paper_type, annotation_status=annotation_status)

    for row in extra_rows or ():
        if row['date'].year not in excluded_years and row.get('date_precision', 3) >= 2:
            paper_rows.setdefault(row['id'], row.copy())

    if conference_publications:
        from papers.conference_library import apply_publication_dates
        apply_publication_dates(paper_rows.values(), conference_publications)
        paper_rows = {key: row for key, row in paper_rows.items() if row['date'].year not in excluded_years}

    for label in labels:
        topic = label.name
        rows = [row.copy() for row in paper_rows.values() if topic in row["topics"]]
        rows.sort(key=lambda row: (row["date"], row["id"]), reverse=True)

        grouped_years = {}
        for row in rows:
            if row["paper_type"] == "survey":
                grouped_years.setdefault(
                    row["date"].year, {"surveys": [], "months": {}}
                )["surveys"].append(row)
                continue
            day_range = day_range_bounds(row["date"]) if row.get('date_precision', 3) == 3 else (0, 0)
            year = row["date"].year
            month = row["date"].month
            grouped_years.setdefault(year, {"surveys": [], "months": {}})[
                "months"
            ].setdefault(month, {}).setdefault(day_range, []).append(row)

        years = OrderedDict()
        for year in sorted(grouped_years, reverse=True):
            months = OrderedDict()
            for month in sorted(grouped_years[year]["months"], reverse=True):
                day_ranges = grouped_years[year]["months"][month]
                months[month] = OrderedDict(
                    (day_range, day_ranges[day_range])
                    for day_range in sorted(day_ranges, reverse=True)
                )
            years[year] = {
                "surveys": sorted(
                    grouped_years[year]["surveys"],
                    key=lambda row: (row["date"], row["id"]),
                    reverse=True,
                ),
                "months": months,
            }

        category = {
            "topic": topic,
            "theme": topic,
            "subtype": None,
            "slug": label.slug,
            "alias_slugs": tuple(slugify(alias) for alias in label.aliases),
            "count": len(rows),
            "years": years,
        }
        categories.append(category)
        themes.setdefault(topic, []).append(category)

    return categories, themes


def month_anchor(category: dict, year: int, month: int) -> str:
    return f'{category["slug"]}-{year}-{month:02d}'


def survey_anchor(category: dict, year: int) -> str:
    return f'{category["slug"]}-{year}-surveys'


def others_anchor(category: dict, year: int) -> str:
    return f'{category["slug"]}-{year}-others'


def day_range_anchor(
    category: dict, year: int, month: int, day_range: tuple[int, int]
) -> str:
    return f'{month_anchor(category, year, month)}-days-{day_range[0]:02d}-{day_range[1]:02d}'


def day_range_bounds(published: datetime.date) -> tuple[int, int]:
    if published.day <= 10:
        return 1, 10
    if published.day <= 20:
        return 11, 20
    return 21, calendar.monthrange(published.year, published.month)[1]


def month_paper_count(day_ranges: OrderedDict) -> int:
    return sum(len(rows) for rows in day_ranges.values())


def year_paper_count(year_data: dict) -> int:
    return len(year_data["surveys"]) + len(year_data.get("others", ())) + sum(
        month_paper_count(day_ranges)
        for day_ranges in year_data["months"].values()
    )


def filter_recent_archive(
    categories: list[dict], current_year: int, year_count: int = RECENT_YEAR_COUNT
) -> tuple[list[dict], OrderedDict]:
    earliest_year = current_year - year_count + 1
    recent_categories = []
    recent_themes = OrderedDict()

    for category in categories:
        years = OrderedDict()
        for year, year_data in category["years"].items():
            if earliest_year <= year <= current_year:
                years[year] = year_data
            elif year < earliest_year:
                months = OrderedDict()
                for month, ranges in year_data['months'].items():
                    kept = OrderedDict((period, [row for row in rows if row.get('conference_library')])
                                       for period, rows in ranges.items())
                    kept = OrderedDict((period, rows) for period, rows in kept.items() if rows)
                    if kept:
                        months[month] = kept
                kept_year = {**year_data, 'months': months,
                             'surveys': [row for row in year_data['surveys'] if row.get('conference_library')]}
                if year_paper_count(kept_year):
                    years[year] = kept_year

        recent_category = {
            **category,
            "count": sum(year_paper_count(year_data) for year_data in years.values()),
            "years": years,
        }
        recent_categories.append(recent_category)
        recent_themes.setdefault(recent_category["theme"], []).append(recent_category)

    return recent_categories, recent_themes


def partition_archive_sources(categories: list[dict], conference_editions: set[str]) -> None:
    """Group the dated papers by source for the Learning archive tabs."""
    def featured(row: dict) -> bool:
        return bool(hf_daily_url(row)) or any(
            item['edition'] in conference_editions for item in row.get('conferences', ()))

    for category in categories:
        for year_data in category['years'].values():
            others = []
            surveys = []
            for row in year_data['surveys']:
                (surveys if featured(row) else others).append(row)
            months = OrderedDict()
            for month, ranges in year_data['months'].items():
                kept = OrderedDict()
                for period, rows in ranges.items():
                    monthly = []
                    for row in rows:
                        (monthly if featured(row) else others).append(row)
                    if monthly:
                        kept[period] = monthly
                if kept:
                    months[month] = kept
            year_data.update(surveys=surveys, months=months, others=sorted(
                others, key=lambda row: (row['date'], row['id']), reverse=True))


def _iter_category_rows(category: dict):
    for year_data in category["years"].values():
        yield from year_data["surveys"]
        for day_ranges in year_data["months"].values():
            for rows in day_ranges.values():
                yield from rows
        yield from year_data.get("others", ())


def _summary_for_paper(summary_catalog: dict[str, dict], paper_id: str) -> dict:
    for topic_summaries in summary_catalog.values():
        summary = topic_summaries.get(paper_id)
        if summary:
            return summary
    return {}


def build_paper_search_documents(
    categories: list[dict], summary_catalog: dict[str, dict]
) -> list[SearchDocument]:
    """Create one result per canonical paper, targeting its first public table row."""
    documents: dict[str, SearchDocument] = {}
    for category in categories:
        for row in _iter_category_rows(category):
            paper_id = row["id"]
            document = SearchDocument(
                id=f"paper:{paper_id}",
                title=row["title"],
                url=f"index.html#paper-{paper_id}",
                section="learning",
                kind="paper",
                published_at=row["date"].isoformat() if row.get('date_precision', 3) == 3 else None,
                topics=tuple(row.get('topics', (category['topic'],))),
                tags=tuple(row.get('tags', ())),
            )
            existing = documents.get(paper_id)
            if existing is None:
                documents[paper_id] = document
    return list(documents.values())


def apply_subtopic_markers(rows: list[dict], ledger: dict, config: dict) -> None:
    """Carry curated search markers without claiming a completed annotation."""
    allowed = {label['name'] for label in config.get('paper_tag_groups', {}).get('subtopic', [])}
    for row in rows:
        markers = ledger.get('papers', {}).get(row['id'], {}).get('subtopics', [])
        row['tags'] = tuple(dict.fromkeys([tag for tag in markers if tag in allowed] + list(row.get('tags', ()))))


def render_sidebar(
    themes: OrderedDict,
    show_book_notes: bool = SHOW_BOOK_NOTES_NAV,
) -> str:
    output = [
        '      <div class="sidebar-actions">',
        '        <button type="button" data-sidebar-action="expand">Expand all</button>',
        '        <button type="button" data-sidebar-action="collapse">Collapse all</button>',
        '      </div>',
    ]

    for theme_index, (theme, categories) in enumerate(themes.items()):
        theme_count = sum(category["count"] for category in categories)
        open_attribute = " open" if theme_index == 0 else ""
        output.append(f'    <details class="nav-theme"{open_attribute}>')
        output.append(
            f'      <summary><span>{html.escape(theme)}</span>'
            f'<span class="nav-count">{theme_count}</span></summary>'
        )

        for category_index, category in enumerate(categories):
            has_subtype = category["subtype"] is not None
            if has_subtype:
                category_open = " open" if theme_index == 0 and category_index == 0 else ""
                output.append(f'      <details class="nav-subtopic"{category_open}>')
                output.append(
                    f'        <summary><span>{html.escape(category["subtype"])}</span>'
                    f'<span class="nav-count">{category["count"]}</span></summary>'
                )

            indent = "        " if has_subtype else "      "
            for year_index, (year, year_data) in enumerate(category["years"].items()):
                year_count = year_paper_count(year_data)
                year_open = " open" if theme_index == 0 and category_index == 0 and year_index == 0 else ""
                output.append(f'{indent}<details class="nav-year"{year_open}>')
                output.append(
                    f'{indent}  <summary><span>{year}</span>'
                    f'<span class="nav-count">{year_count}</span></summary>'
                )
                output.append(f'{indent}  <ul>')
                if year_data["surveys"]:
                    anchor = survey_anchor(category, year)
                    output.append(
                        f'{indent}    <li><a href="#{anchor}">'
                        '<span>Surveys</span></a></li>'
                    )
                for month, day_ranges in year_data["months"].items():
                    anchor = month_anchor(category, year, month)
                    output.append(
                        f'{indent}    <li><a href="#{anchor}">'
                        f'<span>{calendar.month_name[month]}</span>'
                        f'<span class="nav-count">{month_paper_count(day_ranges)}</span></a></li>'
                    )
                if others := year_data.get('others'):
                    output.append(
                        f'{indent}    <li><a href="#{others_anchor(category, year)}">'
                        f'<span>Others</span><span class="nav-count">{len(others)}</span></a></li>'
                    )
                output.append(f'{indent}  </ul>')
                output.append(f'{indent}</details>')

            if has_subtype:
                output.append("      </details>")

        output.append("    </details>")

    return "\n".join(output)


def load_summary_catalog(output_path: str | Path) -> dict[str, dict]:
    from papers import paths
    from papers.summaries.store import load_all_summaries, shard_for_arxiv_id
    if paths.SUMMARIES.is_dir():
        summaries = load_all_summaries(paths.SUMMARIES)
        if summaries:
            return {
                "all": {
                    paper_id: {
                        "status": "ready",
                        "url": f"data/summaries/{shard_for_arxiv_id(paper_id)}.json#summary-{paper_id}",
                        "summary_id": f"summary-{paper_id}",
                    }
                    for paper_id in summaries
                }
            }
    notes_directory = Path(output_path).parent / NOTES_DIRECTORY_NAME
    if not notes_directory.is_dir():
        return {}

    catalog = {}
    manifest_pattern = re.compile(
        r'<script type="application/json" id="summary-catalog">(.*?)</script>',
        re.DOTALL,
    )
    for summary_path in sorted(notes_directory.glob("*.html")):
        document = summary_path.read_text(encoding="utf-8")
        match = manifest_pattern.search(document)
        if match is None:
            continue
        try:
            manifest = json.loads(match.group(1))
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid summary manifest: {summary_path}") from error
        topic = manifest.get("topic")
        papers = manifest.get("papers")
        if not isinstance(topic, str) or not isinstance(papers, dict):
            raise ValueError(f"Invalid summary manifest schema: {summary_path}")
        catalog[topic] = papers
    return catalog


def hf_daily_url(row: dict) -> str:
    url = row.get('hf_daily', {}).get('url', '')
    return url if re.fullmatch(r'https://huggingface\.co/papers/[A-Za-z0-9][A-Za-z0-9._-]{0,199}', url) else ''


def paper_table_sort_key(row: dict) -> tuple[bool, datetime.date, str]:
    return bool(hf_daily_url(row)), row["date"], row["id"]


def render_table(
    rows: list[dict],
    topic: str,
    summary_catalog: dict[str, dict],
    candidate_statuses: dict[str, str] | None = None,
    anchored_papers: set[str] | None = None,
    label_slugs: dict[str, str] | None = None,
) -> str:
    output = [
        '<div class="table-scroll">',
        '  <table class="paper-table">',
        '    <thead><tr><th>Arxiv ID</th><th>Paper</th><th>Conference</th><th>Summary</th></tr></thead>',
        '    <tbody>',
    ]
    candidate_statuses = candidate_statuses or {}
    anchored_papers = anchored_papers if anchored_papers is not None else set()
    label_slugs = label_slugs or {}
    for row in rows:
        paper_url = html.escape(row["paper_url"], quote=True)
        summary = _summary_for_paper(summary_catalog, row["id"])
        if summary.get('status') != 'ready':
            summary = row.get('conference_summary', summary)
        summary_cell = '<span class="muted">—</span>'
        if summary.get("status") == "pending":
            summary_cell = '<span class="summary-pending">待生成</span>'
        elif summary.get("status") == "ready" and summary.get("url"):
            summary_url = html.escape(summary["url"], quote=True)
            summary_id = html.escape(summary.get('summary_id', f"summary-{row['id']}"), quote=True)
            summary_cell = (
                f'<a class="summary-link" href="{summary_url}" '
                f'data-summary-url="{summary_url}" data-summary-id="{summary_id}" '
                'aria-controls="paper-summary-panel" aria-expanded="false">要点</a>'
            )
        elif row.get('summary_pending') or candidate_statuses.get(row["id"]) in {"pending", "accepted"}:
            summary_cell = '<span class="summary-pending">待生成</span>'
        anchor = ""
        aliases = ""
        if row["id"] not in anchored_papers:
            anchor = f' id="paper-{html.escape(row["id"], quote=True)}"'
            anchored_papers.add(row["id"])
            for alias in row.get('conference_aliases', ()):
                if alias not in anchored_papers:
                    aliases += f'<span id="paper-{html.escape(alias, quote=True)}" data-paper-alias></span>'
                    anchored_papers.add(alias)
        tags = "".join(
            f'<span class="paper-tag">{html.escape(tag)}</span>'
            for tag in row.get("tags", ())
        )
        tag_markup = f'<span class="paper-tags">{tags}</span>' if tags else ""
        hf_markup = ''
        hf_url = hf_daily_url(row)
        if hf_url:
            hf_markup = (f' <a class="hf-daily-link" href="{html.escape(hf_url, quote=True)}" '
                         'title="Hugging Face Daily Papers" aria-label="Hugging Face Daily Papers" '
                         'target="_blank" rel="noopener">🤗</a>')
        conference_markup = '; '.join(
            html.escape(re.sub(r"\s+\d{4}$", "", item["edition"]))
            for item in row.get('conferences', ())
        ) or '-'
        published = row['date'].isoformat()
        if row.get('date_precision', 3) == 2:
            published = published[:7]
        publication = f'<time datetime="{published}">{published}</time>'
        source_url = row.get('date_source', {}).get('url', '')
        if source_url:
            publication = (f'<a href="{html.escape(source_url, quote=True)}" target="_blank" rel="noopener" '
                           f'title="发表日期来源">{publication}</a>')
        output.append(
            f'      <tr{anchor}>'
            f'<td class="paper-id" data-label="Arxiv ID">{aliases}<a href="{paper_url}" target="_blank" rel="noopener">'
            f'{html.escape(row.get("display_id", row["id"]))}</a>'
            f'<span class="paper-date">{publication}</span></td>'
            f'<td class="paper-title" data-label="Paper"><a class="paper-title-link" href="{paper_url}" target="_blank" rel="noopener">'
            f'{html.escape(row["title"])}</a>{hf_markup}{tag_markup}</td>'
            f'<td data-label="Conference">{conference_markup}</td>'
            f'<td class="paper-summary" data-label="Summary">{summary_cell}</td>'
            "</tr>"
        )
    output.extend(["    </tbody>", "  </table>", "</div>"])
    return "\n".join(output)


def render_period_tab(label: str, anchor: str | None, selected: bool = False) -> str:
    if anchor is None:
        return (f'        <button type="button" role="tab" disabled '
                f'aria-disabled="true" aria-selected="false">{label}</button>')
    return (f'        <button id="{anchor}-tab" type="button" role="tab" '
            f'aria-controls="{anchor}" aria-selected="{str(selected).lower()}" '
            f'tabindex="{0 if selected else -1}" data-period-target="{anchor}">{label}</button>')


def render_content(
    categories: list[dict],
    summary_catalog: dict[str, dict],
    candidate_statuses: dict[str, str] | None = None,
    label_slugs: dict[str, str] | None = None,
    conference_section: str = "",
) -> str:
    output = []
    anchored_papers: set[str] = set()
    for category_index, category in enumerate(categories):
        eyebrow = category["theme"]
        heading = category["subtype"] or category["theme"]
        active_class = " is-topic-active" if category_index == 0 else ""
        output.extend([
            f'<section class="topic-section{active_class}" id="{category["slug"]}" '
            f'data-topic-section="{category["slug"]}" '
            f'data-topic-aliases="{html.escape(" ".join(category.get("alias_slugs", ())), quote=True)}">',
            '  <header class="topic-header">',
            f'    <p>{html.escape(eyebrow)}</p>',
            f'    <h2>{html.escape(heading)}</h2>',
            f'    <span>{category["count"]} papers</span>',
            '  </header>',
        ])
        if not category["years"]:
            output.append('  <p class="archive-empty">No papers in the current archive window.</p>')
        for year_index, (year, year_data) in enumerate(category["years"].items()):
            surveys = year_data["surveys"]
            months = year_data["months"]
            others = year_data.get('others', ())
            year_count = year_paper_count(year_data)
            year_id = f'{category["slug"]}-{year}-content'
            year_expanded = "true" if year_index == 0 else "false"
            selected_period = "surveys" if surveys else next(iter(months), 'others')
            output.append(
                f'  <section class="archive-year" id="{category["slug"]}-{year}" data-archive-year '
                f'data-expanded="{year_expanded}">'
            )
            output.extend([
                '    <div class="archive-year-header">',
                f'      <button class="archive-year-toggle" type="button" '
                f'aria-expanded="{year_expanded}" aria-controls="{year_id}">',
                f'        <span>{year}</span>',
                '      </button>',
                f'      <div class="archive-month-tabs" role="tablist" '
                f'aria-label="{year} paper periods">',
            ])
            surveys_anchor = survey_anchor(category, year)
            survey_selected = selected_period == "surveys"
            output.append(render_period_tab('Surveys', surveys_anchor if surveys else None, survey_selected))
            for month in range(1, 13):
                anchor = month_anchor(category, year, month) if month in months else None
                output.append(render_period_tab(calendar.month_abbr[month], anchor, month == selected_period))
            other_anchor = others_anchor(category, year)
            other_selected = selected_period == 'others'
            output.append(render_period_tab('Others', other_anchor if others else None, other_selected))
            output.extend([
                '      </div>',
                f'      <span class="archive-year-count">{year_count} papers</span>',
                '    </div>',
                f'    <div class="archive-year-content" id="{year_id}">',
            ])
            if surveys:
                output.append(
                    f'      <section class="archive-period-panel archive-survey-panel" '
                    f'id="{surveys_anchor}" role="tabpanel" aria-labelledby="{surveys_anchor}-tab" '
                    f'aria-hidden="{"false" if survey_selected else "true"}" '
                    f'data-active="{str(survey_selected).lower()}" data-period="surveys">'
                )
                output.append(
                    render_table(
                        sorted(surveys, key=paper_table_sort_key, reverse=True),
                        category["topic"],
                        summary_catalog,
                        candidate_statuses,
                        anchored_papers,
                        label_slugs,
                    )
                )
                output.append("      </section>")
            for month, day_ranges in months.items():
                anchor = month_anchor(category, year, month)
                is_active = month == selected_period
                active = "true" if is_active else "false"
                output.append(
                    f'      <section class="archive-period-panel archive-month-panel" id="{anchor}" '
                    f'role="tabpanel" aria-labelledby="{anchor}-tab" '
                    f'aria-hidden="{"false" if is_active else "true"}" data-active="{active}">'
                )
                for day_range in day_ranges:
                    anchor_id = day_range_anchor(category, year, month, day_range)
                    output.append(f'<span class="archive-date-alias" id="{anchor_id}" aria-hidden="true"></span>')
                rows = sorted((row for members in day_ranges.values() for row in members),
                              key=paper_table_sort_key, reverse=True)
                output.append(render_table(rows, category['topic'], summary_catalog,
                                           candidate_statuses, anchored_papers, label_slugs))
                output.append("      </section>")
            if others:
                output.append(
                    f'      <section class="archive-period-panel archive-others-panel" id="{other_anchor}" '
                    f'role="tabpanel" aria-labelledby="{other_anchor}-tab" '
                    f'aria-hidden="{str(not other_selected).lower()}" '
                    f'data-active="{str(other_selected).lower()}" data-period="others">'
                )
                old_anchors = set()
                for row in others:
                    month = row['date'].month
                    if month not in months:
                        old_anchors.add(month_anchor(category, year, month))
                    period = day_range_bounds(row['date']) if row.get('date_precision', 3) == 3 else (0, 0)
                    if period not in months.get(month, {}):
                        old_anchors.add(day_range_anchor(category, year, month, period))
                for alias in sorted(old_anchors):
                    output.append(f'<span class="archive-date-alias" id="{alias}" aria-hidden="true"></span>')
                output.append(render_table(others, category['topic'], summary_catalog,
                                           candidate_statuses, anchored_papers, label_slugs))
                output.append("      </section>")
            output.extend(["    </div>", "  </section>"])
        output.append("</section>")
    archive = "\n".join(output)
    return f"""<div class="learning-workspace">
  <div class="learning-archive">
{archive}
{conference_section}
  </div>
  <div data-summary-panel-home></div>
  <aside class="paper-summary-panel" id="paper-summary-panel" aria-live="polite">
    <header class="paper-summary-header"><h2 data-summary-title>论文要点</h2></header>
    <div data-summary-content><p>选择一篇已有摘要的论文查看要点。</p></div>
  </aside>
</div>"""


def render_paper_navigation(
    categories: list[dict], *, include_conferences: bool = False
) -> str:
    """Render full paper-topic names as the learning archive switcher."""
    links = list(
        (category["topic"], f'?tag={category["slug"]}#{category["slug"]}')
        for category in categories
    )
    filter_keys = [category["slug"] for category in categories]
    topic_strip = render_context_strip(tuple(links), filter_keys=tuple(filter_keys))
    if not include_conferences:
        return topic_strip
    return (
        '<div class="paper-context-navigation">'
        + topic_strip
        + '<a class="context-strip-link conference-navigation-link" '
        'href="?tag=conferences#conferences" data-topic-filter="conferences">时间线</a>'
        '</div>'
    )


def lookup_archive_paper(archive: dict, paper_id: str) -> dict:
    if archive.get("version") == 2 and isinstance(archive.get("papers"), dict):
        record = archive["papers"][paper_id]
        return {
            "id": paper_id,
            "date": datetime.date.fromisoformat(record["date"]),
            "title": record["title"],
            "authors": record["authors"],
            "paper_url": record["paper_url"],
            "code_url": record.get("code_url"),
            "topics": tuple(record.get("topics", ())),
        }
    topics = [topic for topic, entries in archive.items() if isinstance(entries, dict) and paper_id in entries]
    first_row = parse_entry(paper_id, archive[topics[0]][paper_id])
    return {**first_row, "topics": tuple(topics)}


def load_candidate_statuses(
    candidate_path: str | Path | None, *, review_required_since: str | None = None
) -> dict[str, str]:
    if candidate_path is None:
        return {}
    payload = load_candidate_ledger(candidate_path)
    if not payload.get("papers"):
        return {}
    cutoff = (
        datetime.datetime.fromisoformat(str(review_required_since).replace("Z", "+00:00"))
        if review_required_since is not None else None
    )
    if cutoff is not None and cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=datetime.timezone.utc)

    def is_new_candidate(entry: dict) -> bool:
        if cutoff is None:
            return True
        collected_at = entry.get("collected_at")
        if not isinstance(collected_at, str):
            return False
        try:
            collected = datetime.datetime.fromisoformat(collected_at.replace("Z", "+00:00"))
            if collected.tzinfo is None:
                collected = collected.replace(tzinfo=datetime.timezone.utc)
            return collected >= cutoff
        except (ValueError, TypeError):
            return False

    return {
        paper_id: entry.get("status") if entry.get("status") in {"accepted", "rejected"} else "pending"
        for paper_id, entry in payload["papers"].items()
        if isinstance(entry, dict)
        and is_new_candidate(entry)
    }


def generate_site(
    json_path: str | Path,
    output_path: str | Path,
    candidate_path: str | Path | None = None,
    milestone_catalog_path: str | Path = DEFAULT_MILESTONE_CATALOG,
    *,
    output_root: str | Path | None = None,
    search_index_path: str | Path | None = None,
    generated_on: datetime.date | None = None,
    config_path: str | Path = DEFAULT_SITE_CONFIG,
    conference_config_path: str | Path = DEFAULT_CONFERENCE_CONFIG,
    annotation_path: str | Path = DEFAULT_ANNOTATION_CATALOG,
    refresh_related: bool = True,
) -> None:
    data = json.loads(Path(json_path).read_text(encoding="utf-8"))
    labels = load_label_definitions(config_path)
    annotations = load_annotation_catalog(annotation_path, load_annotation_definitions(config_path))
    milestone_catalog = load_milestone_catalog(milestone_catalog_path)
    summary_catalog = load_summary_catalog(output_path)
    site_config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    if candidate_path is None:
        candidate_path = Path(config_path).resolve().parent.parent / site_config.get(
            'candidate_ledger_path', 'content/papers/ledger')
    ledger = load_candidate_ledger(candidate_path)
    cutoff = site_config.get("collection", {}).get("review_required_since")
    candidate_statuses = (
        load_candidate_statuses(candidate_path, review_required_since=str(cutoff))
        if cutoff is not None else {}
    )
    from papers.conference_library import load_library, library_rows, publish_library_notes, retain_library_matches, conference_annotation
    library = load_library()
    from papers.scope import filter_archive, excluded_row
    data = filter_archive(data, ledger, site_config, annotations)
    normalized_data = normalize_archive_dict(data)
    archive_ids = set(normalized_data)
    merged_conferences = {}
    for record in library['papers'].values():
        paper_id = record.get('arxiv_id')
        if paper_id not in archive_ids or not record['topics'] or candidate_statuses.get(paper_id) == 'rejected':
            continue
        merged_conferences.setdefault(paper_id, []).append(record)
        existing = annotations.get(paper_id)
        inherited = conference_annotation(record)
        current_topics = list(normalized_data.get(paper_id, {}).get('topics', ()))
        topics = tuple(dict.fromkeys((*current_topics, *record['topics'], *(_annotation_values(existing)[0] if existing else ()))))
        source = existing or inherited
        _, tags, paper_type, institutions = _annotation_values(source) if source else ((), (), 'paper', ())
        annotations[paper_id] = PaperAnnotation(topics, tags, paper_type, institutions)
    extra_rows = library_rows(library, data, ledger)
    from papers.huggingface import external_rows
    extra_rows.extend(external_rows(ledger))
    extra_rows = [row for row in extra_rows if not excluded_row(site_config, row)]
    excluded_years = set(site_config.get('publication', {}).get('excluded_years', []))
    all_categories, _ = build_archive(data, labels, annotations, candidate_statuses, extra_rows,
                                      publication_ledger=ledger['papers'], excluded_years=excluded_years,
                                      conference_publications=library.get('publications_by_arxiv'))
    from papers.proceedings import load_catalog, match_papers
    all_rows = [row for category in all_categories for row in _iter_category_rows(category)]
    if library['papers']:
        visible_conference_ids = {row['id'] for row in all_rows if row.get('conference_library')}
        visible_conference_ids.update(record['id'] for row in all_rows
                                      for record in merged_conferences.get(row['id'], ()))
        summary_catalog['conference'] = publish_library_notes(library, Path(output_root or Path(output_path).parent), visible_conference_ids)
    apply_subtopic_markers(all_rows, ledger, site_config)
    proceedings_catalog = load_catalog()
    conference_matches = match_papers(all_rows, proceedings_catalog)
    for row in all_rows:
        records = merged_conferences.get(row['id'], ())
        if records:
            row['conference_aliases'] = [record['id'] for record in records]
            for record in records:
                summary = summary_catalog.get('conference', {}).get(record['id'], {})
                if summary.get('status') == 'ready':
                    row['conference_summary'] = {**summary, 'summary_id': 'summary-' + record['id']}
                    break
        row['conferences'] = conference_matches.get(row['id'], row.get('conferences', []))
        hf_daily = ledger.get('papers', {}).get(row['id'], {}).get('hf_daily')
        if hf_daily:
            row['hf_daily'] = hf_daily
    retain_library_matches(all_rows, library, ledger)
    today = generated_on or datetime.date.today()
    conferences = load_conferences(conference_config_path, as_of=today)
    from papers.conference_dashboards import navigation_links, publish_conference_dashboards
    categories, _ = filter_recent_archive(all_categories, today.year)
    partition_archive_sources(categories, {meeting.edition for conference in conferences for meeting in conference.meetings})
    label_slugs = {label.name: label.slug for label in labels}
    updated = today.isoformat()

    page_output = Path(output_path)
    site_root = Path(output_root) if output_root is not None else page_output.parent
    archive_rows = list({
        row["id"]: row for category in categories for row in _iter_category_rows(category)
    }.values())
    latest_date = max((row["date"] for row in archive_rows), default=today)
    latest_count = sum(row["date"] == latest_date for row in archive_rows)
    archive_count = len(archive_rows)
    main_content = f"""    <div class="section-sticky-header">
    <header class="hero section-header">
{render_section_intro("learning")}
      <div class="hero-stats" aria-label="主题统计">
        <div><strong>{latest_count:,}</strong><span>LATEST BATCH</span></div>
        <div><strong>{archive_count:,}</strong><span>ARCHIVED</span></div>
      </div>
    </header>
{render_paper_navigation(categories, include_conferences=bool(conferences))}
    </div>
{render_content(categories, summary_catalog, candidate_statuses, label_slugs, conference_section=render_conference_section(conferences, as_of=today) if conferences else "")}
    <footer>Research papers from arXiv and official proceedings · Source: <a href="https://github.com/zyf515730395/LOKEN">{SITE_NAME}</a></footer>
"""
    document = render_site_page(
        output_file=page_output,
        output_root=site_root,
        active_section="learning",
        page_title=SITE_NAME,
        meta_description=(
            "A daily, multi-label index of research papers from arXiv, with "
            "survey and publication-month browsing."
        ),
        main_content=main_content,
        body_class="learning-page",
        sidebar_status=f"{updated.replace('-', '.')} / DAILY",
        conference_links=navigation_links(conferences),
    )
    atomic_write_text(page_output, document)
    if Path(conference_config_path).resolve() == DEFAULT_CONFERENCE_CONFIG.resolve():
        publish_conference_dashboards(conferences, proceedings_catalog, output_root=site_root, as_of=today)
    else:
        publish_conference_dashboards(conferences, proceedings_catalog, output_root=site_root, as_of=today,
                                      dashboard_catalog=Path(conference_config_path).with_name("conference-dashboards.yaml"))

    from papers.digests import publish_paper_digests
    publish_paper_digests(config_path, output_root=site_root, generated_on=today,
                         archive_path=json_path, candidate_path=candidate_path,
                         annotation_path=annotation_path)

    from milestones.publisher import build_milestone_search_documents

    # Rebuild from owned catalogs in both modes; never retain foreign search rows.
    documents = [*build_paper_search_documents(categories, summary_catalog),
                 *build_milestone_search_documents(milestone_catalog)]
    atomic_write_text(Path(search_index_path or site_root / "search-index.json"),
                      serialize_search_index(documents, generated_on=today))
