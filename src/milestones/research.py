"""Compile reviewed model dossiers into the same data for maps, search and comparison."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from latex2mathml.converter import convert

FIELDS = {"data", "latent", "text", "architecture", "training", "limits", "objective", "inference", "evaluation"}
SECTIONS = ("data", "architecture", "math", "training", "inference", "experiments", "limitations")


def _check_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Expected a public HTTPS model reference")


def _check_math(tex):
    if not tex.strip() or re.search(r"\\(?:href|url|style|class|html|include)|[<]", tex):
        raise ValueError("Invalid equation")
    math = convert(tex, display="block")
    if "<merror" in math or "javascript:" in math.lower():
        raise ValueError("Invalid MathML")
    return math


def compile_family(topic, family, models_root: Path):
    slug = family["slug"]
    data = json.loads((models_root / "research" / f"{slug}.json").read_text(encoding="utf-8"))
    if (data["family"] != slug or set(data["sections"]) != set(SECTIONS)
            or any(not s.strip() for s in data["sections"].values())
            or not data["intro"].strip() or not data["derivation"].strip()
            or not all(re.search(r"\[\d+\]", text) for text in [*data["sections"].values(), data["replication"]])
            or len(data["pipeline"]) < 3 or any(len(pair) != 2 for pair in data["pipeline"])):
        raise ValueError(f"Incomplete research: {slug}")
    dt.date.fromisoformat(data["reviewed"])
    source_count = len(data["references"])
    for ref in data["references"]:
        if not ref["title"].strip():
            raise ValueError(f"Missing reference title: {slug}")
        _check_url(ref["url"])
    for citation in re.findall(r"\[(\d+)\]", json.dumps(data, ensure_ascii=False)):
        if not 1 <= int(citation) <= source_count:
            raise ValueError(f"Unresolved reference [{citation}] in {slug}")
    analyses = data.pop("releases")
    if set(analyses) != {r["slug"] for r in family["releases"]}:
        raise ValueError(f"Release inventory differs from reviewed data: {slug}")
    if (set(data["generations"]) != {r["generation"] for r in analyses.values()}
            or any(not label.strip() for label in data["generations"].values())):
        raise ValueError(f"Missing generation highlight: {slug}")
    items, generation_marks, options = [], [], []
    for rel in family["releases"]:
        rid = rel["slug"]
        row = analyses[rid]
        if (list(row["variants"]) != rel["variants"] or not row["delta"].strip()
                or not row["generation"] or set(row["fields"]) - FIELDS
                or type(row["major"]) is not bool):
            raise ValueError(f"Review the variant inventory and fields: {slug}/{rid}")
        if row["major"]:
            generation_marks.append({"name": row["generation"], "date": rel["release_date"],
                                     "slug": rid, "status": rel["status"]})
        references = []
        for link in rel["sources"]:
            _check_url(link["url"])
            idx = next((i for i, ref in enumerate(data["references"], 1)
                        if ref["url"] == link["url"]), None)
            if not idx:
                data["references"].append({"title": f'{rel["name"]} · {link["type"].replace("_", " ")}',
                                           "url": link["url"]})
                idx = len(data["references"])
            references.append(idx)
        variants = []
        for i, (name, fields) in enumerate(row["variants"].items()):
            uid = f"{rid}:{i}"
            if not fields["focus"].strip() or set(fields) - FIELDS - {"focus", "event"}:
                raise ValueError(f"Unknown comparison field: {uid}")
            # A field can be shared only by explicit decision in the reviewed release record.
            values = {**row["fields"], **fields}
            if not all(isinstance(v, str) and v.strip() for v in values.values()):
                raise ValueError(f"Empty comparison value: {uid}")
            event = values.pop("event", None)
            variants.append({"id": uid, "name": name, "fields": values, "event": event})
            options.append({"id": uid, "name": name})
        items.append({"slug": rid, "name": rel["name"], "date": rel["release_date"],
                      "status": rel["status"], "generation": row["generation"],
                      "delta": row["delta"], "sources": references, "variants": variants})
    ids = {v["id"] for v in options}
    if (not generation_marks or len(ids) != len(options) or len(set(data["defaults"])) != 2
            or len(data["defaults"]) != 2 or not set(data["defaults"]) <= ids):
        raise ValueError(f"Invalid model anchors: {slug}")
    for edge in data["relations"]:
        if (not {edge["from"], edge["to"]} <= ids or edge["from"] == edge["to"]
                or not edge["label"].strip() or not 1 <= edge["ref"] <= source_count):
            raise ValueError(f"Invalid relationship: {slug}")
    data["equation"] = _check_math(data.pop("formula"))
    data.update(name=family["name"], organization=family["organization"], topic=topic["navigation_topic"],
                releases=items, sections={k: data["sections"][k] for k in SECTIONS})
    meta = {"slug": slug, "name": family["name"], "organization": family["organization"],
            "topic": topic["navigation_topic"], "release_count": len(items),
            "variant_count": len(options), "latest_release_date": items[-1]["date"],
            "latest_release_name": items[-1]["name"]}
    return data, meta, {**meta, "marks": generation_marks, "options": options}
