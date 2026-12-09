(() => {
  'use strict';

  const root = document.getElementById('loken-milestone-root');
  if (!root) return;

  const esc = window.LokenEscape || (v => String(v));
  const ROOT = window.LokenRoot || '../';
  const slug = root.dataset.slug;
  const mode = root.dataset.mode === 'notes' ? 'notes' : 'overview';

  let family = null;
  let activeGroup = 'all';
  let baselineSlug = '';
  let diffOnly = false;
  let selectedRelease = '';

  function renderOverview() {
    const releases = family.releases || [];
    const groups = family.comparison_groups || [];
    const shown = activeGroup === 'all' ? releases : releases.filter(r => r.comparison_group === activeGroup);
    if (!baselineSlug || !shown.some(r => r.slug === baselineSlug)) {
      const grpObj = groups.find(g => g.slug === activeGroup);
      baselineSlug = (grpObj && grpObj.baseline_release) || (shown[0] && shown[0].slug) || '';
    }
    const baseline = shown.find(r => r.slug === baselineSlug) || shown[0];
    const focusRel = releases.find(r => r.slug === selectedRelease) || releases.at(-1);

    const timelineHtml = releases.map(r => `
      <button type="button" class="timeline-node${focusRel && r.slug === focusRel.slug ? ' is-active' : ''}" data-select-rel="${esc(r.slug)}">
        <div class="mono" style="font-size:11px;color:var(--muted-2);">${esc(r.release_date)}</div>
        <div style="font-weight:600;margin:4px 0;font-size:13.5px;">${esc(r.name)}</div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;">
          <span class="badge">${esc(r.status_label)}</span>
          ${r.deep_reading_ready ? '<span class="badge badge-ok">精读就绪</span>' : ''}
        </div>
      </button>
    `).join('');

    const headers = family.field_headers || [];
    const stripHtml = s => String(s || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    const matrixRows = headers.map(h => {
      const baseVal = stripHtml((baseline && baseline.fields_html && baseline.fields_html[h]) || '');
      const cells = shown.map(r => {
        const html = (r.fields_html && r.fields_html[h]) || '<p>/</p>';
        const val = stripHtml(html);
        const isDiff = diffOnly && baseline && r.slug !== baseline.slug && val !== baseVal;
        return `<td class="${isDiff ? 'is-diff' : ''}">${html}</td>`;
      }).join('');
      return `<tr><th>${esc(h)}</th>${cells}</tr>`;
    }).join('');

    root.className = '';
    root.innerHTML = `
      <header class="page-header">
        <div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;">
          <h1 class="page-title">${esc(family.name)}</h1>
          ${(family.organization || family.topic) ? `<span class="badge">${esc(family.organization || family.topic)}</span>` : ''}
        </div>
        ${family.summary ? `<p class="page-subtitle" style="flex-basis:100%;margin-top:2px;">${esc(family.summary)}</p>` : ''}
        <div style="display:flex;gap:8px;">
          <a class="btn btn-primary" href="${ROOT}milestone-models/${esc(family.slug)}-notes.html">完整文章精读 (${family.ready_notes_count}) →</a>
        </div>
      </header>

      <div class="timeline-rail" role="list" aria-label="版本时间线">${timelineHtml}</div>

      ${focusRel ? `
        <section class="card" style="margin-bottom:20px;" id="milestone-${esc(focusRel.slug)}">
          <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:start;gap:12px;">
            <div>
              <span class="mono" style="font-size:11px;color:var(--muted-2);">${esc(focusRel.release_date)} · ${esc(focusRel.status_label)}</span>
              <h2 style="margin:4px 0 6px;font-family:var(--font-display);font-size:19px;">${esc(focusRel.name)}</h2>
              <p style="margin:0;color:var(--muted);font-size:13.5px;">${esc(focusRel.summary)}</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              ${focusRel.deep_reading_ready ? `<a class="btn btn-sm btn-primary" href="${ROOT}milestone-models/${esc(family.slug)}-notes.html#milestone-${esc(focusRel.slug)}">阅读本章精读 ↗</a>` : ''}
              ${(focusRel.sources || focusRel.links || []).map(l => `<a class="btn btn-sm" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.label || l.type || '出处')} ↗</a>`).join('')}
            </div>
          </div>
        </section>
      ` : ''}

      <section>
        <div class="results-bar" style="flex-wrap:wrap;">
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
            <h2 style="font-family:var(--font-display);font-size:16px;margin:0 8px 0 0;">架构演进对比矩阵</h2>
            ${groups.length > 1 ? `<button type="button" class="topic-tab" data-cmp-group="all" aria-pressed="${activeGroup === 'all'}">全部版本</button>` + groups.map(g => `<button type="button" class="topic-tab" data-cmp-group="${esc(g.slug)}" aria-pressed="${activeGroup === g.slug}">${esc(g.name)}</button>`).join('') : ''}
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <label style="font-size:12px;color:var(--muted);">基线对比：
              <select id="ms-baseline-select" class="select">
                ${shown.map(r => `<option value="${esc(r.slug)}" ${r.slug === baselineSlug ? 'selected' : ''}>${esc(r.name)}</option>`).join('')}
              </select>
            </label>
            <button type="button" class="btn btn-sm${diffOnly ? ' btn-primary' : ''}" id="ms-diff-toggle" aria-pressed="${diffOnly}">高亮差异</button>
          </div>
        </div>
        <div class="matrix-scroll">
          <table class="matrix-table">
            <thead>
              <tr>
                <th>技术维度</th>
                ${shown.map(r => `<th><div>${esc(r.name)}</div><div class="mono" style="font-size:10.5px;color:var(--muted-2);font-weight:400;">${esc(r.release_date)}</div></th>`).join('')}
              </tr>
            </thead>
            <tbody>${matrixRows}</tbody>
          </table>
        </div>
      </section>
    `;

    root.querySelectorAll('[data-select-rel]').forEach(btn => {
      btn.addEventListener('click', () => { selectedRelease = btn.dataset.selectRel; renderOverview(); });
    });
    root.querySelectorAll('[data-cmp-group]').forEach(btn => {
      btn.addEventListener('click', () => { activeGroup = btn.dataset.cmpGroup; renderOverview(); });
    });
    const baseSel = document.getElementById('ms-baseline-select');
    if (baseSel) baseSel.addEventListener('change', ev => { baselineSlug = ev.target.value; renderOverview(); });
    const diffBtn = document.getElementById('ms-diff-toggle');
    if (diffBtn) diffBtn.addEventListener('click', () => { diffOnly = !diffOnly; renderOverview(); });
  }

  function renderNotes() {
    const readyReleases = (family.releases || []).filter(r => r.deep_reading_ready);
    root.className = '';
    root.innerHTML = `
      <header class="page-header">
        <div>
          <h1 class="page-title">${esc(family.name)} · 文章精读</h1>
        </div>
        <div>
          <a class="btn" href="${ROOT}milestone-models/${esc(family.slug)}.html">← 返回系列对比矩阵</a>
        </div>
      </header>

      <div class="periodical-body-grid">
        <div class="prose" id="ms-notes-body" style="max-width:78ch;">
          ${readyReleases.map(r => `
            <article id="milestone-${esc(r.slug)}" class="periodical-section">
              <div style="margin-bottom:10px;">
                <span class="mono" style="font-size:11.5px;color:var(--muted-2);">${esc(r.release_date)} · ${esc(r.status_label)}</span>
              </div>
              ${r.article_html}
            </article>
          `).join('') || '<div class="card"><p style="margin:0;color:var(--muted);">当前系列尚未同步可用的深度精读文章。</p></div>'}
        </div>
        <nav class="periodical-toc" aria-label="版本章节导航">
          <span class="mono" style="font-size:10.5px;color:var(--muted-2);padding:2px 8px;">版本目录</span>
          ${readyReleases.map(r => `<a href="#milestone-${esc(r.slug)}">${esc(r.name)}</a>`).join('')}
        </nav>
      </div>
    `;

    const hash = window.location.hash.slice(1);
    if (hash) {
      const target = document.getElementById(hash);
      if (target) target.scrollIntoView({ block: 'start' });
    }
  }

  async function init() {
    try {
      family = await fetch(`${ROOT}data/milestones/${encodeURIComponent(slug)}.json`, { credentials: 'same-origin' }).then(r => r.json());
      if (mode === 'notes') renderNotes();
      else renderOverview();
    } catch (err) {
      root.innerHTML = `<p style="color:var(--danger);">模型精读数据加载失败：${esc(err && err.message)}</p>`;
    }
  }

  init();
})();
