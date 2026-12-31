(() => {
  'use strict';

  const root = document.getElementById('loken-milestone-root');
  if (!root) return;
  const slug = root.dataset.slug;
  const base = window.LokenRoot || '../';
  const esc = window.LokenEscape;
  const cache = new Map();
  const $ = selector => root.querySelector(selector);

  async function data(key) {
    if (!cache.has(key)) {
      const request = fetch(`${base}data/${key}.json`, { credentials: 'same-origin', cache: 'no-cache' })
        .then(r => { if (!r.ok) throw Error('HTTP ' + r.status); return r.json(); })
        .catch(err => { cache.delete(key); throw err; });
      cache.set(key, request);
    }
    return cache.get(key);
  }

  const familyData = key => data('milestones/' + key);
  const familyLink = (family, id) => (family === slug ? '' : family + '.html') + '#milestone-' + id;
  const heading = (title, sub, right = '') => `
    <header class="page-header">
      <div><h1 class="page-title">${esc(title)}</h1><p class="page-subtitle">${esc(sub)}</p></div>
      ${right}
    </header>`;
  const categories = ['Image', 'Video', '3D'];
  const shortName = (s, prefix) => s.startsWith(prefix + ' ') ? s.slice(prefix.length + 1).replace(/^·\s*/, '') : s;
  const fmtDay = iso => iso.replaceAll('-', '.');
  const tags = {
    'text-to-image': 'Text → Image', 'image-to-image': 'Image → Image',
    'image-text-to-image': 'Image + Text → Image', 'unconditional-image-generation': 'Unconditional',
    'text-to-video': 'Text → Video', 'image-to-video': 'Image → Video', 'video-to-video': 'Video → Video',
    'image-text-to-video': 'Image + Text → Video', 'text-to-3d': 'Text → 3D', 'image-to-3d': 'Image → 3D',
  };

  function trendCard(group, rows) {
    return `<section class="md-rank" data-domain="${group}">
      <h3><i class="md-dot"></i>${group}<small>HF score</small></h3>
      <ol>${rows.map((r, i) => {
        const parts = r.id.split('/');
        const name = parts.pop();
        const label = r.change === null ? '—' : r.change === 'new' ? 'NEW' : r.change === 'return' ? 'BACK'
          : r.change === 0 ? '→' : r.change > 0 ? '+' + r.change : '−' + Math.abs(r.change);
        const tone = r.change > 0 || r.change === 'new' ? 'up' : r.change < 0 ? 'down' : '';
        const info = `${r.id} · ${r.task} 原榜 #${r.rank} · 首次观测 ${r.first} · 归并依据 ${r.key}`;
        return `<li><a href="https://huggingface.co/${esc(r.id)}" title="${esc(info)}" target="_blank" rel="noopener noreferrer">
          <span class="md-pos">0${i + 1}</span>
          <span class="md-rank-main"><strong>${esc(name)}</strong>
            <small>${esc(parts[0] || 'HF')} · ${esc(tags[r.task] || r.task)} #${r.rank}</small>
            <small>首次上榜 ${fmtDay(r.first)}</small></span>
          <span class="md-rank-score">${r.score}<small class="${tone}">${label}</small></span>
        </a></li>`;
      }).join('')}</ol></section>`;
  }

  function roadmap(families) {
    const all = families.flatMap(f => f.marks);
    const begin = Number(all.map(m => m.date).sort()[0].slice(0, 4));
    const end = Number(all.map(m => m.date).sort().at(-1).slice(0, 4)) + 1;
    const start = Date.UTC(begin, 0, 1);
    const position = date => (Date.parse(date) - start) / (Date.UTC(end, 0, 1) - start) * 100;
    const years = Array.from({ length: end - begin }, (_, i) => begin + i);
    const rules = years.map(y => `<b aria-hidden="true" style="left:${position(y + '-01-01')}%">${y}</b>`).join('');
    const row = f => {
      const points = f.marks.map(m => {
        const label = shortName(m.name, f.name);
        const x = position(m.date);
        const caption = `${f.name} · ${m.name} · ${m.date}`;
        return `<a class="md-mark" href="${familyLink(f.slug, m.slug)}"
          aria-label="${esc(caption)}" style="left:${x}%">
          <span>${esc(label)}</span><i></i><time>${m.date}</time></a>`;
      }).join('');
      return `<div class="md-road-row"><a class="md-road-name" href="${f.slug}.html">${esc(f.name)}</a>
        <div class="md-axis">${rules}
          <div class="md-thread" style="left:${position(f.marks[0].date)}%;right:${100-position(f.marks.at(-1).date)}%"></div>
          ${points}
        </div></div>`;
    };
    return `<section class="md-block">
      <div class="md-heading"><h2>Release Roadmap</h2><span>主要代际 · 选择节点查看版本</span></div>
      <div class="md-scroll md-road card" role="region" tabindex="0" aria-label="模型系列共用发布时间轴">
        <div class="md-road-inner">
          <div class="md-road-row md-years"><span class="md-road-name">Series</span><div class="md-axis">${rules}</div></div>
          ${categories.map(g => `<div data-domain="${g}"><div class="md-group"><i class="md-dot"></i>${g}</div>
            ${families.filter(f => f.topic.startsWith(g)).sort((a,b) => a.name.localeCompare(b.name)).map(row).join('')}</div>`).join('')}
        </div>
      </div>
    </section>`;
  }

  // Measure labels in the active font. Only labels move lanes, never release dates.
  function layoutRoad() {
    const rows = [...root.querySelectorAll('.md-road-row:not(.md-years) .md-axis')];
    const positions = rows.map(axis => ({
      axis,
      width: axis.clientWidth,
      marks: [...axis.querySelectorAll('.md-mark')].map(el => ({
        el, x: el.offsetLeft, width: el.querySelector('span').offsetWidth,
      })),
    }));
    for (const {axis, width, marks} of positions) {
      const edges = [];
      marks.forEach(({el, x, width: w}, i) => {
        const prev = marks[i - 1];
        const next = marks[i + 1];
        const tight = next && next.x - x < 15;
        const target = tight ? x - w - 4 : prev && x - prev.x < 15 ? x + 4 : x - w / 2;
        const left = Math.max(0, Math.min(width - w, target));
        let lane = edges.findIndex(edge => edge + 5 <= left);
        if (lane < 0) lane = edges.length;
        edges[lane] = left + w;
        el.style.setProperty('--lane', lane);
        el.style.setProperty('--label-offset', (left - x) + 'px');
        el.style.setProperty('--date-offset', Math.max(-x, Math.min(width - 90 - x, -45)) + 'px');
        el.classList.toggle('tight', Boolean(tight));
      });
      axis.style.setProperty('--lanes', edges.length);
    }
  }

  async function dashboard(index) {
    const dates = [...index.dates].reverse();
    const day = new URL(location.href).searchParams.get('date');
    root.innerHTML = heading('Dashboard', `${index.families.length} 个模型系列 · Image / Video / 3D`)
      + `<section class="md-block">
        <div class="md-heading">
          <h2>Hugging Face Trending <span class="md-dim">Top 5</span></h2>
          <div class="md-actions"><span id="md-observed" aria-live="polite"></span>
          ${dates.length ? `<select class="select" aria-label="查看历史榜单" id="md-date">${dates.map(d =>
            `<option value="${d}"${d === day ? ' selected' : ''}>${d}</option>`).join('')}</select>` : ''}</div>
        </div>
        <div id="md-chart-error" role="status"></div>
        <div id="md-chart" aria-live="polite"></div>
        <details class="md-help"><summary>榜单口径与更新时间</summary>
          <p>按 HF Trending 分数合并十个任务榜，模型名链接到 HF，# 标明原任务名次。Image 含文生图、图生图、图文生图及无条件生成，Video 含文生、图生、视频转视频和图文生视频，3D 含文生和图生。已识别的同源衍生版本取最高名次，分数不累加。同分依任务顺序及原名次排列。</p>
          <p>每天随 HF 论文更新。计划在北京时间 13:30、16:00 采集，18:15 批次发布当天最新完整榜单。页面时间为实际采集时间。变化相对上一份有效快照。NEW 是首次上榜，BACK 是重返榜单，首日无对照。首次上榜日期从本站开始观测时起算，与模型发布日期分开记录。</p>
        </details>
      </section>` + roadmap(index.families);
    layoutRoad();
    let lastWidth = 0;
    new ResizeObserver(([entry]) => {
      if (lastWidth === entry.contentRect.width) return;
      lastWidth = entry.contentRect.width;
      requestAnimationFrame(layoutRoad);
    }).observe($('.md-road-inner'));
    document.fonts.ready.then(layoutRoad);
    const picker = $('#md-date');
    if (!picker) {
      $('#md-chart').textContent = '尚无已核验的日榜，发布时间轴仍可浏览。';
      return;
    }
    let seq = 0;
    let loaded = null;
    const notice = $('#md-chart-error');
    async function refresh() {
      const request = ++seq;
      const selected = picker.value;
      notice.replaceChildren();
      $('#md-observed').textContent = '正在加载…';
      $('#md-chart').setAttribute('aria-busy', 'true');
      try {
        const item = await familyData('trending-' + selected);
        if (seq !== request) return;
        const clock = new Date(item.captured).toLocaleTimeString('zh-CN', {hour:'2-digit',minute:'2-digit',timeZone:'Asia/Shanghai'});
        const display = `${clock} 北京时间 · ${dates.at(-1) === selected ? '基准日' : '对比上期'}`;
        $('#md-chart').innerHTML = `<div class="md-ranks card">${categories.map(g => trendCard(g, item.groups[g])).join('')}</div>`;
        $('#md-observed').textContent = display;
        loaded = {selected, display};
        const url = new URL(location.href);
        if (selected === dates[0]) url.searchParams.delete('date');
        else url.searchParams.set('date', selected);
        history.replaceState(null, '', url);
      } catch {
        if (seq !== request) return;
        $('#md-observed').textContent = loaded?.display || '';
        if (loaded) picker.value = loaded.selected;
        notice.textContent = `${selected} 榜单读取失败。${loaded ? '仍显示 ' + loaded.selected + ' 的结果。' : ''} `;
        const retry = document.createElement('button');
        retry.className = 'btn';
        retry.textContent = '重新加载';
        retry.onclick = () => { picker.value = selected; refresh(); };
        notice.append(retry);
      } finally {
        if (seq === request) $('#md-chart').removeAttribute('aria-busy');
      }
    }
    picker.onchange = refresh;
    await refresh();
  }


  const fields = [
    ['date','发布节点'], ['focus','版本定位'], ['data','数据构造'], ['latent','潜空间与表征'],
    ['text','条件编码'], ['architecture','核心网络'], ['objective','数学目标'],
    ['training','训练方法'], ['inference','推理与加速'], ['evaluation','实验与指标'], ['limits','技术局限'],
  ];
  const articleTitles = {
    data: 'Data Construction', architecture: 'Architecture', math: 'Mathematical Foundations',
    training: 'Training Strategy', inference: 'Inference & Acceleration',
    experiments: 'Experiments & Ablation', limitations: 'Limitations',
  };

  function cite(n, source) {
    const ref = source.references[n - 1];
    if (!ref) return '';
    const dest = source.family === slug ? '' : source.family + '.html';
    return `<a class="md-cite" href="${dest}#ref-${n}" title="${esc(ref.title)}">[${n}]</a>`;
  }

  function cited(text, source) {
    return esc(text).replace(/\[(\d+)\]/g, (_, n) => cite(Number(n), source));
  }

  function pipeline(f) {
    const width = f.pipeline.length * 156 - 24;
    const summary = f.pipeline.map(a => a.join(' · ')).join(' → ');
    return `<figure class="md-flow md-scroll" tabindex="0">
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} 84" role="img" aria-label="${esc(summary)}"
        style="min-width:${width}px;max-width:${width * 1.18}px">
        ${f.pipeline.map(([first, second], i) => `<g transform="translate(${i * 156},6)">
          ${i ? '<path d="M-24 36H-3m-5 -4 5 4-5 4"/>' : ''}
          <rect class="${i === 0 || i === f.pipeline.length - 1 ? 'endpoint' : ''}" x="1" y="2" width="130" height="68" rx="11"/>
          <text x="66" y="31">${esc(first)}</text><text class="md-flow-sub" x="66" y="51">${esc(second)}</text>
        </g>`).join('')}
      </svg>
    </figure>`;
  }

  function sourceType(ref) {
    const {hostname, pathname} = new URL(ref.url);
    if (/社区|维护者|答疑/.test(ref.title) || pathname.includes('/issues/')) return '讨论';
    if (/独立/.test(ref.title)) return '独立评测';
    if (hostname === 'arxiv.org') return '论文';
    if (hostname === 'github.com' || /config\.json|pipeline\.json/.test(pathname)) return '实现';
    if (/sander\.ai|lilianweng|utexas\.edu/.test(hostname) || (pathname.includes('/blog/') && hostname === 'huggingface.co')) return '研究解读';
    if (hostname === 'huggingface.co') return '模型卡';
    return '发布与文档';
  }

  function article(f) {
    return `<section class="md-block md-study" id="technical-analysis">
      <div class="md-heading"><h2>Technical Analysis</h2><span>资料核对 · ${fmtDay(f.reviewed)}</span></div>
      <div class="md-paper">
        <nav aria-label="技术分析章节">${Object.keys(f.sections).map(k => `<a href="#part-${k}">${articleTitles[k]}</a>`).join('')}
          <a href="#references">References</a></nav>
        <div class="md-reading">
        ${Object.entries(f.sections).map(([key, text]) => `<section id="part-${key}">
          <h3>${articleTitles[key]}</h3>
          ${key === 'architecture' ? pipeline(f) : ''}
          <p>${cited(text, f)}</p>
          ${key === 'experiments' ? `<details class="md-derivation"><summary>复现建议与证据边界</summary><p>${cited(f.replication, f)}</p></details>` : ''}
          ${key === 'math' ? `<div class="md-math md-scroll" tabindex="0">${f.equation}</div>
            <details class="md-derivation"><summary>推导与适用条件</summary><p>${cited(f.derivation, f)}</p></details>` : ''}
        </section>`).join('')}
        <details id="references" class="md-refs"><summary>References · ${f.references.length}</summary>
          <ol>${f.references.map((src, i) => `<li id="ref-${i + 1}" tabindex="-1">
            <a href="${esc(src.url)}" rel="noopener noreferrer" target="_blank">${esc(src.title)} ↗</a>
            <small>${sourceType(src)} · ${esc(new URL(src.url).hostname)}</small></li>`).join('')}</ol>
        </details></div>
      </div>
    </section>`;
  }

  const allVersions = f => f.releases.flatMap(rel => rel.variants.map(v => ({
    ...v, rel, source: f, key: f.family + '/' + v.id,
  })));
  function openRef() {
    const id = location.hash.slice(1);
    if (!/^ref-\d+$/.test(id) && id !== 'references') return;
    const line = document.getElementById(id);
    if (line) {
      $('#references').open = true;
      if (id !== 'references') line.setAttribute('aria-current', 'location');
      line.focus({preventScroll:true});
      line.scrollIntoView({block:'center'});
    }
  }

  function versionOptions(index, selected, current) {
    return [...index.families].sort((a, b) => Number(b.slug === slug) - Number(a.slug === slug)).map(f => `<optgroup label="${esc(f.name)}">${f.options.map(v => {
      const key = f.slug + '/' + v.id;
      const state = key === current ? ' selected' : selected.includes(key) ? ' disabled' : '';
      return `<option value="${key}"${state}>${esc(v.name)}</option>`;
    }).join('')}</optgroup>`).join('');
  }

  function comparison(index, versions, diff) {
    const selected = versions.map(v => v.key);
    const rows = fields.map(([key, title]) => {
      const cells = versions.map(v => key === 'date' ? v.event || v.rel.date : v.fields[key] || '/');
      const plain = cells.map(c => c.replace(/\[\d+\]/g, '').trim());
      const same = plain.every(c => c === plain[0]);
      if (diff && same) return '';
      return `<tr><th scope="row">${title}</th>${cells.map((cell, i) => {
        const v = versions[i];
        const note = key === 'date' && !/\[\d+\]/.test(v.event || '') ? v.rel.sources.map(n => cite(n, v.source)).join('') : '';
        const changed = cell !== '/' && cells[0] !== '/' && i && plain[i] !== plain[0] && key !== 'date';
        return `<td class="${changed ? 'is-diff' : ''}">${cell === '/' ? '<span class="md-dim" aria-label="未披露">/</span>' : cited(cell, v.source)}${note}</td>`;
      }).join('')}</tr>`;
    }).join('');
    return `<div class="md-heading">
      <h2>Comparison</h2><div class="md-actions">
        <label class="md-check"><input type="checkbox" id="md-diff"${diff ? ' checked' : ''}>仅看差异</label>
        <button type="button" class="btn" data-reset>重置</button>
        ${selected.length < 4 ? `<label class="btn md-add">＋ 添加对比
          <select aria-label="添加任意系列版本" data-column="${versions.length}"><option selected disabled value="">添加版本</option>
            ${versionOptions(index, selected, '')}</select></label>` : ''}
      </div></div>
      <p class="md-note">首列为基准，可跨系列选择 2–4 项。斜线表示缺少可核实的披露，底色只标记有记录的差异。</p>
      <div class="md-scroll md-matrix" tabindex="0" role="region" aria-label="模型技术对比">
        <table style="--columns:${selected.length}"><thead><tr><th scope="col">技术维度</th>
        ${versions.map((v, i) => `<th scope="col"><div class="md-col">
          <a href="${familyLink(v.source.family, v.id)}">${esc(v.source.name)} ↗</a>
          ${versions.length > 2 ? `<button type="button" aria-label="移除 ${esc(v.name)}" data-remove="${i}">×</button>` : ''}
          </div>
          <label class="md-version">
            <span aria-hidden="true">${esc(v.name)}</span>
            <select class="select" aria-label="对比版本 ${i + 1}" data-column="${i}">${versionOptions(index, selected, v.key)}</select>
          </label>
        </th>`).join('')}</tr></thead><tbody>${rows}</tbody></table>
      </div>`;
  }

  function evolution(f, current, selected) {
    const versions = allVersions(f);
    const inGroup = f.releases.filter(r => r.generation === current.rel.generation);
    const groups = f.releases.filter((r, i) => i === f.releases.findIndex(item => item.generation === r.generation));
    const relations = f.relations.filter(e => e.from === current.id || e.to === current.id);
    const position = selected.indexOf(current.key);
    const action = position >= 0
      ? `<a class="btn" href="#comparison" aria-label="查看 ${esc(current.name)} 的对比，第 ${position + 1} 列">查看对比 ↓</a>`
      : `<button type="button" class="btn" data-compare="${current.key}">${selected.length < 4 ? '加入对比' : '替换末列'}</button>
         <button type="button" class="btn" data-pair="${current.key}">与基准对比 ↓</button>`;
    const relation = e => {
      const incoming = e.to === current.id;
      const other = versions.find(v => v.id === (incoming ? e.from : e.to));
      const label = other.rel === current.rel ? shortName(other.name, current.rel.name) : other.name;
      const link = `<button type="button" data-node="${other.id}">${esc(label)}</button>`;
      return `<div>${incoming ? link : '当前版本'} <span>→ ${esc(e.label)} →</span>
        ${incoming ? '当前版本' : link}${cite(e.ref, f)}</div>`;
    };
    const lineage = relations.length ? `<details class="md-lineage">
      <summary>版本关系</summary>${relations.map(relation).join('')}
    </details>` : '';
    return `<div class="md-heading"><h2>Evolution</h2><span>${f.releases.length} 个发布节点 · ${versions.length} 个条目</span></div>
      <div class="md-graph card">
        <div class="md-gens" role="group" aria-label="按首次出现时间排列的代际与分支">
        ${groups.map(rel => `<button type="button" data-generation="${rel.slug}" aria-pressed="${rel.generation === current.rel.generation}">
          <time>${fmtDay(rel.date)}</time><i></i><strong>${esc(rel.generation)}</strong>
          <small>${esc(f.generations[rel.generation])}</small>
        </button>`).join('')}
        </div>
        <div class="md-branches">
        ${inGroup.map(r => `<div class="md-branch${r === current.rel ? ' active' : ''}">
          <div class="md-release"><time>${fmtDay(r.date)}</time>
            <strong>${esc(r.name)}</strong>${r.status === 'released' ? '' : `<em>${r.status === 'announced' ? '预告' : '早期体验'}</em>`}
            <span>${esc(r.delta)}${r.sources.map(n => cite(n,f)).join('')}</span>
          </div><div class="md-variants">
          ${r.variants.map(v => `<button type="button" data-node="${v.id}" aria-pressed="${v.id === current.id}">
             <strong>${esc(shortName(v.name, r.name))}</strong>${v.fields.focus === r.delta ? '' : `<span>${esc(v.fields.focus)}</span>`}
             ${v.event ? `<span>${esc(v.event.replace(/\[\d+\]/g, '').trim())}</span>` : ''}
          </button>`).join('')}</div>
          ${current.rel === r ? `<div class="md-selected">
            ${lineage}
            <div class="md-actions">${action}</div>
          </div>` : ''}
        </div>`).join('')}
        </div>
      </div>`;
  }


  async function familyView(index) {
    const f = await familyData(slug);
    const versions = allVersions(f);
    const defaults = f.defaults.map(id => slug + '/' + id);
    const eligible = new Set(index.families.flatMap(x => x.options.map(o => x.slug + '/' + o.id)));
    const url = new URL(location.href);
    const supplied = [...new Set((url.searchParams.get('compare') || '').split(',').filter(k => eligible.has(k)))];
    let selected = supplied.length >= 2 ? supplied.slice(0,4) : [...defaults];
    let diff = url.searchParams.get('diff') === '1';
    const hashVersion = () => {
      const id = location.hash.replace(/^#milestone-/, '');
      return versions.find(v => v.id === id || v.rel.slug === id);
    };
    let current = hashVersion() || versions.find(v => v.key === selected.at(-1)) || versions.at(-1);
    let seq = 0;
    root.innerHTML = heading(f.name, f.intro, `<span class="md-org">${esc(f.organization)}</span>`)
      + `<section id="evolution" class="md-block"></section>
        <section id="comparison" class="md-block"></section>
        <p id="md-status" role="status"></p>${article(f)}`;
    function drawGraph() {
      $('#evolution').innerHTML = evolution(f, current, selected);
    }
    const update = () => {
      const state = new URL(location.href);
      state.searchParams.set('compare', selected.join(','));
      if (diff) state.searchParams.set('diff','1');
      else state.searchParams.delete('diff');
      state.hash = 'milestone-' + current.id;
      history.replaceState(null, '', state);
    };
    async function drawTable(next, focus = '') {
      const request = ++seq;
      const scroll = $('.md-matrix')?.scrollLeft || 0;
      $('#md-status').textContent = '';
      $('#comparison').setAttribute('aria-busy','true');
      try {
        const columns = await Promise.all(next.map(async key => {
          const doc = await familyData(key.split('/')[0]);
          const target = allVersions(doc).find(v => v.key === key);
          if (!target) throw Error('missing version');
          return target;
        }));
        if (seq !== request) return;
        selected = next;
        $('#comparison').innerHTML = comparison(index, columns, diff);
        const matrix = $('.md-matrix');
        matrix.scrollLeft = focus === 'add' || focus === '.md-selected .md-actions a' ? matrix.scrollWidth : scroll;
        if (focus) {
          update();
          drawGraph();
          if (focus === 'add') {
            $(`[data-column="${selected.length - 1}"]`)?.focus({preventScroll:true});
          } else $(focus)?.focus({preventScroll:true});
        }
      } catch (err) {
        if (seq === request) {
          if (!$('.md-matrix')) throw err;
          $('#md-status').textContent = '无法加载该版本，保留上次对比。请重新选择。';
          root.querySelectorAll('[data-column]').forEach(el => { el.value = selected[Number(el.dataset.column)] || ''; });
        }
      } finally {
        if (seq === request) $('#comparison').removeAttribute('aria-busy');
      }
    }
    function choose(v, focus) {
      if (!v) return;
      current = v;
      drawGraph();
      update();
      const element = focus && $(focus);
      if (element) {
        element.focus({preventScroll:true});
        const bottom = element.closest('.md-branch')?.getBoundingClientRect().bottom;
        if (bottom > innerHeight) element.closest('.md-branch').scrollIntoView({block:'nearest'});
      }
    }
    function linkedColumns(v) {
      const peers = versions.filter(item => item.rel === v.rel).map(item => item.key);
      if (peers.length > 1 && peers.length <= 4) return peers;
      return defaults.includes(v.key) ? [...defaults] : [defaults[0], v.key];
    }
    if (hashVersion() && supplied.length < 2) selected = linkedColumns(current);
    drawGraph();
    await drawTable(selected);

    root.addEventListener('click', ev => {
      const target = ev.target.closest('button,a');
      if (!target) return;
      const d = target.dataset;
      if (d.generation) {
        choose(versions.find(v => v.rel.slug === d.generation), `[data-generation="${d.generation}"]`);
      } else if (d.node) {
        choose(versions.find(v => v.id === d.node), `.md-variants [data-node="${d.node}"]`);
      } else if (d.compare) {
        drawTable([...selected.slice(0, 3), d.compare], '.md-selected .md-actions a');
      } else if (d.pair) {
        drawTable([selected[0], d.pair], 'add').then(() => $('#comparison').scrollIntoView());
      } else if (d.remove !== undefined) {
        drawTable(selected.filter((_, i) => i !== Number(d.remove)), '[data-column="0"]');
      } else if (d.reset !== undefined) {
        diff = false;
        current = versions.find(v => v.key === defaults[1]);
        drawTable([...defaults], '[data-reset]');
      } else if (target.hash?.startsWith('#milestone-') && target.getAttribute('href') === location.hash) {
        ev.preventDefault();
        navigate();
      } else if (target.getAttribute('href') === '#comparison') {
        ev.preventDefault();
        const column = selected.indexOf(current.key);
        $('#comparison').scrollIntoView();
        $(`[data-column="${column}"]`)?.focus({preventScroll:true});
        const matrix = $('.md-matrix');
        matrix.scrollLeft = column * $('.md-matrix th:nth-child(2)').offsetWidth;
      } else if (target.getAttribute('href')?.startsWith('#ref-') || target.getAttribute('href') === '#references') {
        $('#references').open = true;
        requestAnimationFrame(openRef);
      }
    });
    root.addEventListener('change', ev => {
      if (ev.target.id === 'md-diff') {
        diff = ev.target.checked;
        drawTable(selected, '#md-diff');
      } else if (ev.target.dataset.column !== undefined) {
        const i = Number(ev.target.dataset.column);
        const edited = [...selected];
        edited[i] = ev.target.value;
        if (eligible.has(edited[i]) && new Set(edited).size === edited.length && edited.length <= 4) {
          drawTable(edited, i === selected.length ? 'add' : `[data-column="${i}"]`);
        }
      }
    });
    const navigate = async () => {
      $('.md-refs [aria-current]')?.removeAttribute('aria-current');
      const v = hashVersion();
      if (v) {
        current = v;
        const keys = new URL(location.href).searchParams.get('compare');
        const next = keys ? selected : linkedColumns(v);
        if (next.join() !== selected.join()) await drawTable(next);
        if (v !== current) return;
        drawGraph();
        const node = $(`.md-variants [data-node="${v.id}"]`);
        const rect = node?.getBoundingClientRect();
        if (rect && (rect.top < 64 || rect.bottom > innerHeight)) node.scrollIntoView({block:'center'});
      } else if (location.hash.startsWith('#ref-') || location.hash === '#references') openRef();
      else if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
    };
    window.addEventListener('hashchange', navigate);
    navigate();
  }

  async function start() {
    try {
      const index = await data('milestones-index');
      if (slug === 'index') await dashboard(index);
      else await familyView(index);
    } catch (err) {
      console.error(err);
      root.innerHTML = '<p role="alert">模型数据读取失败，已保留当前地址。</p><button class="btn">重新加载</button>';
      $('button').onclick = () => location.reload();
    }
  }
  start();
})();
