"""Validate the public imaging and AIGC competition briefing."""
from datetime import date
from urllib.parse import urlsplit

from papers.briefings import Briefing, validate_date, validate_text


def validate_issue(issue: dict, day: date) -> dict:
    if not isinstance(issue, dict) or set(issue) != {"date", "time", "lead", "events"}:
        raise ValueError("Expected date, time, lead and events")
    validate_date(issue, day)
    events, lead = issue["events"], issue["lead"]
    if not isinstance(events, list):
        raise ValueError("Expected an ordered list of industry events")
    if not events:
        if lead is not None:
            raise ValueError("An observation must be supported by at least one event")
        return issue
    if not isinstance(lead, dict) or set(lead) != {"title", "summary"}:
        raise ValueError("Expected a product observation with title and summary")
    for key, value in lead.items():
        validate_text(value, f"lead.{key}")
    titles = set()
    for item in events:
        if not isinstance(item, dict) or set(item) != {"title", "summary", "source", "url"}:
            raise ValueError("Each event needs title, summary, source and url")
        for key, value in item.items():
            validate_text(value, f"events.{key}")
        title = item["title"].strip().casefold()
        if title in titles:
            raise ValueError("Duplicate event title")
        titles.add(title)
        url = item["url"]
        parsed = urlsplit(url)
        if (not url.startswith("https://") or not parsed.hostname or "." not in parsed.hostname
                or parsed.username is not None or parsed.port not in (None, 443)
                or "\\" in url or any(c.isspace() for c in url)):
            raise ValueError("Expected a public HTTPS source link without credentials")
    return issue


INDUSTRY = Briefing("industry briefing", "行业动态", validate_issue)


if __name__ == "__main__":
    INDUSTRY.main()
