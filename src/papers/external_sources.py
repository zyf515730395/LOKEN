"""External-evidence-first paper acquisition without local GPU inference.

Waterfall for arXiv-backed papers:
  1. Hugging Face paper metadata API (/api/papers/{id}) + existing ledger hf_daily
  2. alphaXiv Overview Markdown (/overview/{id}.md) with strict identity check
  3. alphaXiv web AI Overview (/abs/{id}) with canonical + title check
  4. arXiv official abstract (/abs/{id}) + optional HTML5 introduction (/html/{id})
  5. OpenAlex batch API (institutions enrichment, up to 50 IDs per request)

All raw responses and parsed evidence caches stay under gitignored
build/paper-summaries/external-cache/.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import requests

from papers import paths
from papers.candidate_ledger import atomic_write_json, normalize_arxiv_id
from papers.huggingface import extract_hf_metadata
from papers.summaries.extraction import (
    extract_abstract_page,
    extract_html_document,
    extract_introduction,
)
from papers.summaries.models import PaperSummaryError
from papers.summaries.paths import private_path


ALLOWED_HOSTS = frozenset({
    "www.alphaxiv.org",
    "huggingface.co",
    "arxiv.org",
    "api.openalex.org",
})
CONNECT_TIMEOUT = 8
READ_TIMEOUT = 20
USER_AGENT = (
    "Mozilla/5.0 (compatible; LOKEN-PaperCollector/2.5; "
    "+https://github.com/zyf515730395/LOKEN)"
)
MAX_EVIDENCE_CHARS = 2200
MAX_ABSTRACT_CHARS = 1500
_ARXIV_ID_RE = re.compile(r"\d{4}\.\d{4,5}")
_REPORT_RE = re.compile(
    r"^\s*(?:#{1,6}\s*|\*\*)?(?:Detailed\s+)?(?:Research\s+)?(?:Paper\s+)?"
    r"(?:Analysis\b|Report(?:\s+on\b|\s*:))",
    re.I,
)


def _cache_root(cache_root: Path | None = None) -> Path:
    return cache_root if cache_root is not None else private_path("external-cache")


def _safe_url(url: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
    ):
        raise ValueError(f"Unsupported external source URL: {url}")
    return url


def _norm_alnum(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).casefold()
    return "".join(ch for ch in normalized if ch.isalnum())


def title_key(value: str) -> str:
    cleaned = re.sub(r"\\(?:mathrm|mathbb|mathbf|text|texttt|emph|LaTeX)\b", "", value)
    return _norm_alnum(cleaned)


def same_title(left: str, right: str) -> bool:
    lk, rk = title_key(left), title_key(right)
    return bool(lk and lk == rk)


def _flat(value: str) -> str:
    return " ".join(re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", value).split())


def _is_alphaxiv_report(text: str) -> bool:
    return bool(
        _REPORT_RE.match(text)
        or re.search(
            r"(?:this|following) report provides (?:a|an) (?:detailed |comprehensive )?analysis",
            text[:600],
            re.I,
        )
        or (
            re.search(r"(?im)^(?:#{1,6}\s*|\*\*)1\.\s*Authors", text)
            and re.search(r"(?im)^(?:#{1,6}\s*|\*\*)4\.\s*Methodology", text)
        )
    )


def _report_title_agrees(report: str, title: str, authors: str = "") -> bool:
    wanted = title_key(title)
    if not wanted:
        return False
    head = report[:2600]
    if wanted in title_key(head):
        return True
    supplied = re.findall(r'["“]([^"”]{40,240})["”]', head[:600])
    for line in head[:820].splitlines()[:9]:
        if not line.strip():
            continue
        cleaned = re.sub(
            r"^\s*(?:#{1,6})?\s*\**\s*(?:Detailed\s+)?(?:Research\s+)?(?:Paper\s+)?(?:Analysis|Report)(?:\s+on\b|\s*:)?\s*",
            "",
            line,
            flags=re.I,
        )
        supplied.append(cleaned)
    first_author = re.split(r"\s+et\.?\s*al\.?|;", authors or "", maxsplit=1, flags=re.I)[0]
    author_terms = [_norm_alnum(part) for part in first_author.split() if len(_norm_alnum(part)) > 1]
    return bool(
        author_terms
        and all(term in _norm_alnum(head) for term in author_terms)
        and any(len(title_key(x)) >= 46 and title_key(x) in wanted for x in supplied)
    )


def _compact_alphaxiv_report(text: str, *, limit: int = MAX_EVIDENCE_CHARS) -> str:
    """Extract the highest-signal Problem/Method/Results sections within the char budget."""
    flat_all = _flat(text)
    if len(flat_all) <= limit:
        return flat_all
    methods = re.search(
        r"(?im)^(?:#{1,6}\s*|\*\*)\s*(?:[234]\.[ \t]+(?:Overview|Problem|Method|Technical)|Methods?\b|Methodology\b)",
        text,
    )
    results = re.search(
        r"(?im)^(?:#{1,6}\s*|\*\*)\s*(?:[456]\.[ \t]+(?:Main|Results|Findings|Experiment)|Main Findings\b|Results\b)",
        text,
    )
    intro_part = flat_all[:700]
    if methods and results and methods.end() < results.start():
        method_part = _flat(text[methods.end() : results.start()])[:900]
        result_part = _flat(text[results.end() :])[:550]
        combined = f"{intro_part} [METHOD] {method_part} [RESULTS] {result_part}"
        return combined[:limit]
    if methods:
        method_part = _flat(text[methods.end() :])[: limit - 720]
        return f"{intro_part} [METHOD] {method_part}"[:limit]
    return (flat_all[: limit - 420] + " […] " + flat_all[-400:])[:limit]


def _make_session(session: requests.Session | None = None) -> requests.Session:
    if session is not None:
        return session
    sess = requests.Session()
    sess.trust_env = False
    return sess


def _http_get(
    url: str,
    *,
    session: requests.Session | None = None,
    accept: str = "text/html,application/json,text/markdown;q=0.9,*/*;q=0.8",
) -> tuple[int, str, str]:
    safe = _safe_url(url)
    sess = _make_session(session)
    if session is None:
        sess.proxies = requests.utils.get_environ_proxies(safe)
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    response = sess.get(safe, headers=headers, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), allow_redirects=False)
    if response.status_code in {301, 302, 307, 308}:
        location = response.headers.get("Location", "")
        target = location if location.startswith("https://") else (
            f"https://{urlsplit(safe).hostname}{location}" if location.startswith("/") else ""
        )
        if target:
            parsed_orig = urlsplit(safe)
            parsed_next = urlsplit(target)
            if (
                parsed_next.scheme == "https"
                and parsed_next.hostname == parsed_orig.hostname
                and parsed_next.path.rstrip("/") == parsed_orig.path.rstrip("/")
            ):
                response.close()
                response = sess.get(
                    target,
                    headers=headers,
                    timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                    allow_redirects=False,
                )
    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().casefold()
    return response.status_code, content_type, response.text


def _read_cache(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def fetch_hf_paper(
    arxiv_id: str,
    *,
    session: requests.Session | None = None,
    cache_root: Path | None = None,
    fetch_remote: bool = True,
) -> dict[str, Any] | None:
    """Fetch Hugging Face paper metadata (ai_summary, ai_keywords, githubRepo, upvotes, organization)."""
    paper_id = normalize_arxiv_id(arxiv_id)
    cache_path = _cache_root(cache_root) / paper_id / "hf-paper.json"
    cached = _read_cache(cache_path)
    if cached is not None:
        return cached.get("data")
    if not fetch_remote:
        return None
    url = f"https://huggingface.co/api/papers/{paper_id}"
    try:
        status, _, body = _http_get(url, session=session, accept="application/json")
    except requests.RequestException:
        return None
    if status == 404:
        atomic_write_json(cache_path, {"url": url, "status": 404, "data": None}, pretty=False)
        return None
    if status != 200:
        return None
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    meta = extract_hf_metadata(payload)
    summary = payload.get("summary")
    if isinstance(summary, str) and summary.strip():
        meta["abstract"] = _flat(summary)
    title = payload.get("title")
    if isinstance(title, str) and title.strip():
        meta["title"] = _flat(title)
    atomic_write_json(cache_path, {"url": url, "status": 200, "data": meta}, pretty=False)
    return meta


def fetch_alphaxiv_evidence(
    arxiv_id: str,
    expected_title: str,
    *,
    authors: str = "",
    session: requests.Session | None = None,
    cache_root: Path | None = None,
    fetch_remote: bool = True,
) -> dict[str, Any] | None:
    """Fetch identity-verified alphaXiv Overview Markdown or web AI Overview."""
    paper_id = normalize_arxiv_id(arxiv_id)
    cache_path = _cache_root(cache_root) / paper_id / "alphaxiv-evidence.json"
    cached = _read_cache(cache_path)
    if cached is not None and cached.get("expected_title_key") == title_key(expected_title):
        return cached.get("data")
    if not fetch_remote:
        return None

    # Step A: try lightweight LLM-friendly overview Markdown endpoint
    md_url = f"https://www.alphaxiv.org/overview/{paper_id}.md"
    try:
        md_status, _, md_body = _http_get(md_url, session=session, accept="text/markdown,text/plain;q=0.9")
    except requests.RequestException:
        md_status, md_body = 0, ""

    if md_status == 200 and len(md_body.strip()) >= 300:
        if _is_alphaxiv_report(md_body) and _report_title_agrees(md_body, expected_title, authors):
            compact = _compact_alphaxiv_report(md_body, limit=MAX_EVIDENCE_CHARS)
            result = {
                "source": "alphaxiv_overview_md",
                "url": md_url,
                "verified_title": expected_title,
                "content": compact,
                "abstract": "",
                "evidence_sha256": hashlib.sha256(md_body.encode("utf-8")).hexdigest(),
            }
            atomic_write_json(
                cache_path,
                {"expected_title_key": title_key(expected_title), "data": result},
                pretty=False,
            )
            return result

    # Step B: fall back to alphaXiv HTML /abs/{id} AI Overview section
    web_url = f"https://www.alphaxiv.org/abs/{paper_id}"
    try:
        web_status, _, web_body = _http_get(web_url, session=session)
    except requests.RequestException:
        return None
    if web_status != 200 or not web_body:
        if web_status in {404, 410}:
            atomic_write_json(
                cache_path,
                {"expected_title_key": title_key(expected_title), "data": None},
                pretty=False,
            )
        return None

    soup = BeautifulSoup(web_body, "html.parser")
    canonical = soup.find("link", rel="canonical")
    canonical_href = canonical.get("href", "") if canonical else ""
    if not re.fullmatch(rf"https://www\.alphaxiv\.org/abs/{re.escape(paper_id)}(?:v\d+)?", canonical_href):
        return None
    page_title_tag = soup.title.get_text(strip=True) if soup.title else ""
    display_title = page_title_tag.removesuffix(" | alphaXiv").strip()
    if not same_title(display_title, expected_title):
        return None

    overview_text = ""
    heading = soup.find(["h2", "h3"], string=lambda t: t and t.strip() == "AI Overview")
    section = heading.find_parent("section") if heading else None
    if section:
        overview_text = _flat(section.get_text(" ", strip=True))
    if len(overview_text) < 250 or overview_text.startswith("AI Overview No overview yet"):
        overview_text = ""
    else:
        overview_text = re.sub(r"^AI Overview(?:\s+Copy Edit)?\s*", "", overview_text).strip()

    abstract_text = ""
    abs_heading = soup.find(["h2", "h3"], string=lambda t: t and t.strip() == "Abstract")
    abs_section = abs_heading.find_parent("section") if abs_heading else None
    if abs_section:
        abstract_text = _flat(abs_section.get_text(" ", strip=True).removeprefix("Abstract"))
    elif abs_heading and abs_heading.find_next_sibling():
        abstract_text = _flat(abs_heading.find_next_sibling().get_text(" ", strip=True))

    if not overview_text and len(abstract_text) < 100:
        return None

    content = (overview_text or abstract_text)[:MAX_EVIDENCE_CHARS]
    result = {
        "source": "alphaxiv_web_overview" if overview_text else "alphaxiv_web_abstract",
        "url": canonical_href,
        "verified_title": display_title,
        "content": content,
        "abstract": abstract_text[:MAX_ABSTRACT_CHARS],
        "evidence_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }
    atomic_write_json(
        cache_path,
        {"expected_title_key": title_key(expected_title), "data": result},
        pretty=False,
    )
    return result


def fetch_arxiv_fallback(
    arxiv_id: str,
    expected_title: str,
    *,
    session: requests.Session | None = None,
    cache_root: Path | None = None,
    fetch_remote: bool = True,
) -> dict[str, Any] | None:
    """Bounded fallback to arXiv official /abs/{id} and optional HTML5 /html/{id} intro."""
    paper_id = normalize_arxiv_id(arxiv_id)
    cache_path = _cache_root(cache_root) / paper_id / "arxiv-fallback.json"
    cached = _read_cache(cache_path)
    if cached is not None and cached.get("expected_title_key") == title_key(expected_title):
        return cached.get("data")
    if not fetch_remote:
        return None

    abs_url = f"https://arxiv.org/abs/{paper_id}"
    try:
        status, _, body = _http_get(abs_url, session=session)
    except requests.RequestException:
        return None
    if status != 200:
        return None
    try:
        abstract = extract_abstract_page(body.encode("utf-8"), paper_id, expected_title)
    except PaperSummaryError:
        return None

    intro = ""
    html_url = f"https://arxiv.org/html/{paper_id}"
    try:
        h_status, h_type, h_body = _http_get(html_url, session=session)
        if h_status == 200 and h_type in {"text/html", "application/xhtml+xml"}:
            doc = extract_html_document(h_body.encode("utf-8"), expected_title)
            intro = _flat(extract_introduction(doc))[:MAX_EVIDENCE_CHARS]
    except (requests.RequestException, PaperSummaryError, ValueError):
        intro = ""

    content = intro or _flat(abstract)[:MAX_EVIDENCE_CHARS]
    result = {
        "source": "arxiv_html_intro" if intro else "arxiv_abstract",
        "url": html_url if intro else abs_url,
        "verified_title": expected_title,
        "content": content,
        "abstract": _flat(abstract)[:MAX_ABSTRACT_CHARS],
        "evidence_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }
    atomic_write_json(
        cache_path,
        {"expected_title_key": title_key(expected_title), "data": result},
        pretty=False,
    )
    return result


def fetch_openalex_institutions_batch(
    arxiv_ids: list[str],
    *,
    session: requests.Session | None = None,
    cache_root: Path | None = None,
    fetch_remote: bool = True,
) -> dict[str, list[str]]:
    """Batch-resolve author institutions from OpenAlex (up to 50 arXiv IDs per request)."""
    normalized = []
    for raw_id in arxiv_ids:
        try:
            pid = normalize_arxiv_id(raw_id)
        except PaperSummaryError:
            continue
        if pid not in normalized:
            normalized.append(pid)
    results: dict[str, list[str]] = {}
    missing: list[str] = []
    root = _cache_root(cache_root)
    for pid in normalized:
        cached = _read_cache(root / pid / "openalex.json")
        if cached is not None and isinstance(cached.get("institutions"), list):
            results[pid] = [str(x) for x in cached["institutions"] if isinstance(x, str)]
        else:
            missing.append(pid)

    if not fetch_remote or not missing:
        return results

    sess = _make_session(session)
    for idx in range(0, len(missing), 50):
        chunk = missing[idx : idx + 50]
        filter_expr = "|".join(chunk)
        url = f"https://api.openalex.org/works?filter=ids.arxiv:{filter_expr}&per-page=50&select=ids,authorships"
        if session is None:
            sess.proxies = requests.utils.get_environ_proxies(url)
        try:
            resp = sess.get(
                url,
                headers={"User-Agent": f"{USER_AGENT} mailto:loken-bot@users.noreply.github.com"},
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                allow_redirects=False,
            )
            if resp.status_code != 200:
                continue
            payload = resp.json()
        except (requests.RequestException, ValueError):
            continue
        found_for_chunk: dict[str, list[str]] = {}
        for work in payload.get("results", []):
            if not isinstance(work, dict):
                continue
            arxiv_ref = (work.get("ids") or {}).get("arxiv", "")
            match = _ARXIV_ID_RE.search(str(arxiv_ref))
            if not match:
                continue
            pid = normalize_arxiv_id(match.group(0))
            insts: list[str] = []
            for authorship in work.get("authorships", []) or []:
                if not isinstance(authorship, dict):
                    continue
                for inst in authorship.get("institutions", []) or []:
                    name = inst.get("display_name") if isinstance(inst, dict) else None
                    if isinstance(name, str) and name.strip() and name.strip() not in insts:
                        insts.append(" ".join(name.split()))
            found_for_chunk[pid] = insts[:5]
        for pid in chunk:
            insts = found_for_chunk.get(pid, [])
            results[pid] = insts
            atomic_write_json(root / pid / "openalex.json", {"institutions": insts}, pretty=False)
    return results


def _cached_local_abstract(arxiv_id: str) -> str:
    """Read locally cached arXiv abstract without network calls if already extracted."""
    extracted_path = paths.ROOT / "build/paper-summaries/sources" / arxiv_id / "extracted.json"
    if not extracted_path.is_file():
        return ""
    try:
        doc = json.loads(extracted_path.read_text(encoding="utf-8")).get("document", {})
        return _flat(str(doc.get("abstract") or ""))[:MAX_ABSTRACT_CHARS]
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return ""


def acquire_unified_evidence(
    paper_id: str,
    title: str,
    *,
    authors: str = "",
    ledger_entry: dict[str, Any] | None = None,
    conf_record: dict[str, Any] | None = None,
    published_summary: dict[str, Any] | None = None,
    institutions: list[str] | None = None,
    fetch_remote: bool = True,
    session: requests.Session | None = None,
    cache_root: Path | None = None,
) -> dict[str, Any]:
    """Assemble compact, bounded external evidence for single-pass processing."""
    clean_title = _flat(title)
    hf_daily = (ledger_entry or {}).get("hf_daily") if isinstance(ledger_entry, dict) else None
    hf_meta: dict[str, Any] = {}
    if isinstance(hf_daily, dict):
        for k in ("ai_summary", "ai_keywords", "github_repo", "github_stars", "upvotes", "organization"):
            if k in hf_daily and hf_daily[k] not in (None, "", []):
                hf_meta[k] = hf_daily[k]

    ledger_abstract = _flat(str((ledger_entry or {}).get("abstract") or ""))[:MAX_ABSTRACT_CHARS]
    resolved_arxiv_id: str | None = None
    if re.fullmatch(r"\d{4}\.\d{4,5}", paper_id):
        resolved_arxiv_id = paper_id
    elif isinstance(conf_record, dict) and conf_record.get("arxiv_id"):
        raw_ax = str(conf_record["arxiv_id"]).strip()
        if re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?", raw_ax):
            resolved_arxiv_id = normalize_arxiv_id(raw_ax)

    # 0. Fast-path reuse of already-published Chinese summary (e.g., annotation-only backfill)
    if (
        isinstance(published_summary, dict)
        and published_summary.get("one_sentence")
        and published_summary.get("problem")
    ):
        abstract = ledger_abstract or (
            _cached_local_abstract(resolved_arxiv_id) if resolved_arxiv_id else ""
        )
        parts = [
            f"One-sentence: {_flat(str(published_summary['one_sentence']))}",
            f"Problem: {_flat(str(published_summary['problem']))}",
            "Contributions: " + "; ".join(_flat(str(c)) for c in (published_summary.get("contributions") or [])[:6]),
        ]
        if abstract:
            parts.append(f"Abstract: {abstract}")
        evidence_text = "\n".join(parts)[:MAX_EVIDENCE_CHARS]
        inst_list = list(institutions or ())
        if not inst_list and hf_meta.get("organization"):
            inst_list = [str(hf_meta["organization"])]
        out: dict[str, Any] = {
            "id": paper_id,
            "title": clean_title,
            "evidence_source": "published_summary",
            "evidence_text": evidence_text,
            "abstract": abstract[:MAX_ABSTRACT_CHARS],
            "hf_ai_summary": hf_meta.get("ai_summary", ""),
            "ai_keywords": hf_meta.get("ai_keywords", []),
            "github_repo": hf_meta.get("github_repo", ""),
            "github_stars": hf_meta.get("github_stars"),
            "upvotes": hf_meta.get("upvotes"),
            "organization": hf_meta.get("organization", ""),
            "institutions": inst_list[:5],
            "evidence_sha256": hashlib.sha256((clean_title + "\0" + evidence_text).encode("utf-8")).hexdigest(),
        }
        if resolved_arxiv_id is not None:
            out["arxiv_id"] = resolved_arxiv_id
        return out

    # 1. Non-arXiv HF record
    if paper_id.startswith("hf-"):
        evidence_text = ledger_abstract[:MAX_EVIDENCE_CHARS]
        source = "hf_ledger_abstract"
        if hf_meta.get("ai_summary") and evidence_text:
            evidence_text = f"HF AI Summary: {hf_meta['ai_summary']}\nAbstract: {evidence_text}"[:MAX_EVIDENCE_CHARS]
        inst_list = list(institutions or ())
        if not inst_list and hf_meta.get("organization"):
            inst_list = [str(hf_meta["organization"])]
        return {
            "id": paper_id,
            "title": clean_title,
            "evidence_source": source,
            "evidence_text": evidence_text,
            "abstract": ledger_abstract,
            "hf_ai_summary": hf_meta.get("ai_summary", ""),
            "ai_keywords": hf_meta.get("ai_keywords", []),
            "github_repo": hf_meta.get("github_repo", ""),
            "github_stars": hf_meta.get("github_stars"),
            "upvotes": hf_meta.get("upvotes"),
            "organization": hf_meta.get("organization", ""),
            "institutions": inst_list[:5],
            "evidence_sha256": hashlib.sha256((clean_title + "\0" + evidence_text).encode("utf-8")).hexdigest(),
        }

    # 2. Numeric arXiv ID (either arXiv queue or arXiv-backed conference paper)
    if resolved_arxiv_id is not None:
        remote_hf = fetch_hf_paper(
            resolved_arxiv_id, session=session, cache_root=cache_root, fetch_remote=fetch_remote
        )
        if remote_hf:
            for k, v in remote_hf.items():
                if k not in hf_meta and v not in (None, "", []):
                    hf_meta[k] = v

        alpha = fetch_alphaxiv_evidence(
            resolved_arxiv_id,
            clean_title,
            authors=authors,
            session=session,
            cache_root=cache_root,
            fetch_remote=fetch_remote,
        )
        abstract = ledger_abstract or hf_meta.get("abstract", "")
        evidence_text = ""
        evidence_source = "ledger_abstract"
        if alpha and alpha.get("content"):
            evidence_text = alpha["content"]
            evidence_source = alpha["source"]
            if not abstract and alpha.get("abstract"):
                abstract = alpha["abstract"]
        elif not abstract or len(abstract) < 120:
            fallback = fetch_arxiv_fallback(
                resolved_arxiv_id,
                clean_title,
                session=session,
                cache_root=cache_root,
                fetch_remote=fetch_remote,
            )
            if fallback:
                evidence_text = fallback["content"]
                evidence_source = fallback["source"]
                abstract = abstract or fallback.get("abstract", "")
        if not evidence_text:
            evidence_text = abstract[:MAX_EVIDENCE_CHARS]
        if hf_meta.get("ai_summary") and hf_meta["ai_summary"] not in evidence_text:
            prefix = f"HF AI Summary: {hf_meta['ai_summary']}\n"
            evidence_text = (prefix + evidence_text)[:MAX_EVIDENCE_CHARS]

        inst_list = list(institutions or ())
        if not inst_list and hf_meta.get("organization"):
            inst_list = [str(hf_meta["organization"])]
        return {
            "id": paper_id,
            "arxiv_id": resolved_arxiv_id,
            "title": clean_title,
            "evidence_source": evidence_source,
            "evidence_text": evidence_text,
            "abstract": abstract[:MAX_ABSTRACT_CHARS],
            "hf_ai_summary": hf_meta.get("ai_summary", ""),
            "ai_keywords": hf_meta.get("ai_keywords", []),
            "github_repo": hf_meta.get("github_repo", ""),
            "github_stars": hf_meta.get("github_stars"),
            "upvotes": hf_meta.get("upvotes"),
            "organization": hf_meta.get("organization", ""),
            "institutions": inst_list[:5],
            "evidence_sha256": hashlib.sha256((clean_title + "\0" + evidence_text).encode("utf-8")).hexdigest(),
        }

    # 3. Pure conference record without arXiv ID
    if isinstance(conf_record, dict):
        from papers.conference_evidence import select_evidence
        from papers.conference_intake import conference_source_cache_root
        from papers.conference_sources import (
            _html_document,
            _pdf_document,
            acquire_conference_abstract,
            acquire_conference_paper,
        )

        source_cache = conference_source_cache_root(
            conf_record, paths.ROOT / "build/conferences/intake/sources" / paper_id
        )
        evidence_text = ""
        abstract = ""
        evidence_source = "conference_unavailable"

        # First check local cached evidence on disk (works cross-platform without Linux workers)
        sel_path = source_cache / "selected-evidence.json"
        if sel_path.is_file():
            try:
                sel = json.loads(sel_path.read_text(encoding="utf-8"))
                if isinstance(sel, dict) and sel.get("text"):
                    evidence_text = _flat(str(sel["text"]))[:MAX_EVIDENCE_CHARS]
                    evidence_source = f"conference_cached_{sel.get('basis', 'body')}"
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                pass
        if not evidence_text and (source_cache / "source.pdf").is_file():
            try:
                doc = _pdf_document((source_cache / "source.pdf").read_bytes(), clean_title, "", cache_root=source_cache)
                abstract = _flat(doc.abstract)[:MAX_ABSTRACT_CHARS]
                if doc.sections:
                    body = select_evidence(doc)
                    evidence_text = _flat(body["text"])[:MAX_EVIDENCE_CHARS]
                    evidence_source = f"conference_cached_{body['basis']}"
                elif abstract:
                    evidence_text = abstract[:MAX_EVIDENCE_CHARS]
                    evidence_source = "conference_cached_abstract"
            except (OSError, PaperSummaryError, ValueError):
                pass
        if not evidence_text and (source_cache / "source.html").is_file():
            try:
                doc = _html_document((source_cache / "source.html").read_bytes(), clean_title, "")
                if doc is not None:
                    abstract = _flat(doc.abstract)[:MAX_ABSTRACT_CHARS]
                    if doc.sections:
                        body = select_evidence(doc)
                        evidence_text = _flat(body["text"])[:MAX_EVIDENCE_CHARS]
                        evidence_source = f"conference_cached_{body['basis']}"
                    elif abstract:
                        evidence_text = abstract[:MAX_EVIDENCE_CHARS]
                        evidence_source = "conference_cached_abstract"
            except (OSError, PaperSummaryError, ValueError):
                pass

        if not evidence_text:
            try:
                paper, _ = acquire_conference_abstract(
                    conf_record, source_cache, allow_description=True, cache_only=True
                )
                abstract = _flat(paper.document.abstract)[:MAX_ABSTRACT_CHARS]
                evidence_text = abstract[:MAX_EVIDENCE_CHARS]
                evidence_source = "conference_cached_abstract"
            except PaperSummaryError:
                pass

        if not evidence_text and fetch_remote:
            try:
                paper, _ = acquire_conference_paper(conf_record, source_cache, refresh=False)
                abstract = _flat(paper.document.abstract)[:MAX_ABSTRACT_CHARS]
                if paper.document.sections:
                    body = select_evidence(paper.document)
                    evidence_text = _flat(body["text"])[:MAX_EVIDENCE_CHARS]
                    evidence_source = f"conference_{body['basis']}"
                elif abstract:
                    evidence_text = abstract[:MAX_EVIDENCE_CHARS]
                    evidence_source = "conference_official_abstract"
            except PaperSummaryError:
                try:
                    paper, _ = acquire_conference_abstract(
                        conf_record, source_cache, refresh=False, allow_description=True
                    )
                    abstract = _flat(paper.document.abstract)[:MAX_ABSTRACT_CHARS]
                    evidence_text = abstract[:MAX_EVIDENCE_CHARS]
                    evidence_source = "conference_official_abstract"
                except PaperSummaryError:
                    pass
        return {
            "id": paper_id,
            "title": clean_title,
            "evidence_source": evidence_source,
            "evidence_text": evidence_text,
            "abstract": abstract,
            "hf_ai_summary": "",
            "ai_keywords": [],
            "github_repo": "",
            "github_stars": None,
            "upvotes": None,
            "organization": "",
            "institutions": list(institutions or ())[:5],
            "evidence_sha256": hashlib.sha256((clean_title + "\0" + evidence_text).encode("utf-8")).hexdigest(),
        }

    return {
        "id": paper_id,
        "title": clean_title,
        "evidence_source": "unavailable",
        "evidence_text": ledger_abstract[:MAX_EVIDENCE_CHARS],
        "abstract": ledger_abstract,
        "hf_ai_summary": hf_meta.get("ai_summary", ""),
        "ai_keywords": hf_meta.get("ai_keywords", []),
        "github_repo": hf_meta.get("github_repo", ""),
        "github_stars": hf_meta.get("github_stars"),
        "upvotes": hf_meta.get("upvotes"),
        "organization": hf_meta.get("organization", ""),
        "institutions": list(institutions or ())[:5],
        "evidence_sha256": hashlib.sha256((clean_title + "\0" + ledger_abstract).encode("utf-8")).hexdigest(),
    }
