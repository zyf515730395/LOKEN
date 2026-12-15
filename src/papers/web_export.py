"""Compile sharded, structured JSON data bundles from content/ and config/ for LOKEN 2.0."""

from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from milestones.catalog import iter_families, load_milestone_catalog
from milestones.publisher import (
    DEEP_READING_FIELDS,
    DEFAULT_READINGS_DIR,
    STATUS_LABELS,
    build_milestone_search_documents,
    load_snapshot_release_notes,
)
from papers import paths
from papers.ai_daily import read_issue
from papers.annotations.catalog import (
    load_annotation_catalog,
    load_annotation_definitions,
    load_label_definitions,
)
from papers.archive_store import export_legacy_topic_map, normalize_archive_dict
from papers.candidate_ledger import atomic_write_json, load_candidate_ledger, publication_date
from papers.conference_dashboards import (
    DASHBOARD_CATALOG,
    dashboard_route,
    load_dashboard_catalog,
    navigation_links,
)
from papers.conference_library import (
    conference_annotation,
    library_rows,
    load_library,
    retain_library_matches,
)
from papers.conferences import Conference, load_conferences
from papers.digest_analysis import (
    load_analysis,
    load_period_document,
    render_topic,
    validate_analysis,
    validate_daily_editorial,
    validate_weekly_editorial,
)
from papers.digests import (
    DATE_NOTE,
    WEEKLY_NOTE,
    _first_collected,
    digest_period_includes,
    load_digest_evidence,
    load_public_papers,
    retained_weekly_limit,
)
from papers.huggingface import external_rows
from papers.proceedings import load_catalog as load_proceedings_catalog, match_papers
from papers.scope import excluded_row, filter_archive
from papers.site import (
    PaperAnnotation,
    _annotation_values,
    _iter_category_rows,
    apply_subtopic_markers,
    build_archive,
    build_paper_search_documents,
    filter_recent_archive,
    hf_daily_url,
    load_candidate_statuses,
    paper_table_sort_key,
    partition_archive_sources,
)
from papers.summaries.store import load_all_summaries, shard_for_arxiv_id
from shared.rendering import atomic_write_text
from shared.search_index import serialize_search_index
from shared.site_shell import SECTIONS_BY_KEY


ZONE = ZoneInfo("Asia/Shanghai")


def _write_compact_json(path: Path, payload: Any) -> None:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    atomic_write_text(path, text)


def _summary_bucket_for_id(paper_id: str) -> str:
    if paper_id.startswith("conf-") and len(paper_id) >= 6:
        return f"conf-{paper_id[5]}"
    return shard_for_arxiv_id(paper_id)


def _truncate_teaser(text: str, limit: int = 68) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def _date_precision(row: dict[str, Any]) -> int:
    return int(row.get("date_precision", 3))


def _serialize_compact_paper(
    row: dict[str, Any],
    *,
    label_slugs: dict[str, str],
    summary_buckets: dict[str, tuple[str, str]],
    candidate_statuses: dict[str, str],
    visible_topics_order: dict[str, int],
    added_date: dt.date | None = None,
) -> dict[str, Any]:
    paper_id = row["id"]
    row_date: dt.date = row["date"]
    precision = _date_precision(row)
    if precision == 1:
        date_str = f"{row_date.year:04d}"
    elif precision == 2:
        date_str = f"{row_date.year:04d}-{row_date.month:02d}"
    else:
        date_str = row_date.isoformat()

    hf_url = hf_daily_url(row)
    if row.get("conference_library"):
        source = "conference"
    elif hf_url or row.get("hf_daily"):
        source = "hf"
    else:
        source = "arxiv"

    venues = [
        str(item["edition"])
        for item in row.get("conferences", ())
        if isinstance(item, dict) and item.get("edition")
    ]
    venue = venues[0] if venues else ""

    bucket_info = summary_buckets.get(paper_id)
    has_summary = bucket_info is not None
    summary_bucket = bucket_info[0] if bucket_info else None
    pending = (
        not has_summary
        and (
            bool(row.get("summary_pending"))
            or candidate_statuses.get(paper_id) in {"pending", "accepted"}
        )
    )

    topic_slugs = sorted(
        (label_slugs[t] for t in row.get("topics", ()) if t in label_slugs),
        key=lambda slug: visible_topics_order.get(slug, 999),
    )

    record: dict[str, Any] = {
        "id": paper_id,
        "display_id": str(row.get("display_id") or paper_id),
        "title": str(row["title"]),
        "url": str(row.get("paper_url") or ""),
        "date": date_str,
        "date_precision": precision,
        "topics": topic_slugs,
        "source": source,
        "paper_type": str(row.get("paper_type") or "paper"),
        "has_summary": has_summary,
    }
    if added_date is not None:
        record["added_date"] = added_date.isoformat()
    if row.get("code_url"):
        record["code_url"] = str(row["code_url"])
    if hf_url:
        record["hf_url"] = str(hf_url)
    if venue:
        record["venue"] = venue
    if len(venues) > 1:
        record["venues"] = venues
    if row.get("tags"):
        record["tags"] = list(row["tags"])
    if row.get("institutions"):
        record["institutions"] = list(row["institutions"])
    if summary_bucket:
        record["summary_bucket"] = summary_bucket
    if pending:
        record["pending"] = True
    if row.get("conference_aliases"):
        record["aliases"] = list(row["conference_aliases"])
    return record


def _export_conferences(
    out_dir: Path,
    *,
    conferences: tuple[Conference, ...],
    proceedings_catalog: dict[str, Any],
    dashboard_catalog: dict[str, Any],
    all_rows_by_id: dict[str, dict[str, Any]],
    label_slugs: dict[str, str],
    summary_buckets: dict[str, tuple[str, str]],
    as_of: dt.date,
) -> list[dict[str, Any]]:
    editions_map = {
        (row["conference"], row["edition"]): row
        for row in proceedings_catalog.get("editions", [])
    }
    by_edition: dict[str, list[dict[str, Any]]] = {}
    for row in all_rows_by_id.values():
        seen_editions: set[str] = set()
        for conf in row.get("conferences", ()):
            edition = conf.get("edition") if isinstance(conf, dict) else None
            if isinstance(edition, str) and edition and edition not in seen_editions:
                seen_editions.add(edition)
                by_edition.setdefault(edition, []).append(row)

    summary_rows: list[dict[str, Any]] = []
    nav_order = {cid: idx for idx, (_, _, route) in enumerate(navigation_links(conferences)) for cid in [route.rsplit("/", 1)[-1].removesuffix(".html")]}
    for conference in sorted(conferences, key=lambda c: nav_order.get(c.id, 999)):
        meetings = sorted(
            conference.meetings,
            key=lambda m: (m.end_date or m.start_date or dt.date.min, m.edition),
            reverse=True,
        )
        if not meetings:
            continue
        editions_payload: list[dict[str, Any]] = []
        default_edition = next(
            (m.edition for m in meetings if m.end_date and m.end_date < as_of),
            meetings[0].edition,
        )
        for meeting in meetings:
            year_match = re.search(r"(\d{4})", meeting.edition)
            year = int(year_match.group(1)) if year_match else (meeting.start_date.year if meeting.start_date else as_of.year)
            if meeting.end_date is None:
                state = "日期未公布"
            elif meeting.end_date < as_of:
                state = "已举办"
            elif meeting.start_date and meeting.start_date <= as_of:
                state = "举办中"
            else:
                state = "已确认"

            proc = editions_map.get((conference.id, meeting.edition), {})
            dash = dashboard_catalog.get(meeting.edition, {})
            matched = sorted(
                by_edition.get(meeting.edition, ()),
                key=lambda r: (r["date"], r["id"]),
                reverse=True,
            )

            topic_counts: dict[str, int] = {}
            inst_counts: dict[str, int] = {}
            tag_counts: dict[str, int] = {}
            papers_out: list[dict[str, Any]] = []
            for r in matched:
                t_slugs = [label_slugs[t] for t in r.get("topics", ()) if t in label_slugs]
                for ts in t_slugs:
                    topic_counts[ts] = topic_counts.get(ts, 0) + 1
                for inst in r.get("institutions", ()):
                    inst_counts[inst] = inst_counts.get(inst, 0) + 1
                for tag in r.get("tags", ()):
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1
                b_info = summary_buckets.get(r["id"])
                hf_url = hf_daily_url(r)
                paper_out: dict[str, Any] = {
                    "id": r["id"],
                    "display_id": str(r.get("display_id") or r["id"]),
                    "title": str(r["title"]),
                    "url": str(r.get("paper_url") or ""),
                    "date": r["date"].isoformat(),
                    "hf": bool(hf_url or r.get("hf_daily")),
                    "topics": t_slugs,
                    "tags": list(r.get("tags", ())),
                    "institutions": list(r.get("institutions", ())),
                    "has_summary": b_info is not None,
                    "summary_bucket": b_info[0] if b_info else None,
                    "teaser": b_info[1] if b_info else "",
                }
                if hf_url:
                    paper_out["hf_url"] = str(hf_url)
                if r.get("code_url"):
                    paper_out["code_url"] = str(r["code_url"])
                papers_out.append(paper_out)

            editions_payload.append({
                "edition": meeting.edition,
                "year": year,
                "state": state,
                "start_date": meeting.start_date.isoformat() if meeting.start_date else None,
                "end_date": meeting.end_date.isoformat() if meeting.end_date else None,
                "location": meeting.location,
                "website": meeting.website or meeting.source_url,
                "proceedings_url": meeting.proceedings_url,
                "proceedings_count": len(proc.get("papers", [])) if proc.get("status") in {"collected", "refresh_failed"} else 0,
                "proceedings_status": proc.get("status"),
                "proceedings_source_url": proc.get("source_url"),
                "statistics": dash.get("statistics", []),
                "awards": dash.get("awards", []),
                "themes": dash.get("themes", []),
                "indexed_count": len(papers_out),
                "topic_counts": sorted(
                    ({"slug": k, "count": v} for k, v in topic_counts.items()),
                    key=lambda x: (-x["count"], x["slug"]),
                ),
                "institution_counts": sorted(
                    ({"name": k, "count": v} for k, v in inst_counts.items()),
                    key=lambda x: (-x["count"], x["name"]),
                )[:15],
                "tag_counts": sorted(
                    ({"name": k, "count": v} for k, v in tag_counts.items()),
                    key=lambda x: (-x["count"], x["name"]),
                )[:20],
                "papers": papers_out,
            })

        detail = {
            "id": conference.id,
            "name": conference.name,
            "homepage": conference.homepage,
            "research_h_index": conference.research_h_index,
            "route": dashboard_route(conference.id),
            "default_edition": default_edition,
            "editions": editions_payload,
        }
        _write_compact_json(out_dir / "data/conferences" / f"{conference.id}.json", detail)
        summary_rows.append({
            "id": conference.id,
            "name": conference.name,
            "homepage": conference.homepage,
            "research_h_index": conference.research_h_index,
            "route": dashboard_route(conference.id),
            "default_edition": default_edition,
            "editions": [
                {
                    "edition": e["edition"],
                    "year": e["year"],
                    "state": e["state"],
                    "start_date": e["start_date"],
                    "end_date": e["end_date"],
                    "location": e["location"],
                    "website": e["website"],
                    "proceedings_url": e["proceedings_url"],
                    "indexed_count": e["indexed_count"],
                }
                for e in editions_payload
            ],
        })

    _write_compact_json(
        out_dir / "data/conferences.json",
        {"generated_on": as_of.isoformat(), "conferences": summary_rows},
    )
    return summary_rows


def _shorten_text(text: str, limit: int) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip("，；。,:; ") + "…"


def _first_sentences(text: str, max_sentences: int = 2, limit: int = 155) -> str:
    clean = " ".join(str(text or "").split())
    if not clean:
        return ""
    parts = [p.strip() for p in clean.split("。") if p.strip()]
    joined = "。".join(parts[:max_sentences])
    if joined and not joined.endswith(("。", "!", "？", "…")):
        joined += "。"
    return _shorten_text(joined or clean, limit)


def _paper_lookup_entry(
    pid: str,
    *,
    member: dict[str, Any] | None,
    summary_buckets: dict[str, tuple[str, str]],
    contrib: dict[str, Any] | None = None,
) -> dict[str, Any]:
    row = member or {}
    hf_url = hf_daily_url(row) if row else ""
    hf = bool(hf_url or row.get("hf_daily"))
    b_info = summary_buckets.get(pid)
    entry: dict[str, Any] = {
        "id": pid,
        "display_id": str(row.get("display_id") or pid),
        "title": str(row.get("title") or pid),
        "url": str(row.get("paper_url") or (f"https://arxiv.org/abs/{pid}" if re.fullmatch(r"\d{4}\.\d{4,5}", pid) else "")),
        "hf": hf,
        "source": "hf" if hf else ("conference" if pid.startswith("conf-") else "arxiv"),
        "has_summary": b_info is not None,
        "summary_bucket": b_info[0] if b_info else None,
        "teaser": b_info[1] if b_info else "",
    }
    if hf_url:
        entry["hf_url"] = str(hf_url)
    if isinstance(contrib, dict):
        if contrib.get("problem"):
            entry["problem"] = str(contrib["problem"])
        if contrib.get("contribution"):
            entry["contribution"] = str(contrib["contribution"])
        if contrib.get("text"):
            entry["text"] = str(contrib["text"])
    return entry


def _build_daily_editorial(
    *,
    sections: list[dict[str, Any]],
    analyses: dict[str, Any],
    raw_editorial: Any,
    topic_titles: dict[str, str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    all_by_id: dict[str, dict[str, Any]] = {}
    all_order: list[str] = []
    for sec in sections:
        slug = sec["slug"]
        title = sec["topic"]
        for item in sec.get("items", ()):
            pid = item["id"]
            if pid not in all_by_id:
                all_order.append(pid)
                all_by_id[pid] = {
                    **item,
                    "topic_slugs": [slug],
                    "topic_labels": [title],
                    "source": "hf" if item.get("hf") else "arxiv",
                }
            else:
                if slug not in all_by_id[pid]["topic_slugs"]:
                    all_by_id[pid]["topic_slugs"].append(slug)
                    all_by_id[pid]["topic_labels"].append(title)
                if not all_by_id[pid].get("contribution") and item.get("contribution"):
                    all_by_id[pid].update({
                        k: item[k] for k in ("problem", "contribution", "text") if item.get(k)
                    })

    all_papers = [all_by_id[pid] for pid in all_order]

    def attach_paper(pid: str, headline: str = "", summary: str = "", extra: dict[str, Any] | None = None) -> dict[str, Any]:
        base = all_by_id.get(pid, {"id": pid, "display_id": pid, "title": pid, "url": ""})
        res = dict(base)
        if headline:
            res["headline"] = headline
        if summary:
            res["summary"] = summary
        if extra:
            res.update(extra)
        return res

    if isinstance(raw_editorial, dict):
        try:
            validate_daily_editorial(raw_editorial, analyses)
            hero_raw = raw_editorial.get("hero")
            hero = (
                attach_paper(
                    hero_raw["paper_id"],
                    hero_raw["headline"],
                    hero_raw["summary"],
                    {"kicker": hero_raw["kicker"], "topic_slug": hero_raw["topic_slug"]},
                )
                if isinstance(hero_raw, dict)
                else None
            )
            ed_sections = [
                {
                    "slug": s["slug"],
                    "title": s["title"],
                    "items": [
                        attach_paper(it["paper_id"], it["headline"], it["summary"], {"topic_slug": s["slug"]})
                        for it in s["items"]
                    ],
                }
                for s in raw_editorial.get("sections", [])
            ]
            briefs = [
                attach_paper(
                    b["paper_id"],
                    b["headline"],
                    "",
                    {"topic_slug": b["topic_slug"], "tag": b["tag"]},
                )
                for b in raw_editorial.get("briefs", [])
            ]
            return {
                "source": "model",
                "model": raw_editorial.get("model"),
                "hero": hero,
                "takeaways": list(raw_editorial.get("takeaways", [])),
                "sections": ed_sections,
                "briefs": briefs,
            }, all_papers
        except (ValueError, TypeError, KeyError):
            pass

    # Deterministic concise fallback so every historical day is readable in AIHOT style.
    if not all_papers:
        return {
            "source": "auto",
            "hero": None,
            "takeaways": [],
            "sections": [],
            "briefs": [],
        }, []

    ranked = sorted(
        all_papers,
        key=lambda p: (
            1 if p.get("hf") else 0,
            1 if p.get("contribution") else 0,
            1 if p.get("has_summary") else 0,
            p["id"],
        ),
        reverse=True,
    )
    hero_p = ranked[0]
    hero_slug = hero_p["topic_slugs"][0]
    hero_topic = topic_titles.get(hero_slug, hero_slug)
    hero_kicker = f"头条 · {hero_topic}" + (" · HF Daily" if hero_p.get("hf") else "")
    hero_summary = _shorten_text(hero_p.get("contribution") or hero_p.get("text") or hero_p["title"], 95)
    hero = attach_paper(
        hero_p["id"],
        _shorten_text(hero_p["title"], 72),
        hero_summary,
        {"kicker": hero_kicker, "topic_slug": hero_slug},
    )

    used_ids = {hero_p["id"]}
    curated_sections: list[dict[str, Any]] = []
    curated_total = 0
    for sec in sections:
        if curated_total >= 8:
            break
        slug = sec["slug"]
        pool = sorted(
            (all_by_id[it["id"]] for it in sec.get("items", ()) if it["id"] not in used_ids),
            key=lambda p: (
                1 if p.get("hf") else 0,
                1 if p.get("contribution") else 0,
                1 if p.get("has_summary") else 0,
                p["id"],
            ),
            reverse=True,
        )
        picked: list[dict[str, Any]] = []
        cap = 2 if len(sections) <= 4 else (2 if curated_total < 6 else 1)
        for p in pool:
            if len(picked) >= cap or curated_total >= 8:
                break
            used_ids.add(p["id"])
            curated_total += 1
            picked.append(
                attach_paper(
                    p["id"],
                    _shorten_text(p["title"], 72),
                    _shorten_text(p.get("contribution") or p.get("text") or "暂无一句话要点。", 88),
                    {"topic_slug": slug},
                )
            )
        if picked:
            curated_sections.append({"slug": slug, "title": sec["topic"], "items": picked})

    briefs: list[dict[str, Any]] = []
    for p in ranked:
        if len(briefs) >= 5:
            break
        if p["id"] in used_ids:
            continue
        used_ids.add(p["id"])
        slug = p["topic_slugs"][0]
        short_topic = topic_titles.get(slug, slug).replace("生成与编辑", "").replace("生成与重建", "")
        tag = f"{short_topic} · HF" if p.get("hf") else short_topic
        snippet = p.get("contribution") or p["title"]
        briefs.append(
            attach_paper(
                p["id"],
                _shorten_text(f"{p['title'].split(':', 1)[0]}：{snippet}", 78),
                "",
                {"topic_slug": slug, "tag": tag},
            )
        )

    takeaways = []
    for sec in curated_sections[:3]:
        first_item = sec["items"][0]
        takeaways.append(_shorten_text(f"{sec['title']}：{first_item['summary']}", 74))

    return {
        "source": "auto",
        "hero": hero,
        "takeaways": takeaways,
        "sections": curated_sections,
        "briefs": briefs,
    }, all_papers


def _build_weekly_editorial(
    *,
    sections: list[dict[str, Any]],
    analyses: dict[str, Any],
    raw_editorial: Any,
    public_rows_by_id: dict[str, dict[str, Any]],
    summary_buckets: dict[str, tuple[str, str]],
    topic_titles: dict[str, str],
) -> dict[str, Any]:
    cited_map: dict[str, dict[str, Any]] = {}
    all_contribs: dict[str, dict[str, Any]] = {}
    for slug, obj in analyses.items():
        if isinstance(obj, dict) and isinstance(obj.get("contributions"), dict):
            for pid, c in obj["contributions"].items():
                if isinstance(c, dict):
                    all_contribs.setdefault(pid, c)
    for sec in sections:
        for pid, pinfo in (sec.get("cited_papers") or {}).items():
            cited_map[pid] = {
                **pinfo,
                **({k: all_contribs[pid][k] for k in ("problem", "contribution", "text") if all_contribs.get(pid, {}).get(k)} if pid in all_contribs else {}),
            }

    def ensure_cited(pid: str) -> None:
        if pid not in cited_map:
            cited_map[pid] = _paper_lookup_entry(
                pid,
                member=public_rows_by_id.get(pid),
                summary_buckets=summary_buckets,
                contrib=all_contribs.get(pid),
            )

    if isinstance(raw_editorial, dict):
        try:
            validate_weekly_editorial(raw_editorial, analyses)
            for tsec in raw_editorial.get("topics", []):
                for tr in tsec.get("trends", []):
                    for pid in tr.get("paper_ids", []):
                        ensure_cited(pid)
            for pm in raw_editorial.get("paradigms", []):
                ensure_cited(pm["paper_id"])
            return {
                "source": "model",
                "model": raw_editorial.get("model"),
                "lead": raw_editorial.get("lead", ""),
                "topics": raw_editorial.get("topics", []),
                "paradigms": raw_editorial.get("paradigms", []),
                "cited_papers": cited_map,
            }
        except (ValueError, TypeError, KeyError):
            pass

    ed_topics: list[dict[str, Any]] = []
    ed_paradigms: list[dict[str, Any]] = []
    seen_paradigm_names: set[str] = set()
    lead_claims: list[str] = []

    for sec in sections:
        slug = sec["slug"]
        trends = sec.get("trends") or []
        if not trends:
            continue
        selected_trends = []
        for idx, tr in enumerate(trends[:2]):
            refs = list(tr.get("paper_ids") or ())[:4]
            for pid in refs:
                ensure_cited(pid)
            claim = _shorten_text(tr.get("claim", ""), 78)
            if idx == 0 and claim and len(lead_claims) < 2:
                lead_claims.append(f"{sec['topic']}方面{claim.rstrip('。')}")
            selected_trends.append({
                "claim": claim,
                "summary": _first_sentences(tr.get("reasoning", ""), max_sentences=2, limit=150),
                "boundary": _shorten_text(tr.get("limitations", ""), 95),
                "paper_ids": refs,
            })
        ed_topics.append({
            "slug": slug,
            "title": topic_titles.get(slug, sec["topic"]),
            "count": sec.get("count", 0),
            "trends": selected_trends,
            "skipped_trend": sec.get("skipped_trend"),
            "skipped_papers": sec.get("skipped_papers"),
        })
        an = analyses.get(slug) if isinstance(analyses, dict) else None
        if isinstance(an, dict):
            for pm in an.get("paradigms") or ():
                if len(ed_paradigms) >= 4:
                    break
                name = str(pm.get("name") or "").strip()
                refs = pm.get("paper_ids") or []
                if name and refs and name not in seen_paradigm_names:
                    seen_paradigm_names.add(name)
                    pid = str(refs[0])
                    ensure_cited(pid)
                    ed_paradigms.append({
                        "name": name,
                        "flow": _shorten_text(f"{pm.get('previous', '')} → {pm.get('mechanism', '')}", 88),
                        "paper_id": pid,
                    })

    lead = (
        _shorten_text("；".join(lead_claims) + "。", 165)
        if lead_claims
        else "本周暂无已生成的跨主题技术趋势综合。"
    )
    return {
        "source": "auto",
        "lead": lead,
        "topics": ed_topics,
        "paradigms": ed_paradigms,
        "cited_papers": cited_map,
    }


def _export_ai_daily(out: Path, source: Path, today: dt.date) -> None:
    periods = []
    latest = None
    for path in sorted(source.glob("????-??-??.json"), reverse=True):
        day = dt.date.fromisoformat(path.stem)
        if day > today:
            continue
        issue = read_issue(path, day)
        name = f"ai-daily-{day}.json"
        entry = {
            "id": day.isoformat(),
            "date": day.isoformat(),
            "title": f"{day} · AI 日报",
            "subtitle": "每日 09:00 更新 · 北京时间",
            "data_url": f"periods/{name}",
        }
        payload = {**entry, **issue}
        periods.append(entry)
        if latest is None:
            latest = payload
        _write_compact_json(out / "reports/periods" / name, payload)
    _write_compact_json(out / "data/digests/ai-daily-index.json", {
        "kind": "ai-daily", "generated_on": today.isoformat(), "periods": periods, "latest": latest,
    })
    retained = {entry["data_url"] for entry in periods}
    for path in (out / "reports/periods").glob("ai-daily-????-??-??.json"):
        if f"periods/{path.name}" not in retained:
            path.unlink()


def _export_digests(
    out_dir: Path,
    *,
    rows: list[dict[str, Any]],
    topics: list[tuple[str, str]],
    digest_evidence: dict[str, str],
    summary_buckets: dict[str, tuple[str, str]],
    analysis_root: Path,
    today: dt.date,
    daily_limit: int = 30,
    weekly_limit: int = 12,
) -> None:
    weekly_limit = retained_weekly_limit(analysis_root, today, weekly_limit)
    public_rows_by_id = {row["id"]: row for row in rows}
    topic_titles = {slug: name for name, slug in topics}
    kinds_spec = [
        ("daily", daily_limit, [row for row in rows if row.get("recent_visible", True)]),
        ("weekly", weekly_limit, rows),
    ]
    for kind, limit, kind_rows in kinds_spec:
        filtered_rows = [row for row in kind_rows if digest_period_includes(kind, row["id"])]
        step = 1 if kind == "daily" else 7
        anchor = today if kind == "daily" else today - dt.timedelta(days=today.weekday())
        index_entries: list[dict[str, Any]] = []
        latest_payload: dict[str, Any] | None = None

        for offset in range(limit):
            start = anchor - dt.timedelta(days=offset * step)
            end = start + dt.timedelta(days=step - 1)
            selected = {
                row["id"]: row
                for row in filtered_rows
                if start <= row["digest_date"] <= min(end, today)
            }
            period_doc = load_period_document(analysis_root, kind, start.isoformat()) if analysis_root.is_dir() else {"topics": {}, "editorial": None}
            analyses = period_doc["topics"]
            raw_editorial = period_doc.get("editorial")
            sections: list[dict[str, Any]] = []
            for topic_name, slug in topics:
                members = sorted(
                    (row for row in selected.values() if topic_name in row["topics"]),
                    key=lambda row: (row["digest_date"], row["id"]),
                    reverse=True,
                )
                if not members:
                    continue
                an = analyses.get(slug)
                ids = [row["id"] for row in members]
                valid = False
                if an:
                    try:
                        validate_analysis(
                            an,
                            ids,
                            digest_evidence,
                            titles={row["id"]: row["title"] for row in members},
                            require_trends=(kind == "weekly"),
                        )
                        valid = True
                    except (ValueError, TypeError, KeyError):
                        valid = False
                rendered_html = render_topic(
                    members,
                    digest_evidence,
                    an,
                    include_papers=(kind == "daily"),
                )
                section_obj: dict[str, Any] = {
                    "id": slug,
                    "slug": slug,
                    "topic": topic_name,
                    "label": f"{topic_name} · {len(members)}",
                    "count": len(members),
                    "valid": valid,
                    "html": rendered_html,
                }
                if kind == "daily":
                    contributions = an.get("contributions", {}) if valid and isinstance(an, dict) else {}
                    skipped = an.get("skipped_papers", {}) if valid and isinstance(an, dict) else {}
                    items_out = []
                    for member in members:
                        pid = member["id"]
                        c = contributions.get(pid) if isinstance(contributions, dict) else None
                        base_item = _paper_lookup_entry(pid, member=member, summary_buckets=summary_buckets, contrib=c)
                        base_item.update({
                            "date_basis": member["date_basis"],
                            "digest_date": member["digest_date"].isoformat(),
                            "published_at": str(member.get("published_at") or member["date"].isoformat()),
                            "problem": c.get("problem", "") if isinstance(c, dict) else "",
                            "contribution": c.get("contribution", "") if isinstance(c, dict) else "",
                            "text": c.get("text", "") if isinstance(c, dict) else "",
                            "skipped": skipped.get(pid) if isinstance(skipped, dict) else None,
                        })
                        items_out.append(base_item)
                    section_obj["items"] = items_out
                else:
                    cited_ids: list[str] = []
                    seen_cited: set[str] = set()
                    trends_out = []
                    if valid and isinstance(an, dict):
                        for tr in an.get("trends", []):
                            refs = list(tr.get("paper_ids", ()))
                            for ref in refs:
                                if ref not in seen_cited:
                                    seen_cited.add(ref)
                                    cited_ids.append(ref)
                            trends_out.append({
                                "claim": tr.get("claim", ""),
                                "reasoning": tr.get("reasoning", ""),
                                "limitations": tr.get("limitations", ""),
                                "paper_ids": refs,
                            })
                    contributions = an.get("contributions", {}) if isinstance(an, dict) else {}
                    cited_papers = {}
                    for cid in cited_ids:
                        row = next((m for m in members if m["id"] == cid), public_rows_by_id.get(cid))
                        cited_papers[cid] = _paper_lookup_entry(
                            cid,
                            member=row,
                            summary_buckets=summary_buckets,
                            contrib=contributions.get(cid) if isinstance(contributions, dict) else None,
                        )
                    section_obj["trends"] = trends_out
                    section_obj["skipped_trend"] = an.get("skipped_trend") if valid and isinstance(an, dict) else None
                    section_obj["skipped_papers"] = an.get("skipped_papers") if valid and isinstance(an, dict) else None
                    section_obj["cited_papers"] = cited_papers

                sections.append(section_obj)

            label = start.isoformat() if kind == "daily" else f"{start.isoformat()} — {end.isoformat()}"
            summary_count = sum(pid in digest_evidence for pid in selected)
            period_id = start.isoformat()
            period_filename = f"{kind}-{period_id}.json"
            metadata = {
                "note": DATE_NOTE if kind == "daily" else WEEKLY_NOTE,
                "empty_message": (
                    "本日没有符合公开条件的新论文。" if kind == "daily" else "本周没有符合公开条件的新论文。"
                ),
            }
            period_payload: dict[str, Any] = {
                "id": period_id,
                "date": period_id,
                "title": f"{label} · {'日报' if kind == 'daily' else '周报'}",
                "subtitle": f"{len(selected)} 篇公开论文 · {summary_count} 篇已有摘要"
                + (" · 本周更新中" if kind == "weekly" and today < end else ""),
                "sections": sections,
                "metadata": metadata,
            }
            if kind == "daily":
                editorial, all_papers = _build_daily_editorial(
                    sections=sections,
                    analyses=analyses,
                    raw_editorial=raw_editorial,
                    topic_titles=topic_titles,
                )
                period_payload["editorial"] = editorial
                period_payload["all_papers"] = all_papers
            else:
                period_payload["editorial"] = _build_weekly_editorial(
                    sections=sections,
                    analyses=analyses,
                    raw_editorial=raw_editorial,
                    public_rows_by_id=public_rows_by_id,
                    summary_buckets=summary_buckets,
                    topic_titles=topic_titles,
                )

            _write_compact_json(out_dir / "reports/periods" / period_filename, period_payload)
            if offset == 0:
                latest_payload = period_payload

            index_entries.append({
                "id": period_id,
                "date": period_id,
                "title": period_payload["title"],
                "subtitle": period_payload["subtitle"],
                "paper_count": len(selected),
                "summary_count": summary_count,
                "data_url": f"periods/{period_filename}",
                "section_labels": [s["label"] for s in sections],
                "metadata": metadata,
            })

        _write_compact_json(
            out_dir / "data/digests" / f"{kind}-index.json",
            {
                "kind": kind,
                "generated_on": today.isoformat(),
                "periods": index_entries,
                "latest": latest_payload,
            },
        )


def _export_milestones(
    out_dir: Path,
    *,
    milestone_catalog: dict[str, Any],
    readings_dir: Path = DEFAULT_READINGS_DIR,
) -> list[dict[str, Any]]:
    index_items: list[dict[str, Any]] = []
    for topic, family in iter_families(milestone_catalog):
        if family.get("page_status") != "ready":
            continue
        notes = load_snapshot_release_notes(family, readings_dir=readings_dir)
        releases_out: list[dict[str, Any]] = []
        ready_count = 0
        for rel in family.get("releases", []):
            slug = rel["slug"]
            note = notes.get(slug)
            ready = bool(note and note.get("ready"))
            if ready:
                ready_count += 1
            raw_fields = (note or {}).get("fields_html") or {}
            fields_html = {
                heading: (
                    raw_fields[heading]
                    if isinstance(raw_fields.get(heading), str) and raw_fields[heading].strip()
                    else "<p>/</p>"
                )
                for heading, _ in DEEP_READING_FIELDS
            }
            releases_out.append({
                "slug": slug,
                "name": rel["name"],
                "release_date": rel["release_date"],
                "status": rel.get("status", "released"),
                "status_label": STATUS_LABELS.get(rel.get("status", "released"), rel.get("status", "released")),
                "comparison_group": rel.get("comparison_group", ""),
                "summary": rel.get("summary") or "/",
                "sources": rel.get("sources", []),
                "links": rel.get("links", []),
                "deep_reading_ready": ready,
                "fields_html": fields_html,
                "article_html": (note or {}).get("article_html", "") if ready else "",
            })

        detail = {
            "slug": family["slug"],
            "name": family["name"],
            "organization": family.get("organization", ""),
            "topic": topic["name"],
            "summary": family.get("summary", ""),
            "comparison_groups": family.get("comparison_groups", []),
            "field_headers": [label for _, label in DEEP_READING_FIELDS],
            "ready_notes_count": ready_count,
            "releases": releases_out,
        }
        _write_compact_json(out_dir / "data/milestones" / f"{family['slug']}.json", detail)
        release_dates = [r["release_date"] for r in releases_out]
        index_items.append({
            "slug": family["slug"],
            "name": family["name"],
            "organization": family.get("organization", ""),
            "topic": topic["name"],
            "summary": family.get("summary", ""),
            "release_count": len(releases_out),
            "ready_notes_count": ready_count,
            "latest_release_date": max(release_dates) if release_dates else None,
            "latest_release_name": releases_out[-1]["name"] if releases_out else "",
        })

    _write_compact_json(
        out_dir / "data/milestones-index.json",
        {"families": index_items},
    )
    return index_items


def _json_default(value: Any) -> Any:
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, tuple):
        return list(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def export_web(
    out_dir: str | Path,
    *,
    config_path: str | Path = paths.CONFIG,
    conference_config_path: str | Path = paths.ROOT / "config/conferences.yaml",
    milestone_catalog_path: str | Path = paths.ROOT / "config/milestone_models.yaml",
    readings_dir: Path = DEFAULT_READINGS_DIR,
    generated_on: dt.date | None = None,
) -> dict[str, Any]:
    """Compile all public content and config into structured static web artifacts."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    today = generated_on or dt.datetime.now(ZONE).date()
    cfg_path = Path(config_path).resolve()
    project_root = cfg_path.parent.parent
    site_config = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    def cfg_source(key: str, fallback: str) -> Path:
        raw = Path(site_config.get(key, fallback))
        return raw if raw.is_absolute() else project_root / raw

    archive_path = cfg_source("json_gitpage_path", "content/papers/archive.json")
    ledger_path = cfg_source("candidate_ledger_path", "content/papers/ledger")
    annotation_path = cfg_source("annotation_path", "content/papers/paper-annotations.json")
    conf_lib_path = cfg_source("conference_library_path", "content/papers/conference-library.json")
    analysis_root = project_root / "content/papers/digests"
    summaries_dir = project_root / "content/papers/summaries"

    data = json.loads(archive_path.read_text(encoding="utf-8"))
    labels = load_label_definitions(cfg_path)
    annotations = load_annotation_catalog(annotation_path, load_annotation_definitions(cfg_path))
    milestone_catalog = load_milestone_catalog(milestone_catalog_path)
    ledger = load_candidate_ledger(ledger_path)
    cutoff = site_config.get("collection", {}).get("review_required_since")
    candidate_statuses = (
        load_candidate_statuses(ledger_path, review_required_since=str(cutoff))
        if cutoff is not None
        else {}
    )
    library = load_library(conf_lib_path)

    filtered_data = filter_archive(data, ledger, site_config, annotations)
    normalized_data = normalize_archive_dict(filtered_data)
    archive_ids = set(normalized_data)
    merged_conferences: dict[str, list[dict[str, Any]]] = {}
    for record in library.get("papers", {}).values():
        paper_id = record.get("arxiv_id")
        if paper_id not in archive_ids or not record.get("topics") or candidate_statuses.get(paper_id) == "rejected":
            continue
        merged_conferences.setdefault(paper_id, []).append(record)
        existing = annotations.get(paper_id)
        inherited = conference_annotation(record)
        current_topics = list(normalized_data.get(paper_id, {}).get("topics", ()))
        merged_topics = tuple(
            dict.fromkeys((*current_topics, *record["topics"], *(_annotation_values(existing)[0] if existing else ())))
        )
        source = existing or inherited
        _, tags, paper_type, institutions = _annotation_values(source) if source else ((), (), "paper", ())
        annotations[paper_id] = PaperAnnotation(merged_topics, tags, paper_type, institutions)

    extra_rows = library_rows(library, filtered_data, ledger)
    extra_rows.extend(external_rows(ledger))
    extra_rows = [row for row in extra_rows if not excluded_row(site_config, row)]
    excluded_years = {int(year) for year in site_config.get("publication", {}).get("excluded_years", [])}

    all_categories, _ = build_archive(
        filtered_data,
        labels,
        annotations,
        candidate_statuses,
        extra_rows,
        publication_ledger=ledger["papers"],
        excluded_years=excluded_years,
    )
    all_rows = [row for category in all_categories for row in _iter_category_rows(category)]
    apply_subtopic_markers(all_rows, ledger, site_config)

    proceedings_catalog = load_proceedings_catalog()
    conference_matches = match_papers(all_rows, proceedings_catalog)
    for row in all_rows:
        records = merged_conferences.get(row["id"], ())
        if records:
            row["conference_aliases"] = [record["id"] for record in records]
        row["conferences"] = conference_matches.get(row["id"], row.get("conferences", []))
        hf_daily = ledger.get("papers", {}).get(row["id"], {}).get("hf_daily")
        if hf_daily:
            row["hf_daily"] = hf_daily
    retain_library_matches(all_rows, library, ledger)

    conferences = load_conferences(conference_config_path, as_of=today)
    categories, _ = filter_recent_archive(all_categories, today.year)
    partition_archive_sources(
        categories,
        {meeting.edition for conf in conferences for meeting in conf.meetings},
    )

    label_slugs = {label.name: label.slug for label in labels}
    visible_topics_order = {label.slug: idx for idx, label in enumerate(labels)}

    archive_rows_map: dict[str, dict[str, Any]] = {}
    for category in categories:
        for row in _iter_category_rows(category):
            archive_rows_map.setdefault(row["id"], row)
    archive_rows = sorted(archive_rows_map.values(), key=paper_table_sort_key, reverse=True)

    all_rows_by_id: dict[str, dict[str, Any]] = {}
    for row in all_rows:
        all_rows_by_id.setdefault(row["id"], row)

    # 1) Compile sharded summaries (arXiv + conference library) into data/summaries/*.json
    arxiv_summaries = load_all_summaries(summaries_dir) if summaries_dir.is_dir() else {}
    bucketed_summaries: dict[str, dict[str, dict[str, Any]]] = {}
    summary_buckets: dict[str, tuple[str, str]] = {}

    for paper_id, s in arxiv_summaries.items():
        bucket = _summary_bucket_for_id(paper_id)
        entry = {
            "one_sentence": s["one_sentence"],
            "problem": s["problem"],
            "contributions": list(s["contributions"]),
            "url": f"https://arxiv.org/abs/{paper_id}",
        }
        bucketed_summaries.setdefault(bucket, {})[paper_id] = entry
        summary_buckets[paper_id] = (bucket, _truncate_teaser(s["one_sentence"]))

    for record_id, record in library.get("papers", {}).items():
        raw_s = record.get("summary")
        if isinstance(raw_s, dict) and raw_s.get("one_sentence") and raw_s.get("problem") and raw_s.get("contributions"):
            bucket = _summary_bucket_for_id(record_id)
            url = record.get("url") or (f"https://arxiv.org/abs/{record['arxiv_id']}" if record.get("arxiv_id") else "")
            entry = {
                "one_sentence": " ".join(str(raw_s["one_sentence"]).split()),
                "problem": " ".join(str(raw_s["problem"]).split()),
                "contributions": [" ".join(str(c).split()) for c in raw_s["contributions"]],
                "url": str(url),
            }
            bucketed_summaries.setdefault(bucket, {})[record_id] = entry
            summary_buckets.setdefault(record_id, (bucket, _truncate_teaser(entry["one_sentence"])))

    # Ensure arXiv papers that have conference_summary fallback also resolve by their own ID
    for row in all_rows_by_id.values():
        pid = row["id"]
        if pid in summary_buckets:
            continue
        for alias in row.get("conference_aliases", ()):
            rec = library.get("papers", {}).get(alias, {})
            raw_s = rec.get("summary")
            if isinstance(raw_s, dict) and raw_s.get("one_sentence") and raw_s.get("problem") and raw_s.get("contributions"):
                bucket = _summary_bucket_for_id(alias)
                entry = {
                    "one_sentence": " ".join(str(raw_s["one_sentence"]).split()),
                    "problem": " ".join(str(raw_s["problem"]).split()),
                    "contributions": [" ".join(str(c).split()) for c in raw_s["contributions"]],
                    "url": str(rec.get("url") or row.get("paper_url") or ""),
                }
                bucketed_summaries.setdefault(bucket, {})[pid] = entry
                summary_buckets[pid] = (bucket, _truncate_teaser(entry["one_sentence"]))
                break

    for bucket, entries in sorted(bucketed_summaries.items()):
        _write_compact_json(out / "data/summaries" / f"{bucket}.json", entries)

    # 2) Build monthly 12-month density sparkline & papers-index.json
    topic_counts = {label.slug: 0 for label in labels}
    papers_out: list[dict[str, Any]] = []
    density_map: dict[str, dict[str, Any]] = {}
    months_axis: list[str] = []
    y, m = today.year, today.month
    for _ in range(12):
        ym = f"{y:04d}-{m:02d}"
        months_axis.append(ym)
        density_map[ym] = {"month": ym, "total": 0, "topics": {}}
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months_axis.reverse()

    for row in archive_rows:
        pid = row["id"]
        added_date = _first_collected(ledger.get("papers", {}).get(pid, {}).get("collected_at"))
        if added_date is None and row.get("conference_library"):
            added_date = _first_collected(library.get("papers", {}).get(pid, {}).get("first_seen_at"))
        if added_date is None and _date_precision(row) == 3:
            added_date = row["date"]
        item = _serialize_compact_paper(
            row,
            label_slugs=label_slugs,
            summary_buckets=summary_buckets,
            candidate_statuses=candidate_statuses,
            visible_topics_order=visible_topics_order,
            added_date=added_date,
        )
        papers_out.append(item)
        for slug in item["topics"]:
            topic_counts[slug] = topic_counts.get(slug, 0) + 1
        if item["date_precision"] >= 2:
            ym = item["date"][:7]
            if ym in density_map:
                density_map[ym]["total"] += 1
                for slug in item["topics"]:
                    density_map[ym]["topics"][slug] = density_map[ym]["topics"].get(slug, 0) + 1

    latest_paper_date = max(
        (
            item["date"]
            for item in papers_out
            if item.get("date_precision") == 3 and item.get("date")
        ),
        default=today.isoformat(),
    )
    latest_batch_count = sum(
        1
        for item in papers_out
        if item.get("date_precision") == 3 and item.get("date") == latest_paper_date
    )

    topics_meta = [
        {
            "slug": label.slug,
            "name": label.name,
            "count": topic_counts.get(label.slug, 0),
            "description": str(getattr(label, "description", "") or ""),
        }
        for label in labels
    ]
    _write_compact_json(
        out / "data/papers-index.json",
        {
            "generated_on": today.isoformat(),
            "latest_batch_date": latest_paper_date,
            "topics": topics_meta,
            "monthly_density": [density_map[ym] for ym in months_axis],
            "papers": papers_out,
        },
    )

    # 3) Conferences
    dashboard_cat = load_dashboard_catalog(DASHBOARD_CATALOG, conferences)
    conf_meta = _export_conferences(
        out,
        conferences=conferences,
        proceedings_catalog=proceedings_catalog,
        dashboard_catalog=dashboard_cat,
        all_rows_by_id=all_rows_by_id,
        label_slugs=label_slugs,
        summary_buckets=summary_buckets,
        as_of=today,
    )

    # 4) Digests
    _export_ai_daily(out, project_root / "content/ai-daily", today)
    digest_rows, digest_topics = load_public_papers(
        cfg_path,
        today=today,
        archive_path=archive_path,
        candidate_path=ledger_path,
        annotation_path=annotation_path,
        include_historical=True,
    )
    digest_evidence = load_digest_evidence(project_root / "docs", analysis_root)
    _export_digests(
        out,
        rows=digest_rows,
        topics=digest_topics,
        digest_evidence=digest_evidence,
        summary_buckets=summary_buckets,
        analysis_root=analysis_root,
        today=today,
    )

    # 5) Milestones
    milestones_meta = _export_milestones(
        out,
        milestone_catalog=milestone_catalog,
        readings_dir=readings_dir,
    )

    # 6) Search Index + Legacy togos-papers.json + Site Meta
    summary_catalog = {
        "all": {
            pid: {
                "status": "ready",
                "url": f"data/summaries/{bucket}.json#summary-{pid}",
                "summary_id": f"summary-{pid}",
            }
            for pid, (bucket, _) in summary_buckets.items()
        }
    }
    search_docs = [
        *build_paper_search_documents(categories, summary_catalog),
        *build_milestone_search_documents(milestone_catalog),
    ]
    atomic_write_text(
        out / "search-index.json",
        serialize_search_index(search_docs, generated_on=today),
    )

    legacy_map = export_legacy_topic_map(filtered_data)
    togos_archive = {
        topic: {
            key: row
            for key, row in entries.items()
            if publication_date(ledger["papers"].get(key, {})) is not None
        }
        for topic, entries in legacy_map.items()
    }
    atomic_write_text(
        out / "togos-papers.json",
        json.dumps(togos_archive, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )

    site_meta = {
        "generated_on": today.isoformat(),
        "latest_batch_date": latest_paper_date,
        "latest_batch_count": latest_batch_count,
        "archived_count": len(archive_rows),
        "ready_summary_count": sum(1 for item in papers_out if item["has_summary"]),
        "milestone_families_count": len(milestones_meta),
        "section_intros": {
            key: {"title": sec.label, "subtitle": sec.description, "badge": sec.content_label, "route": sec.route}
            for key, sec in SECTIONS_BY_KEY.items()
            if key in {"learning", "milestones"}
        },
        "topics": topics_meta,
        "tag_groups": site_config.get("paper_tag_groups", {}),
        "topic_tag_dimensions": site_config.get("paper_topic_tag_dimensions", {}),
        "conferences": conf_meta,
        "milestones": milestones_meta,
    }
    _write_compact_json(out / "data/site-meta.json", site_meta)

    return {
        "out_dir": str(out),
        "papers": len(papers_out),
        "summary_buckets": len(bucketed_summaries),
        "conferences": len(conf_meta),
        "milestones": len(milestones_meta),
        "search_documents": len(search_docs),
    }
