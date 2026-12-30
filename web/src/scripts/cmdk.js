(() => {
  'use strict';

  const esc = window.LokenEscape || (v => String(v));
  const ROOT = window.LokenRoot || './';

  let indexPromise = null;
  let activeIndex = 0;
  let currentResults = [];

  async function loadSearchData() {
    if (!indexPromise) {
      indexPromise = Promise.all([
        fetch(`${ROOT}search-index.json`, { credentials: 'same-origin' }).then(r => r.json()),
        fetch(`${ROOT}data/site-meta.json`, { credentials: 'same-origin' }).then(r => r.json()).catch(() => ({})),
        fetch(`${ROOT}data/milestones-index.json`, { credentials: 'same-origin' }).then(r => r.json()).catch(() => ({})),
      ]).then(([searchData, meta, models]) => {
        const docs = Array.isArray(searchData.documents) ? searchData.documents : [];
        return {
          docs: [...docs.filter(d => d.kind === 'model'), ...docs.filter(d => d.kind !== 'model')],
          options: new Map((models.families || []).map(f => ['model:' + f.slug, f.options])),
          meta,
        };
      });
    }
    return indexPromise;
  }

  function buildStaticCommands(meta) {
    const cmds = [
      { type: 'nav', title: 'All Papers', subtitle: '论文归档与筛选', url: `${ROOT}index.html`, badge: '导航' },
      { type: 'nav', title: '行业动态', subtitle: 'AIGC 与影像竞品日报', url: `${ROOT}reports/industry.html`, badge: '期刊' },
      { type: 'nav', title: 'AI Daily', subtitle: 'AI 日报 · AI HOT', url: `${ROOT}reports/ai-daily.html`, badge: '期刊' },
      { type: 'nav', title: '论文周报', subtitle: '每周论文趋势', url: `${ROOT}reports/weekly.html`, badge: '期刊' },
      { type: 'nav', title: 'Dashboard · Models', subtitle: '模型看板 · Trending · Release Roadmap', url: `${ROOT}milestone-models/index.html`, badge: '模型' },
      { type: 'nav', title: 'Dashboard · Conferences', subtitle: '会议看板 · 会期时间轴 · Conference Roadmap', url: `${ROOT}reports/conferences/index.html`, badge: '会议' },
      { type: 'theme', mode: 'light', title: '切换主题：白天模式', subtitle: 'Overcast Daylight Noir', badge: '主题' },
      { type: 'theme', mode: 'dark', title: '切换主题：夜晚模式', subtitle: 'Neon Noir Dark', badge: '主题' },
      { type: 'theme', mode: 'system', title: '切换主题：跟随系统', subtitle: '自动适配操作系统外观', badge: '主题' },
    ];
    for (const c of meta.conferences || []) {
      cmds.push({
        type: 'nav',
        title: `${c.name} · Conferences`,
        subtitle: `${(c.editions || []).length} 届会期、录用与奖项`,
        url: `${ROOT}${c.route}`,
        badge: '会议',
      });
    }
    return cmds;
  }

  const normalized = value => value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');

  function filterItems(rawQuery, data) {
    const q = rawQuery.trim();
    const commands = buildStaticCommands(data.meta);
    if (!q) {
      const recentModels = data.docs.filter(d => d.kind === 'model').slice(0, 4).map(d => ({
        type: 'doc',
        title: d.title,
        subtitle: `${d.published_at || ''} · 模型系列`,
        url: `${ROOT}${d.url}`,
        badge: '模型',
      }));
      return [...commands.slice(0, 9), ...recentModels];
    }

    const low = q.toLowerCase();
    const compact = low.replace(/\s+/g, '');
    const matchedCmds = commands.filter(c =>
      c.title.toLowerCase().replace(/\s+/g, '').includes(compact) || c.subtitle.toLowerCase().includes(low)
    ).slice(0, 6);

    let pool = data.docs;
    let textQuery = low;
    if (low.startsWith('#')) {
      const needle = low.slice(1).trim();
      pool = pool.filter(d =>
        (d.tags || []).some(t => t.toLowerCase().includes(needle))
        || (d.topics || []).some(t => t.toLowerCase().includes(needle))
      );
      textQuery = '';
    } else if (low.startsWith('model:')) {
      textQuery = low.slice(6).trim();
      pool = pool.filter(d => d.kind === 'model');
    } else if (low.startsWith('hf:')) {
      textQuery = low.slice(3).trim();
      pool = pool.filter(d => d.kind === 'paper');
    }

    const needle = normalized(textQuery);
    const docHits = [];
    for (const d of pool) {
      if (docHits.length >= 24) break;
      const hay = `${d.title} ${d.id} ${(d.tags || []).join(' ')} ${(d.topics || []).join(' ')}`.toLowerCase();
      const isModel = d.kind === 'model' && needle.length > 1;
      const family = isModel ? normalized(d.title) : '';
      const matches = isModel && needle !== family
        ? (data.options.get(d.id) || []).filter(v => normalized(v.name).includes(needle))
        : [];
      const exact = matches.find(v => normalized(v.name) === needle);
      const focus = exact || (matches.length === 1 && !family.includes(needle) ? matches[0] : null);
      if (!textQuery || hay.includes(textQuery) || matches.length || (isModel && family.includes(needle))) {
        docHits.push({
          type: 'doc',
          title: focus ? focus.name : d.title,
          subtitle: `${d.published_at || ''}${d.topics && d.topics.length ? ' · ' + d.topics.slice(0, 2).join(', ') : ''}`,
          url: `${ROOT}${d.url}${focus ? '#milestone-' + focus.id : ''}`,
          badge: d.kind === 'model' ? '模型' : '论文',
        });
      }
    }
    return [...matchedCmds, ...docHits].slice(0, 28);
  }

  function ensureModal() {
    let backdrop = document.getElementById('loken-cmdk-backdrop');
    if (backdrop) return backdrop;
    backdrop = document.createElement('div');
    backdrop.id = 'loken-cmdk-backdrop';
    backdrop.className = 'cmdk-backdrop';
    backdrop.hidden = true;
    backdrop.innerHTML = `
      <div class="cmdk-dialog" role="dialog" aria-modal="true" aria-label="全局搜索与命令面板">
        <div class="cmdk-input-row">
          <span class="mono" style="color:var(--muted-2);">⌘K</span>
          <input id="loken-cmdk-input" class="cmdk-input" type="search" placeholder="搜索论文、模型、会议，或输入 #标签 / model: / 主题…" autocomplete="off" />
          <button type="button" class="kbd" id="loken-cmdk-esc">ESC</button>
        </div>
        <div id="loken-cmdk-list" class="cmdk-list"></div>
        <footer class="cmdk-footer">
          <span>↑↓ 选择 · Enter 跳转 · 支持 <code>#标签</code> / <code>model:</code></span>
          <span id="loken-cmdk-count" class="mono"></span>
        </footer>
      </div>
    `;
    document.body.append(backdrop);

    const input = backdrop.querySelector('#loken-cmdk-input');
    const list = backdrop.querySelector('#loken-cmdk-list');
    const count = backdrop.querySelector('#loken-cmdk-count');

    const close = () => {
      backdrop.hidden = true;
      document.body.style.overflow = '';
    };

    const runItem = item => {
      if (!item) return;
      if (item.type === 'theme' && window.LokenTheme) {
        window.LokenTheme.setMode(item.mode);
        close();
        return;
      }
      if (item.url) {
        close();
        window.location.href = item.url;
      }
    };

    const render = () => {
      count.textContent = `${currentResults.length} 项`;
      if (!currentResults.length) {
        list.innerHTML = '<div style="padding:20px;text-align:center;color:var(--muted);">没有匹配的结果，请尝试其他关键词或标签。</div>';
        return;
      }
      if (activeIndex >= currentResults.length) activeIndex = 0;
      list.innerHTML = currentResults.map((item, idx) => `
        <button type="button" class="cmdk-item${idx === activeIndex ? ' is-active' : ''}" data-cmdk-idx="${idx}">
          <div style="min-width:0;">
            <div class="cmdk-item-title">${esc(item.title)}</div>
            <div style="font-size:11.5px;color:var(--muted-2);">${esc(item.subtitle || '')}</div>
          </div>
          <span class="badge">${esc(item.badge)}</span>
        </button>
      `).join('');
    };

    let searchTimer = null;
    input.addEventListener('input', () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(async () => {
        const data = await loadSearchData();
        activeIndex = 0;
        currentResults = filterItems(input.value, data);
        render();
      }, 60);
    });

    input.addEventListener('keydown', ev => {
      if (ev.key === 'ArrowDown') {
        activeIndex = Math.min(currentResults.length - 1, activeIndex + 1);
        render();
        list.querySelector('.is-active')?.scrollIntoView({ block: 'nearest' });
        ev.preventDefault();
      } else if (ev.key === 'ArrowUp') {
        activeIndex = Math.max(0, activeIndex - 1);
        render();
        list.querySelector('.is-active')?.scrollIntoView({ block: 'nearest' });
        ev.preventDefault();
      } else if (ev.key === 'Enter') {
        runItem(currentResults[activeIndex]);
        ev.preventDefault();
      } else if (ev.key === 'Escape') {
        close();
        ev.preventDefault();
      }
    });

    list.addEventListener('click', ev => {
      const btn = ev.target.closest('[data-cmdk-idx]');
      if (btn) runItem(currentResults[Number(btn.dataset.cmdkIdx)]);
    });

    backdrop.addEventListener('click', ev => {
      if (ev.target === backdrop) close();
    });
    backdrop.querySelector('#loken-cmdk-esc').addEventListener('click', close);

    backdrop._openPalette = async () => {
      backdrop.hidden = false;
      document.body.style.overflow = 'hidden';
      input.value = '';
      input.focus();
      list.innerHTML = '<div style="padding:18px;text-align:center;color:var(--muted);">正在载入全局索引…</div>';
      const data = await loadSearchData();
      activeIndex = 0;
      currentResults = filterItems('', data);
      render();
    };
    return backdrop;
  }

  function openPalette() {
    ensureModal()._openPalette();
  }

  document.addEventListener('click', ev => {
    if (ev.target.closest('[data-cmdk-open]')) openPalette();
  });

  document.addEventListener('keydown', ev => {
    if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') {
      ev.preventDefault();
      openPalette();
      return;
    }
    const tag = (document.activeElement && document.activeElement.tagName) || '';
    if (ev.key === '/' && tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') {
      ev.preventDefault();
      openPalette();
    }
  });
})();
