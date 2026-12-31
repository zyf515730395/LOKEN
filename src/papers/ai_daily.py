"""Validate and publish one AI HOT heartbeat result without fetching news."""
from datetime import date
import re

from papers.briefings import Briefing, validate_date, validate_text


ITEM_URL = re.compile(r"https://aihot\.news/(?:items|story|api/v1/agent/stories)/[a-zA-Z0-9_-]+")

# Keep acquisition metadata in the issue header. News may contain real event times.
RANKING_COPY = re.compile(
    r"(?:最[新近](?:进展|动态)(?:时间)?(?:为|是|来自|在|于|截至|更新至|[:：])?"
    r"|(?:榜单|热榜|AI HOT|相关进展|此条)(?:最近|最后)?(?:更新至|更新于|记录于)"
    r"|更新时间(?:为|是|[:：])?|最新一条报道发表于|榜单将这项进展记在)"
    r"\s*(?:北京时间\s*)?(?:今早|今晨|今天|昨日|昨天|昨晚)?\s*"
    r"(?:\d{1,2}\s*月\s*\d{1,2}\s*日\s*)?\d{1,2}[:：]\d{2}"
    r"|消息于(?:今天|昨日|昨天)?\s*\d{1,2}[:：]\d{2}\s*更新"
    r"|\d{1,2}[:：]\d{2}\s*收录的后续报道"
    r"|(?:日报|晨报)截稿后(?:仍有(?:新报道|跟进)|更新)"
    r"|持续上榜|仍在热榜|进入热榜|登上热榜首位"
)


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
        for position, item in enumerate(issue[section], 1):
            if not isinstance(item, dict) or set(item) != {"title", "summary", "url"}:
                raise ValueError(f"Expected title, summary and url in {section}")
            for key in ("title", "summary"):
                validate_text(item[key], f"{section}.{key}")
                if RANKING_COPY.search(item[key]):
                    raise ValueError(
                        f"{section}[{position}].{key} contains ranking boilerplate. "
                        "Keep the event facts and remove collection or refresh details."
                    )
            if not (section == "daily" and url and item["url"] == url) and not ITEM_URL.fullmatch(str(item["url"])):
                raise ValueError(f"Missing or invalid AI HOT source in {section}")
    return issue


def daily_sources(report: dict) -> list[str]:
    """Use one AI HOT report to recover the ordered, non-flash reading list."""
    try:
        edition = report["links"]["aihot"]
        if edition != f"https://aihot.news/daily/{report['date']}":
            raise ValueError("AI HOT source date and edition link differ")
        headline = report["lead"]["title"]
        validate_text(headline, "lead.title")
        sections = report["sections"]
        highlights = report["highlights"]
        flashes = report["flashes"]
        if not all(isinstance(items, list) for items in (sections, highlights, flashes)):
            raise ValueError("Expected complete AI HOT sections, highlights and flashes")
        articles = []
        excluded = list(flashes)
        for section in sections:
            if not isinstance(section["items"], list):
                raise ValueError("Invalid AI HOT section")
            target = excluded if section["label"].strip() == "快讯" else articles
            target.extend(section["items"])

        # Some highlights only appear in 今日看点. An item URL takes precedence
        # over the title so separate reports on the same subject stay distinct.
        def key(item: dict) -> str:
            return item["links"]["aihot"] or item["title"]

        skip = {key(item) for item in excluded}
        ordered = {}
        lead = None
        for item in articles + highlights:
            source = key(item)
            if source in skip:
                continue
            if item["title"] == headline:
                lead = source
            ordered.setdefault(source, item["links"]["aihot"] or edition)
        if lead is not None:
            return [ordered.pop(lead), *ordered.values()]
        if not ordered and "无大事" in headline:
            return []
        # A standalone lead can lack an item URL. Cite the edition in that case.
        return [edition, *ordered.values()]
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("Incomplete AI HOT report. Check the original response.") from error


def prepare_issue(payload: dict, day: date) -> dict:
    """Check coverage before the public part alone enters the publication path."""
    if not isinstance(payload, dict) or set(payload) != {"issue", "report"}:
        raise ValueError("Provide issue and the report from the same daily request")
    issue = validate_issue(payload["issue"], day)
    report = payload["report"]
    if report is None and issue["daily_url"] is None:
        return issue
    expected = daily_sources(report)
    if report["links"]["aihot"] != issue["daily_url"]:
        raise ValueError("The issue must cite the supplied AI HOT edition")
    actual = [item["url"] for item in issue["daily"]]
    if actual != expected:
        raise ValueError(f"Check the headline and all non-flash items in order. Expected {expected}")
    return issue


AI_DAILY = Briefing("AI daily", "AI 日报", validate_issue)


if __name__ == "__main__":
    AI_DAILY.main(prepare=prepare_issue)
