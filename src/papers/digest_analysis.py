"""Validate source-bound editorial analyses and render compact contribution tables."""
from __future__ import annotations
import hashlib
import html
import json
from pathlib import Path
import re


def evidence_hash(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


EDITORIAL_VERSION = 'editorial-v2'


def daily_editorial_evidence_hash(topics: dict) -> str:
    payload = {}
    for slug in sorted(topics):
        item = topics.get(slug)
        if not isinstance(item, dict):
            continue
        contribs = item.get('contributions') or {}
        if not isinstance(contribs, dict):
            continue
        payload[slug] = {
            pid: {
                'evidence_hash': contribs[pid].get('evidence_hash'),
                'text': contribs[pid].get('text'),
            }
            for pid in sorted(contribs)
            if isinstance(contribs.get(pid), dict)
        }
    return evidence_hash(json.dumps(payload, sort_keys=True, ensure_ascii=False))


def weekly_editorial_evidence_hash(topics: dict) -> str:
    payload = {}
    for slug in sorted(topics):
        item = topics.get(slug)
        if not isinstance(item, dict):
            continue
        payload[slug] = {
            'trends': item.get('trends') or [],
            'paradigms': item.get('paradigms') or [],
        }
    return evidence_hash(json.dumps(payload, sort_keys=True, ensure_ascii=False))


def trend_evidence_hash(ids: list[str], contributions: dict) -> str:
    return evidence_hash(json.dumps({'paper_ids':sorted(ids),'contributions':contributions},sort_keys=True,ensure_ascii=False))


def plain(value: str) -> str:
    return re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', value))).strip()


def validate_analysis(item: dict, ids: list[str], summaries: dict[str, str], *, titles: dict | None = None,
                      require_trends: bool = True) -> None:
    if not isinstance(item, dict) or item.get('generator_version') != 'problem-contribution-v2':
        raise ValueError('Independent local-model paper sentences have not been generated')
    if not isinstance(item, dict) or not isinstance(item.get('paper_ids'), list) or not all(isinstance(key, str) for key in item['paper_ids']):
        raise ValueError('Analysis must contain a paper ID list')
    if set(item.get('paper_ids', [])) != set(ids) or len(item.get('paper_ids', [])) != len(ids):
        raise ValueError('Analysis must cover exactly the visible topic papers')
    contributions = item.get('contributions', {})
    skipped = item.get('skipped_papers', {})
    if not isinstance(skipped, dict) or not set(skipped) <= set(ids):
        raise ValueError('Invalid explicit paper skips')
    for key, skip in skipped.items():
        if (not isinstance(skip, dict) or not all(isinstance(skip.get(k),str) and skip[k].strip() for k in ('title','stage','reason'))
                or 'evidence_hash' not in skip or skip['stage'] not in ('evidence','sentence')
                or skip.get('evidence_hash') != (evidence_hash(summaries[key]) if key in summaries else None)
                or (titles is not None and skip['title'] != titles.get(key))):
            raise ValueError('Skipped paper identity or evidence changed')
    if not isinstance(contributions, dict):
        raise ValueError('Contributions must be an object')
    if set(contributions) != {key for key in ids if key in summaries and key not in skipped}:
        raise ValueError('Contributions must cover every available summary')
    for key, contribution in contributions.items():
        if not isinstance(contribution, dict):
            raise ValueError('Contribution must be an object')
        if not isinstance(contribution.get('text'), str) or not 1 <= len(contribution['text']) <= 350:
            raise ValueError('Expected a concise contribution sentence')
        if contribution.get('evidence_hash') != evidence_hash(summaries[key]):
            raise ValueError('Analysis evidence changed')
        if contribution.get('generator_version') != 'problem-contribution-v2' or not all(contribution.get(k) for k in ('problem','contribution','model','generated_at')):
            raise ValueError('Per-paper local generation provenance required')
    if not require_trends:
        return
    if 'paradigms' in item or 'paradigm_version' in item:
        from papers.paradigms import OBSERVATION_VERSION, validate_observations
        if item.get('paradigm_version') != OBSERVATION_VERSION:
            raise ValueError('Unknown paradigm observation version')
        validate_observations(item.get('paradigms'), contributions)
    trends = item.get('trends')
    trend_skip = item.get('skipped_trend')
    if trend_skip is not None:
        if (not isinstance(trend_skip,dict) or type(trend_skip.get('attempts')) is not int or trend_skip['attempts'] != 3
                or not isinstance(trend_skip.get('reason'),str) or not trend_skip['reason'].strip()
                or not isinstance(trend_skip.get('failures'),list) or len(trend_skip['failures']) != 3
                or not all(isinstance(error,str) and error.strip() for error in trend_skip['failures'])
                or trend_skip.get('evidence_hash') != trend_evidence_hash(ids,contributions) or trends != []):
            raise ValueError('Invalid or stale explicit topic skip')
    if not isinstance(trends, list) or (contributions and not trends and trend_skip is None):
        raise ValueError('Evidence-backed topic analysis required')
    for trend in trends:
        if not isinstance(trend, dict):
            raise ValueError('Trend must be an object')
        if not all(isinstance(trend.get(k), str) and trend[k].strip() for k in ('claim', 'reasoning', 'limitations')):
            raise ValueError('Trend needs claim, technical reasoning and limitations')
        refs = trend.get('paper_ids', [])
        if not isinstance(refs, list) or not refs or not all(isinstance(key, str) for key in refs) or not set(refs) <= set(contributions):
            raise ValueError('Trend references must have published evidence in this topic and period')


def render_topic(members: list[dict], summaries: dict[str, str], analysis: dict | None, *, include_papers: bool = True) -> str:
    ids = [row['id'] for row in members]
    valid = False
    if analysis:
        try:
            validate_analysis(analysis, ids, summaries, titles={row['id']:row['title'] for row in members},
                              require_trends=not include_papers)
            valid = True
        except (ValueError, TypeError, KeyError):
            pass
    contributions = analysis['contributions'] if valid else {}
    rows = []
    urls = {}
    for row in members:
        key = row['id']
        url = str(row.get('paper_url', ''))
        title = html.escape(row['title'])
        if url.startswith(('https://', 'http://')):
            urls[key] = url
            title = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{title}</a>'
        if not include_papers:
            continue
        sentence = contributions.get(key, {}).get('text')
        if sentence is None:
            sentence = '问题与贡献待本地模型生成。' if key in summaries else '摘要证据暂缺，不推断问题与贡献。'
            if key in summaries:
                from papers.digest_writer import contribution
                try:
                    sentence = '原摘要结论（逐篇问题与贡献待更新）：' + contribution(summaries[key])
                except ValueError:
                    pass
        basis = '首次采集' if row['date_basis'] == 'first_collected' else '发表日期'
        rows.append(f'<tr><td>{title}<small>{html.escape(str(row.get("display_id", key)))}</small><small class="digest-paper-date">{row["digest_date"].isoformat()} · {basis}</small></td><td>{html.escape(sentence)}</td></tr>')
    result = ('<div class="digest-table-wrap" role="region" aria-label="论文问题与贡献表" tabindex="0"><table class="digest-table"><thead><tr><th scope="col">论文</th><th scope="col">一句话：问题与贡献</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>') if include_papers else ''
    if include_papers:
        return result
    if not valid:
        return result + '<p class="periodical-note">本期分析待生成或证据已更新；不以论文标题推断技术趋势。</p>'
    skipped = analysis.get('skipped_papers', {})
    if skipped:
        result += f'<p class="periodical-note">本主题共 {len(ids)} 篇，分析覆盖 {len(contributions)} 篇；{len(skipped)} 篇因证据或生成失败暂未纳入。以下结论仅基于已覆盖样本，缺口保留待补。</p>'
    if analysis.get('skipped_trend'):
        return result + '<p class="periodical-note">本主题技术趋势生成连续失败3次，已跳过；已成功的逐篇结果保留，本期不提供该主题趋势结论。</p>'
    result += '<p class="periodical-note">以下为本期公开样本的综合分析，不代表全领域统计；论文事实与趋势判断分开呈现。</p>'
    for trend in analysis['trends']:
        refs = '、'.join(f'<a href="{html.escape(urls[key], quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(key)}</a>' if key in urls else html.escape(key) for key in trend['paper_ids'])
        result += f'<div class="digest-trend"><h4>{html.escape(trend["claim"])}</h4><p>{html.escape(trend["reasoning"])}</p><p class="periodical-note">适用边界：{html.escape(trend["limitations"])}</p><p class="periodical-note">依据：{refs}</p></div>'
    return result


def load_period_document(root: Path, kind: str, period: str) -> dict:
    path = root / f'{kind}-{period}.json'
    if not path.exists():
        return {'topics': {}, 'editorial': None}
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict) or value.get('schema_version') != 1 or value.get('kind') != kind or value.get('period') != period or not isinstance(value.get('topics'), dict):
        raise ValueError(f'Invalid digest analysis identity: {path.name}')
    return {'topics': value.get('topics', {}), 'editorial': value.get('editorial')}


def load_analysis(root: Path, kind: str, period: str) -> dict:
    return load_period_document(root, kind, period)['topics']


def _require_len_str(value: object, *, min_len: int = 1, max_len: int, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f'Editorial field {field} must be text')
    cleaned = ' '.join(value.split())
    if not min_len <= len(cleaned) <= max_len:
        raise ValueError(f'Editorial field {field} length out of bounds ({len(cleaned)})')
    return cleaned


def validate_daily_editorial(editorial: dict, topics: dict) -> None:
    if not isinstance(editorial, dict) or editorial.get('editorial_version') != EDITORIAL_VERSION:
        raise ValueError('Invalid daily editorial version')
    for req in ('model', 'generated_at'):
        _require_len_str(editorial.get(req), max_len=120, field=req)
    if editorial.get('evidence_hash') != daily_editorial_evidence_hash(topics):
        raise ValueError('Daily editorial evidence hash mismatch')

    valid_by_topic: dict[str, set[str]] = {}
    for slug, obj in topics.items():
        if isinstance(obj, dict) and isinstance(obj.get('contributions'), dict):
            valid_by_topic[slug] = set(obj['contributions'].keys())
        else:
            valid_by_topic[slug] = set()
    all_valid = set().union(*valid_by_topic.values()) if valid_by_topic else set()

    if not all_valid:
        if editorial.get('hero') is not None or editorial.get('takeaways') != [] or editorial.get('sections') != [] or editorial.get('briefs') != []:
            raise ValueError('Empty daily digest must have empty editorial')
        return

    hero = editorial.get('hero')
    if not isinstance(hero, dict):
        raise ValueError('Daily editorial requires hero')
    hero_id = _require_len_str(hero.get('paper_id'), max_len=64, field='hero.paper_id')
    hero_topic = _require_len_str(hero.get('topic_slug'), max_len=64, field='hero.topic_slug')
    if hero_topic not in valid_by_topic or hero_id not in valid_by_topic[hero_topic]:
        raise ValueError('Daily editorial hero paper must belong to its declared topic')
    _require_len_str(hero.get('kicker'), max_len=60, field='hero.kicker')
    _require_len_str(hero.get('headline'), max_len=80, field='hero.headline')
    _require_len_str(hero.get('summary'), max_len=140, field='hero.summary')

    takeaways = editorial.get('takeaways')
    if not isinstance(takeaways, list) or len(takeaways) > 3:
        raise ValueError('Daily editorial takeaways must be 0..3 items')
    for idx, line in enumerate(takeaways):
        _require_len_str(line, max_len=100, field=f'takeaways[{idx}]')

    sections = editorial.get('sections')
    if not isinstance(sections, list):
        raise ValueError('Daily editorial sections must be a list')
    seen_ids = {hero_id}
    curated_count = 0
    seen_topics: set[str] = set()
    for sec in sections:
        if not isinstance(sec, dict):
            raise ValueError('Daily editorial section must be an object')
        slug = _require_len_str(sec.get('slug'), max_len=64, field='sections.slug')
        if slug not in valid_by_topic or slug in seen_topics:
            raise ValueError(f'Invalid or duplicate daily editorial topic: {slug}')
        seen_topics.add(slug)
        _require_len_str(sec.get('title'), max_len=60, field='sections.title')
        items = sec.get('items')
        if not isinstance(items, list) or not items:
            raise ValueError('Daily editorial section items must be non-empty')
        for item in items:
            if not isinstance(item, dict):
                raise ValueError('Daily editorial item must be an object')
            pid = _require_len_str(item.get('paper_id'), max_len=64, field='items.paper_id')
            if pid not in valid_by_topic[slug] or pid in seen_ids:
                raise ValueError(f'Invalid or duplicate daily curated paper: {pid}')
            seen_ids.add(pid)
            _require_len_str(item.get('headline'), max_len=80, field='items.headline')
            _require_len_str(item.get('summary'), max_len=140, field='items.summary')
            curated_count += 1
    if curated_count > 10:
        raise ValueError('Daily editorial curated items exceed 10')

    briefs = editorial.get('briefs')
    if not isinstance(briefs, list) or len(briefs) > 6:
        raise ValueError('Daily editorial briefs must be 0..6 items')
    for b in briefs:
        if not isinstance(b, dict):
            raise ValueError('Daily editorial brief must be an object')
        pid = _require_len_str(b.get('paper_id'), max_len=64, field='briefs.paper_id')
        slug = _require_len_str(b.get('topic_slug'), max_len=64, field='briefs.topic_slug')
        if slug not in valid_by_topic or pid not in valid_by_topic[slug] or pid in seen_ids:
            raise ValueError(f'Invalid or duplicate daily brief paper: {pid}')
        seen_ids.add(pid)
        _require_len_str(b.get('tag'), max_len=30, field='briefs.tag')
        _require_len_str(b.get('headline'), max_len=90, field='briefs.headline')


def validate_weekly_editorial(editorial: dict, topics: dict) -> None:
    if not isinstance(editorial, dict) or editorial.get('editorial_version') != EDITORIAL_VERSION:
        raise ValueError('Invalid weekly editorial version')
    for req in ('model', 'generated_at'):
        _require_len_str(editorial.get(req), max_len=120, field=req)
    if editorial.get('evidence_hash') != weekly_editorial_evidence_hash(topics):
        raise ValueError('Weekly editorial evidence hash mismatch')

    valid_by_topic: dict[str, set[str]] = {}
    topics_with_trends: set[str] = set()
    for slug, obj in topics.items():
        if not isinstance(obj, dict):
            continue
        contribs = obj.get('contributions') or {}
        valid_by_topic[slug] = set(contribs.keys()) if isinstance(contribs, dict) else set()
        if isinstance(obj.get('trends'), list) and obj['trends']:
            topics_with_trends.add(slug)
    all_valid = set().union(*valid_by_topic.values()) if valid_by_topic else set()

    if not topics_with_trends:
        if editorial.get('topics') != [] or editorial.get('paradigms') != []:
            raise ValueError('Weekly digest without trends must have empty editorial')
        return

    _require_len_str(editorial.get('lead'), max_len=220, field='lead')
    ed_topics = editorial.get('topics')
    if not isinstance(ed_topics, list) or not ed_topics:
        raise ValueError('Weekly editorial topics must be non-empty')
    seen_slugs: set[str] = set()
    for sec in ed_topics:
        if not isinstance(sec, dict):
            raise ValueError('Weekly editorial topic must be an object')
        slug = _require_len_str(sec.get('slug'), max_len=64, field='topics.slug')
        if slug not in valid_by_topic or slug in seen_slugs:
            raise ValueError(f'Invalid or duplicate weekly editorial topic: {slug}')
        seen_slugs.add(slug)
        _require_len_str(sec.get('title'), max_len=60, field='topics.title')
        trends = sec.get('trends')
        if not isinstance(trends, list) or not 1 <= len(trends) <= 2:
            raise ValueError('Each weekly editorial topic must have 1..2 concise trends')
        for tr in trends:
            if not isinstance(tr, dict):
                raise ValueError('Weekly editorial trend must be an object')
            _require_len_str(tr.get('claim'), max_len=90, field='trend.claim')
            _require_len_str(tr.get('summary'), max_len=200, field='trend.summary')
            _require_len_str(tr.get('boundary'), max_len=120, field='trend.boundary')
            refs = tr.get('paper_ids')
            if not isinstance(refs, list) or not refs or not all(isinstance(r, str) and r in valid_by_topic[slug] for r in refs):
                raise ValueError(f'Invalid weekly editorial trend references in {slug}')

    paradigms = editorial.get('paradigms')
    if not isinstance(paradigms, list) or len(paradigms) > 5:
        raise ValueError('Weekly editorial paradigms must be 0..5 items')
    for pm in paradigms:
        if not isinstance(pm, dict):
            raise ValueError('Weekly editorial paradigm must be an object')
        _require_len_str(pm.get('name'), max_len=40, field='paradigm.name')
        _require_len_str(pm.get('flow'), max_len=110, field='paradigm.flow')
        pid = _require_len_str(pm.get('paper_id'), max_len=64, field='paradigm.paper_id')
        if pid not in all_valid:
            raise ValueError(f'Weekly editorial paradigm cites unknown paper: {pid}')
