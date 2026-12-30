(() => {
  'use strict';

  const root = document.getElementById('loken-conference-roadmap');
  if (!root) return;
  const base = window.LokenRoot || '../../';
  const esc = window.LokenEscape;
  const DAY = 86400000;
  const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date());
  const short = day => day.slice(5).replace('-', '.');
  const period = ed => ed.start_date === ed.end_date ? short(ed.start_date) : short(ed.start_date) + '–' + short(ed.end_date);
  const byStart = (a, b) => (a.start_date || '9999').localeCompare(b.start_date || '9999') || a.name.localeCompare(b.name);

  // Project calendar dates, including the final day. UTC arithmetic avoids DST shifts.
  function axis(year) {
    const jan = Date.UTC(year, 0, 1);
    const duration = Date.UTC(year + 1, 0, 1) - jan;
    const at = stamp => (stamp - jan) / duration * 100;
    const ticks = Array.from({ length: 12 }, (_, i) => {
      const start = at(Date.UTC(year, i, 1));
      const end = at(Date.UTC(year, i + 1, 1));
      return `<span style="left:${start}%;width:${end - start}%">${i + 1}</span>`;
    }).join('');
    const marker = today.startsWith(year + '-') ? `<i class="cb-today" style="left:${at(Date.parse(today) + DAY / 2)}%"></i>` : '';
    return {
      grid: `<span class="cb-grid" aria-hidden="true">${ticks}${marker}</span>`,
      position(ed) {
        const left = at(Date.parse(ed.start_date));
        const right = at(Date.parse(ed.end_date) + DAY);
        return `--start:${left}%;--span:${right - left}%;--mid:${(left + right) / 2}%`;
      },
    };
  }

  function link(ed) {
    const label = [ed.edition, ed.location, ed.start_date ? period(ed) : '日期待定', ed.date_note].filter(Boolean).join(' · ');
    return `href="${esc(base + ed.route)}#year-${ed.year}" title="${esc(label)}" aria-label="${esc(label)}"`;
  }

  function mark(ed, scale) {
    return `<span class="cb-window" style="${scale.position(ed)}">
      <span class="cb-range">${esc(period(ed))}${ed.date_note ? '<sup>*</sup>' : ''}</span>
      <span class="cb-bar"></span>
    </span>`;
  }

  function annual(year, rows, next) {
    const scale = axis(year);
    const dated = rows.filter(ed => ed.start_date);
    const pending = rows.filter(ed => !ed.start_date);
    const active = ed => ed.start_date <= today && today <= ed.end_date;
    const state = ed => active(ed) ? '举办中' : ed === next ? '下一场' : '';
    const status = [dated.length && `${dated.length} 届已公布会期`, pending.length && `${pending.length} 届待定`].filter(Boolean);
    if (today.startsWith(year + '-')) status.push('<span class="cb-key">今天</span>');
    return `<div class="md-heading"><h2>Conference Roadmap</h2><span>${status.join(' · ')}</span></div>
      ${dated.length ? `<div class="card cb-calendar">
        <div class="cb-row cb-months"><span class="cb-name">${year} · 月份</span>
          <span class="cb-track">${scale.grid}</span></div>
        ${dated.map(ed => `<a class="cb-row${state(ed) ? ' is-next' : ''}" ${link(ed)}>
          <span class="cb-name">
            <strong>${esc(ed.name)}${state(ed) ? `<small>${state(ed)}</small>` : ''}</strong>
            <span>${esc(ed.location.split(',')[0])}</span>
          </span>
          <span class="cb-track">${scale.grid}${mark(ed, scale)}</span>
        </a>`).join('')}
      </div>` : ''}
      ${pending.length ? `<div class="cb-pending">
        <h3>日期待定</h3>
        ${pending.map(ed => `<a ${link(ed)}><strong>${esc(ed.edition)}</strong> · ${esc(ed.location)} <span aria-hidden="true">›</span></a>`).join('')}
      </div>` : ''}`;
  }

  function historyGrid(conferences, years, next) {
    const axes = new Map(years.map(year => [year, axis(year)]));
    const count = conferences.reduce((total, c) => total + c.editions.length, 0);
    return `<div class="md-heading"><h2>Conference Roadmap</h2><span>${count} 届 · 按年份对照</span></div>
      <div class="card cb-matrix">
        <table>
          <thead><tr><th scope="col">会议</th>${years.map(y =>
              `<th scope="col"><button type="button" data-year="${y}">${y}</button></th>`).join('')}</tr></thead>
          <tbody>${conferences.map(c => `<tr>
            <th scope="row"><a href="${esc(base + c.route)}">${esc(c.name)}</a></th>
            ${years.map(year => {
              const ed = c.editions.find(e => e.year === year);
              if (!ed) return '<td class="cb-empty">—</td>';
              return `<td><a class="cb-slot${ed === next ? ' is-next' : ''}" data-label="${year}" ${link(ed)}>
                ${ed.start_date ? mark(ed, axes.get(year)) : '待定'}
              </a></td>`;
            }).join('')}
          </tr>`).join('')}</tbody>
        </table>
      </div>`;
  }

  function notes(rows) {
    return rows.filter(ed => ed.date_note).map(ed =>
      `<p class="cb-note">* <a href="${esc(ed.source_url)}" target="_blank" rel="noopener noreferrer">${esc(ed.edition)} ↗</a> · ${esc(ed.date_note)}</p>`
    ).join('');
  }

  function render({ conferences }) {
    const series = conferences.map(c => ({
      ...c, editions: c.editions.map(e => ({ ...e, name: c.name, route: c.route })),
    }));
    const rows = series.flatMap(c => c.editions).sort(byStart);
    const years = [...new Set(rows.map(r => r.year))].sort((a, b) => a - b);
    if (!years.length) throw Error('暂无会期记录');
    const next = rows.find(r => r.end_date && r.end_date >= today);
    const current = Number(today.slice(0, 4));
    const fallback = next?.year ?? years.find(y => y >= current) ?? years.at(-1);
    const options = [...years.map(String), 'all'];
    root.innerHTML = `<header class="page-header">
      <div><h1 class="page-title">Dashboard</h1>
        <p class="page-subtitle">${conferences.length} 个会议系列 · ${years[0]}–${years.at(-1)} · 按举办地日期</p></div>
      <div class="topic-tabs" role="group" aria-label="会议年份">
        ${options.map(y => `<button type="button" class="topic-tab" data-year="${y}">${y === 'all' ? '历届' : y}</button>`).join('')}
      </div></header>
      <section class="md-block" id="cb-content" aria-live="polite"></section>`;
    function show(value) {
      const selected = options.includes(value) ? value : String(fallback);
      root.querySelectorAll('.topic-tab').forEach(btn => btn.setAttribute('aria-pressed', String(btn.dataset.year === selected)));
      const visible = selected === 'all' ? rows : rows.filter(r => r.year === Number(selected));
      root.querySelector('#cb-content').innerHTML = (selected === 'all'
        ? historyGrid(series, years, next)
        : annual(Number(selected), visible, next)) + notes(visible);
    }
    root.onclick = ev => {
      const button = ev.target.closest('button[data-year]');
      if (!button) return;
      const year = button.dataset.year;
      const url = new URL(location.href);
      url.searchParams.set('year', year);
      history.replaceState(null, '', url);
      show(year);
      if (!button.isConnected) root.querySelector('.topic-tab[aria-pressed="true"]').focus();
    };
    show(new URLSearchParams(location.search).get('year'));
  }

  async function load() {
    try {
      const res = await fetch(base + 'data/conferences.json', { credentials: 'same-origin', cache: 'no-cache' });
      if (!res.ok) throw Error('HTTP ' + res.status);
      render(await res.json());
    } catch (error) {
      root.innerHTML = `<p role="alert">暂时无法加载会期（${esc(error.message)}）。<button class="btn btn-sm" type="button">重新加载</button></p>`;
      root.querySelector('button').onclick = load;
    }
  }

  load();
})();
