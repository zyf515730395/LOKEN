(() => {
  'use strict';

  const root = document.getElementById('loken-periodical-root');
  if (!root) return;

  const esc = window.LokenEscape || (v => String(v));
  const ROOT = window.LokenRoot || '../';
  const kind = root.dataset.kind;
  const edition = {
    daily: { label: '论文日报', render: renderDailyEditorial },
    weekly: { label: '论文周报', render: renderWeeklyEditorial },
    'ai-daily': { label: 'AI 日报', render: renderAiDaily },
  }[kind];

  const periodCache = new Map();
  let catalog = [];
  let chronological = [];
  let currentPeriod = null;
  let calendarMonth = '';
  let observer = null;
  let reqSeq = 0;

  // Per-period UI state & flat paper list for drawer Prev/Next navigation.
  let archiveOpen = false;
  let archiveQuery = '';
  let fullTrendsOpen = false;
  let activePapersByKey = new Map();
  let navigableCurated = [];

  // UTC date-only helpers so browser timezone never shifts publication dates.
  const dateValue = str => new Date(`${str}T00:00:00Z`);
  const dateKey = dt => dt.toISOString().slice(0, 10);
  const shiftDate = (str, days) => {
    const dt = dateValue(str);
    dt.setUTCDate(dt.getUTCDate() + days);
    return dateKey(dt);
  };
  const rangeOf = period => [period.date, kind === 'weekly' ? shiftDate(period.date, 6) : period.date];
  const findForDate = dayStr => catalog.find(p => { const [s, e] = rangeOf(p); return dayStr >= s && dayStr <= e; });

  function registerPaper(paper, listForNav = false) {
    if (!paper || !paper.id) return '';
    activePapersByKey.set(paper.id, paper);
    if (listForNav && !navigableCurated.some(p => p.id === paper.id)) {
      navigableCurated.push(paper);
    }
    return paper.id;
  }

  function openPaperById(pid) {
    const paper = activePapersByKey.get(pid);
    if (!paper) return;
    const idx = navigableCurated.findIndex(p => p.id === pid);
    const hasNav = idx >= 0 && navigableCurated.length > 1;
    window.LokenDrawer.open(paper, hasNav ? {
      onPrev: idx > 0 ? () => openPaperById(navigableCurated[idx - 1].id) : null,
      onNext: idx < navigableCurated.length - 1 ? () => openPaperById(navigableCurated[idx + 1].id) : null,
    } : {});
  }

  function hfEmoji(paper) {
    if (window.LokenHfEmoji) return window.LokenHfEmoji(paper);
    if (!paper || (!paper.hf && !paper.hf_url && paper.source !== 'hf')) return '';
    if (paper.hf_url) {
      return ` <a class="hf-daily-link" href="${esc(paper.hf_url)}" title="在 Hugging Face 查看" aria-label="Hugging Face Daily Papers" target="_blank" rel="noopener noreferrer">🤗</a>`;
    }
    return ' <span class="hf-daily-link" title="Hugging Face Daily Papers">🤗</span>';
  }

  function renderAiDaily(period) {
    const { daily, hot, daily_url: original, time } = period;
    const [hero, ...news] = daily;
    const sourceDate = original?.split('/').pop();
    const toc = [];
    const link = (url, label, css) =>
      `<a class="${css}" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} <span aria-hidden="true">↗</span></a>`;
    const items = (rows, ranked) => rows.map((item, idx) => `
      <article class="ed-item">
        ${ranked ? `<span class="ai-rank mono">${String(idx + 1).padStart(2, '0')}</span>` : ''}
        <div>
          <h3 class="ed-item-title-row">${link(item.url, item.title, 'ed-item-title')}</h3>
          <p class="ed-item-desc">${esc(item.summary)}</p>
        </div>
      </article>
    `).join('');

    let html = `<div class="ed-stream ai-edition">
      <div class="ed-meta-bar">
        <span>本期由 LOKEN 根据 AI HOT ${daily.length && hot.length ? '日报与热榜' : daily.length ? '日报' : '热榜'}整理</span>
        ${original ? link(original, `AI HOT 日报原文 · ${sourceDate}`, 'ai-original') : ''}
      </div>`;
    if (hero) {
      if (sourceDate !== period.date) {
        html += `<p class="ed-item-desc">截至北京时间 ${esc(time)}，当日日报尚未发布。以下要闻来自 ${esc(sourceDate)} 的最新一期。</p>`;
      }
      toc.push({ id: 'ed-hero', label: '头条' });
      html += `<section class="ed-hero" id="ed-hero">
        <div class="ed-hero-kicker">AI HOT · 头条</div>
        <h2 class="ed-hero-title-row">${link(hero.url, hero.title, 'ed-hero-title')}</h2>
        <p class="ed-hero-summary">${esc(hero.summary)}</p>
      </section>`;
      if (news.length) {
        toc.push({ id: 'ai-news', label: `日报要闻 · ${news.length}` });
        html += `<section class="ed-section periodical-section" id="ai-news">
          <h2 class="ed-section-title">日报要闻<span class="ed-section-count">${news.length} 条</span></h2>
          ${items(news, false)}
        </section>`;
      }
    } else {
      html += '<p class="ed-item-desc">本期未能取得 AI HOT 日报，仅收录最热事件。</p>';
    }
    toc.push({ id: 'ai-hot', label: '最热事件' });
    html += `<section class="ed-section periodical-section" id="ai-hot">
      <h2 class="ed-section-title">最热事件<span class="ed-section-count">北京时间 ${esc(time)}</span></h2>
      ${hot.length ? items(hot, true) : '<p class="ed-item-desc">本期未能取得 AI HOT 热榜。</p>'}
    </section></div>`;
    return { html, toc };
  }

  function renderDailyEditorial(period) {
    const ed = period.editorial;
    const allPapers = Array.isArray(period.all_papers) ? period.all_papers : [];
    if (!ed || (!ed.hero && !(ed.sections || []).length)) {
      return { html: '', toc: [] };
    }

    allPapers.forEach(p => registerPaper(p, false));
    if (ed.hero) registerPaper(ed.hero, true);
    (ed.sections || []).forEach(sec => (sec.items || []).forEach(it => registerPaper(it, true)));
    (ed.briefs || []).forEach(b => registerPaper(b, true));

    const hfCount = allPapers.filter(p => p.hf).length;
    const curatedCount = (ed.sections || []).reduce((acc, s) => acc + (s.items || []).length, 0);
    const briefsCount = (ed.briefs || []).length;
    const readMins = Math.max(1, Math.min(4, Math.ceil((1 + curatedCount) / 3)));
    const sourceBadge = ed.source === 'model' ? 'Qwen 精编' : '自动精选';

    const toc = [];
    let html = `<div class="ed-stream">`;
    html += `
      <div class="ed-meta-bar">
        <span>${hfCount ? `${hfCount} 篇 🤗 · ` : ''}${ed.hero ? '1 条头条 + ' : ''}${curatedCount} 篇精选${briefsCount ? ` + ${briefsCount} 条快讯` : ''} · 约 ${readMins} 分钟读完</span>
        <span class="ed-source-tag">${esc(sourceBadge)}</span>
      </div>
    `;

    if (ed.hero) {
      toc.push({ id: 'ed-hero', label: '今日头条' });
      const heroKicker = String(ed.hero.kicker || '头条推荐').replace(/\s*·\s*HF Daily/gi, '');
      const heroHasSummary = Boolean(ed.hero.has_summary || ed.hero.summary_bucket);
      html += `
        <section class="ed-hero" id="ed-hero">
          <div class="ed-hero-kicker">${esc(heroKicker)}</div>
          <div class="ed-hero-title-row">
            <button type="button" class="ed-hero-title" data-open-paper="${esc(ed.hero.id)}">${esc(ed.hero.headline || ed.hero.title)}</button>${hfEmoji(ed.hero)}
          </div>
          <p class="ed-hero-summary">${esc(ed.hero.summary || ed.hero.text || '')}</p>
          <div class="ed-hero-foot">
            <span class="mono">${esc(ed.hero.display_id || ed.hero.id)}</span>
            ${heroHasSummary
              ? `<button type="button" class="ed-link-btn" data-open-paper="${esc(ed.hero.id)}">查看要点 →</button>`
              : '<button type="button" class="ed-link-btn" disabled aria-disabled="true" title="要点暂未生成">查看要点 →</button>'}
          </div>
        </section>
      `;
    }

    if (ed.takeaways && ed.takeaways.length) {
      html += `
        <section class="ed-takeaways">
          <h2 class="ed-sub-head">今日看点</h2>
          <ul class="ed-takeaway-list">
            ${ed.takeaways.map((line, i) => `<li><span class="ed-takeaway-num">0${i + 1}</span><span>${esc(line)}</span></li>`).join('')}
          </ul>
        </section>
      `;
    }

    (ed.sections || []).forEach(sec => {
      const secId = `ed-sec-${sec.slug}`;
      toc.push({ id: secId, label: `${sec.title} · ${sec.items.length}` });
      html += `
        <section class="ed-section periodical-section" id="${esc(secId)}">
          <h2 class="ed-section-title">
            <span>${esc(sec.title)}</span>
            <span class="ed-section-count">${sec.items.length} 篇精选</span>
          </h2>
          ${sec.items.map((it, idx) => `
            <article class="ed-item">
              <div class="ed-item-meta">
                <span>${idx + 1}.</span>
                <span>${esc(it.display_id || it.id)}</span>
              </div>
              <div class="ed-item-title-row">
                <button type="button" class="ed-item-title" data-open-paper="${esc(it.id)}">${esc(it.headline || it.title)}</button>${hfEmoji(it)}
              </div>
              <p class="ed-item-desc">${esc(it.summary || it.text || '')}</p>
            </article>
          `).join('')}
        </section>
      `;
    });

    if (ed.briefs && ed.briefs.length) {
      toc.push({ id: 'ed-briefs', label: `快讯 · ${ed.briefs.length}` });
      html += `
        <section class="ed-section periodical-section" id="ed-briefs">
          <h2 class="ed-section-title"><span>快讯</span><span class="ed-section-count">${ed.briefs.length} 条速览</span></h2>
          <ul class="ed-briefs">
            ${ed.briefs.map(b => {
              const cleanTag = String(b.tag || '速览').replace(/\s*·\s*HF/gi, '');
              return `
                <li>
                  <div class="ed-brief-main">
                    <span class="ed-brief-tag">[${esc(cleanTag)}]</span>
                    <button type="button" class="ed-brief-title" data-open-paper="${esc(b.id)}">${esc(b.headline || b.title)}</button>${hfEmoji(b)}
                  </div>
                  <span class="ed-brief-id">${esc(b.display_id || b.id)}</span>
                </li>
              `;
            }).join('')}
          </ul>
        </section>
      `;
    }

    if (allPapers.length) {
      toc.push({ id: 'ed-archive', label: `完整归档 (${allPapers.length})` });
      html += `
        <footer class="ed-archive" id="ed-archive">
          <button type="button" class="ed-archive-btn" id="ed-archive-toggle" aria-expanded="${String(archiveOpen)}">
            <span>完整归档索引：查看当日全部 ${allPapers.length} 篇收录</span>
            <span class="mono" id="ed-archive-caret">${archiveOpen ? '收起 ▴' : '展开 ▾'}</span>
          </button>
          <div class="ed-archive-panel" id="ed-archive-panel" ${archiveOpen ? '' : 'hidden'}>
            <input type="search" class="ed-archive-search" id="ed-archive-q" placeholder="按标题、arXiv ID 或关键词筛选当日 ${allPapers.length} 篇…" value="${esc(archiveQuery)}" />
            <div id="ed-archive-rows"></div>
          </div>
        </footer>
      `;
    }

    html += `</div>`;
    return { html, toc };
  }

  function renderArchiveRows() {
    const container = document.getElementById('ed-archive-rows');
    if (!container || !currentPeriod) return;
    const allPapers = Array.isArray(currentPeriod.all_papers) ? currentPeriod.all_papers : [];
    const q = archiveQuery.trim().toLowerCase();
    const list = allPapers.filter(p => !q
      || p.id.toLowerCase().includes(q)
      || (p.display_id || '').toLowerCase().includes(q)
      || (p.title || '').toLowerCase().includes(q)
      || (p.text || '').toLowerCase().includes(q));
    if (!list.length) {
      container.innerHTML = '<p style="font-size:13px;color:var(--muted);padding:10px 4px;">没有匹配的论文记录。</p>';
      return;
    }
    container.innerHTML = list.map(p => `
      <div class="ed-archive-row" role="button" tabindex="0" data-open-paper="${esc(p.id)}">
        <span class="ed-archive-id">${esc(p.display_id || p.id)}</span>
        <span style="flex:1;min-width:0;">${esc(p.title)}${hfEmoji(p)}</span>
        <span class="ed-archive-topic">${esc((p.topic_labels || []).join(' / '))}</span>
      </div>
    `).join('');
  }

  function renderWeeklyEditorial(period) {
    const ed = period.editorial;
    const rawSections = period.sections || [];
    if (!ed || !(ed.topics || []).length) {
      return { html: '', toc: [] };
    }

    const cited = ed.cited_papers || {};
    Object.values(cited).forEach(p => registerPaper(p, false));
    rawSections.forEach(s => Object.values(s.cited_papers || {}).forEach(p => registerPaper(p, false)));

    const totalRawTrends = rawSections.reduce((acc, s) => acc + ((s.trends || []).length), 0);
    const totalEdTrends = ed.topics.reduce((acc, s) => acc + ((s.trends || []).length), 0);
    const sourceBadge = ed.source === 'model' ? 'Qwen 精编' : '自动精选';
    const toc = [{ id: 'ed-hero', label: '本周总览' }];

    let html = `<div class="ed-stream">`;
    html += `
      <div class="ed-meta-bar">
        <span>精选 ${totalEdTrends} 条核心走向 · 约 5 分钟读完</span>
        <span class="ed-source-tag">${esc(sourceBadge)}</span>
      </div>
      <section class="ed-hero" id="ed-hero">
        <div class="ed-hero-kicker">本周总览</div>
        <p class="ed-hero-summary" style="color:var(--ink);font-size:15px;">${esc(ed.lead || '')}</p>
      </section>
    `;

    ed.topics.forEach(sec => {
      const secId = `ed-sec-${sec.slug}`;
      const rawSec = rawSections.find(s => s.slug === sec.slug) || {};
      const countText = rawSec.count ? `${rawSec.count} 篇` : '';
      toc.push({ id: secId, label: `${sec.title}${countText ? ' · ' + rawSec.count : ''}` });

      const gapNotes = [];
      if (rawSec.skipped_trend) gapNotes.push('本主题趋势生成曾跳过，保留说明。');
      if (rawSec.skipped_papers && Object.keys(rawSec.skipped_papers).length) {
        gapNotes.push(`保留 ${Object.keys(rawSec.skipped_papers).length} 篇缺失证据论文缺口`);
      }

      html += `
        <section class="ed-section periodical-section" id="${esc(secId)}">
          <h2 class="ed-section-title">
            <span>${esc(sec.title)}</span>
            <span class="ed-section-count">${esc(countText)}</span>
          </h2>
          ${gapNotes.length ? `<div class="ed-boundary" style="margin-bottom:8px;">覆盖提示：${esc(gapNotes.join('；'))}</div>` : ''}
          ${sec.trends.map((tr, idx) => {
            const citesHtml = (tr.paper_ids || []).map(pid => {
              const p = cited[pid] || { id: pid, display_id: pid, title: pid };
              registerPaper(p, true);
              return `<span class="ed-cite-wrap"><button type="button" class="ed-cite-btn" data-open-paper="${esc(pid)}" title="${esc(p.title)}">${esc(p.display_id || pid)}</button>${hfEmoji(p)}</span>`;
            }).join('');
            return `
              <article class="ed-item">
                <div class="ed-item-meta"><span>0${idx + 1}</span><span>· 核心走向</span></div>
                <h3 class="ed-item-title" style="cursor:default;">${esc(tr.claim)}</h3>
                <p class="ed-item-desc">${esc(tr.summary)}${citesHtml ? ` 代表论文：${citesHtml}` : ''}</p>
                ${tr.boundary ? `<div class="ed-boundary">边界：${esc(tr.boundary)}</div>` : ''}
              </article>
            `;
          }).join('')}
        </section>
      `;
    });

    if (ed.paradigms && ed.paradigms.length) {
      toc.push({ id: 'ed-paradigms', label: `新范式速览 · ${ed.paradigms.length}` });
      html += `
        <section class="ed-section periodical-section" id="ed-paradigms">
          <h2 class="ed-section-title"><span>本周新范式速览</span><span class="ed-section-count">${ed.paradigms.length} 项</span></h2>
          <ul class="ed-briefs">
            ${ed.paradigms.map(pm => {
              const pid = pm.paper_id;
              const p = cited[pid] || { id: pid, display_id: pid, title: pid };
              registerPaper(p, true);
              return `
                <li>
                  <div class="ed-brief-main">
                    <strong>${esc(pm.name)}</strong>
                    <span style="color:var(--muted);">${esc(pm.flow)}</span>
                  </div>
                  <button type="button" class="ed-cite-btn" data-open-paper="${esc(pid)}" title="${esc(p.title)}">${esc(p.display_id || pid)}</button>
                </li>
              `;
            }).join('')}
          </ul>
        </section>
      `;
    }

    if (totalRawTrends > totalEdTrends) {
      toc.push({ id: 'ed-full-trends', label: `全部原始趋势 (${totalRawTrends})` });
      html += `
        <footer class="ed-archive" id="ed-full-trends">
          <button type="button" class="ed-archive-btn" id="ed-raw-trends-toggle" aria-expanded="${String(fullTrendsOpen)}">
            <span>查看本周全部 ${totalRawTrends} 条原始技术趋势详情</span>
            <span class="mono" id="ed-raw-trends-caret">${fullTrendsOpen ? '收起 ▴' : '展开 ▾'}</span>
          </button>
          <div class="ed-archive-panel" id="ed-raw-trends-panel" ${fullTrendsOpen ? '' : 'hidden'}>
            ${rawSections.map(sec => {
              if (!sec.trends || !sec.trends.length) return '';
              return `
                <div style="margin-top:16px;">
                  <h3 style="margin:0 0 8px;font-size:14.5px;">${esc(sec.label)}</h3>
                  ${sec.trends.map(tr => `
                    <article class="trend-card" style="padding:12px 14px;">
                      <h4 style="margin:0 0 6px;font-size:14px;">${esc(tr.claim)}</h4>
                      <p style="margin:0 0 6px;font-size:13px;color:var(--ink-2);line-height:1.6;">${esc(tr.reasoning)}</p>
                      <p style="margin:0;font-size:12px;color:var(--muted);">边界：${esc(tr.limitations)}</p>
                    </article>
                  `).join('')}
                </div>
              `;
            }).join('')}
          </div>
        </footer>
      `;
    }

    html += `</div>`;
    return { html, toc };
  }

  function renderCalendar(selected, resetMonth = false) {
    const [start, end] = selected ? rangeOf(selected) : ['', ''];
    if (selected && resetMonth) calendarMonth = end.slice(0, 7);
    const first = dateValue(`${calendarMonth}-01`);
    const year = first.getUTCFullYear();
    const month = first.getUTCMonth();

    const caption = document.getElementById('per-cal-caption');
    if (caption && selected) {
      caption.textContent = kind === 'weekly' ? `${start} — ${end}` : selected.date;
    }

    const monthTitle = document.getElementById('per-cal-month');
    const grid = document.getElementById('per-cal-grid');
    if (monthTitle) monthTitle.textContent = `${year} 年 ${month + 1} 月`;

    const earliest = chronological[0]?.date || `${calendarMonth}-01`;
    const latest = chronological.length ? rangeOf(chronological.at(-1))[1] : `${calendarMonth}-01`;
    document.getElementById('per-cal-prev-m').disabled = calendarMonth <= earliest.slice(0, 7);
    document.getElementById('per-cal-next-m').disabled = calendarMonth >= latest.slice(0, 7);

    const cells = [];
    for (let i = 0; i < (first.getUTCDay() + 6) % 7; i++) cells.push('<span></span>');
    const days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
    for (let d = 1; d <= days; d++) {
      const k = `${calendarMonth}-${String(d).padStart(2, '0')}`;
      const p = findForDate(k);
      const inRange = !!selected && k >= start && k <= end;
      cells.push(`<button type="button" data-cal-day="${k}" ${!p ? 'disabled' : ''} class="${inRange ? 'is-in-range' : ''}" aria-pressed="${k === end}">${d}</button>`);
    }
    if (grid) grid.innerHTML = cells.join('');

    const idx = selected ? chronological.findIndex(p => p.id === selected.id) : -1;
    document.getElementById('per-prev-issue').disabled = idx <= 0;
    document.getElementById('per-next-issue').disabled = idx < 0 || idx >= chronological.length - 1;
  }

  function renderPeriod(period) {
    currentPeriod = period;
    archiveOpen = false;
    archiveQuery = '';
    fullTrendsOpen = false;
    activePapersByKey = new Map();
    navigableCurated = [];

    document.getElementById('per-title').textContent = period.title;
    document.getElementById('per-subtitle').textContent = period.subtitle || '';
    const sel = document.getElementById('per-select');
    if (sel) sel.value = period.id;

    const article = document.getElementById('per-article');
    const tocEl = document.getElementById('per-toc');

    const rendered = edition.render(period);
    if (!rendered.html) {
      article.innerHTML = `<div class="ed-stream"><div class="card"><p style="margin:0;color:var(--muted);">${esc((period.metadata && period.metadata.empty_message) || '本期暂无已发布内容。')}</p></div></div>`;
      tocEl.innerHTML = '<span style="font-size:12px;color:var(--muted-2);">暂无目录</span>';
    } else {
      article.innerHTML = rendered.html;
      if (kind === 'daily') renderArchiveRows();
      tocEl.innerHTML = `<span class="mono" style="font-size:10.5px;color:var(--muted-2);padding:2px 8px;">本期版面</span>`
        + rendered.toc.map(t => `<a href="#${esc(t.id)}">${esc(t.label)}</a>`).join('');
    }

    renderCalendar(period, true);
    window.scrollTo({ top: 0, behavior: 'instant' });
    if (observer) observer.disconnect();
    if ('IntersectionObserver' in window && rendered.toc.length) {
      observer = new IntersectionObserver(entries => {
        const hit = entries.filter(e => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (!hit) return;
        tocEl.querySelectorAll('a').forEach(a => {
          if (a.getAttribute('href') === `#${hit.target.id}`) a.setAttribute('aria-current', 'location');
          else a.removeAttribute('aria-current');
        });
      }, { root: null, rootMargin: '-80px 0px -65% 0px' });
      rendered.toc.forEach(t => {
        const target = document.getElementById(t.id);
        if (target) observer.observe(target);
      });
    }
  }

  async function selectPeriod(id, pushUrl = true) {
    const seq = ++reqSeq;
    const status = document.getElementById('per-status');
    status.textContent = '正在加载本期内容…';
    try {
      let data = periodCache.get(id);
      if (!data) {
        const meta = catalog.find(p => p.id === id);
        if (!meta) return;
        const res = await fetch(`${ROOT}reports/${meta.data_url}`, { credentials: 'same-origin' });
        if (!res.ok) throw new Error('load failed');
        data = await res.json();
        periodCache.set(id, data);
      }
      if (seq !== reqSeq) return;
      renderPeriod(data);
      status.textContent = '';
      if (pushUrl) {
        const url = new URL(window.location.href);
        url.searchParams.set('period', id);
        window.history.replaceState(null, '', url);
      }
    } catch (_) {
      if (seq === reqSeq) status.textContent = '加载失败，请重试。';
    }
  }

  function renderScaffold() {
    root.className = '';
    root.innerHTML = `
      <div class="periodical-workspace-grid">
        <div class="periodical-main-col">
          <header class="periodical-compact-head">
            <h1 class="page-title" id="per-title">${edition.label}</h1>
            <span class="periodical-subtitle-pill" id="per-subtitle"></span>
          </header>
          <div id="per-status" role="status" style="font-size:12px;color:var(--muted);margin-bottom:8px;"></div>
          <div id="per-article" class="periodical-article"></div>
        </div>

        <aside class="periodical-aside">
          <section class="periodical-cal-card" aria-label="期刊日历导航">
            <div class="per-cal-top">
              <span class="mono" style="font-size:10.5px;color:var(--muted-2);">${kind === 'weekly' ? 'WEEKLY' : 'DAILY'} / CAL</span>
              <span id="per-cal-caption" class="mono" style="font-size:11.5px;color:var(--accent);font-weight:600;">—</span>
            </div>
            <div class="calendar-nav">
              <button type="button" class="icon-btn" id="per-cal-prev-m" aria-label="上个月">‹</button>
              <span id="per-cal-month"></span>
              <button type="button" class="icon-btn" id="per-cal-next-m" aria-label="下个月">›</button>
            </div>
            <div class="calendar-weekdays"><span>一</span><span>二</span><span>三</span><span>四</span><span>五</span><span>六</span><span>日</span></div>
            <div id="per-cal-grid" class="calendar-grid"></div>
            <div class="per-cal-switch">
              <button type="button" class="btn btn-sm" id="per-prev-issue" title="上一期">← 上一期</button>
              <button type="button" class="btn btn-sm" id="per-next-issue" title="下一期">下一期 →</button>
            </div>
            <details class="per-archive-jump">
              <summary>共 ${catalog.length} 期归档快速跳转 ▾</summary>
              <select id="per-select" class="select" aria-label="选择期次" style="width:100%;margin-top:6px;">
                ${catalog.map(p => `<option value="${esc(p.id)}">${esc(p.title)}</option>`).join('')}
              </select>
            </details>
          </section>

          <nav id="per-toc" class="periodical-toc" aria-label="版面目录"></nav>
        </aside>
      </div>
    `;

    document.getElementById('per-select').addEventListener('change', ev => selectPeriod(ev.target.value, true));
    document.getElementById('per-prev-issue').addEventListener('click', () => {
      const idx = chronological.findIndex(p => p.id === currentPeriod?.id);
      if (idx > 0) selectPeriod(chronological[idx - 1].id, true);
    });
    document.getElementById('per-next-issue').addEventListener('click', () => {
      const idx = chronological.findIndex(p => p.id === currentPeriod?.id);
      if (idx >= 0 && idx < chronological.length - 1) selectPeriod(chronological[idx + 1].id, true);
    });

    document.getElementById('per-cal-prev-m').addEventListener('click', () => {
      const dt = dateValue(`${calendarMonth}-01`);
      dt.setUTCMonth(dt.getUTCMonth() - 1);
      calendarMonth = dateKey(dt).slice(0, 7);
      renderCalendar(currentPeriod, false);
    });
    document.getElementById('per-cal-next-m').addEventListener('click', () => {
      const dt = dateValue(`${calendarMonth}-01`);
      dt.setUTCMonth(dt.getUTCMonth() + 1);
      calendarMonth = dateKey(dt).slice(0, 7);
      renderCalendar(currentPeriod, false);
    });
    document.getElementById('per-cal-grid').addEventListener('click', ev => {
      const btn = ev.target.closest('[data-cal-day]');
      if (!btn || btn.disabled) return;
      const p = findForDate(btn.dataset.calDay);
      if (p) selectPeriod(p.id, true);
    });

    const articleEl = document.getElementById('per-article');
    articleEl.addEventListener('click', ev => {
      if (ev.target.closest('a')) return;
      const paperBtn = ev.target.closest('[data-open-paper]');
      if (paperBtn) {
        openPaperById(paperBtn.dataset.openPaper);
        return;
      }
      if (ev.target.closest('#ed-archive-toggle')) {
        archiveOpen = !archiveOpen;
        const panel = document.getElementById('ed-archive-panel');
        const btn = document.getElementById('ed-archive-toggle');
        const caret = document.getElementById('ed-archive-caret');
        if (panel) panel.hidden = !archiveOpen;
        if (btn) btn.setAttribute('aria-expanded', String(archiveOpen));
        if (caret) caret.textContent = archiveOpen ? '收起 ▴' : '展开 ▾';
        return;
      }
      if (ev.target.closest('#ed-raw-trends-toggle')) {
        fullTrendsOpen = !fullTrendsOpen;
        const panel = document.getElementById('ed-raw-trends-panel');
        const btn = document.getElementById('ed-raw-trends-toggle');
        const caret = document.getElementById('ed-raw-trends-caret');
        if (panel) panel.hidden = !fullTrendsOpen;
        if (btn) btn.setAttribute('aria-expanded', String(fullTrendsOpen));
        if (caret) caret.textContent = fullTrendsOpen ? '收起 ▴' : '展开 ▾';
      }
    });

    articleEl.addEventListener('keydown', ev => {
      if (ev.key !== 'Enter' && ev.key !== ' ') return;
      const row = ev.target.closest('[role="button"][data-open-paper]');
      if (!row || ev.target.closest('a')) return;
      ev.preventDefault();
      openPaperById(row.dataset.openPaper);
    });

    articleEl.addEventListener('input', ev => {
      if (ev.target && ev.target.id === 'ed-archive-q') {
        archiveQuery = ev.target.value;
        renderArchiveRows();
      }
    });

    document.getElementById('per-toc').addEventListener('click', ev => {
      const a = ev.target.closest('a');
      if (!a) return;
      const target = document.getElementById(a.getAttribute('href').slice(1));
      if (target) {
        ev.preventDefault();
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }

  async function init() {
    try {
      const payload = await fetch(`${ROOT}data/digests/${kind}-index.json`, { credentials: 'same-origin' }).then(r => r.json());
      catalog = payload.periods || [];
      if (!catalog.length) {
        root.textContent = `${edition.label}暂无已发布期次。`;
        return;
      }
      chronological = [...catalog].sort((a, b) => a.date.localeCompare(b.date));
      if (payload.latest) periodCache.set(payload.latest.id, payload.latest);

      renderScaffold();
      const requested = new URLSearchParams(window.location.search).get('period');
      const initial = (requested && catalog.find(p => p.id === requested)) || payload.latest || catalog[0];
      if (initial) await selectPeriod(initial.id, false);
    } catch (err) {
      root.innerHTML = `<p style="color:var(--danger);">期刊索引加载失败：${esc(err && err.message)}</p>`;
    }
  }

  init();
})();
