"""Validate and publish one AI HOT heartbeat result without fetching news."""
from datetime import date
import re

from papers.briefings import Briefing, validate_date, validate_text


ITEM_URL = re.compile(r"https://aihot\.news/(?:items|story|api/v1/agent/stories)/[a-zA-Z0-9_-]+")


def validate_issue(issue: dict, day: date) -> dict:
    if not isinstance(issue, dict) or set(issue) != {"date", "time", "daily_url", "daily", "hot"}:
        raise ValueError("Expected date, time, daily_url, daily and hot")
    url = issue["daily_url"]
    if issue["time"] is None:
        if issue["date"] != day.isoformat() or issue["hot"] != [] or url != f"https://aihot.news/daily/{day}":
            raise ValueError("A retrospective requires the matching edition and no live ranking")
    else:
        validate_date(issue, day)
    if url is not None:
        match = re.fullmatch(r"https://aihot\.news/daily/(\d{4}-\d{2}-\d{2})", str(url))
        if not match or date.fromisoformat(match[1]) > day or (not issue["daily"] and match[1] != issue["date"]):
            raise ValueError("Invalid AI HOT daily edition link")
    elif issue["daily"] or not issue["hot"]:
        raise ValueError("Missing daily requires a null link and at least one hot event")
    for section in ("daily", "hot"):
        if not isinstance(issue[section], list):
            raise ValueError(f"Expected a list for {section}")
        for item in issue[section]:
            if not isinstance(item, dict) or set(item) != {"title", "summary", "url"}:
                raise ValueError(f"Expected title, summary and url in {section}")
            for key in ("title", "summary"):
                validate_text(item[key], f"{section}.{key}")
            if not (section == "daily" and item["url"] == url) and not ITEM_URL.fullmatch(str(item["url"])):
                raise ValueError(f"Missing or invalid AI HOT source in {section}")
    return issue


AI_DAILY = Briefing("AI daily", "AI 日报", validate_issue)


if __name__ == "__main__":
    AI_DAILY.main()
