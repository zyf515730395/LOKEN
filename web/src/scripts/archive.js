(() => {
  'use strict';

  const root = document.getElementById('loken-archive-root');
  if (!root) return;

  const esc = window.LokenEscape || (v => String(v));
  const ROOT = window.LokenRoot || './';
  const PAGE_SIZE = 50;

  const state = {
    topic: 'all',
    source: 'all',
    tag: '',
    month: '',
    query: '',
    sort: 'date_desc',
    page: 1,
    focusedIdx: -1,
  };

  let allPapers = [];
  let topicsMeta = [];
  let monthlyDensity = [];
  let siteMeta = {};
  let latestBatchDate = '';
  let filtered = [];
  let topicNameMap = new Map();

  function getActiveNewDate() {
    let best = '';
    for (const p of allPapers) {
      if (state.topic !== 'all' && !(p.topics || []).includes(state.topic)) continue;
      if (p.added_date && p.added_date > best) best = p.added_date;
    }
    return best || latestBatchDate || siteMeta.latest_batch_date || '';
  }

  function isDailyNew(paper, newDate) {
    return Boolean(newDate && paper && paper.added_date === newDate);
  }

  function paperTier(paper) {
    if (paper.source === 'conference' || Boolean(paper.venue)) return 0;
    if (paper.source === 'hf' || Boolean(paper.hf_url) || Boolean(paper.hf)) return 1;
    return 2;
  }

  function compareByDateDesc(a, b) {
    return (b.date || '').localeCompare(a.date || '')
      || (b.added_date || '').localeCompare(a.added_date || '')
      || b.id.localeCompare(a.id);
  }

  function compareDailyNew(a, b) {
    return (paperTier(a) - paperTier(b)) || compareByDateDesc(a, b);
  }

  function compareBySortMode(a, b) {
    if (state.sort === 'date_asc') {
      return (a.date || '').localeCompare(b.date || '') || a.id.localeCompare(b.id);
    }
    if (state.sort === 'title') {
      return (a.title || '').localeCompare(b.title || '');
    }
    return compareByDateDesc(a, b);
  }

  function sourceLabel(paper) {
    if (paper.source === 'conference') return '<span class="badge badge-purple">顶会</span>';
    if (String(paper.id || '').startsWith('hf-')) return '<span class="badge">HF</span>';
    return '<span class="badge">arXiv</span>';
  }

  function hfEmojiMarkup(paper) {
    if (paper.hf_url) {
      return ` <a class="hf-daily-link" href="${esc(paper.hf_url)}" title="Hugging Face Daily Papers" aria-label="Hugging Face Daily Papers" target="_blank" rel="noopener noreferrer">🤗</a>`;
    }
    if (paper.source === 'hf' || paper.hf) {
      return ' <span class="hf-daily-link" title="Hugging Face Daily Papers">🤗</span>';
    }
    return '';
  }

  function applyHashOrParams() {
    const params = new URLSearchParams(window.location.search);
    if (params.get('q')) state.query = params.get('q');
    if (params.get('topic')) state.topic = params.get('topic');
    if (params.get('source')) state.source = params.get('source');
    if (params.get('tag')) state.tag = params.get('tag');
    if (params.get('month')) state.month = params.get('month');

    const rawHash = window.location.hash.slice(1);
    if (!rawHash) return;
    let decoded = rawHash;
    try { decoded = decodeURIComponent(rawHash); } catch (_) {}

    if (decoded === 'topic-all' || decoded === 'all') {
      state.topic = 'all';
    } else if (decoded.startsWith('topic-')) {
      const slug = decoded.slice(6);
      if (topicNameMap.has(slug)) state.topic = slug;
    } else if (topicNameMap.has(decoded)) {
      state.topic = decoded;
    } else if (decoded.startsWith('paper-')) {
      const pid = decoded.slice(6);
      const match = allPapers.find(p => p.id === pid || (p.aliases && p.aliases.includes(pid)));
      if (match) {
        state.topic = 'all';
        state.query = '';
        filtered = allPapers.slice();
        const idx = filtered.indexOf(match);
        state.page = Math.floor(idx / PAGE_SIZE) + 1;
        state.focusedIdx = idx;
        renderList();
        window.LokenDrawer.open(match);
        return;
      }
    }
  }

  function computeFiltered() {
    const q = state.query.trim().toLowerCase();
    const activeNewDate = getActiveNewDate();
    const list = allPapers.filter(p => {
      if (state.topic !== 'all' && !(p.topics || []).includes(state.topic)) return false;
      if (state.source === 'new') {
        if (!isDailyNew(p, activeNewDate)) return false;
      } else if (state.source === 'conference') {
        if (p.source !== 'conference' && !p.venue) return false;
      } else if (state.source === 'hf') {
        if (p.source !== 'hf' && !p.hf_url && !p.hf) return false;
      } else if (state.source === 'arxiv') {
        if (p.source !== 'arxiv' || p.venue || p.hf_url) return false;
      }
      if (state.tag && !(p.tags || []).includes(state.tag)) return false;
      if (state.month && !String(p.date || '').startsWith(state.month)) return false;
      if (q) {
        const hay = `${p.title} ${p.display_id} ${p.id} ${p.venue || ''} ${(p.tags || []).join(' ')}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (state.source === 'new') {
      list.sort(compareDailyNew);
    } else if (state.source === 'all') {
      list.sort((a, b) => {
        const aNew = isDailyNew(a, activeNewDate);
        const bNew = isDailyNew(b, activeNewDate);
        if (aNew !== bNew) return aNew ? -1 : 1;
        if (aNew) return compareDailyNew(a, b);
        return compareBySortMode(a, b);
      });
    } else {
      list.sort(compareBySortMode);
    }
    filtered = list;
    state.page = 1;
    state.focusedIdx = filtered.length ? 0 : -1;
  }

  function renderSparkbar() {
    const container = document.getElementById('archive-sparkbars');
    if (!container) return;
    const maxVal = Math.max(1, ...monthlyDensity.map(m => state.topic === 'all' ? m.total : (m.topics[state.topic] || 0)));
    container.innerHTML = monthlyDensity.map(m => {
      const val = state.topic === 'all' ? m.total : (m.topics[state.topic] || 0);
      const pct = Math.max(6, Math.round((val / maxVal) * 100));
      const active = state.month === m.month;
      return `
        <button type="button" class="sparkbar-col${active ? ' is-active' : ''}" data-month-bar="${esc(m.month)}" title="${esc(m.month)} · ${val} 篇" aria-pressed="${active}">
          <span class="sparkbar-fill" style="height:${pct}%"></span>
          <span class="sparkbar-lbl">${esc(m.month.slice(5))}</span>
        </button>
      `;
    }).join('');
  }

  function renderActiveChips() {
    const box = document.getElementById('archive-active-chips');
    if (!box) return;
    const chips = [];
    const sourceNames = { new: '每日新增', conference: '顶会', hf: '🤗 HF Daily', arxiv: 'arXiv' };
    if (state.topic !== 'all') chips.push(`<button type="button" class="filter-chip" data-clear-key="topic">方向：${esc(topicNameMap.get(state.topic) || state.topic)} ✕</button>`);
    if (state.source !== 'all') chips.push(`<button type="button" class="filter-chip" data-clear-key="source">分类：${esc(sourceNames[state.source] || state.source)} ✕</button>`);
    if (state.month) chips.push(`<button type="button" class="filter-chip" data-clear-key="month">月份：${esc(state.month)} ✕</button>`);
    if (state.tag) chips.push(`<button type="button" class="filter-chip" data-clear-key="tag">标签：${esc(state.tag)} ✕</button>`);
    if (state.query) chips.push(`<button type="button" class="filter-chip" data-clear-key="query">关键词：“${esc(state.query)}” ✕</button>`);
    if (chips.length) chips.push('<button type="button" class="btn btn-sm" data-reset-all>重置全部</button>');
    box.innerHTML = chips.join('');
    box.hidden = chips.length === 0;
  }

  function openPaperAtIndex(idx) {
    const paper = filtered[idx];
    if (!paper) return;
    state.focusedIdx = idx;
    state.page = Math.floor(idx / PAGE_SIZE) + 1;
    renderList();
    window.LokenDrawer.open(paper, {
      onPrev: idx > 0 ? () => openPaperAtIndex(idx - 1) : null,
      onNext: idx < filtered.length - 1 ? () => openPaperAtIndex(idx + 1) : null,
    });
  }

  function renderList() {
    const listEl = document.getElementById('archive-paper-list');
    const metaEl = document.getElementById('archive-results-meta');
    const pagerEl = document.getElementById('archive-pagination');
    const titleEl = document.getElementById('archive-page-title');
    if (!listEl) return;

    const headingLabel = state.topic === 'all'
      ? '全部方向'
      : (topicNameMap.get(state.topic) || state.topic);

    if (titleEl) {
      titleEl.textContent = headingLabel;
    }
    const crumbEl = document.querySelector('.breadcrumb-current');
    if (crumbEl) {
      crumbEl.textContent = headingLabel;
    }

    const activeNewDate = getActiveNewDate();
    const newCount = activeNewDate
      ? allPapers.filter(p => (state.topic === 'all' || (p.topics || []).includes(state.topic)) && isDailyNew(p, activeNewDate)).length
      : 0;

    const total = filtered.length;
    const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    if (state.page > totalPages) state.page = totalPages;
    const start = (state.page - 1) * PAGE_SIZE;
    const end = Math.min(total, start + PAGE_SIZE);
    const slice = filtered.slice(start, end);

    metaEl.textContent = total
      ? `显示第 ${start + 1}–${end} 篇，共 ${total.toLocaleString()} 篇`
      : '没有符合当前筛选条件的论文';

    document.querySelectorAll('[data-topic-nav]').forEach(link => {
      link.classList.toggle('is-active', link.dataset.topicNav === state.topic);
    });
    document.querySelectorAll('[data-source-btn]').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.dataset.sourceBtn === state.source));
      if (btn.dataset.sourceBtn === 'new') {
        btn.title = activeNewDate ? `最新批次 ${activeNewDate} · ${newCount} 篇` : '每日新增';
      }
    });

    renderSparkbar();
    renderActiveChips();

    if (!slice.length) {
      listEl.innerHTML = '<div style="padding:36px;text-align:center;color:var(--muted);">暂无匹配论文，请尝试放宽筛选条件。</div>';
    } else {
      listEl.innerHTML = slice.map((p, i) => {
        const globalIdx = start + i;
        const focused = globalIdx === state.focusedIdx;
        const topicBadges = (p.topics || []).slice(0, 3).map(slug => `<span class="badge">${esc(topicNameMap.get(slug) || slug)}</span>`).join('');
        const tagBadges = (p.tags || []).slice(0, 4).map(t => `<button type="button" class="badge" data-quick-tag="${esc(t)}" title="按标签筛选">${esc(t)}</button>`).join('');
        const newBadge = isDailyNew(p, activeNewDate)
          ? `<span class="new-badge" title="每日新增 · ${esc(p.added_date)}">NEW</span>`
          : '';
        const actionBtn = p.has_summary
          ? `<button type="button" class="btn btn-sm btn-primary" data-open-paper="${globalIdx}">要点</button>`
          : p.pending
            ? '<span class="badge badge-info">待生成</span>'
            : '<span class="badge">—</span>';
        return `
          <article class="paper-row${focused ? ' is-focused' : ''}" id="paper-${esc(p.id)}" data-row-idx="${globalIdx}">
            <div class="paper-row-id">
              <span>${esc(p.display_id || p.id)}</span>
              <span class="paper-row-date">${esc(p.date)}</span>
              <div>${sourceLabel(p)}</div>
            </div>
            <div class="paper-row-main">
              <h3 class="paper-row-title">
                ${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.title)}</a>` : esc(p.title)}${hfEmojiMarkup(p)}${newBadge}
              </h3>
              <div class="paper-row-meta">
                ${p.paper_type === 'survey' ? '<span class="badge badge-ok">Survey</span>' : ''}
                ${p.venue ? `<span class="badge badge-purple">${esc(p.venue)}</span>` : ''}
                ${topicBadges}
                ${tagBadges}
              </div>
            </div>
            <div class="paper-row-actions">
              ${actionBtn}
              ${p.code_url ? `<a class="btn btn-sm" href="${esc(p.code_url)}" target="_blank" rel="noopener noreferrer">Code</a>` : ''}
            </div>
          </article>
        `;
      }).join('');
    }

    pagerEl.innerHTML = `
      <span class="mono">PAGE ${state.page} / ${totalPages}</span>
      <div style="display:flex;gap:6px;">
        <button type="button" class="btn btn-sm" data-page-step="-1" ${state.page <= 1 ? 'disabled' : ''}>← 上一页</button>
        <button type="button" class="btn btn-sm" data-page-step="1" ${state.page >= totalPages ? 'disabled' : ''}>下一页 →</button>
      </div>
    `;
  }

  function collectTagFacets() {
    const tagCounts = new Map();
    for (const p of allPapers) {
      for (const t of p.tags || []) tagCounts.set(t, (tagCounts.get(t) || 0) + 1);
    }
    return [...tagCounts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 80);
  }

  function renderScaffold() {
    const topTags = collectTagFacets();

    root.className = '';
    root.innerHTML = `
      <header class="page-header">
        <div>
          <h1 class="page-title" id="archive-page-title">全部方向</h1>
        </div>
        <div style="display:flex;gap:8px;">
          <a class="btn" href="${ROOT}reports/daily.html">今日日报 →</a>
          <a class="btn" href="${ROOT}reports/weekly.html">本周周报 →</a>
        </div>
      </header>

      <section class="overview-grid" aria-label="站点概览">
        <div class="kpi-strip">
          <div class="kpi-cell">
            <span class="kpi-label">LATEST BATCH</span>
            <strong class="kpi-value">${(siteMeta.latest_batch_count || 0).toLocaleString()}</strong>
            <span class="kpi-sub">${esc(siteMeta.latest_batch_date || '')}</span>
          </div>
          <div class="kpi-cell">
            <span class="kpi-label">ARCHIVED</span>
            <strong class="kpi-value">${allPapers.length.toLocaleString()}</strong>
            <span class="kpi-sub">公开论文</span>
          </div>
          <div class="kpi-cell">
            <span class="kpi-label">SUMMARIES</span>
            <strong class="kpi-value">${(siteMeta.ready_summary_count || 0).toLocaleString()}</strong>
            <span class="kpi-sub">含要点</span>
          </div>
          <div class="kpi-cell">
            <span class="kpi-label">CLASSIC MODELS</span>
            <strong class="kpi-value">${siteMeta.milestone_families_count || 0}</strong>
            <span class="kpi-sub">模型系列</span>
          </div>
        </div>
        <div class="sparkbar-card">
          <div class="sparkbar-head">
            <span>近 12 个月收录</span>
            <span class="mono" style="font-size:11px;">12M PULSE</span>
          </div>
          <div id="archive-sparkbars" class="sparkbar-bars"></div>
        </div>
      </section>

      <section class="filter-dock" aria-label="多维筛选栏">
        <div class="filter-controls">
          <div class="search-input-wrap">
            <span class="search-input-icon">⌕</span>
            <input id="archive-search-input" class="input" type="search" placeholder="筛选当前列表：标题、arXiv ID 或标签…" value="${esc(state.query)}">
          </div>
          <div class="segmented" role="group" aria-label="来源筛选">
            <button type="button" data-source-btn="all" aria-pressed="true">全部</button>
            <button type="button" data-source-btn="new" aria-pressed="false">每日新增</button>
            <button type="button" data-source-btn="conference" aria-pressed="false">顶会</button>
            <button type="button" data-source-btn="hf" aria-pressed="false">🤗 HF Daily</button>
            <button type="button" data-source-btn="arxiv" aria-pressed="false">arXiv</button>
          </div>
          <select id="archive-tag-select" class="select" aria-label="按标签筛选">
            <option value="">全部标签</option>
            ${topTags.map(([name, cnt]) => `<option value="${esc(name)}">${esc(name)} (${cnt})</option>`).join('')}
          </select>
          <select id="archive-sort-select" class="select" aria-label="排序方式">
            <option value="date_desc">最新优先</option>
            <option value="date_asc">最早优先</option>
            <option value="title">按标题排序</option>
          </select>
        </div>
        <div id="archive-active-chips" class="active-chips" hidden></div>
      </section>

      <div class="results-bar">
        <span id="archive-results-meta"></span>
      </div>

      <section id="archive-paper-list" class="paper-list" aria-label="论文索引列表"></section>
      <div id="archive-pagination" class="pagination-bar"></div>
    `;

    bindEvents();
  }

  function bindEvents() {
    root.addEventListener('click', ev => {
      const sourceBtn = ev.target.closest('[data-source-btn]');
      if (sourceBtn) {
        state.source = sourceBtn.dataset.sourceBtn;
        computeFiltered();
        renderList();
        return;
      }
      const monthBtn = ev.target.closest('[data-month-bar]');
      if (monthBtn) {
        const m = monthBtn.dataset.monthBar;
        state.month = state.month === m ? '' : m;
        computeFiltered();
        renderList();
        return;
      }
      const openBtn = ev.target.closest('[data-open-paper]');
      if (openBtn) {
        openPaperAtIndex(Number(openBtn.dataset.openPaper));
        return;
      }
      const qTag = ev.target.closest('[data-quick-tag]');
      if (qTag) {
        state.tag = qTag.dataset.quickTag;
        document.getElementById('archive-tag-select').value = state.tag;
        computeFiltered();
        renderList();
        return;
      }
      const clearChip = ev.target.closest('[data-clear-key]');
      if (clearChip) {
        const key = clearChip.dataset.clearKey;
        if (key === 'topic' || key === 'source') state[key] = 'all';
        else {
          state[key] = '';
          if (key === 'tag') document.getElementById('archive-tag-select').value = '';
          if (key === 'query') document.getElementById('archive-search-input').value = '';
        }
        computeFiltered();
        renderList();
        return;
      }
      if (ev.target.closest('[data-reset-all]')) {
        state.topic = 'all'; state.source = 'all';
        state.tag = ''; state.month = ''; state.query = '';
        document.getElementById('archive-tag-select').value = '';
        document.getElementById('archive-search-input').value = '';
        computeFiltered();
        renderList();
        return;
      }
      const pager = ev.target.closest('[data-page-step]');
      if (pager) {
        state.page += Number(pager.dataset.pageStep);
        state.focusedIdx = (state.page - 1) * PAGE_SIZE;
        renderList();
        window.scrollTo({ top: document.querySelector('.filter-dock').offsetTop - 64, behavior: 'smooth' });
      }
    });

    let debounce = null;
    document.getElementById('archive-search-input').addEventListener('input', ev => {
      clearTimeout(debounce);
      debounce = setTimeout(() => {
        state.query = ev.target.value;
        computeFiltered();
        renderList();
      }, 90);
    });

    document.getElementById('archive-tag-select').addEventListener('change', ev => {
      state.tag = ev.target.value;
      computeFiltered();
      renderList();
    });

    document.getElementById('archive-sort-select').addEventListener('change', ev => {
      state.sort = ev.target.value;
      computeFiltered();
      renderList();
    });

    document.addEventListener('keydown', ev => {
      const tag = (document.activeElement && document.activeElement.tagName) || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const drawerOpen = !document.getElementById('loken-drawer-panel')?.hidden;
      const cmdkOpen = !document.getElementById('loken-cmdk-backdrop')?.hidden;
      if (drawerOpen || cmdkOpen || !filtered.length) return;

      if (ev.key === 'j' || ev.key === 'J') {
        state.focusedIdx = Math.min(filtered.length - 1, Math.max(0, state.focusedIdx + 1));
        state.page = Math.floor(state.focusedIdx / PAGE_SIZE) + 1;
        renderList();
        document.querySelector('.paper-row.is-focused')?.scrollIntoView({ block: 'nearest' });
      } else if (ev.key === 'k' || ev.key === 'K') {
        state.focusedIdx = Math.max(0, state.focusedIdx - 1);
        state.page = Math.floor(state.focusedIdx / PAGE_SIZE) + 1;
        renderList();
        document.querySelector('.paper-row.is-focused')?.scrollIntoView({ block: 'nearest' });
      } else if (ev.key === 'Enter' && state.focusedIdx >= 0) {
        openPaperAtIndex(state.focusedIdx);
      }
    });

    window.addEventListener('hashchange', () => {
      applyHashOrParams();
      computeFiltered();
      renderList();
    });
  }

  async function init() {
    try {
      const [indexPayload, metaPayload] = await Promise.all([
        fetch(`${ROOT}data/papers-index.json`, { credentials: 'same-origin' }).then(r => r.json()),
        fetch(`${ROOT}data/site-meta.json`, { credentials: 'same-origin' }).then(r => r.json()),
      ]);
      allPapers = indexPayload.papers || [];
      topicsMeta = indexPayload.topics || [];
      monthlyDensity = indexPayload.monthly_density || [];
      latestBatchDate = indexPayload.latest_batch_date || '';
      siteMeta = metaPayload || {};
      topicNameMap = new Map(topicsMeta.map(t => [t.slug, t.name]));

      renderScaffold();
      applyHashOrParams();
      computeFiltered();
      renderList();
    } catch (err) {
      root.innerHTML = `<p style="color:var(--danger);">归档数据加载失败：${esc(err && err.message)}</p>`;
    }
  }

  init();
})();
