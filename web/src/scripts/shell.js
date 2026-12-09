(() => {
  'use strict';

  const THEME_KEY = 'arxiv-theme';
  const SIDEBAR_KEY = 'togos-secondary-sidebar-collapsed';
  const NAV_GROUP_PREFIX = 'loken-nav-group:';
  const ROOT = document.documentElement.dataset.siteRoot || './';

  const esc = v => String(v ?? '').replace(/[&<>"']/g, ch => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
  ));
  window.LokenEscape = esc;
  window.LokenRoot = ROOT;

  // ---------- 3-State Theme (light | dark | system) ----------
  const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  const themeLabels = { light: '白天', dark: '夜晚', system: '跟随' };

  function readThemeMode() {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === 'light' || saved === 'dark' || saved === 'system') return saved;
    } catch (_) {}
    return 'system';
  }

  function applyTheme(mode, persist = true) {
    const valid = mode === 'light' || mode === 'dark' || mode === 'system' ? mode : 'system';
    const resolved = valid === 'system' ? (media && media.matches ? 'dark' : 'light') : valid;
    document.documentElement.dataset.themeMode = valid;
    document.documentElement.dataset.theme = resolved;
    if (persist) {
      try { localStorage.setItem(THEME_KEY, valid); } catch (_) {}
    }
    document.querySelectorAll('[data-theme-choice]').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.dataset.themeChoice === valid));
    });
    document.querySelectorAll('[data-theme-cycle]').forEach(btn => {
      const label = btn.querySelector('[data-theme-cycle-label]');
      if (label) label.textContent = themeLabels[valid] || '跟随';
      btn.setAttribute('aria-label', `切换主题，当前：${themeLabels[valid] || '跟随'}`);
    });
  }

  window.LokenTheme = {
    getMode: readThemeMode,
    setMode: mode => applyTheme(mode, true),
    cycle: () => {
      const order = ['system', 'light', 'dark'];
      const next = order[(order.indexOf(readThemeMode()) + 1) % order.length];
      applyTheme(next, true);
      return next;
    },
  };

  applyTheme(readThemeMode(), false);
  if (media) {
    const onSystemChange = () => {
      if (readThemeMode() === 'system') applyTheme('system', false);
    };
    if (media.addEventListener) media.addEventListener('change', onSystemChange);
    else if (media.addListener) media.addListener(onSystemChange);
  }

  document.addEventListener('click', ev => {
    const choice = ev.target.closest('[data-theme-choice]');
    if (choice) {
      applyTheme(choice.dataset.themeChoice, true);
      return;
    }
    if (ev.target.closest('[data-theme-cycle]')) {
      window.LokenTheme.cycle();
    }
  });

  // ---------- Sidebar & Navigation Persistence ----------
  function syncSidebarState() {
    try {
      if (localStorage.getItem(SIDEBAR_KEY) === '1') {
        document.documentElement.classList.add('sidebar-collapsed');
      }
    } catch (_) {}
    document.querySelectorAll('[data-nav-group]').forEach(details => {
      const key = NAV_GROUP_PREFIX + details.dataset.navGroup;
      try {
        const val = localStorage.getItem(key);
        if (val === 'open') details.open = true;
        else if (val === 'closed') details.open = false;
      } catch (_) {}
      details.addEventListener('toggle', () => {
        try { localStorage.setItem(key, details.open ? 'open' : 'closed'); } catch (_) {}
      });
    });
  }

  syncSidebarState();

  document.addEventListener('click', ev => {
    if (ev.target.closest('[data-sidebar-toggle]')) {
      const collapsed = document.documentElement.classList.toggle('sidebar-collapsed');
      try { localStorage.setItem(SIDEBAR_KEY, collapsed ? '1' : '0'); } catch (_) {}
      return;
    }
    if (ev.target.closest('[data-mobile-menu-open]')) {
      document.documentElement.classList.add('mobile-nav-open');
      return;
    }
    if (ev.target.closest('[data-mobile-menu-close]')) {
      document.documentElement.classList.remove('mobile-nav-open');
      return;
    }
    if (document.documentElement.classList.contains('mobile-nav-open')) {
      const sidebar = document.querySelector('.sidebar');
      if (sidebar && !sidebar.contains(ev.target)) {
        document.documentElement.classList.remove('mobile-nav-open');
      }
    }
  });

  // ---------- Slide-Over Summary Reading Drawer ----------
  const summaryCache = new Map();
  let drawerSeq = 0;
  let activeNavHandlers = { prev: null, next: null };

  function ensureDrawerDom() {
    let backdrop = document.getElementById('loken-drawer-backdrop');
    if (backdrop) return {
      backdrop,
      panel: document.getElementById('loken-drawer-panel'),
      body: document.getElementById('loken-drawer-body'),
      meta: document.getElementById('loken-drawer-meta'),
      prevBtn: document.getElementById('loken-drawer-prev'),
      nextBtn: document.getElementById('loken-drawer-next'),
    };
    backdrop = document.createElement('div');
    backdrop.id = 'loken-drawer-backdrop';
    backdrop.className = 'drawer-backdrop';
    backdrop.hidden = true;

    const panel = document.createElement('aside');
    panel.id = 'loken-drawer-panel';
    panel.className = 'drawer-panel';
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-modal', 'true');
    panel.setAttribute('aria-label', '论文要点精读');
    panel.hidden = true;
    panel.innerHTML = `
      <header class="drawer-header">
        <span class="mono" id="loken-drawer-meta" style="font-size:12px;color:var(--muted);">PAPER SUMMARY</span>
        <div class="drawer-nav">
          <button type="button" class="btn btn-sm" id="loken-drawer-prev" title="上一篇 (←)">← 上一篇</button>
          <button type="button" class="btn btn-sm" id="loken-drawer-next" title="下一篇 (→)">下一篇 →</button>
          <button type="button" class="icon-btn" id="loken-drawer-close" aria-label="关闭抽屉">✕</button>
        </div>
      </header>
      <div class="drawer-body" id="loken-drawer-body"></div>
    `;
    document.body.append(backdrop, panel);

    const close = () => {
      backdrop.hidden = true;
      panel.hidden = true;
      document.body.style.overflow = '';
    };
    backdrop.addEventListener('click', close);
    panel.querySelector('#loken-drawer-close').addEventListener('click', close);
    panel.querySelector('#loken-drawer-prev').addEventListener('click', () => {
      if (typeof activeNavHandlers.prev === 'function') activeNavHandlers.prev();
    });
    panel.querySelector('#loken-drawer-next').addEventListener('click', () => {
      if (typeof activeNavHandlers.next === 'function') activeNavHandlers.next();
    });
    document.addEventListener('keydown', ev => {
      if (panel.hidden) return;
      if (ev.key === 'Escape') { close(); ev.preventDefault(); }
      else if (ev.key === 'ArrowLeft' && typeof activeNavHandlers.prev === 'function') {
        activeNavHandlers.prev(); ev.preventDefault();
      } else if (ev.key === 'ArrowRight' && typeof activeNavHandlers.next === 'function') {
        activeNavHandlers.next(); ev.preventDefault();
      }
    });
    return {
      backdrop,
      panel,
      body: panel.querySelector('#loken-drawer-body'),
      meta: panel.querySelector('#loken-drawer-meta'),
      prevBtn: panel.querySelector('#loken-drawer-prev'),
      nextBtn: panel.querySelector('#loken-drawer-next'),
    };
  }

  async function fetchSummaryBucket(bucket) {
    if (!bucket) return null;
    if (summaryCache.has(bucket)) return summaryCache.get(bucket);
    const url = `${ROOT}data/summaries/${encodeURIComponent(bucket)}.json`;
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    summaryCache.set(bucket, data);
    return data;
  }

  window.LokenDrawer = {
    close() {
      const b = document.getElementById('loken-drawer-backdrop');
      const p = document.getElementById('loken-drawer-panel');
      if (b) b.hidden = true;
      if (p) p.hidden = true;
      document.body.style.overflow = '';
    },
    async open(paper, options = {}) {
      const ui = ensureDrawerDom();
      const seq = ++drawerSeq;
      activeNavHandlers = { prev: options.onPrev || null, next: options.onNext || null };
      ui.prevBtn.disabled = !activeNavHandlers.prev;
      ui.nextBtn.disabled = !activeNavHandlers.next;

      ui.meta.textContent = `${paper.display_id || paper.id}${paper.date ? ' · ' + paper.date : ''}`;
      ui.backdrop.hidden = false;
      ui.panel.hidden = false;
      document.body.style.overflow = 'hidden';

      const extLinks = [];
      if (paper.url) extLinks.push(`<a class="btn btn-sm btn-primary" href="${esc(paper.url)}" target="_blank" rel="noopener noreferrer">论文原文 ↗</a>`);
      if (paper.hf_url) extLinks.push(`<a class="btn btn-sm" href="${esc(paper.hf_url)}" target="_blank" rel="noopener noreferrer">HF Daily ↗</a>`);
      if (paper.code_url) extLinks.push(`<a class="btn btn-sm" href="${esc(paper.code_url)}" target="_blank" rel="noopener noreferrer">代码仓库 ↗</a>`);

      const headerHtml = `
        <div class="paper-row-meta" style="margin-bottom:6px;">
          ${paper.venue ? `<span class="badge badge-purple">${esc(paper.venue)}</span>` : ''}
          ${(paper.source === 'hf' || paper.hf) ? '<span class="badge badge-warn">🤗 HF Daily</span>' : ''}
          ${(paper.institutions || []).map(i => `<span class="badge">${esc(i)}</span>`).join('')}
        </div>
        <h2 class="drawer-title">${esc(paper.title)}</h2>
        <div class="drawer-links">${extLinks.join('')}</div>
      `;
      ui.body.innerHTML = `${headerHtml}<p style="color:var(--muted);">正在加载结构化要点…</p>`;

      const renderFallbackBoxes = emptyMsg => {
        const blocks = [];
        if (paper.text) {
          blocks.push(`<div class="drawer-callout"><div class="drawer-callout-label">一句话结论</div><p style="margin:0;font-weight:500;">${esc(paper.text)}</p></div>`);
        }
        if (paper.problem) {
          blocks.push(`<div class="drawer-section"><h3>解决的问题</h3><p>${esc(paper.problem)}</p></div>`);
        }
        if (paper.contribution) {
          blocks.push(`<div class="drawer-section"><h3>主要创新与贡献</h3><p>${esc(paper.contribution)}</p></div>`);
        }
        if (!blocks.length) {
          blocks.push(`<div class="drawer-callout"><div class="drawer-callout-label">状态</div><p style="margin:0;">${esc(emptyMsg)}</p></div>`);
        }
        ui.body.innerHTML = `${headerHtml}${blocks.join('')}`;
      };

      if (!paper.summary_bucket) {
        renderFallbackBoxes('该论文完整结构化摘要尚未生成或暂无公开正文，请点击上方链接查看原文。');
        return;
      }
      try {
        const shard = await fetchSummaryBucket(paper.summary_bucket);
        if (seq !== drawerSeq) return;
        const item = (shard && shard[paper.id]) || null;
        if (!item) {
          renderFallbackBoxes('未在分片索引中检索到该论文的完整摘要正文。');
          return;
        }
        const contribs = (item.contributions || []).map(c => `<li>${esc(c)}</li>`).join('');
        ui.body.innerHTML = `
          ${headerHtml}
          <div class="drawer-callout">
            <div class="drawer-callout-label">一句话结论</div>
            <p style="margin:0;font-weight:500;">${esc(item.one_sentence)}</p>
          </div>
          <div class="drawer-section">
            <h3>解决的问题</h3>
            <p>${esc(item.problem)}</p>
          </div>
          <div class="drawer-section">
            <h3>主要创新与贡献</h3>
            <ul>${contribs}</ul>
          </div>
        `;
      } catch (_) {
        if (seq !== drawerSeq) return;
        ui.body.innerHTML = `${headerHtml}<p style="color:var(--danger);">摘要分片加载失败，请重试或直接访问原文。</p>`;
      }
    },
  };
})();
