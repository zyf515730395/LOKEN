(() => {
  'use strict';

  const THEME_KEY = 'arxiv-theme';
  const SIDEBAR_KEY = 'togos-secondary-sidebar-collapsed';
  const REDUCE_TRANSPARENCY_KEY = 'loken-reduce-transparency';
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

  // ---------- Reduce Transparency Accessibility Mode ----------
  const reduceMedia = window.matchMedia ? window.matchMedia('(prefers-reduced-transparency: reduce)') : null;

  function readReduceTransparency() {
    try {
      const saved = localStorage.getItem(REDUCE_TRANSPARENCY_KEY);
      if (saved === '1') return true;
      if (saved === '0') return false;
    } catch (_) {}
    return Boolean(reduceMedia && reduceMedia.matches);
  }

  function applyReduceTransparency(enabled, persist = true) {
    const active = Boolean(enabled);
    document.documentElement.dataset.reduceTransparency = String(active);
    if (persist) {
      try { localStorage.setItem(REDUCE_TRANSPARENCY_KEY, active ? '1' : '0'); } catch (_) {}
    }
    document.querySelectorAll('[data-reduce-transparency-toggle]').forEach(btn => {
      btn.setAttribute('aria-pressed', String(active));
      btn.textContent = active ? '玻璃恢复' : '实心降级';
    });
  }

  applyReduceTransparency(readReduceTransparency(), false);
  if (reduceMedia) {
    const onReduceChange = () => {
      try {
        const saved = localStorage.getItem(REDUCE_TRANSPARENCY_KEY);
        if (saved === '1' || saved === '0') return;
      } catch (_) {}
      applyReduceTransparency(reduceMedia.matches, false);
    };
    if (reduceMedia.addEventListener) reduceMedia.addEventListener('change', onReduceChange);
    else if (reduceMedia.addListener) reduceMedia.addListener(onReduceChange);
  }

  document.addEventListener('click', ev => {
    const choice = ev.target.closest('[data-theme-choice]');
    if (choice) {
      applyTheme(choice.dataset.themeChoice, true);
      return;
    }
    if (ev.target.closest('[data-reduce-transparency-toggle]')) {
      const current = document.documentElement.dataset.reduceTransparency === 'true';
      applyReduceTransparency(!current, true);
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

  // ---------- Hugging Face Link & Summary Rendering Helpers ----------
  const HF_URL_RE = /^https:\/\/huggingface\.co\/papers\/[A-Za-z0-9][A-Za-z0-9._-]{0,199}$/;

  function resolveHfUrl(paper) {
    if (!paper) return '';
    if (paper.hf_url && HF_URL_RE.test(paper.hf_url)) return paper.hf_url;
    if (paper.hf || paper.source === 'hf') {
      if (paper.url && HF_URL_RE.test(paper.url)) return paper.url;
      const pid = String(paper.id || '');
      if (/^\d{4}\.\d{4,5}(?:v\d+)?$/.test(pid)) {
        return `https://huggingface.co/papers/${pid.replace(/v\d+$/, '')}`;
      }
      const disp = String(paper.display_id || '');
      if (/^\d{4}\.\d{4,5}(?:v\d+)?$/.test(disp)) {
        return `https://huggingface.co/papers/${disp.replace(/v\d+$/, '')}`;
      }
    }
    return '';
  }

  function renderHfEmoji(paper) {
    if (!paper || (!paper.hf_url && !paper.hf && paper.source !== 'hf')) return '';
    const url = resolveHfUrl(paper);
    if (url) {
      return ` <a class="hf-daily-link" href="${esc(url)}" title="在 Hugging Face 查看" aria-label="Hugging Face Daily Papers" target="_blank" rel="noopener noreferrer">🤗</a>`;
    }
    return ' <span class="hf-daily-link" title="Hugging Face Daily Papers">🤗</span>';
  }

  window.LokenHfUrl = resolveHfUrl;
  window.LokenHfEmoji = renderHfEmoji;

  const summaryCache = new Map();
  let drawerSeq = 0;
  let activeNavHandlers = { prev: null, next: null };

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

  function getCachedSummaryItem(paper) {
    if (!paper || !paper.summary_bucket || !summaryCache.has(paper.summary_bucket)) return undefined;
    const shard = summaryCache.get(paper.summary_bucket);
    return (shard && shard[paper.id]) || null;
  }

  async function fetchSummaryItem(paper) {
    if (!paper || !paper.summary_bucket) return null;
    const shard = await fetchSummaryBucket(paper.summary_bucket);
    return (shard && shard[paper.id]) || null;
  }

  function renderSummaryBlocks(paper, item, emptyMsg = '该论文完整结构化摘要尚未生成或暂无公开正文，请点击标题查看原文。') {
    if (item) {
      const contribs = (item.contributions || []).map((c, idx) => `
        <li class="contrib-item">
          <span class="contrib-num">${String(idx + 1).padStart(2, '0')}</span>
          <span>${esc(c)}</span>
        </li>
      `).join('');
      return `
        <div class="summary-callout">
          <div class="summary-label">一句话结论</div>
          <p>${esc(item.one_sentence)}</p>
        </div>
        <div class="summary-block">
          <h4>解决的问题</h4>
          <p>${esc(item.problem)}</p>
        </div>
        <div class="summary-block">
          <h4>核心创新点</h4>
          <ol class="contrib-list">${contribs}</ol>
        </div>
      `;
    }
    const blocks = [];
    if (paper.text) {
      blocks.push(`<div class="summary-callout"><div class="summary-label">一句话结论</div><p>${esc(paper.text)}</p></div>`);
    }
    if (paper.problem) {
      blocks.push(`<div class="summary-block"><h4>解决的问题</h4><p>${esc(paper.problem)}</p></div>`);
    }
    if (paper.contribution) {
      blocks.push(`<div class="summary-block"><h4>核心创新点</h4><p>${esc(paper.contribution)}</p></div>`);
    }
    if (!blocks.length) {
      blocks.push(`<div class="summary-callout"><div class="summary-label">状态</div><p>${esc(emptyMsg)}</p></div>`);
    }
    return blocks.join('');
  }

  window.LokenSummary = {
    getCached: getCachedSummaryItem,
    fetch: fetchSummaryItem,
    renderBlocksHtml: renderSummaryBlocks,
  };

  // ---------- Centered Summary Reader Modal (for inline citations) ----------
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
        <span class="mono" id="loken-drawer-meta" style="font-size:12px;color:var(--accent);">PAPER SUMMARY</span>
        <div class="drawer-nav">
          <button type="button" class="btn btn-sm" id="loken-drawer-prev" title="上一篇 (←)">← 上一篇</button>
          <button type="button" class="btn btn-sm" id="loken-drawer-next" title="下一篇 (→)">下一篇 →</button>
          <button type="button" class="icon-btn" id="loken-drawer-close" aria-label="关闭">✕</button>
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

      const hfUrl = resolveHfUrl(paper);
      const hfBadge = (paper.source === 'hf' || paper.hf || hfUrl)
        ? (hfUrl
            ? `<a class="badge badge-warn badge-link" href="${esc(hfUrl)}" target="_blank" rel="noopener noreferrer" title="在 Hugging Face 查看">🤗 HF Daily ↗</a>`
            : '<span class="badge badge-warn">🤗 HF Daily</span>')
        : '';

      const codeLinks = paper.code_url
        ? `<div class="drawer-links"><a class="btn btn-sm" href="${esc(paper.code_url)}" target="_blank" rel="noopener noreferrer">代码仓库 ↗</a></div>`
        : '';

      const titleHtml = paper.url
        ? `<a href="${esc(paper.url)}" target="_blank" rel="noopener noreferrer">${esc(paper.title)}</a>`
        : esc(paper.title);

      const headerHtml = `
        <div class="paper-row-meta" style="margin-bottom:6px;">
          ${paper.venue ? `<span class="badge badge-purple">${esc(paper.venue)}</span>` : ''}
          ${hfBadge}
          ${(paper.institutions || []).map(i => `<span class="badge">${esc(i)}</span>`).join('')}
        </div>
        <h2 class="drawer-title">${titleHtml}</h2>
        ${codeLinks}
      `;
      ui.body.innerHTML = `${headerHtml}<p style="color:var(--muted);">正在加载结构化要点…</p>`;

      if (!paper.summary_bucket) {
        ui.body.innerHTML = `${headerHtml}${renderSummaryBlocks(paper, null)}`;
        return;
      }
      try {
        const item = await fetchSummaryItem(paper);
        if (seq !== drawerSeq) return;
        ui.body.innerHTML = `${headerHtml}${renderSummaryBlocks(paper, item, '未在分片索引中检索到该论文的完整摘要正文，请点击标题查看原文。')}`;
      } catch (_) {
        if (seq !== drawerSeq) return;
        ui.body.innerHTML = `${headerHtml}<p style="color:var(--danger);">摘要分片加载失败，请重试或点击标题访问原文。</p>`;
      }
    },
  };
})();
