#!/usr/bin/env node
/**
 * LOKEN Zero-Dependency Static Site Builder (Liquid Glass · Duoasa Design Spec)
 * Reads compiled JSON shards under `<out>/data/` and generates static HTML views.
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB_SRC = path.join(__dirname, 'src');
const PERIODICALS = [
  { kind: 'industry', label: '行业动态', description: '全球 AIGC 与影像竞品日报，每天 09:00 更新「AIGC」和「影像」两栏，每栏最多 10 条。' },
  { kind: 'ai-daily', label: 'AI Daily', description: 'AI HOT 日报要闻与当日热门事件，按日期回看。' },
  { kind: 'weekly', label: '论文周报', description: '按自然周浏览各研究方向的论文趋势与分析。' },
];

function parseArgs(argv) {
  let outDir = 'dist';
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--out' && argv[i + 1]) {
      outDir = argv[i + 1];
      i++;
    } else if (argv[i].startsWith('--out=')) {
      outDir = argv[i].slice(6);
    }
  }
  return { outDir: path.resolve(process.cwd(), outDir) };
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  })[ch]);
}

function copyDir(src, dst) {
  if (!fs.existsSync(src)) return;
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    const srcPath = path.join(src, entry.name);
    const dstPath = path.join(dst, entry.name);
    if (entry.isDirectory()) copyDir(srcPath, dstPath);
    else fs.copyFileSync(srcPath, dstPath);
  }
}

function readJson(filePath) {
  return JSON.parse(fs.readFileSync(filePath, 'utf8'));
}

function writeHtml(targetPath, html) {
  fs.mkdirSync(path.dirname(targetPath), { recursive: true });
  fs.writeFileSync(targetPath, html, 'utf8');
}

const HEAD_BOOTSTRAP_SCRIPT = `<script>(function(){try{var k='arxiv-theme',s='togos-secondary-sidebar-collapsed';var m=localStorage.getItem(k)||'system';var v=(m==='light'||m==='dark')?m:(window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');var r=document.documentElement;r.dataset.themeMode=m;r.dataset.theme=v;if(localStorage.getItem(s)==='1')r.classList.add('sidebar-collapsed');}catch(_){}})();</script>`;

function renderLayout({
  rootPrefix,
  title,
  description,
  activeSection,
  activeRoute,
  breadcrumbs,
  meta,
  bodyHtml,
  extraScripts = [],
  inlineScriptData = '',
}) {
  const topics = meta.topics || [];
  const conferences = meta.conferences || [];
  const milestones = meta.milestones || [];
  const isLearning = activeSection === 'learning';

  const topicNav = topics.map(t => {
    const active = activeRoute === `topic:${t.slug}`;
    return `<li><a class="nav-item${active ? ' is-active' : ''}" href="${rootPrefix}index.html#topic-${escapeHtml(t.slug)}" data-topic-nav="${escapeHtml(t.slug)}"><span class="nav-item-label">${escapeHtml(t.name)}</span><span class="nav-count">${t.count}</span></a></li>`;
  }).join('\n');

  const periodicalItems = PERIODICALS.map(({ kind, label }) => {
    const active = activeRoute === kind;
    return `<li><a class="nav-item${active ? ' is-active' : ''}" href="${rootPrefix}reports/${kind}.html"${active ? ' aria-current="page"' : ''}><span class="nav-item-label">${escapeHtml(label)}</span></a></li>`;
  }).join('\n');

  const confIndex = { id: 'index', name: 'Dashboard', route: 'reports/conferences/index.html' };
  const confNav = [confIndex, ...conferences].map(c => {
    const active = activeRoute === `conf:${c.id}`;
    return `<li><a class="nav-item${active ? ' is-active' : ''}" href="${rootPrefix}${escapeHtml(c.route)}"${active ? ' aria-current="page"' : ''}><span class="nav-item-label">${escapeHtml(c.name)}</span>${c.editions ? `<span class="nav-count">${c.editions.length}</span>` : ''}</a></li>`;
  }).join('\n');

  const modelNav = [{ name: 'Dashboard', slug: 'index' }, ...milestones].map(m => {
    const active = activeRoute === `model:${m.slug}`;
    return `<li><a class="nav-item${active ? ' is-active' : ''}" href="${rootPrefix}milestone-models/${escapeHtml(m.slug)}.html"${active ? ' aria-current="page"' : ''}><span class="nav-item-label">${escapeHtml(m.name)}</span>${m.release_count ? `<span class="nav-count">${m.release_count}</span>` : ''}</a></li>`;
  }).join('\n');

  const breadcrumbHtml = breadcrumbs.map((crumb, idx) => {
    const last = idx === breadcrumbs.length - 1;
    const node = crumb.href && !last
      ? `<a href="${escapeHtml(crumb.href)}">${escapeHtml(crumb.label)}</a>`
      : `<span class="${last ? 'breadcrumb-current' : ''}">${escapeHtml(crumb.label)}</span>`;
    return idx === 0 ? node : `<span class="breadcrumb-sep">/</span>${node}`;
  }).join('');

  const scriptsHtml = [
    `<script src="${rootPrefix}assets/js/shell.js?v=8" defer></script>`,
    `<script src="${rootPrefix}assets/js/cmdk.js?v=11" defer></script>`,
    ...extraScripts.map(src => `<script src="${rootPrefix}${escapeHtml(src)}?v=16" defer></script>`),
  ].join('\n  ');

  return `<!doctype html>
<html lang="zh-CN" data-site-root="${escapeHtml(rootPrefix)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(title)}</title>
  <meta name="description" content="${escapeHtml(description)}">
  <link rel="icon" type="image/png" href="${rootPrefix}assets/images/loken-logo.png">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Figtree:wght@500;600;700&family=Noto+Sans+SC:wght@400;500;600;700&display=swap" rel="stylesheet">
  ${HEAD_BOOTSTRAP_SCRIPT}
  <link rel="stylesheet" href="${rootPrefix}assets/css/geist.css?v=13">
</head>
<body>
  <div class="aurora-backdrop" aria-hidden="true"></div>
  <div class="app-shell">
    <aside class="sidebar" aria-label="站点导航">
      <div class="sidebar-brand">
        <a class="brand-link" href="${rootPrefix}index.html">
          <span class="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8">
              <path d="M3 2.5v11h10" stroke-linecap="square"/>
              <rect x="7" y="3.5" width="5.5" height="5.5"/>
            </svg>
          </span>
          <span class="brand-text">
            <span class="brand-name">LOKEN</span>
          </span>
        </a>
        <button type="button" class="icon-btn" data-sidebar-toggle aria-label="折叠或展开侧边栏" title="折叠侧边栏">⇄</button>
      </div>

      <div class="sidebar-scroll">
        <details class="nav-group" data-nav-group="periodicals" open>
          <summary class="nav-group-summary"><span>Daily Hot</span><span class="nav-group-chevron">›</span></summary>
          <ul class="nav-list">
            ${periodicalItems}
          </ul>
        </details>

        <details class="nav-group" data-nav-group="topics"${isLearning && !activeRoute.startsWith('conf:') ? ' open' : ''}>
          <summary class="nav-group-summary"><span>Papers · ${topics.length}</span><span class="nav-group-chevron">›</span></summary>
          <ul class="nav-list">
            <li><a class="nav-item${activeRoute === 'archive' ? ' is-active' : ''}" href="${rootPrefix}index.html#topic-all" data-topic-nav="all"><span class="nav-item-label">All Papers</span></a></li>
            ${topicNav}
          </ul>
        </details>

        <details class="nav-group" data-nav-group="milestones"${!isLearning ? ' open' : ''}>
          <summary class="nav-group-summary"><span>Models · ${milestones.length}</span><span class="nav-group-chevron">›</span></summary>
          <ul class="nav-list">
            ${modelNav}
          </ul>
        </details>

        <details class="nav-group" data-nav-group="conferences"${activeRoute.startsWith('conf:') ? ' open' : ''}>
          <summary class="nav-group-summary"><span>Conferences · ${conferences.length}</span><span class="nav-group-chevron">›</span></summary>
          <ul class="nav-list">
            ${confNav}
          </ul>
        </details>
      </div>

      <footer class="sidebar-footer">
        <div class="theme-switcher" role="group" aria-label="主题切换" data-theme-switcher>
          <button type="button" class="theme-choice" data-theme-choice="light" aria-pressed="false" aria-label="白天模式" title="白天模式">
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
              <circle cx="8" cy="8" r="3"/>
              <path d="M8 1.5v1.5M8 13v1.5M1.5 8H3M13 8h1.5M3.4 3.4l1.05 1.05M11.55 11.55l1.05 1.05M12.6 3.4l-1.05 1.05M4.45 11.55L3.4 12.6"/>
            </svg>
          </button>
          <button type="button" class="theme-choice" data-theme-choice="dark" aria-pressed="false" aria-label="夜晚模式" title="夜晚模式">
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M13.2 10.1A5.6 5.6 0 0 1 5.9 2.8a5.6 5.6 0 1 0 7.3 7.3Z"/>
            </svg>
          </button>
          <button type="button" class="theme-choice" data-theme-choice="system" aria-pressed="true" aria-label="跟随系统" title="跟随系统">
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
              <circle cx="8" cy="8" r="5.5"/>
              <path d="M8 2.5a5.5 5.5 0 0 1 0 11Z" fill="currentColor" stroke="none"/>
            </svg>
          </button>
        </div>
        <div class="sidebar-meta">
          <span>UPDATED</span>
          <span>${escapeHtml(meta.generated_on || '')}</span>
        </div>
      </footer>
    </aside>

    <div class="workspace">
      <header class="topbar">
        <div class="topbar-left">
          <button type="button" class="icon-btn mobile-menu-btn" data-mobile-menu-open aria-label="打开导航">☰</button>
          <nav class="breadcrumb" aria-label="面包屑">${breadcrumbHtml}</nav>
        </div>
        <div class="topbar-right">
          <button type="button" class="cmdk-trigger" data-cmdk-open>
            <span>搜索<span class="cmdk-hint">论文、模型、会议…</span></span>
            <span class="kbd">⌘K</span>
          </button>
        </div>
      </header>

      <main class="main-content">
        ${bodyHtml}
        <footer class="site-footer">
          <span>LOKEN</span>
          <span class="mono">Source: <a href="https://github.com/zyf515730395/LOKEN" target="_blank" rel="noopener noreferrer">zyf515730395/LOKEN</a></span>
        </footer>
      </main>
    </div>
  </div>
  ${inlineScriptData}
  ${scriptsHtml}
</body>
</html>`;
}

export function buildSite(outDir) {
  const dataDir = path.join(outDir, 'data');
  if (!fs.existsSync(path.join(dataDir, 'site-meta.json'))) {
    throw new Error(`Missing compiled data in ${dataDir}. Run "python -m papers export-web --out ${outDir}" first.`);
  }
  const meta = readJson(path.join(dataDir, 'site-meta.json'));

  // Incremental builds can still contain the retired page and its assets.
  for (const file of ['reports/paradigms.html', 'data/paradigms.json', 'assets/js/paradigms.js']) {
    fs.rmSync(path.join(outDir, file), { force: true });
  }

  copyDir(path.join(WEB_SRC, 'assets'), path.join(outDir, 'assets'));
  copyDir(path.join(WEB_SRC, 'styles'), path.join(outDir, 'assets', 'css'));
  copyDir(path.join(WEB_SRC, 'scripts'), path.join(outDir, 'assets', 'js'));
  fs.writeFileSync(path.join(outDir, '.nojekyll'), '', 'utf8');

  writeHtml(
    path.join(outDir, 'index.html'),
    renderLayout({
      rootPrefix: './',
      title: 'All Papers · Papers · LOKEN',
      description: '面向生成式视觉、多模态与世界模型的研究索引。',
      activeSection: 'learning',
      activeRoute: 'archive',
      breadcrumbs: [{ label: 'Papers', href: 'index.html' }, { label: 'All Papers' }],
      meta,
      bodyHtml: `<section id="loken-archive-root" class="card"><p style="color:var(--muted);">正在初始化研究索引…</p></section>`,
      extraScripts: ['assets/js/archive.js'],
    })
  );

  let pageCount = 1;

  for (const { kind, label, description } of PERIODICALS) {
    writeHtml(
      path.join(outDir, 'reports', `${kind}.html`),
      renderLayout({
        rootPrefix: '../',
        title: `${label} · Daily Hot · LOKEN`,
        description: `${label} · ${description}`,
        activeSection: 'learning',
        activeRoute: kind,
        breadcrumbs: [{ label: 'Daily Hot', href: '../index.html' }, { label }],
        meta,
        bodyHtml: `<section id="loken-periodical-root" data-kind="${kind}" class="card"><p style="color:var(--muted);">正在加载${label}…</p></section>`,
        extraScripts: ['assets/js/periodicals.js'],
      })
    );
    pageCount++;
  }

  writeHtml(
    path.join(outDir, 'reports', 'conferences', 'index.html'),
    renderLayout({
      rootPrefix: '../../',
      title: 'Dashboard · Conferences · LOKEN',
      description: '按举办地日期查看各年度会议时间轴与历届会期。',
      activeSection: 'learning',
      activeRoute: 'conf:index',
      breadcrumbs: [{ label: 'Conferences', href: 'index.html' }, { label: 'Dashboard' }],
      meta,
      bodyHtml: '<section id="loken-conference-roadmap" class="conf-board"><p role="status">正在加载会议时间轴…</p></section>',
      extraScripts: ['assets/js/conference-board.js'],
    })
  );
  pageCount++;

  for (const conf of meta.conferences || []) {
    writeHtml(
      path.join(outDir, conf.route),
      renderLayout({
        rootPrefix: '../../',
        title: `${conf.name} · Conferences · LOKEN`,
        description: `${conf.name} 历届会议录用统计、获奖论文与研究方向。`,
        activeSection: 'learning',
        activeRoute: `conf:${conf.id}`,
        breadcrumbs: [
          { label: 'Conferences', href: 'index.html' },
          { label: conf.name },
        ],
        meta,
        bodyHtml: `<section id="loken-conference-root" data-conf-id="${escapeHtml(conf.id)}" class="card"><p style="color:var(--muted);">正在加载 ${escapeHtml(conf.name)}…</p></section>`,
        extraScripts: ['assets/js/conference.js'],
      })
    );
    pageCount++;
  }

  const models = [{ slug: 'index', name: 'Dashboard' }, ...meta.milestones];
  const live = new Set(models.map(m => m.slug));
  // Only prune known generated model routes, including abandoned notes pages.
  for (const [folder, extension] of [['milestone-models', '.html'], ['data/milestones', '.json']]) {
    const dir = path.join(outDir, folder);
    if (!fs.existsSync(dir)) continue;
    for (const file of fs.readdirSync(dir)) {
      const id = path.basename(file, extension);
      if (/^[a-z0-9-]+$/.test(id) && file.endsWith(extension) && !live.has(id) && !id.startsWith('trending-')) {
        fs.rmSync(path.join(dir, file), { force: true });
      }
    }
  }
  for (const ms of models) {
    const board = ms.slug === 'index';
    writeHtml(
      path.join(outDir, 'milestone-models', `${ms.slug}.html`),
      renderLayout({
        rootPrefix: '../',
        title: `${ms.name} · Models · LOKEN`,
        description: board ? 'Image、Video 与 3D 生成趋势及模型发布时间线。' : `${ms.name} 版本关系、技术对比与原理。`,
        activeSection: 'milestones',
        activeRoute: `model:${ms.slug}`,
        breadcrumbs: [{ label: 'Models', href: 'index.html' }, { label: ms.name }],
        meta,
        bodyHtml: `<section id="loken-milestone-root" class="models" data-slug="${escapeHtml(ms.slug)}"><p role="status">正在加载 ${escapeHtml(ms.name)}…</p></section>`,
        extraScripts: ['assets/js/milestones.js'],
      })
    );
    pageCount++;
  }

  return { outDir, pages: pageCount };
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  const { outDir } = parseArgs(process.argv.slice(2));
  const summary = buildSite(outDir);
  console.log(JSON.stringify(summary));
}
