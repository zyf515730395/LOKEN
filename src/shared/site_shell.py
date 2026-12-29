"""Shared information architecture and outer page shell for LOKEN."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import html
from pathlib import Path
import re
import unicodedata

import yaml


@dataclass(frozen=True, slots=True)
class Section:
    key: str
    label: str
    content_label: str
    description: str
    route: str


SECTIONS = (
    Section(
        "learning",
        "Papers",
        "PAPERS",
        "毕竟还too young，感觉还要学习一个",
        "index.html",
    ),
    Section(
        "milestones",
        "Models",
        "MODELS",
        "这些模型是身经百战了",
        "milestone-models/index.html",
    ),

)
SECTIONS_BY_KEY = {section.key: section for section in SECTIONS}
SITE_NAME = "LOKEN"
ASSET_VERSION = "17"
SECTION_METADATA = {
    "learning": "01 / PAPERS",
    "milestones": "02 / MODELS",
}


def get_section(key: str) -> Section:
    try:
        return SECTIONS_BY_KEY[key]
    except KeyError as error:
        raise ValueError(f"Unknown knowledge section: {key}") from error


def site_root_for(output_file: str | Path, output_root: str | Path) -> str:
    output = Path(output_file).resolve()
    root = Path(output_root).resolve()
    try:
        relative_parent = output.relative_to(root).parent
    except ValueError as error:
        raise ValueError(f"Output page must be inside site root: {output}") from error
    return "../" * len(relative_parent.parts)


def render_primary_navigation(
    active_section: str,
    site_root: str,
    sidebar_status: str = "AUTOMATED / WEEKDAYS",
) -> str:
    get_section(active_section)
    items = []
    for section in SECTIONS:
        active_class = " is-active" if section.key == active_section else ""
        current = ' aria-current="page"' if section.key == active_section else ""
        items.append(
            f'      <a class="primary-nav-item{active_class}" '
            f'href="{html.escape(site_root + section.route, quote=True)}"{current}>'
            '<span class="primary-nav-copy">'
            f'<span class="primary-nav-label">{html.escape(section.label)}</span>'
            f'<span class="primary-nav-meta">{SECTION_METADATA[section.key]}</span>'
            "</span></a>"
        )
    brand_href = html.escape(site_root + SECTIONS[0].route, quote=True)
    brand_label = html.escape(f"{SITE_NAME} 首页", quote=True)
    logo_src = html.escape(site_root + "assets/images/loken-logo.png", quote=True)
    brand = (
        f'<a class="primary-brand" href="{brand_href}" aria-label="{brand_label}">'
        f'<img class="brand-logo" src="{logo_src}" width="1990" height="329" alt=""></a>'
    )
    return "\n".join(
        [
            '  <aside class="primary-sidebar" aria-label="知识主题">',
            f"    {brand}",
            '    <button class="primary-menu" type="button" data-context-toggle '
            'aria-controls="context-drawer" aria-expanded="true" aria-label="收起二级导航">'
            '<span>MENU</span><span aria-hidden="true">☰</span></button>',
            '    <nav class="primary-navigation" aria-label="知识主题">',
            *items,
            "    </nav>",
            '    <div class="primary-sidebar-status">'
            f'<span>LAST SYNC</span><strong>{html.escape(sidebar_status)}</strong></div>',
            "  </aside>",
        ]
    )


def render_section_intro(section_key: str) -> str:
    """Render the section identity at the top of the page body."""
    section = get_section(section_key)
    return (
        '      <div class="section-intro">\n'
        f'        <h1 class="section-intro-title" id="section-{html.escape(section.key, quote=True)}-title">'
        f'{html.escape(section.content_label)}</h1>\n'
        f'        <p class="section-intro-description">{html.escape(section.description)}</p>\n'
        "      </div>"
    )


def _state_bootstrap() -> str:
    return """  <script>
    (() => {
      document.documentElement.classList.add("js");
      let theme = null;
      let contextOpen = null;
      try {
        theme = window.localStorage.getItem("arxiv-theme");
        contextOpen = window.localStorage.getItem("togos-secondary-sidebar-collapsed");
      } catch (error) { /* Storage can be unavailable. */ }
      if (theme !== "light" && theme !== "dark") {
        theme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      }
      document.documentElement.dataset.theme = theme;
      if (contextOpen !== "true") document.documentElement.dataset.contextOpen = "true";
    })();
  </script>"""


def render_inline_search() -> str:
    return """    <div class="site-search" data-search-root>
      <label class="site-search-field" for="search-input">
        <span aria-hidden="true">⌕</span>
        <input id="search-input" type="search" placeholder="搜索标题或标签"
               aria-label="搜索标题或标签" role="combobox"
               autocomplete="off" aria-autocomplete="list" aria-controls="search-results" aria-expanded="false">
        <kbd aria-hidden="true">Ctrl K</kbd>
      </label>
      <div class="search-popover" data-search-popover hidden>
        <p class="search-status" data-search-status aria-live="polite">输入标题关键词开始搜索</p>
        <div id="search-results" class="search-results" data-search-results role="listbox"></div>
      </div>
    </div>"""


def render_context_strip(
    links: tuple[tuple[str, str], ...],
    *,
    active_index: int = 0,
    filter_keys: tuple[str, ...] | None = None,
) -> str:
    """Render one compact in-content navigation strip."""
    if filter_keys is not None and len(filter_keys) != len(links):
        raise ValueError("filter_keys must align with links")
    rendered_links = []
    for index, (label, href) in enumerate(links):
        active_class = " is-active" if index == active_index else ""
        current = ' aria-current="location"' if index == active_index else ""
        filter_attribute = ""
        if filter_keys is not None:
            filter_attribute = (
                f' data-topic-filter="{html.escape(filter_keys[index], quote=True)}"'
            )
        rendered_links.append(
            f'    <a class="context-strip-link{active_class}" '
            f'href="{html.escape(href, quote=True)}"{current}{filter_attribute}>'
            f'{html.escape(label)}</a>'
        )
    navigation_attribute = " data-topic-navigation" if filter_keys is not None else ""
    return (
        f'<nav class="context-strip" aria-label="本页快捷目录"{navigation_attribute}>\n'
        + "\n".join(rendered_links)
        + "\n  </nav>"
    )


def _take_context_navigation(main_content: str) -> tuple[str, str]:
    """Move only generator-owned navigation; keep all original content byte for byte."""
    blocks: list[str] = []

    def take(match: re.Match[str]) -> str:
        blocks.append(match.group(0))
        return ""

    # Paper navigation has a sibling Conference link outside its nav element.
    content = re.sub(
        r'<div class="paper-context-navigation">.*?</div>', take, main_content, flags=re.S
    )
    content = re.sub(
        r'<nav class="context-strip"[^>]*>.*?</nav>', take, content, flags=re.S
    )
    return content, "\n".join(blocks)


def _nav_group(label: str, content: str) -> str:
    return (f'<details class="secondary-nav-group" open><summary>{html.escape(label)}</summary>'
            f'<div class="secondary-nav-links">{content}</div></details>')


def _nav_link(label: str, route: str, site_root: str, *, active: bool = False) -> str:
    current = ' aria-current="page"' if active else ""
    active_class = " is-active" if active else ""
    return (f'<a class="secondary-nav-link{active_class}" '
            f'href="{html.escape(site_root + route, quote=True)}"{current}>{html.escape(label)}</a>')


def _paper_archive_navigation(site_root: str) -> str:
    config = yaml.safe_load((Path(__file__).resolve().parents[2] / "config/site.yaml").read_text(encoding="utf-8"))
    links = []
    for label in config.get("paper_labels", []):
        name = label["name"]
        normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
        links.append(_nav_link(name, f"index.html?tag={slug}#{slug}", site_root))
    return "\n".join(links)


def render_secondary_navigation(
    active_section: str, site_root: str, original_navigation: str = "", active_subtopic: str = "",
    conference_links: tuple[tuple[str, str, str], ...] | None = None,
) -> str:
    """Render the current theme's vertical navigation and preserve original controls."""
    section = get_section(active_section)
    groups = []
    if active_section == "learning":
        groups.append(_nav_group("Daily Hot", "".join(
            _nav_link(label, route, site_root, active=active_subtopic == key)
            for key, label, route in (("industry", "Industry News", "reports/industry.html"),
                                      ("ai-daily", "AI Daily", "reports/ai-daily.html"),
                                      ("weekly", "Weekly Brief", "reports/weekly.html"))
        )))
        if original_navigation:
            conference = re.search(r'<a\b[^>]*class="[^"]*conference-navigation-link[^"]*"[^>]*>.*?</a>', original_navigation, re.S)
            topics = original_navigation
            if conference:
                topics = topics.replace(conference.group(0), "")
            groups.append(_nav_group("Papers", topics))
        else:
            conference = None
            groups.append(_nav_group("Papers", _paper_archive_navigation(site_root)))
        if conference_links is None:
            from papers.conference_dashboards import configured_navigation
            conference_links = configured_navigation(date.today())
        if conference or conference_links:
            timeline = (conference.group(0) if conference else
                        _nav_link("Timeline", "index.html?tag=conferences#conferences", site_root))
            links = "".join(_nav_link(label, route, site_root, active=active_subtopic == key)
                            for key, label, route in conference_links)
            groups.append(_nav_group("Conferences", timeline + links))
    elif active_section == "milestones":
        groups.append(_nav_group("Models", original_navigation))
    return f'''  <aside class="context-drawer" id="context-drawer" aria-label="{html.escape(section.label)}二级导航">
    <header class="secondary-nav-header"><div><span>{section.content_label}</span><h2>{html.escape(section.label)}</h2></div>
      <button type="button" data-context-close aria-label="收起二级导航">‹</button></header>
    <div class="secondary-nav-scroll">{"".join(groups)}</div>
  </aside>'''


def render_site_page(
    *,
    output_file: Path,
    output_root: Path,
    active_section: str,
    page_title: str,
    meta_description: str,
    main_content: str,
    body_class: str = "",
    sidebar_status: str = "AUTOMATED / WEEKDAYS",
    trailing_dialogs: str = "",
    head_content: str = "",
    active_subtopic: str = "",
    conference_links: tuple[tuple[str, str, str], ...] | None = None,
) -> str:
    site_root = site_root_for(output_file, output_root)
    main_content, original_navigation = _take_context_navigation(main_content)
    body_attributes = (
        f' data-site-root="{html.escape(site_root, quote=True)}"'
        f' data-active-section="{html.escape(active_section, quote=True)}"'
        f' data-active-subtopic="{html.escape(active_subtopic, quote=True)}"'
    )
    if body_class:
        body_attributes += f' class="{html.escape(body_class, quote=True)}"'
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{html.escape(meta_description, quote=True)}">
  <title>{html.escape(page_title)}</title>
{_state_bootstrap()}
{head_content}  <link rel="stylesheet" href="{html.escape(site_root, quote=True)}assets/css/site.css?v={ASSET_VERSION}">
  <script src="{html.escape(site_root, quote=True)}assets/js/site-shell.js?v={ASSET_VERSION}" defer></script>
  <script src="{html.escape(site_root, quote=True)}assets/js/search-core.js?v={ASSET_VERSION}" defer></script>
  <script src="{html.escape(site_root, quote=True)}assets/js/search.js?v={ASSET_VERSION}" defer></script>
  <script src="{html.escape(site_root, quote=True)}assets/js/sidebar.js?v={ASSET_VERSION}" defer></script>
</head>
<body{body_attributes}>
  <header class="site-utility" aria-label="页面工具">
    <button class="sidebar-toggle" type="button" aria-controls="navigation-shell" aria-expanded="false">
      <span aria-hidden="true" data-sidebar-toggle-icon>☰</span><span data-sidebar-toggle-label>导航</span>
    </button>
{render_inline_search()}
    <button class="theme-toggle" type="button" aria-label="切换颜色主题" aria-pressed="false">
      <span data-theme-icon aria-hidden="true"></span>
    </button>
  </header>
  <div class="sidebar-scrim" data-sidebar-close></div>
<div class="navigation-shell" id="navigation-shell">
  <button class="navigation-close" type="button" data-navigation-close
          aria-label="关闭导航" hidden>×</button>
{render_primary_navigation(active_section, site_root, sidebar_status)}
{render_secondary_navigation(active_section, site_root, original_navigation, active_subtopic, conference_links)}
</div>
  <main class="page-content" id="top">
{main_content}
  </main>
{trailing_dialogs}
</body>
</html>
"""


def render_empty_section_page(
    *,
    output_file: Path,
    output_root: Path,
    section_key: str,
    body_copy: str,
) -> str:
    section = get_section(section_key)
    main_content = f"""    <section class="empty-section" aria-labelledby="empty-section-title">
{render_section_intro(section_key)}
      <h1 id="empty-section-title">{html.escape(section.label)}</h1>
      <p class="empty-section-copy">{html.escape(body_copy)}</p>
    </section>
{render_context_strip((("OVERVIEW", "#top"),))}
"""
    return render_site_page(
        output_file=output_file,
        output_root=output_root,
        active_section=section_key,
        page_title=f"{section.label} · {SITE_NAME}",
        meta_description=section.description,
        main_content=main_content,
        body_class="empty-section-page",
    )
