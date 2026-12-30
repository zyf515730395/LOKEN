(() => {
  'use strict';

  const root = document.getElementById('loken-conference-root');
  if (!root) return;

  const esc = window.LokenEscape || (v => String(v));
  const ROOT = window.LokenRoot || '../../';
  const confId = root.dataset.confId;

  let conf = null;
  let activeEdition = '';
  let query = '';
  const expandedIds = new Set();

  function hfEmojiMarkup(paper) {
    if (window.LokenHfEmoji) return window.LokenHfEmoji(paper);
    if (paper.hf_url) {
      return ` <a class="hf-daily-link" href="${esc(paper.hf_url)}" title="在 Hugging Face 查看" aria-label="Hugging Face Daily Papers" target="_blank" rel="noopener noreferrer">🤗</a>`;
    }
    return '';
  }

  function renderConfFooter(paper) {
    return `
      <div class="inline-summary-foot">
        <span class="mono" style="font-size:11px;color:var(--muted);">${esc(paper.display_id || paper.id)} · 可同时展开多篇对比</span>
        <button type="button" class="btn btn-sm" data-toggle-conf-paper="${esc(paper.id)}">收起 ▴</button>
      </div>
    `;
  }

  function renderConfInlineHtml(paper) {
    const summaryApi = window.LokenSummary;
    const cached = summaryApi ? summaryApi.getCached(paper) : undefined;
    if (!paper.summary_bucket) {
      const blocks = summaryApi
        ? summaryApi.renderBlocksHtml(paper, null)
        : '<div class="summary-callout"><div class="summary-label">状态</div><p>暂无公开结构化要点。</p></div>';
      return `${blocks}${renderConfFooter(paper)}`;
    }
    if (cached !== undefined) {
      return `${summaryApi.renderBlocksHtml(paper, cached, '未在分片索引中检索到该论文的完整摘要正文，请点击标题查看原文。')}${renderConfFooter(paper)}`;
    }
    return `<p class="inline-summary-loading">正在加载结构化要点…</p>${renderConfFooter(paper)}`;
  }

  async function hydrateConfInline(paper) {
    if (!paper || !paper.summary_bucket || !window.LokenSummary) return;
    if (window.LokenSummary.getCached(paper) !== undefined) return;
    const escCss = id => (window.CSS && CSS.escape ? CSS.escape(id) : String(id).replace(/[^a-zA-Z0-9_-]/g, '\\$&'));
    try {
      const item = await window.LokenSummary.fetch(paper);
      if (!expandedIds.has(paper.id)) return;
      const box = document.querySelector(`[data-conf-inline="${escCss(paper.id)}"]`);
      if (!box) return;
      const blocks = window.LokenSummary.renderBlocksHtml(paper, item, '未在分片索引中检索到该论文的完整摘要正文，请点击标题查看原文。');
      box.innerHTML = `${blocks}${renderConfFooter(paper)}`;
    } catch (_) {
      if (!expandedIds.has(paper.id)) return;
      const box = document.querySelector(`[data-conf-inline="${escCss(paper.id)}"]`);
      if (!box) return;
      box.innerHTML = `<p style="margin:0;color:var(--danger);font-size:13px;">摘要分片加载失败，请重试或点击标题访问原文。</p>${renderConfFooter(paper)}`;
    }
  }

  function renderEdition() {
    const ed = (conf.editions || []).find(e => e.edition === activeEdition) || conf.editions[0];
    if (!ed) return;

    document.querySelectorAll('[data-edition-tab]').forEach(b => {
      b.setAttribute('aria-pressed', String(b.dataset.editionTab === ed.edition));
    });

    const board = document.querySelector('.breadcrumb a');
    if (board) board.href = `index.html?year=${ed.year}`;
    const latest = conf.editions.find(e => e.edition === conf.default_edition && e.edition !== ed.edition && e.indexed_count);
    const hasPapers = ed.papers?.length > 0;
    const statsCards = [
      ...(ed.statistics || []).map(s => `
        <div class="kpi-cell">
          <span class="kpi-label">${esc(s.label)}</span>
          <strong class="kpi-value">${esc(s.value)}</strong>
          <span class="kpi-sub">${esc(s.scope)} · <a href="${esc(s.source_url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:underline;">出处</a></span>
        </div>
      `),
      `<div class="kpi-cell">
        <span class="kpi-label">INDEXED IN LOKEN</span>
        <strong class="kpi-value">${ed.indexed_count}</strong>
        <span class="kpi-sub">${ed.proceedings_count ? `官方库 ${ed.proceedings_count.toLocaleString()} 条` : '已收录论文'}</span>
      </div>`,
    ].join('');

    const hasAwards = (ed.awards || []).length > 0;
    const awardsSection = hasAwards
      ? `<section style="margin-bottom:22px;">
          <h3 style="font-family:var(--font-display);font-size:16px;margin:0 0 10px;">关键奖项与论文精读</h3>
          <div class="dashboard-grid">${ed.awards.map(a => `
            <div class="card">
              <span class="badge badge-warn">${esc(a.name)}</span>
              <h4 style="margin:8px 0 6px;font-size:14px;"><a href="${esc(a.paper_url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a></h4>
              ${a.reading ? `<p style="margin:0 0 8px;font-size:12.5px;color:var(--muted);">${esc(a.reading)}</p>` : ''}
              <a class="btn btn-sm" href="${esc(a.award_url)}" target="_blank" rel="noopener noreferrer">获奖记录 ↗</a>
            </div>
          `).join('')}</div>
        </section>`
      : '';

    const hasThemes = (ed.themes || []).length > 0;
    const themesSection = hasThemes
      ? `<section style="margin-bottom:22px;">
          <h3 style="font-family:var(--font-display);font-size:16px;margin:0 0 10px;">研究方向观察</h3>
          ${ed.themes.map(th => `
            <div class="trend-card">
              <span class="badge badge-info">${esc(th.kind)}</span>
              <h4 style="margin:8px 0 6px;font-size:14.5px;">${esc(th.title)}</h4>
              <p style="margin:0 0 8px;font-size:13px;color:var(--ink-2);">${esc(th.analysis)}</p>
              <div class="trend-refs">
                ${(th.references || []).map(r => `<a class="citation-chip" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.title)} ↗</a>`).join('')}
              </div>
            </div>
          `).join('')}
        </section>`
      : '';

    const q = query.trim().toLowerCase();
    const papers = (ed.papers || []).filter(p => {
      if (q && !(`${p.title} ${p.display_id} ${(p.tags || []).join(' ')}`.toLowerCase().includes(q))) return false;
      return true;
    });

    const body = document.getElementById('conf-edition-body');
    body.innerHTML = `
      <div class="card" style="margin-bottom:16px;">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;">
          <div>
            <span class="badge${ed.date_note ? ' badge-warn' : ''}">${ed.date_note ? '会期需复核' : esc(ed.state)}</span>
            <h2 style="margin:6px 0 4px;font-family:var(--font-display);font-size:20px;" id="year-${ed.year}">${esc(ed.edition)}</h2>
            <p style="margin:0;font-size:13px;color:var(--muted);">${ed.start_date ? `${esc(ed.start_date)} — ${esc(ed.end_date)} · ` : ''}${esc(ed.location)}</p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${ed.website ? `<a class="btn btn-sm" href="${esc(ed.website)}" target="_blank" rel="noopener noreferrer">会议官网 ↗</a>` : ''}
            ${ed.proceedings_url ? `<a class="btn btn-sm" href="${esc(ed.proceedings_url)}" target="_blank" rel="noopener noreferrer">官方论文库 ↗</a>` : ''}
          </div>
        </div>
        ${ed.date_note ? `<p class="cb-note"><a href="${esc(ed.source_url)}" target="_blank" rel="noopener noreferrer">会期说明 ↗</a> · ${esc(ed.date_note)}</p>` : ''}
      </div>

      ${hasPapers || ed.statistics?.length || ed.proceedings_count ? `<div class="kpi-strip" style="margin-bottom:20px;">${statsCards}</div>` : ''}

      ${awardsSection}
      ${themesSection}

      ${!hasPapers ? `<section class="results-bar">
        <span>本届暂无收录论文</span>
        ${latest ? `<a class="btn btn-sm" href="#year-${latest.year}">查看 ${esc(latest.edition)} 论文</a>` : ''}
      </section>` : `<section>
        <div class="results-bar">
          <h3 style="font-family:var(--font-display);font-size:16px;margin:0;">已收录论文 (${papers.length})</h3>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" id="conf-collapse-all" ${expandedIds.size > 0 ? '' : 'hidden'}>全部收起 (${expandedIds.size})</button>
            <input id="conf-paper-search" class="input" type="search" placeholder="筛选本届论文…" value="${esc(query)}">
            ${query ? '<button type="button" class="btn btn-sm" id="conf-clear-filters">清除筛选</button>' : ''}
          </div>
        </div>
        <div class="paper-list">
          ${papers.slice(0, 120).map(p => {
            const isOpen = expandedIds.has(p.id);
            const actionBtn = p.has_summary
              ? `<button type="button" class="btn btn-sm btn-summary-toggle" aria-expanded="${String(isOpen)}" data-toggle-conf-paper="${esc(p.id)}">${isOpen ? '收起 ▴' : '要点 ▾'}</button>`
              : '<button type="button" class="btn btn-sm btn-summary-toggle" disabled aria-disabled="true" title="要点暂未生成">要点 ▾</button>';
            return `
              <article class="paper-card-wrap${isOpen ? ' is-expanded' : ''}" data-paper-id="${esc(p.id)}">
                <div class="paper-row">
                  <div class="paper-row-id"><span>${esc(p.display_id || p.id)}</span></div>
                  <div class="paper-row-main">
                    <h4 class="paper-row-title">${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.title)}</a>` : esc(p.title)}${hfEmojiMarkup(p)}</h4>
                    ${window.LokenPaperDates(p)}
                    <div class="paper-row-meta">
                      ${(p.tags || []).slice(0, 4).map(t => `<span class="badge">${esc(t)}</span>`).join('')}
                    </div>
                  </div>
                  <div class="paper-row-actions">
                    ${p.code_url ? `<a class="btn btn-sm" href="${esc(p.code_url)}" target="_blank" rel="noopener noreferrer">Code</a>` : ''}
                    ${actionBtn}
                  </div>
                </div>
                ${isOpen ? `<div class="inline-summary" data-conf-inline="${esc(p.id)}">${renderConfInlineHtml(p)}</div>` : ''}
              </article>
            `;
          }).join('') || '<div style="padding:24px;text-align:center;color:var(--muted);">暂无匹配的已收录论文</div>'}
        </div>
      </section>`}
    `;

    const sInput = document.getElementById('conf-paper-search');
    if (sInput) {
      sInput.addEventListener('input', ev => {
        const caret = ev.target.selectionStart;
        query = ev.target.value;
        renderEdition();
        const search = document.getElementById('conf-paper-search');
        search.focus({ preventScroll: true });
        search.setSelectionRange(caret, caret);
      });
    }
    const clr = document.getElementById('conf-clear-filters');
    if (clr) {
      clr.addEventListener('click', () => { query = ''; renderEdition(); });
    }
    const collapseBtn = document.getElementById('conf-collapse-all');
    if (collapseBtn) {
      collapseBtn.addEventListener('click', () => { expandedIds.clear(); renderEdition(); });
    }

    body.querySelectorAll('[data-toggle-conf-paper]').forEach(btn => {
      btn.addEventListener('click', () => {
        const pid = btn.dataset.toggleConfPaper;
        const paper = papers.find(item => item.id === pid);
        if (!paper) return;
        if (expandedIds.has(pid)) {
          expandedIds.delete(pid);
          renderEdition();
        } else {
          expandedIds.add(pid);
          renderEdition();
          hydrateConfInline(paper);
        }
      });
    });
  }

  async function init() {
    try {
      conf = await fetch(`${ROOT}data/conferences/${encodeURIComponent(confId)}.json`, { credentials: 'same-origin', cache: 'no-cache' }).then(r => r.json());
      const fromHash = () => (conf.editions || []).find(e => location.hash === `#year-${e.year}`);
      const current = () => fromHash()?.edition || conf.default_edition || conf.editions?.[0]?.edition || '';
      activeEdition = current();

      root.className = '';
      root.innerHTML = `
        <header class="page-header">
          <div>
            <h1 class="page-title">${esc(conf.name)}</h1>
          </div>
          <div class="topic-tabs">
            ${(conf.editions || []).map(e => `<button type="button" class="topic-tab" data-edition-tab="${esc(e.edition)}" aria-pressed="${e.edition === activeEdition}">${e.year}</button>`).join('')}
          </div>
        </header>
        <div id="conf-edition-body"></div>
      `;

      function selectEdition(edition) {
        activeEdition = edition;
        query = '';
        expandedIds.clear();
        renderEdition();
      }
      root.addEventListener('click', ev => {
        const tab = ev.target.closest('[data-edition-tab]');
        if (!tab) return;
        const ed = conf.editions.find(e => e.edition === tab.dataset.editionTab);
        if (!ed) return;
        history.replaceState(null, '', `#year-${ed.year}`);
        selectEdition(ed.edition);
      });
      window.addEventListener('hashchange', () => selectEdition(current()));

      renderEdition();
    } catch (err) {
      root.innerHTML = `<p style="color:var(--danger);">顶级会议数据加载失败：${esc(err && err.message)}</p>`;
    }
  }

  init();
})();
