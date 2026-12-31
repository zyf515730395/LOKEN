"""Shared local publication path for independently scheduled editorial briefings."""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

from papers import paths
from papers.candidate_ledger import atomic_write_json
from shared.terminology import editorial_copy


ZONE = ZoneInfo("Asia/Shanghai")
BRIEFING_DIRS = {"AI daily": "ai-daily", "industry briefing": "industry"}


def validate_date(issue: dict, day: date) -> None:
    if issue["date"] != day.isoformat() or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(issue["time"])):
        raise ValueError(f"Expected Beijing date {day} and HH:MM time")


def validate_text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"Expected plain text in {field}")


@dataclass(frozen=True)
class Briefing:
    mode: str
    label: str
    validate: Callable[[dict, date], dict]

    @property
    def kind(self) -> str:
        return BRIEFING_DIRS[self.mode]

    @property
    def archive(self) -> Path:
        return paths.ROOT / "content" / self.kind

    @property
    def checkpoints(self) -> Path:
        return paths.ROOT / "build/reports" / self.kind

    def _prepare_issue(self, issue: dict, day: date) -> dict:
        self.validate(issue, day)
        edited = editorial_copy(issue, {"title", "summary"}, news=True)
        return self.validate(edited, day) if edited != issue else issue

    def read_issue(self, path: Path, day: date) -> dict:
        return self._prepare_issue(json.loads(path.read_text(encoding="utf-8")), day)

    def publish_issue(self, day: date, issue: dict) -> None:
        from papers import runtime

        issue = self._prepare_issue(issue, day)
        if issue["time"] is None:
            raise ValueError("The daily heartbeat requires an actual collection time")
        checkpoint = self.checkpoints / f"{day}.json"
        destination = self.archive / f"{day}.json"
        with runtime.lock("runtime.lock"):
            if day != datetime.now(ZONE).date():
                raise ValueError("Only today's issue can be published by the heartbeat")
            if checkpoint.exists() and self.read_issue(checkpoint, day) != issue:
                raise ValueError("A different draft exists for this day. Inspect it before retrying.")
            if not checkpoint.exists():
                atomic_write_json(checkpoint, issue)
            if runtime.PENDING_PUSH.exists():
                receipt = json.loads(runtime.PENDING_PUSH.read_text(encoding="utf-8"))
                if receipt.get("mode") != self.mode:
                    raise RuntimeError("Another publication is pending. Keep the draft and resume later.")
            runtime.clean_pull()
            if runtime.PENDING_PUSH.exists():
                # The original push may have succeeded before its confirmation was interrupted.
                runtime._push_main()
            if destination.exists():
                if self.read_issue(destination, day) != issue:
                    raise ValueError("A different issue is already published for this day")
            else:
                base = runtime.git("rev-parse", "origin/main", capture=True)
                atomic_write_json(destination, issue)
                try:
                    runtime.publish(self.mode, expected_head=base)
                except Exception:
                    # Only undo our own untracked write if the build failed before staging.
                    rel = destination.relative_to(paths.ROOT).as_posix()
                    if (runtime.git("ls-files", "--others", "--exclude-standard", "--", rel, capture=True) == rel
                            and destination.read_bytes() == checkpoint.read_bytes()):
                        destination.unlink()
                    raise
            checkpoint.unlink()

    def main(self, *, prepare: Callable[[dict, date], dict] | None = None) -> None:
        parser = argparse.ArgumentParser(description=f"Publish {self.label} from the existing heartbeat")
        parser.add_argument("action", choices=("status", "publish", "resume"))
        args = parser.parse_args()
        day = datetime.now(ZONE).date()
        checkpoint = self.checkpoints / f"{day}.json"
        archived = self.archive / f"{day}.json"
        saved = checkpoint if checkpoint.exists() else archived
        if args.action == "status":
            result = {"date": day.isoformat(), "status": "missing"}
            if saved.exists():
                result.update(status="saved" if saved == checkpoint else "archived", issue=self.read_issue(saved, day))
            print(json.dumps(result, ensure_ascii=False))
            return
        if args.action == "publish":
            issue = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
            if prepare is not None:
                issue = prepare(issue, day)
        else:
            issue = self.read_issue(saved, day)
        self.publish_issue(day, issue)
        print(json.dumps({"status": "confirmed", "date": day.isoformat()}))
