"""Validate the public imaging and AIGC competition briefing."""
from datetime import date
from urllib.parse import urlsplit

from papers.briefings import Briefing, validate_date, validate_text

MAX_EVENTS_PER_SECTION = 10


def validate_issue(issue: dict, day: date) -> dict:
    if not isinstance(issue, dict) or set(issue) != {"date", "time", "imaging", "aigc"}:
        raise ValueError("Expected date, time, imaging and aigc")
    validate_date(issue, day)
    titles = set()
    for section in ("imaging", "aigc"):
        events = issue[section]
        if not isinstance(events, list):
            raise ValueError(f"Expected an ordered list in {section}")
        if len(events) > MAX_EVENTS_PER_SECTION:
            raise ValueError(f"Expected at most {MAX_EVENTS_PER_SECTION} events in {section}")
        for item in events:
            validate_event(item, section)
            title = item["title"].strip().casefold()
            if title in titles:
                raise ValueError(f"Duplicate industry event in {section}")
            titles.add(title)
    return issue


def validate_event(item: dict, section: str) -> None:
    if not isinstance(item, dict) or set(item) != {"title", "summary", "source", "url"}:
        raise ValueError(f"Each {section} event needs title, summary, source and url")
    for key, value in item.items():
        validate_text(value, f"{section}.{key}")
    url = item["url"]
    parsed = urlsplit(url)
    if (not url.startswith("https://") or not parsed.hostname or "." not in parsed.hostname
            or parsed.username is not None or parsed.port not in (None, 443)
            or "\\" in url or any(c.isspace() for c in url)):
        raise ValueError("Expected a public HTTPS source link without credentials")


INDUSTRY = Briefing("industry briefing", "行业动态", validate_issue)


if __name__ == "__main__":
    INDUSTRY.main()
