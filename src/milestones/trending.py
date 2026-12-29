"""Daily public Hub observations. No inference, tokens or raw model cards."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import re
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from papers import paths
from papers.candidate_ledger import atomic_write_json

ZONE = ZoneInfo("Asia/Shanghai")
ROOT = paths.ROOT / "content/milestones"
REPORTS = paths.ROOT / "build/reports/model-daily"
API = "https://huggingface.co/api/models"
TASKS = {
    "Image": ("text-to-image", "image-to-image", "image-text-to-image",
              "unconditional-image-generation"),
    "Video": ("text-to-video", "image-to-video", "video-to-video", "image-text-to-video"),
    "3D": ("text-to-3d", "image-to-3d"),
}
REPO = re.compile(r"(?:[\w.-]+/)?[\w.-]+", re.ASCII)
QUANT = re.compile(r"[-_.](?:GGUF|fp8|int8|int4|nf4|bnb-4bit|bf16|fp16|q[234568](?:_k_[ms])?)$", re.I)


def valid_id(value):
    return (isinstance(value, str) and 0 < len(value) <= 194 and REPO.fullmatch(value)
            and not set(value.split("/")) & {".", ".."})


def session():
    client = requests.Session()
    client.headers["User-Agent"] = "LOKEN-Models/1.0 (+https://github.com/zyf515730395/LOKEN)"
    retry = Retry(total=2, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504),
                  respect_retry_after_header=False)
    client.mount("https://", HTTPAdapter(max_retries=retry))
    return client


# Confirmed parent when a model card omits machine-readable base_model.
# https://huggingface.co/DataifyResearch/Minimax-h3_Singularity_V3
PARENTS = {"dataifyresearch/minimax-h3_singularity_v3": "minimaxai/minimax-h3"}


def identity(row):
    # Trust a single explicit parent. Do not collapse multi-parent merges or
    # remove real generation/parameter names such as 2.1, 14B, fast or dev.
    bases = {tag.removeprefix("base_model:") for tag in row.get("tags", [])
             if tag.startswith("base_model:") and tag.count(":") == 1}
    metadata = row.get("baseModels") or []
    parents = metadata.get("models", []) if isinstance(metadata, dict) else metadata
    bases.update(b if isinstance(b, str) else b.get("id", "")
                 for b in parents if isinstance(b, (str, dict)))
    bases = {b for b in bases if valid_id(b)}
    if len(bases) == 1:
        return next(iter(bases)).lower()
    name = row["id"]
    return PARENTS.get(name.lower(), (QUANT.sub("", name) or name).lower())


def collect_task(client, task):
    response = client.get(API, params={
        "pipeline_tag": task, "sort": "trendingScore", "limit": 60,
        "expand[]": ["pipeline_tag", "trendingScore", "tags", "baseModels"],
    }, timeout=(5, 16))
    response.raise_for_status()
    records = response.json()
    if not isinstance(records, list) or not records:
        raise ValueError(f"Missing Hub ranking for {task}")
    rows = []
    for rank, raw in enumerate(records, 1):
        if raw.get("pipeline_tag") != task or not valid_id(raw.get("id")):
            continue
        # Codec components cannot generate the requested output on their own.
        if re.search(r"(?:[-_]vae|CrispVAE|[-_]text[-_]encoder)$", raw["id"], re.I):
            continue
        score = raw.get("trendingScore")
        if type(score) is not int or score < 0:
            continue
        rows.append(dict(id=raw["id"], task=task, score=score, rank=rank, key=identity(raw)))
    if not rows:
        raise ValueError(f"No rankable rows for {task}")
    return rows


def top_five(rows):
    # Equal scores retain task order, then original Hub order within each task.
    parents = {r["id"].lower(): r["key"] for r in rows}
    found, result = set(), []
    for row in sorted(rows, key=lambda r: -r["score"]):
        key = row["key"]
        chain = set()
        while key in parents and key != parents[key] and key not in chain:
            chain.add(key)
            key = parents[key]
        if key in chain:
            key = min(chain)
        if key not in found:
            result.append({**row, "key": key})
            found.add(key)
        if len(result) == 5:
            break
    return result


def check_day(day):
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("Expected an ISO calendar date")


def validate(snapshot, day):
    check_day(day)
    if (not isinstance(snapshot, dict) or set(snapshot) != {"date", "captured", "groups"}
            or snapshot["date"] != day or not isinstance(snapshot["captured"], str)
            or not isinstance(snapshot["groups"], dict) or set(snapshot["groups"]) != set(TASKS)):
        raise ValueError("Unexpected model snapshot structure")
    when = datetime.fromisoformat(snapshot["captured"])
    if (not when.tzinfo or when.astimezone(ZONE).date().isoformat() != day
            or when > datetime.now(ZONE) + timedelta(minutes=5)):
        raise ValueError("Snapshot must use its actual observation day")
    for group, items in snapshot["groups"].items():
        if not isinstance(items, list) or len(items) != 5:
            raise ValueError(f"Invalid {group} ranking length")
        seen, ids, ranks = set(), set(), set()
        previous = None
        for row in items:
            if (not isinstance(row, dict) or set(row) != {"id", "task", "score", "rank", "key"}
                    or not valid_id(row["id"]) or not valid_id(row["key"])
                    or row["task"] not in TASKS[group] or row["key"].lower() in seen
                    or row["id"].lower() in ids or type(row["rank"]) is not int
                    or not 1 <= row["rank"] <= 60 or (row["task"], row["rank"]) in ranks
                    or type(row["score"]) is not int or row["score"] < 0):
                raise ValueError(f"Invalid {group} ranking record")
            order = (-row["score"], TASKS[group].index(row["task"]), row["rank"])
            if previous is not None and order < previous:
                raise ValueError(f"Invalid {group} ranking order")
            seen.add(row["key"].lower())
            ids.add(row["id"].lower())
            ranks.add((row["task"], row["rank"]))
            previous = order
    return snapshot


def fetch():
    groups = {}
    with session() as client:
        for group, tasks in TASKS.items():
            groups[group] = top_five([row for task in tasks for row in collect_task(client, task)])
    now = datetime.now(ZONE)
    day = now.date().isoformat()
    return validate(dict(date=day, captured=now.isoformat(timespec="seconds"), groups=groups), day)


def read(path):
    return validate(json.loads(path.read_text(encoding="utf-8")), path.stem)


def stage():
    snapshot = fetch()
    inbox = ROOT / "inbox"
    day = snapshot["date"]
    validate(snapshot, day)
    target = inbox / (day + ".json")
    if not (ROOT / "trending" / target.name).exists():
        previous = None
        if target.is_file():
            try:
                previous = datetime.fromisoformat(read(target)["captured"])
            except ValueError:
                pass  # Supersede a rejected slot with a verified capture.
        if previous is None or previous < datetime.fromisoformat(snapshot["captured"]):
            atomic_write_json(target, snapshot)
    for path in inbox.glob("????-??-??.json"):
        if (date.fromisoformat(path.stem) < date.fromisoformat(day) - timedelta(days=7)
                and (ROOT / "trending" / path.name).is_file()):
            path.unlink()
    return snapshot["captured"]


def prepare(day, *, remote=True):
    """Select the latest successful slot, or take a current-day fallback."""
    check_day(day)
    target = ROOT / "trending" / f"{day}.json"
    if target.exists():
        read(target)
        return None
    candidate = ROOT / "inbox" / target.name
    try:
        observation = read(candidate)
    except (FileNotFoundError, ValueError) as error:
        if not remote or day != datetime.now(ZONE).date().isoformat():
            raise ValueError("No valid same-day HF observation") from error
        observation = fetch()
    atomic_write_json(target, validate(observation, day))
    return target


def history(root=ROOT):
    seen = {key: {} for key in TASKS}
    prev = {key: {} for key in TASKS}
    history = []
    for path in sorted((root / "trending").glob("????-??-??.json")):
        item = read(path)
        day = item["date"]
        for group, rows in item["groups"].items():
            for index, row in enumerate(rows, 1):
                key = row["key"].lower()
                row["first"] = seen[group].setdefault(key, day)
                old = prev[group].get(key)
                if not history:
                    row["change"] = None
                elif old is not None:
                    row["change"] = old - index
                else:
                    row["change"] = "new" if row["first"] == day else "return"
            prev[group] = {r["key"].lower(): i for i, r in enumerate(rows, 1)}
        history.append(item)
    return history
