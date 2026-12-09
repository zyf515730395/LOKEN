(() => {
  'use strict';

  const root = document.getElementById('loken-paradigms-root');
  if (!root) return;

  const esc = window.LokenEscape || (v => String(v));
  const ROOT = window.LokenRoot || '../';
  const STORAGE_KEY = 'loken.paradigms.follow.v1';
  const CHOICES = new Set(['follow', 'watch', 'skip']);

  let data = null;
  let routesMap = new Map();
  let saved = {};
  let activeTopic = '';
  let relatedRoute = '';
  let clueLimit = 12;

  function feedback(msg) {
    const el = document.getElementById('paradigm-feedback');
    if (el) el.textContent = msg;
  }

  function cleanSaved(val) {
    if (!val || typeof val !== 'object' || Array.isArray(val)) throw new Error('format');
    return Object.fromEntries(
      Object.entries(val).filter(([id, s]) => /^[a-f0-9]{20}$/.test(id) && CHOICES.has(s))
    );
  }

  try {
    saved = cleanSaved(JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}'));
  } catch (_) {
    saved = {};
  }

  function persist() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
      feedback('调研安排已保存在当前浏览器。');
    } catch (_) {
      feedback('浏览器未允许保存，请点击“导出备份”。');
    }
  }

  function renderTriageButtons(id) {
    const val = saved[id] || '';
    const opts = [
      ['', '未筛选'],
      ['follow', '准备调研'],
      ['watch', '继续观察'],
      ['skip', '暂不跟进'],
    ];
    return `<div class="segmented" role="group" aria-label="调研安排">${opts.map(([k, lbl]) => `<button type="button" data-triage-id="${esc(id)}" data-triage-val="${k}" aria-pressed="${val === k}">${lbl}</button>`).join('')}</div>`;
  }

  function matchesCommon(item, text) {
    const dim = document.getElementById('paradigm-dimension').value;
    const arr = document.getElementById('paradigm-follow-filter').value;
    const q = document.getElementById('paradigm-query').value.trim().toLowerCase();
    return item.topic === activeTopic
      && (!dim || item.dimension === dim)
      && (!q || text.toLowerCase().includes(q))
      && (arr === 'all' || (saved[item.id] || '') === arr);
  }

  function renderRefs(ids) {
    const papers = data.papers || {};
    const valid = (ids || []).filter(id => papers[id]);
    if (!valid.length) return '';
    return `<div class="trend-refs">${valid.map(id => {
      const p = papers[id];
      return `<button type="button" class="citation-chip" data-open-paradigm-paper="${esc(id)}" title="${esc(p.title)}"><span class="mono">${esc(p.display_id || id)}</span><span>${esc(p.title.slice(0, 44))}${p.title.length > 44 ? '…' : ''}</span></button>`;
    }).join('')}</div>`;
  }

  function updateView() {
    const status = document.getElementById('paradigm-status').value;
    const topicRoutes = (data.routes || []).filter(r => r.topic === activeTopic);
    const papers = data.papers || {};

    document.querySelectorAll('[data-topic-pill]').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.dataset.topicPill === activeTopic));
    });

    // Metro-line roadmap cards grouped by dimension
    const roadmaps = (data.roadmaps && data.roadmaps[activeTopic]) || [];
    const metroHeading = document.getElementById('paradigm-metro-heading');
    const metroBox = document.getElementById('paradigm-metro');
    if (roadmaps.length) {
      if (metroHeading) metroHeading.hidden = false;
      metroBox.hidden = false;
      metroBox.innerHTML = roadmaps.map(stage => `
        <div class="metro-card" id="roadmap-${esc(activeTopic)}">
          <div class="mono" style="font-size:10.5px;color:var(--muted-2);">${esc(stage.period || stage.dimension || 'STAGE')}</div>
          <h3 style="margin:4px 0 6px;font-size:14px;">${esc(stage.title || stage.name)}</h3>
          <p style="margin:0;font-size:12.5px;color:var(--muted);">${esc(stage.summary || stage.description || '')}</p>
        </div>
      `).join('');
    } else {
      if (metroHeading) metroHeading.hidden = true;
      metroBox.hidden = true;
      metroBox.innerHTML = '';
    }

    // Route matrix
    const visibleRoutes = topicRoutes.filter(r => {
      const text = [
        r.name, r.mechanism, r.previous, r.limitations,
        ...(r.sources || []).map(s => s.title || ''),
        ...(r.events || []).flatMap(ev => (ev.paper_ids || []).map(pid => papers[pid]?.title || '')),
      ].join(' ');
      return matchesCommon(r, text) && (!status || r.status === status || r.activity === status);
    });

    document.getElementById('paradigm-route-count').textContent = `${visibleRoutes.length} 条路线`;
    document.getElementById('paradigm-routes').innerHTML = visibleRoutes.length
      ? visibleRoutes.map(r => `
          <article class="route-card" id="route-${esc(r.id)}">
            <div class="route-row">
              <div>
                <div class="paper-row-meta" style="margin-bottom:5px;">
                  ${r.dimension ? `<span class="badge">${esc(r.dimension)}</span>` : ''}
                  ${r.baseline ? '<span class="badge badge-info">主流基线</span>' : '<span class="badge badge-purple">新范式观察</span>'}
                  ${r.activity ? `<span class="badge">${esc(r.activity)}</span>` : ''}
                </div>
                <h3 style="margin:0 0 4px;font-size:15px;">${esc(r.name)}</h3>
                <p style="margin:0;font-size:13px;color:var(--muted);">${esc(r.mechanism || '')}</p>
              </div>
              <div style="display:flex;flex-direction:column;align-items:flex-end;gap:8px;">
                ${renderTriageButtons(r.id)}
                ${(r.associations || []).length ? `<button type="button" class="btn btn-sm" data-related-route="${esc(r.id)}">关联历史线索 (${r.associations.length})</button>` : ''}
              </div>
            </div>
            <details class="route-details">
              <summary style="padding:10px 0;cursor:pointer;font-weight:500;">演进对比、代表论文与局限边界</summary>
              <div style="padding-bottom:8px;display:flex;flex-direction:column;gap:8px;">
                ${r.previous ? `<div><strong>与既有范式差异：</strong>${esc(r.previous)}</div>` : ''}
                ${r.limitations ? `<div><strong>当前边界与局限：</strong>${esc(r.limitations)}</div>` : ''}
                ${(r.events || []).map(ev => `<div><span class="mono" style="font-size:11px;color:var(--muted-2);">${esc(ev.week || '')}</span> ${esc(ev.note || '')} ${renderRefs(ev.paper_ids)}</div>`).join('')}
              </div>
            </details>
          </article>
        `).join('')
      : '<div class="card"><p style="margin:0;color:var(--muted);">当前筛选下没有匹配的路线。</p></div>';

    // Historical clues
    const cluesFiltered = (data.clues || []).filter(c => {
      const text = [c.claim, c.reasoning, c.limitations, ...(c.paper_ids || []).map(id => papers[id]?.title || '')].join(' ');
      return (!relatedRoute || (c.matches || []).includes(relatedRoute))
        && (!status || status === 'clue')
        && matchesCommon(c, text);
    });

    document.getElementById('paradigm-clue-count').textContent = `${cluesFiltered.length} 条`;
    const relBanner = document.getElementById('paradigm-related-banner');
    relBanner.hidden = !relatedRoute;
    if (relatedRoute) {
      relBanner.textContent = `当前已关联路线：${routesMap.get(relatedRoute)?.name || relatedRoute}（点击“重置筛选”恢复全部线索）`;
      document.getElementById('paradigm-clues').open = true;
    }

    document.getElementById('paradigm-clues-list').innerHTML = cluesFiltered.length
      ? cluesFiltered.slice(0, clueLimit).map(c => `
          <article class="trend-card" id="clue-${esc(c.id)}">
            <div style="display:flex;justify-content:space-between;align-items:start;gap:12px;flex-wrap:wrap;margin-bottom:6px;">
              <span class="mono" style="font-size:11px;color:var(--muted-2);">${esc(c.week)} 所在周 · 历史线索</span>
              ${renderTriageButtons(c.id)}
            </div>
            <h3>${esc(c.claim)}</h3>
            <p style="margin:0 0 6px;font-size:13px;color:var(--ink-2);">${esc(c.reasoning)}</p>
            <p style="margin:0;font-size:12.5px;color:var(--muted);"><strong>边界：</strong>${esc(c.limitations)}</p>
            ${renderRefs(c.paper_ids)}
          </article>
        `).join('')
      : '<p style="color:var(--muted);font-size:13px;">当前主题没有符合条件的周报线索。</p>';

    document.getElementById('paradigm-more-clues').hidden = clueLimit >= cluesFiltered.length;
  }

  function applyHash(scroll = false) {
    let raw = window.location.hash.slice(1);
    if (!raw) return;
    try { raw = decodeURIComponent(raw); } catch (_) {}

    const topics = data.topics || [];
    let chosen = topics.find(t => ['topic-', 'roadmap-', 'directions-', 'clues-'].some(p => raw === p + t.id))?.id;
    const route = raw.startsWith('route-') ? routesMap.get(raw.slice(6)) : null;
    const clue = raw.startsWith('clue-') ? (data.clues || []).find(c => c.id === raw.slice(5)) : null;
    chosen = chosen || route?.topic || clue?.topic;
    if (chosen) {
      activeTopic = chosen;
      relatedRoute = '';
      if (clue) {
        clueLimit = (data.clues || []).length;
        document.getElementById('paradigm-clues').open = true;
      }
    }
    if (raw === 'paradigm-clues' || raw.startsWith('clues-')) {
      document.getElementById('paradigm-clues').open = true;
    }
    updateView();
    if (scroll) {
      const targetId = raw.startsWith('clues-') ? 'paradigm-clues' : raw;
      const el = document.getElementById(targetId);
      if (el) el.scrollIntoView({ block: 'start' });
    }
  }

  function renderScaffold() {
    const topics = data.topics || [];
    const dims = [...new Set((data.routes || []).map(r => r.dimension).filter(Boolean))];
    root.className = '';
    root.innerHTML = `
      <header class="page-header">
        <div>
          <h1 class="page-title">范式演进</h1>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <button type="button" class="btn btn-sm" id="paradigm-export-btn">导出安排</button>
          <label class="btn btn-sm" style="cursor:pointer;">导入备份<input id="paradigm-import-input" type="file" accept="application/json" hidden></label>
        </div>
      </header>

      <div id="paradigm-feedback" style="font-size:12px;color:var(--muted);margin-bottom:10px;"></div>

      <section class="filter-dock">
        <div class="topic-tabs">
          ${topics.map(t => `<button type="button" class="topic-tab" data-topic-pill="${esc(t.id)}" aria-pressed="${t.id === activeTopic}">${esc(t.name)}</button>`).join('')}
        </div>
        <div class="filter-controls">
          <div class="search-input-wrap">
            <span class="search-input-icon">⌕</span>
            <input id="paradigm-query" class="input" type="search" placeholder="筛选路线名称、机制或支撑论文…">
          </div>
          <select id="paradigm-dimension" class="select" aria-label="维度筛选">
            <option value="">全部维度</option>
            ${dims.map(d => `<option value="${esc(d)}">${esc(d)}</option>`).join('')}
          </select>
          <select id="paradigm-status" class="select" aria-label="阶段筛选">
            <option value="">全部状态</option>
            <option value="mainstream">主流基线</option>
            <option value="active">活跃演进</option>
            <option value="clue">历史线索</option>
          </select>
          <select id="paradigm-follow-filter" class="select" aria-label="调研筛选">
            <option value="all">全部安排</option>
            <option value="follow">准备调研</option>
            <option value="watch">继续观察</option>
            <option value="skip">暂不跟进</option>
            <option value="">仅未筛选</option>
          </select>
          <button type="button" class="btn btn-sm" id="paradigm-reset-btn">重置筛选</button>
        </div>
      </section>

      <h2 id="paradigm-metro-heading" style="font-family:var(--font-display);font-size:16px;margin:16px 0 10px;">演进轨道</h2>
      <div id="paradigm-metro" class="metro-tracks"></div>

      <div class="results-bar">
        <h2 id="directions-heading" style="font-family:var(--font-display);font-size:16px;margin:0;">路线矩阵</h2>
        <span id="paradigm-route-count" class="mono"></span>
      </div>
      <div id="paradigm-routes"></div>

      <details id="paradigm-clues" class="conf-strip" style="margin-top:20px;">
        <summary>
          <span>周报历史线索</span>
          <span id="paradigm-clue-count" class="mono"></span>
        </summary>
        <div style="padding:12px 14px;border-top:1px solid var(--line);">
          <div id="paradigm-related-banner" class="card" style="margin-bottom:10px;border-color:var(--info);" hidden></div>
          <div id="paradigm-clues-list"></div>
          <button type="button" class="btn btn-sm" id="paradigm-more-clues" style="margin-top:8px;">展开更多线索</button>
        </div>
      </details>
    `;

    root.addEventListener('click', ev => {
      const tp = ev.target.closest('[data-topic-pill]');
      if (tp) { activeTopic = tp.dataset.topicPill; relatedRoute = ''; clueLimit = 12; updateView(); return; }

      const trBtn = ev.target.closest('[data-triage-id]');
      if (trBtn) {
        const id = trBtn.dataset.triageId;
        const val = trBtn.dataset.triageVal;
        if (CHOICES.has(val)) saved[id] = val; else delete saved[id];
        persist();
        updateView();
        return;
      }

      const relBtn = ev.target.closest('[data-related-route]');
      if (relBtn) {
        relatedRoute = relBtn.dataset.relatedRoute;
        clueLimit = 12;
        updateView();
        document.getElementById('paradigm-clues').scrollIntoView({ behavior: 'smooth', block: 'start' });
        return;
      }

      const pBtn = ev.target.closest('[data-open-paradigm-paper]');
      if (pBtn) {
        const pid = pBtn.dataset.openParadigmPaper;
        const p = (data.papers || {})[pid];
        if (p) window.LokenDrawer.open({ ...p, id: pid });
      }
    });

    ['paradigm-query', 'paradigm-dimension', 'paradigm-status', 'paradigm-follow-filter'].forEach(id => {
      document.getElementById(id).addEventListener('input', () => { relatedRoute = ''; clueLimit = 12; updateView(); });
    });

    document.getElementById('paradigm-reset-btn').addEventListener('click', () => {
      document.getElementById('paradigm-query').value = '';
      document.getElementById('paradigm-dimension').value = '';
      document.getElementById('paradigm-status').value = '';
      document.getElementById('paradigm-follow-filter').value = 'all';
      relatedRoute = '';
      clueLimit = 12;
      updateView();
    });

    document.getElementById('paradigm-more-clues').addEventListener('click', () => {
      clueLimit += 12;
      updateView();
    });

    document.getElementById('paradigm-export-btn').addEventListener('click', () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify({ schema_version: 1, choices: saved }, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = 'loken-paradigm-follow-up.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      feedback('已导出调研安排 JSON。');
    });

    document.getElementById('paradigm-import-input').addEventListener('change', async ev => {
      const file = ev.target.files[0];
      if (!file) return;
      try {
        if (file.size > 1024 * 1024) throw new Error('size');
        const parsed = JSON.parse(await file.text());
        if (parsed.schema_version !== 1) throw new Error('version');
        saved = { ...saved, ...cleanSaved(parsed.choices) };
        persist();
        updateView();
      } catch (_) {
        feedback('无法导入，请选择本页导出的合法 JSON 文件（不超过 1 MB）。');
      }
      ev.target.value = '';
    });

    window.addEventListener('hashchange', () => applyHash(true));
  }

  async function init() {
    try {
      data = await fetch(`${ROOT}data/paradigms.json`, { credentials: 'same-origin' }).then(r => r.json());
      routesMap = new Map((data.routes || []).map(r => [r.id, r]));
      activeTopic = (data.topics && data.topics[0] && data.topics[0].id) || '';
      renderScaffold();
      applyHash(true);
      updateView();
    } catch (err) {
      root.innerHTML = `<p style="color:var(--danger);">范式数据加载失败：${esc(err && err.message)}</p>`;
    }
  }

  init();
})();
