"""Validate, archive and publish one AI HOT heartbeat result without fetching news."""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

from papers import paths
from papers.candidate_ledger import atomic_write_json


ZONE = ZoneInfo("Asia/Shanghai")
ARCHIVE = paths.ROOT / "content/ai-daily"
CHECKPOINTS = paths.ROOT / "build/reports/ai-daily"
ITEM_URL = re.compile(r"https://aihot\.news/(?:items|story|api/v1/agent/stories)/[a-zA-Z0-9_-]+")


def validate_issue(issue: dict, day: date) -> dict:
    if not isinstance(issue, dict) or set(issue) != {"date", "time", "daily_url", "daily", "hot"}:
        raise ValueError("Expected date, time, daily_url, daily and hot")
    if issue["date"] != day.isoformat() or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(issue["time"])):
        raise ValueError(f"Expected Beijing date {day} and HH:MM time")
    url = issue["daily_url"]
    if issue["daily"]:
        match = re.fullmatch(r"https://aihot\.news/daily/(\d{4}-\d{2}-\d{2})", str(url))
        if not match or date.fromisoformat(match[1]) > day:
            raise ValueError("Invalid AI HOT daily edition link")
    elif url is not None or not issue["hot"]:
        raise ValueError("Missing daily requires a null link and at least one hot event")
    for section in ("daily", "hot"):
        if not isinstance(issue[section], list):
            raise ValueError(f"Expected a list for {section}")
        for item in issue[section]:
            if not isinstance(item, dict) or set(item) != {"title", "summary", "url"}:
                raise ValueError(f"Expected title, summary and url in {section}")
            for key in ("title", "summary"):
                text = item[key]
                if not isinstance(text, str) or not text.strip() or not text.isprintable():
                    raise ValueError(f"Expected plain text in {section}.{key}")
            if not (section == "daily" and item["url"] == url) and not ITEM_URL.fullmatch(str(item["url"])):
                raise ValueError(f"Missing or invalid AI HOT source in {section}")
    return issue


def read_issue(path: Path, day: date) -> dict:
    return validate_issue(json.loads(path.read_text(encoding="utf-8")), day)


def publish_issue(day: date, issue: dict) -> None:
    from papers import runtime

    validate_issue(issue, day)
    checkpoint = CHECKPOINTS / f"{day}.json"
    destination = ARCHIVE / f"{day}.json"
    with runtime.lock("runtime.lock"):
        if day != datetime.now(ZONE).date():
            raise ValueError("Only today's issue can be published by the heartbeat")
        if checkpoint.exists() and read_issue(checkpoint, day) != issue:
            raise ValueError("A different draft exists for this day. Inspect it before retrying.")
        if not checkpoint.exists():
            atomic_write_json(checkpoint, issue)
        if runtime.PENDING_PUSH.exists():
            receipt = json.loads(runtime.PENDING_PUSH.read_text(encoding="utf-8"))
            if receipt.get("mode") != "AI daily":
                raise RuntimeError("Another publication is pending. Keep the draft and resume later.")
        runtime.clean_pull()
        if runtime.PENDING_PUSH.exists():
            # The original push may have succeeded before its confirmation was interrupted.
            runtime._push_main()
        if destination.exists():
            if read_issue(destination, day) != issue:
                raise ValueError("A different issue is already published for this day")
        else:
            base = runtime.git("rev-parse", "origin/main", capture=True)
            atomic_write_json(destination, issue)
            try:
                runtime.publish("AI daily", expected_head=base)
            except Exception:
                # Only undo our own untracked write if the build failed before staging.
                rel = destination.relative_to(paths.ROOT).as_posix()
                if (runtime.git("ls-files", "--others", "--exclude-standard", "--", rel, capture=True) == rel
                        and destination.read_bytes() == checkpoint.read_bytes()):
                    destination.unlink()
                raise
        checkpoint.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "publish", "resume"))
    args = parser.parse_args()
    day = datetime.now(ZONE).date()
    checkpoint = CHECKPOINTS / f"{day}.json"
    archived = ARCHIVE / f"{day}.json"
    saved = checkpoint if checkpoint.exists() else archived
    if args.action == "status":
        result = {"date": day.isoformat(), "status": "missing"}
        if saved.exists():
            result.update(status="saved" if saved == checkpoint else "archived", issue=read_issue(saved, day))
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.action == "publish":
        issue = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    else:
        issue = read_issue(saved, day)
    publish_issue(day, issue)
    print(json.dumps({"status": "confirmed", "date": day.isoformat()}))


if __name__ == "__main__":
    main()
