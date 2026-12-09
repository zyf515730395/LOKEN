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

  function renderEdition() {
    const ed = (conf.editions || []).find(e => e.edition === activeEdition) || conf.editions[0];
    if (!ed) return;

    document.querySelectorAll('[data-edition-tab]').forEach(b => {
      b.setAttribute('aria-pressed', String(b.dataset.editionTab === ed.edition));
    });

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
            <span class="badge">${esc(ed.state)}</span>
            <h2 style="margin:6px 0 4px;font-family:var(--font-display);font-size:20px;" id="year-${ed.year}">${esc(ed.edition)}</h2>
            <p style="margin:0;font-size:13px;color:var(--muted);">${ed.start_date ? `${esc(ed.start_date)} — ${esc(ed.end_date)} · ` : ''}${esc(ed.location)}</p>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${ed.website ? `<a class="btn btn-sm" href="${esc(ed.website)}" target="_blank" rel="noopener noreferrer">会议官网 ↗</a>` : ''}
            ${ed.proceedings_url ? `<a class="btn btn-sm" href="${esc(ed.proceedings_url)}" target="_blank" rel="noopener noreferrer">官方论文库 ↗</a>` : ''}
          </div>
        </div>
      </div>

      <div class="kpi-strip" style="margin-bottom:20px;">${statsCards}</div>

      ${awardsSection}
      ${themesSection}

      <section>
        <div class="results-bar">
          <h3 style="font-family:var(--font-display);font-size:16px;margin:0;">已收录论文 (${papers.length})</h3>
          <div style="display:flex;gap:8px;align-items:center;">
            <input id="conf-paper-search" class="input" type="search" placeholder="筛选本届论文…" value="${esc(query)}">
            ${query ? '<button type="button" class="btn btn-sm" id="conf-clear-filters">清除筛选</button>' : ''}
          </div>
        </div>
        <div class="paper-list">
          ${papers.slice(0, 120).map((p, idx) => `
            <article class="paper-row">
              <div class="paper-row-id"><span>${esc(p.display_id || p.id)}</span></div>
              <div class="paper-row-main">
                <h4 class="paper-row-title">${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${esc(p.title)}</a>` : esc(p.title)}</h4>
                <div class="paper-row-meta">
                  ${(p.tags || []).slice(0, 4).map(t => `<span class="badge">${esc(t)}</span>`).join('')}
                </div>
              </div>
              <div class="paper-row-actions">
                ${p.has_summary ? `<button type="button" class="btn btn-sm btn-primary" data-open-conf-paper="${idx}">要点</button>` : '<span class="badge">—</span>'}
              </div>
            </article>
          `).join('') || '<div style="padding:24px;text-align:center;color:var(--muted);">暂无匹配的已收录论文</div>'}
        </div>
      </section>
    `;

    const sInput = document.getElementById('conf-paper-search');
    if (sInput) {
      sInput.addEventListener('input', ev => { query = ev.target.value; renderEdition(); });
    }
    const clr = document.getElementById('conf-clear-filters');
    if (clr) {
      clr.addEventListener('click', () => { query = ''; renderEdition(); });
    }

    body.querySelectorAll('[data-open-conf-paper]').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.openConfPaper);
        window.LokenDrawer.open(papers[idx]);
      });
    });
  }

  async function init() {
    try {
      conf = await fetch(`${ROOT}data/conferences/${encodeURIComponent(confId)}.json`, { credentials: 'same-origin' }).then(r => r.json());
      const hashYear = window.location.hash.match(/^#year-(\d{4})$/)?.[1];
      const byHash = hashYear && (conf.editions || []).find(e => String(e.year) === hashYear);
      activeEdition = (byHash && byHash.edition) || conf.default_edition || conf.editions?.[0]?.edition || '';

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

      root.addEventListener('click', ev => {
        const tab = ev.target.closest('[data-edition-tab]');
        if (tab) { activeEdition = tab.dataset.editionTab; query = ''; renderEdition(); }
      });

      renderEdition();
    } catch (err) {
      root.innerHTML = `<p style="color:var(--danger);">顶级会议数据加载失败：${esc(err && err.message)}</p>`;
    }
  }

  init();
})();
