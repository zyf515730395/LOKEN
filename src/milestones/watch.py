"""Discover changes for editorial review; a Hub upload is not a release date."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urljoin, urlsplit
import json
import re

from bs4 import BeautifulSoup
import requests

from .catalog import iter_families, load_milestone_catalog
from .trending import API, REPORTS, ROOT, ZONE, atomic_write_json, prepare, valid_id

SEED_RELEASES = "https://docs.volcengine.com/docs/ark/model-release-announcement?lang=zh"
ALI_RELEASES = "https://www.alibabacloud.com/help/en/model-studio/newly-released-models"

# The first item is an official Hub namespace, other items are release indexes.
FEEDS = {
    "flux": ("black-forest-labs", "https://bfl.ai/blog"),
    "qwen-image": ("Qwen", ALI_RELEASES),
    "seedream": ("", "https://seed.bytedance.com/en", SEED_RELEASES),
    "stable-diffusion": ("stabilityai", "https://stability.ai/news-updates"),
    "z-image": ("Tongyi-MAI",),
    "ltx": ("Lightricks",),
    "wan": ("Wan-AI", ALI_RELEASES),
    "seedance": ("", "https://seed.bytedance.com/en", SEED_RELEASES),
    "hunyuan3d": ("tencent",),
    "trellis": ("microsoft",),
    "vggt": ("facebook", "https://raw.githubusercontent.com/facebookresearch/vggt-omega/main/README.md"),
}


def listing(source):
    if source.startswith("https:"):
        res = requests.get(source, timeout=(4, 12))
        res.raise_for_status()
        if source.endswith("README.md"):
            return {source + "#" + str(i): line[:240] for i, line in enumerate(res.text.splitlines())
                    if line.startswith(("- [", "* [")) and "20" in line}
        page = BeautifulSoup(res.content, "html.parser")
        items = {}
        if source == SEED_RELEASES:
            # Model IDs persist when a launch entry is edited or moved to another table.
            model_ids = re.findall(r"\bdoubao-seed(?:ance|ream)-[a-zA-Z0-9.-]{1,64}", res.text, re.I)
            return {source + "#" + name: name for name in model_ids}
        if source == ALI_RELEASES:
            for row in page.select("p"):
                name = row.get_text(" ", strip=True)
                if re.fullmatch(r"(?:qwen[- ]?image|(?:happy)?wan)[- .]?\d[\w. -]{0,64}", name, re.I):
                    items[source + "#" + name] = name
        if source == "https://seed.bytedance.com/en":
            html = res.text.replace("\\u002F", "/").replace("\\u002f", "/")
            for slug in re.findall(r'/en/(?:blog/)?[a-zA-Z0-9_-]*seed(?:ance|ream)[a-zA-Z0-9_-]*', html, re.I):
                items[urljoin(source, slug)] = slug.split("/")[-1]
        for a in page.select("a[href]"):
            link = urljoin(source, a["href"]).split("#")[0].split("?")[0]
            if urlsplit(link).netloc != urlsplit(source).netloc or not link.startswith("https://"):
                continue
            label = " ".join(a.stripped_strings).strip()
            if label:
                items[link] = label[:180]
        # Some vendors publish updates in a table under one stable URL.
        for row in page.select("tr"):
            text = " ".join(row.stripped_strings)
            if text:
                items[source + "#" + str(len(items))] = text[:240]
        return items
    queries = {"tencent": "Hunyuan3D", "microsoft": "TRELLIS", "facebook": "vggt",
               "Qwen": "Qwen-Image", "stabilityai": "stable-diffusion"}
    res = requests.get(API, params={"author": source, "search": queries.get(source),
                                    "limit": 100, "sort": "createdAt",
                                    "expand[]": "createdAt"}, timeout=(4, 12))
    res.raise_for_status()
    return {"https://huggingface.co/" + row["id"]: row["id"]
            for row in res.json() if valid_id(row.get("id"))}


def collect_source(source):
    try:
        items = listing(source)
        if not items:
            return "empty"
        return items
    except (requests.RequestException, ValueError, KeyError, AttributeError, TypeError) as exc:
        return type(exc).__name__


def watch():
    day = datetime.now(ZONE).date().isoformat()
    path = REPORTS / f"releases-{day}.json"
    if path.exists():
        current = json.loads(path.read_text(encoding="utf-8"))
        if not current["errors"]:
            return current
    files = sorted(REPORTS.glob("releases-????-??-??.json"))
    prev = json.loads(files[-1].read_text(encoding="utf-8")) if files else {}
    previous = prev.get("seen", {})
    catalog = load_milestone_catalog(ROOT.parents[1] / "config/milestone_models.yaml")
    families = [f["slug"] for _, f in iter_families(catalog) if f["page_status"] == "ready"]
    sources = sorted({s for f in families for s in FEEDS.get(f, ()) if s})
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = dict(zip(sources, pool.map(collect_source, sources)))
    seen = {k: list(v) for k, v in previous.items()}
    changes = prev["changes"][:] if prev.get("date") == day else []
    errors = {}
    for family in families:
        if family not in FEEDS:
            errors[family] = "missing feed"
        term = family.replace("-", "")
        for source in FEEDS.get(family, ()):
            if not source:
                continue
            key = f"{family}@{source}"
            data = responses[source]
            if isinstance(data, str):
                errors[key] = data
                continue
            known = set(previous.get(key, []))
            items = []
            for link, title in data.items():
                compare = re.sub("[^a-z0-9]", "", (title + link).lower())
                if term not in compare and not (family == "stable-diffusion" and "sdxl" in compare):
                    continue
                identity = title if "#" in link else link
                items.append(identity)
                if key in previous and identity not in known:
                    changes.append({"family": family, "title": title, "url": link.split("#")[0]})
            if not items:
                errors[key] = "no matching entries"
                continue
            seen[key] = sorted(known.union(items))
    report = dict(date=day, checked=datetime.now(ZONE).isoformat(), seen=seen,
                  changes=changes, errors=errors)
    atomic_write_json(path, report)
    return report


def daily(period, remote):
    """Run inside the existing paper lock, with a separate publication scope."""
    result = {"period": period, "path": None}
    try:
        path = prepare(period, remote=remote)
        result["path"] = path
        result["ranking"] = "prepared" if path else "archived"
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        result["ranking"] = "deferred"
        result["ranking_error"] = str(error)[:250]
    if remote:
        try:
            report = watch()
            result.update(review_day=report["date"], review=report["changes"], feed_errors=report["errors"])
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
            result["feed_errors"] = {"watch": type(error).__name__}
    return result


if __name__ == "__main__":
    report = watch()
    print(json.dumps({k: report[k] for k in ("date", "changes", "errors")}, ensure_ascii=False))
