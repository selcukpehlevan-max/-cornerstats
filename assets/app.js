/* ============================================================
   CORNERSTATS · app.js
   Saf JavaScript. Harici kütüphane yok. Tüm veriler /api üzerinden
   gerçek SQLite içeriğinden gelir; arayüz hiçbir istatistik uydurmaz.
   ============================================================ */
'use strict';

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => Array.from(el.querySelectorAll(sel));
const view = $('#view');
const nf = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 1 });
const nf0 = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 });
const nf2 = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const state = {
  boot: null,
  page: 'overview',
  league: 'all',
  threshold: 4,
  date: null,
  search: '',
  data: null,
  tables: new Map(),
  seq: 0,
  cache: new Map(),
  autoRefresh: false,            // Otomatik yenileme açık mı?
  bgStatus: 'idle',             // Arka plan durumu: idle | checking | fetched | failed
  bgNextCheck: null,            // Sonraki kontrol zamanı
  ui: {
    scope: 'overall',
    dailyStatus: 'fixtures',
    dailyCountry: 'all',
    comboKey: 'all',
    trendKey: 'all',
    trendLimit: 36,
    srcStatus: 'all',
    modalTab: 'general',
    modalKind: null,
    modalData: null,
  },
};

const PAGES = {
  overview: { title: 'Genel Bakış', eyebrow: 'Kontrol Merkezi' },
  daily: { title: 'Günlük Bülten', eyebrow: 'Maç Programı' },
  league: { title: 'Korner Ligi', eyebrow: 'Puan Durumu' },
  home: { title: 'İç Saha Top List', eyebrow: 'Ev Sahibi Gücü' },
  away: { title: 'Deplasman Top List', eyebrow: 'Deplasman Gücü' },
  potential: { title: 'Potansiyel Maçlar', eyebrow: 'Korner Radar' },
  over85: { title: '8.5 Üst Korner', eyebrow: 'Tarihsel Eğilim' },
  over75: { title: '7.5 Üst Korner', eyebrow: 'Tarihsel Eğilim' },
  firsthalf: { title: 'İlk Yarı Korner', eyebrow: 'Yarı Analizi' },
  cards: { title: 'Kart Analizi', eyebrow: 'Disiplin Radarı' },
  combos: { title: 'Gol + Korner + Kart', eyebrow: 'Kombinasyonlar' },
  trends: { title: 'Tekrar Eden Trendler', eyebrow: 'Pattern Motoru' },
  performance: { title: 'Başarı Performansı', eyebrow: 'Model Doğrulama' },
  sources: { title: 'Veri Kaynakları', eyebrow: 'Şeffaflık' },
};

const ICONS = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.6"/><rect x="14" y="3" width="7" height="7" rx="1.6"/><rect x="3" y="14" width="7" height="7" rx="1.6"/><rect x="14" y="14" width="7" height="7" rx="1.6"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/>',
  trophy: '<path d="M8 21h8M12 17v4M7 4h10v5a5 5 0 01-10 0V4z"/><path d="M7 6H4v2a3 3 0 003 3M17 6h3v2a3 3 0 01-3 3"/>',
  home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
  plane: '<path d="M2 16l20-8-8 9-3-3-4 5-1-4-4 1z"/>',
  bolt: '<path d="M13 2L4 14h6l-1 8 9-12h-6l1-8z"/>',
  up: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  half: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3v9"/>',
  card: '<rect x="6" y="3" width="12" height="18" rx="2"/><path d="M9 7h6M9 11h6"/>',
  combo: '<circle cx="7" cy="7" r="3"/><circle cx="17" cy="7" r="3"/><circle cx="12" cy="17" r="3"/><path d="M9.5 8.5l2 5M14.5 8.5l-2 5"/>',
  pulse: '<path d="M2 12h4l2-7 4 14 2-7h8"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/>',
  db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  warn: '<path d="M12 3l9 17H3L12 3z"/><path d="M12 9v5M12 17h.01"/>',
  check: '<path d="M4 12l5 5L20 6"/>',
  arrow: '<path d="M9 6l6 6-6 6"/>',
  eye: '<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.5"/>',
  refresh: '<path d="M20 11a8 8 0 10-2.3 6.7"/><path d="M20 4v7h-7"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
  ball: '<circle cx="12" cy="12" r="9"/><path d="M12 7l3 2-1 3h-4l-1-3 3-2zM5 9l2 3-1 3M19 9l-2 3 1 3M8 19l2-2M16 19l-2-2"/>',
  flag: '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
  layers: '<path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 13l9 5 9-5M3 17l9 5 9-5"/>',
};
function icon(name, cls = '') {
  return `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.ball}</svg>`;
}
function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
}
function attr(value) { return esc(value); }
function fmt(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return digits === 0 ? nf0.format(value) : nf.format(Number(value));
}
function fmt2(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return nf2.format(Number(value));
}
function pctFmt(value) {
  if (value === null || value === undefined) return '—';
  return `${fmt(value, 1)}%`;
}
function dateShort(value) {
  if (!value) return '—';
  const d = new Date(`${value}T12:00:00`);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString('tr-TR', { day: '2-digit', month: 'short' });
}
function dateLong(value) {
  if (!value) return '—';
  const d = new Date(`${value}T12:00:00`);
  return d.toLocaleDateString('tr-TR', { day: '2-digit', month: 'long', year: 'numeric', weekday: 'short' });
}
function timeShort(value) { return value ? String(value).slice(0, 5) : '—'; }
function hashStr(str) {
  let h = 0;
  for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) | 0;
  return Math.abs(h);
}
function initials(name) {
  const words = String(name).replace(/[^\p{L}\p{N} ]/gu, ' ').split(/\s+/).filter(Boolean);
  if (!words.length) return '?';
  if (words.length === 1) return words[0].slice(0, 2).toLocaleUpperCase('tr-TR');
  return (words[0][0] + words[1][0]).toLocaleUpperCase('tr-TR');
}
function teamBadge(name, size = '') {
  const h = hashStr(String(name)) % 360;
  const bg = `linear-gradient(140deg,hsl(${h} 72% 45%),hsl(${(h + 58) % 360} 78% 26%))`;
  return `<span class="badge ${size}" style="background:${bg}" title="${attr(name)}">${esc(initials(name))}</span>`;
}
function teamCell(name, folder, size = '') {
  return `<span class="team-cell" data-team="${attr(name)}" data-folder="${attr(folder)}" title="${attr(name)} detayı">${teamBadge(name, size)}<span class="tname">${esc(name)}</span></span>`;
}
function powerClass(score) {
  if (score === null || score === undefined) return '';
  if (score < 40) return 'red';
  if (score < 60) return 'yellow';
  if (score < 80) return 'green';
  return 'purple';
}
function powerBar(score, sample, extra = '') {
  if (score === null || score === undefined) {
    return `<span class="dim tiny">yetersiz veri</span>`;
  }
  const cls = powerClass(score);
  return `<div class="power" title="Potansiyel puanı ${score}/100${extra ? ' · ' + attr(extra) : ''}"><div class="power-track"><div class="power-fill ${cls}" style="width:${Math.max(2, score)}%"></div></div><span class="power-val ${cls}">${Math.round(score)}</span>${sample !== undefined && sample !== null ? `<small>n=${sample}</small>` : ''}</div>`;
}
function confChip(conf, label) {
  const map = { high: 'Yüksek', medium: 'Orta', low: 'Düşük' };
  return `<span class="conf ${conf || 'low'}">${esc(label || map[conf] || 'Düşük')}</span>`;
}
function formBars(form, threshold) {
  if (!form || !form.length) return '<span class="dim tiny">—</span>';
  return `<div class="form-row">${form.map((s) => {
    const v = s.corners_for ?? 0;
    const h = Math.max(4, Math.min(20, 4 + v * 2.2));
    const hit = v >= threshold;
    return `<span class="fb ${hit ? 'hit' : 'miss'}" style="height:${h}px" title="${esc(s.date)} ${esc(s.opponent)}: ${v} korner"></span>`;
  }).join('')}</div>`;
}
function formDots(form, threshold) {
  if (!form || !form.length) return '<span class="dim tiny">—</span>';
  return `<div class="form-dots">${form.map((s) => `<span class="fdot ${(s.corners_for ?? 0) >= threshold ? 'hit' : 'miss'}" title="${esc(s.date)} ${esc(s.opponent)}: ${s.corners_for}"></span>`).join('')}</div>`;
}
function trendDots(last5Hits, last5Sample) {
  const total = Math.max(5, last5Sample || 5);
  return `<div class="trend-dots">${Array.from({ length: 5 }, (_, i) => `<i class="${i < (last5Hits || 0) ? 'on' : ''}"></i>`).join('')}</div>`;
}
function emptyState(title, text, extra = '') {
  return `<div class="empty-state"><div class="es-ico">${icon('db')}</div><h4>${esc(title)}</h4><p>${esc(text)}</p>${extra}</div>`;
}
function callout(text, kind = '') {
  return `<div class="callout ${kind}"><span class="ci">${icon(kind === 'warn' ? 'warn' : 'info')}</span><div>${text}</div></div>`;
}
function panel(title, body, sub = '', actions = '', flush = false, cls = '') {
  return `<section class="panel ${cls}">
    <div class="panel-head"><div><h3>${title}</h3>${sub ? `<div class="ph-sub">${sub}</div>` : ''}</div>${actions ? `<div class="head-actions">${actions}</div>` : ''}</div>
    <div class="panel-body ${flush ? 'flush' : ''}">${body}</div>
  </section>`;
}
function kpi(label, value, sub, iconName, accent = '') {
  return `<article class="kpi" data-accent="${accent}">
    <div class="kpi-top"><span class="kpi-label">${label}</span><span class="kpi-ico">${icon(iconName)}</span></div>
    <div class="kpi-value">${value}</div><div class="kpi-sub">${sub}</div>
  </article>`;
}
function pageHead(title, sub, chips = '', actions = '') {
  return `<div class="page-head"><div><span class="eyebrow">${esc(PAGES[state.page]?.eyebrow || 'Cornerstats')}</span><h2>${title}</h2>${sub ? `<p class="sub">${sub}</p>` : ''}${chips ? `<div class="chip-row" style="margin-top:9px">${chips}</div>` : ''}</div>${actions ? `<div class="head-actions">${actions}</div>` : ''}</div>`;
}
function leagueName() {
  if (state.league === 'all') return 'Tüm Ligler';
  return state.boot?.leagues?.find((l) => l.folder === state.league)?.name || 'Lig';
}

/* ---------------- API ---------------- */
async function api(name, params = {}) {
  const usp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') usp.set(k, v);
  });
  const key = `${name}?${usp.toString()}`;
  if (state.cache.has(key)) return state.cache.get(key);
  const promise = fetch(`/api/${key}`).then(async (res) => {
    let data;
    try { data = await res.json(); } catch { data = { error: `HTTP ${res.status}` }; }
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  });
  state.cache.set(key, promise);
  try {
    return await promise;
  } catch (err) {
    state.cache.delete(key);
    throw err;
  }
}

/* ---------------- tables ---------------- */
function tableBlock({ columns, rows, pageSize = 25, search = true, onRow = null,
  emptyText = 'Kayıt yok.', id = null, compact = false, initialSort = null }) {
  const tid = id || `tbl_${++state.seq}`;
  const block = {
    id: tid, columns, rows, pageSize, query: '', page: 1,
    sortKey: initialSort?.key || null,
    sortDir: initialSort?.dir || 'desc',
    onRow, emptyText, viewRows: [],
    search, compact,
  };
  state.tables.set(tid, block);
  return `<div class="table-block" data-table-id="${tid}"></div>`;
}
function rowHaystack(row) {
  if (row.__h === undefined) {
    const bits = [];
    for (const v of Object.values(row)) {
      if (v === null || v === undefined) continue;
      if (typeof v === 'object') continue;
      bits.push(String(v));
    }
    row.__h = bits.join(' ').toLocaleLowerCase('tr-TR');
  }
  return row.__h;
}
function compareValues(a, b) {
  if (a === null || a === undefined) return 1;
  if (b === null || b === undefined) return -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), 'tr');
}
function renderTableRow(cols, row) {
  return cols.map((col) => {
    const cls = [col.className || '', col.key === 'rank' ? 'num' : ''].filter(Boolean).join(' ');
    const content = col.render ? col.render(row) : esc(row[col.key] ?? '—');
    return `<td class="${cls}">${content}</td>`;
  }).join('');
}
function tableHTML(id) {
  const b = state.tables.get(id);
  if (!b) return '';
  const gq = state.search.trim().toLocaleLowerCase('tr-TR');
  let rows = b.rows.filter((row) => {
    if (gq && !rowHaystack(row).includes(gq)) return false;
    if (b.query && !rowHaystack(row).includes(b.query.toLocaleLowerCase('tr-TR'))) return false;
    return true;
  });
  if (b.sortKey) {
    const col = b.columns.find((c) => c.key === b.sortKey);
    const accessor = col?.value || ((r) => r[b.sortKey]);
    rows = rows.slice().sort((ra, rb) => {
      const cmp = compareValues(accessor(ra), accessor(rb));
      return b.sortDir === 'asc' ? cmp : -cmp;
    });
  }
  b.viewRows = rows;
  const pages = Math.max(1, Math.ceil(rows.length / b.pageSize));
  b.page = Math.min(Math.max(1, b.page), pages);
  const start = (b.page - 1) * b.pageSize;
  const pageRows = rows.slice(start, start + b.pageSize);
  const arrow = (key) => b.sortKey === key ? (b.sortDir === 'asc' ? '▲' : '▼') : '↕';
  const thead = b.columns.map((col) => {
    const sortable = col.sortable !== false;
    const cls = [sortable ? 'sortable' : '', b.sortKey === col.key ? 'sorted' : '', col.thClass || ''].join(' ').trim();
    return `<th class="${cls}" ${sortable ? `data-sort-key="${attr(col.key)}"` : ''} ${col.width ? `style="min-width:${col.width}"` : ''} title="${attr(col.title || col.label)}">${col.label}${sortable ? `<span class="arrow">${arrow(col.key)}</span>` : ''}</th>`;
  }).join('');
  const tbody = pageRows.length
    ? pageRows.map((row, i) => `<tr class="${b.onRow ? 'clickable' : ''}" data-row-index="${i}">${renderTableRow(b.columns, row)}</tr>`).join('')
    : `<tr><td colspan="${b.columns.length}"><div class="empty-state" style="padding:26px">${esc(b.emptyText)}</div></td></tr>`;
  const pageButtons = [];
  const maxButtons = 5;
  let from = Math.max(1, b.page - Math.floor(maxButtons / 2));
  let to = Math.min(pages, from + maxButtons - 1);
  from = Math.max(1, to - maxButtons + 1);
  pageButtons.push(`<button data-table-page="${b.page - 1}" ${b.page === 1 ? 'disabled' : ''} aria-label="Önceki">‹</button>`);
  for (let p = from; p <= to; p++) {
    pageButtons.push(`<button data-table-page="${p}" class="${p === b.page ? 'active' : ''}">${p}</button>`);
  }
  pageButtons.push(`<button data-table-page="${b.page + 1}" ${b.page === pages ? 'disabled' : ''} aria-label="Sonraki">›</button>`);
  const tools = b.search
    ? `<div class="table-tools"><div class="table-search"><span class="si">${icon('search')}</span><input type="search" placeholder="Tabloda ara…" value="${attr(b.query)}" aria-label="Tabloda ara"></div><div class="table-count">${nf0.format(rows.length)} kayıt · ${b.rows.length ? nf0.format(b.rows.length) + ' toplam' : ''}</div></div>`
    : `<div class="table-tools"><span class="table-count">${nf0.format(rows.length)} kayıt</span></div>`;
  return `${tools}
    <div class="table-scroll"><table class="tbl"><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table></div>
    <div class="table-pager"><span>${rows.length ? `${nf0.format(start + 1)}–${nf0.format(Math.min(start + b.pageSize, rows.length))} / ${nf0.format(rows.length)}` : '0 kayıt'}</span><div class="pager-btns">${pageButtons.join('')}</div></div>`;
}
function renderTableBlock(id) {
  const el = document.querySelector(`[data-table-id="${id}"]`);
  if (el) el.innerHTML = tableHTML(id);
}
function renderAllTables() {
  $$('[data-table-id]').forEach((el) => renderTableBlock(el.dataset.tableId));
}
function refreshAllTables() {
  $$('[data-table-id]').forEach((el) => {
    const b = state.tables.get(el.dataset.tableId);
    if (b) { b.page = 1; }
    renderTableBlock(el.dataset.tableId);
  });
}

/* ---------------- charts ---------------- */
let chartSeq = 0;
function lineChart(points, { height = 180, unit = '', emptyText = 'Veri yok', maxY = null } = {}) {
  const valid = points.map((p, i) => ({ ...p, i })).filter((p) => p.value !== null && p.value !== undefined);
  if (!valid.length) return `<div class="chart-empty">${esc(emptyText)}</div>`;
  const uid = `ch${++chartSeq}`;
  const w = 640, h = height, pl = 38, pr = 12, pt = 14, pb = 26;
  const values = valid.map((p) => Number(p.value));
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const span = Math.max(1, max - min);
  const yMax = maxY !== null ? Math.max(maxY, max) : max + span * 0.12;
  const x = (i) => pl + (i / Math.max(1, points.length - 1)) * (w - pl - pr);
  const y = (v) => pt + (1 - (v - 0) / yMax) * (h - pt - pb);
  const grid = [0, .25, .5, .75, 1].map((f) => {
    const yy = pt + f * (h - pt - pb);
    const val = yMax * (1 - f);
    return `<line class="grid-line" x1="${pl}" y1="${yy}" x2="${w - pr}" y2="${yy}"/><text class="axis-label" x="${pl - 6}" y="${yy + 3}" text-anchor="end">${fmt(val, 0)}</text>`;
  }).join('');
  const segs = [];
  let cur = [];
  points.forEach((p, i) => {
    if (p.value === null || p.value === undefined) {
      if (cur.length) segs.push(cur);
      cur = [];
    } else cur.push([x(i), y(Number(p.value)), p, i]);
  });
  if (cur.length) segs.push(cur);
  const paths = segs.map((seg) => seg.map((pt, i) => `${i ? 'L' : 'M'}${pt[0].toFixed(1)},${pt[1].toFixed(1)}`).join(' ')).join(' ');
  const dots = valid.map((p) => `<circle class="dot" r="2.6" cx="${x(p.i).toFixed(1)}" cy="${y(Number(p.value)).toFixed(1)}"><title>${esc(p.label)}: ${fmt(p.value)}${unit}</title></circle>`).join('');
  const step = Math.max(1, Math.ceil(points.length / 7));
  const xlabels = points.map((p, i) => i % step === 0 || i === points.length - 1
    ? `<text class="axis-label" x="${x(i).toFixed(1)}" y="${h - 6}" text-anchor="middle">${esc(p.label)}</text>` : '').join('');
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Çizgi grafik">
    <defs>
      <linearGradient id="${uid}line" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#a855f7"/><stop offset=".55" stop-color="#38bdf8"/><stop offset="1" stop-color="#2dd4bf"/></linearGradient>
      <linearGradient id="${uid}area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#38bdf8" stop-opacity=".32"/><stop offset="1" stop-color="#38bdf8" stop-opacity="0"/></linearGradient>
    </defs>
    ${grid}
    ${valid.length > 1 ? `<path d="${paths}" fill="none" stroke="url(#${uid}line)" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>` : ''}
    ${dots}${xlabels}
  </svg>`;
}
function donut(value, label, { size = 104, sub = '' } = {}) {
  const v = Math.max(0, Math.min(100, Number(value) || 0));
  const uid = `dg${++chartSeq}`;
  const r = 42, c = 2 * Math.PI * r;
  return `<div class="donut" style="width:${size}px;height:${size}px">
    <svg viewBox="0 0 100 100"><defs><linearGradient id="${uid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#a855f7"/><stop offset=".55" stop-color="#38bdf8"/><stop offset="1" stop-color="#2dd4bf"/></linearGradient></defs>
      <circle class="track" cx="50" cy="50" r="${r}"/>
      <circle class="pb" cx="50" cy="50" r="${r}" stroke="url(#${uid})" stroke-dasharray="${(v / 100) * c} ${c}"/>
    </svg><div class="dc"><strong>${value === null || value === undefined ? '—' : fmt(value, 1) + '%'}</strong><span>${esc(label)}</span>${sub ? `<em style="font-style:normal;font-size:8px;color:var(--dim)">${esc(sub)}</em>` : ''}</div>
  </div>`;
}
function barList(items, { valueKey = 'value', labelKey = 'label', unit = '', digits = 1 } = {}) {
  if (!items.length) return `<div class="chart-empty">Veri yok</div>`;
  const max = Math.max(...items.map((i) => Number(i[valueKey]) || 0), 1);
  return `<div class="bar-list">${items.map((it) => `<div class="bar-item"><span class="bl-name" title="${attr(it[labelKey])}">${esc(it[labelKey])}</span><span class="bl-track"><span class="bl-fill" style="width:${Math.max(2, ((Number(it[valueKey]) || 0) / max) * 100)}%"></span></span><span class="bl-val">${fmt(it[valueKey], digits)}${unit}</span></div>`).join('')}</div>`;
}

/* ---------------- modal ---------------- */
const modal = { root: $('#modalBackdrop'), body: $('#modalBody'), title: $('#modalTitle'), eyebrow: $('#modalEyebrow') };
function showModal() {
  modal.root.hidden = false;
  document.body.style.overflow = 'hidden';
}
function closeModal() {
  modal.root.hidden = true;
  document.body.style.overflow = '';
  state.ui.modalKind = null;
  state.ui.modalData = null;
}
function modalLoading(title = 'Yükleniyor…') {
  modal.title.textContent = title;
  modal.eyebrow.textContent = 'Detay';
  modal.body.innerHTML = `<div class="loading-line"><span class="spinner"></span> Veri getiriliyor…</div>`;
  showModal();
}
function modalError(message) {
  modal.body.innerHTML = `<div class="empty-state"><div class="es-ico">${icon('warn')}</div><h4>Veri alınamadı</h4><p>${esc(message)}</p></div>`;
}
async function openTeam(folder, name) {
  if (!folder || !name) return;
  if (state.ui.modalKind === 'team' && state.ui.modalData?.folder === folder && state.ui.modalData?.team === name) {
    showModal(); return;
  }
  modalLoading(name);
  try {
    const data = await api('team', { folder, name, threshold: state.threshold });
    state.ui.modalKind = 'team';
    state.ui.modalData = data;
    modal.eyebrow.textContent = `${data.league_name} · Takım`;
    modal.title.textContent = data.team;
    modal.body.innerHTML = teamModalHTML(data);
    showModal();
    modal.root.scrollTop = 0;
  } catch (err) { modalError(err.message); }
}
async function openMatch(id) {
  if (!id) return;
  modalLoading('Maç detayı');
  try {
    const data = await api('match', { id, threshold: state.threshold });
    state.ui.modalKind = 'match';
    state.ui.modalData = data;
    state.ui.modalTab = 'general';
    modal.eyebrow.textContent = `${data.league_name} · ${dateShort(data.date)} ${timeShort(data.time)}`;
    modal.title.textContent = `${data.home} – ${data.away}`;
    modal.body.innerHTML = matchModalHTML(data, 'general');
    showModal();
    modal.root.scrollTop = 0;
  } catch (err) { modalError(err.message); }
}

/* ---------------- boot / routing ---------------- */
function updateChrome() {
  const meta = PAGES[state.page] || PAGES.overview;
  $('#pageTitle').textContent = meta.title;
  $('#pageEyebrow').textContent = meta.eyebrow;
  document.title = `${meta.title} · CORNERSTATS`;
  $$('.nav-item').forEach((a) => a.classList.toggle('active', a.dataset.page === state.page));
  $$('.nav-item .ico[data-icon]').forEach((el) => {
    if (!el.firstChild) el.innerHTML = icon(el.dataset.icon);
  });
  $('#footSeason').textContent = state.boot?.season || '2026/27';
}
function fillLeagues() {
  const sel = $('#leagueSelect');
  if (!state.boot) return;
  const groups = new Map();
  state.boot.leagues.forEach((lg) => {
    const key = lg.country || 'Diğer';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(lg);
  });
  let html = `<option value="all">Tüm Ligler (${state.boot.leagues.length})</option>`;
  Array.from(groups.entries()).sort((a, b) => a[0].localeCompare(b[0], 'tr')).forEach(([country, leagues]) => {
    html += `<optgroup label="${attr(country)}">`;
    leagues.sort((a, b) => a.name.localeCompare(b.name, 'tr')).forEach((lg) => {
      html += `<option value="${attr(lg.folder)}">${esc(lg.name)}</option>`;
    });
    html += '</optgroup>';
  });
  sel.innerHTML = html;
  sel.value = state.league;
}
function freshnessText() {
  const raw = state.boot?.last_update;
  if (!raw) return 'güncelleme bilgisi yok';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return 'son güncelleme bilinmiyor';
  const diff = Date.now() - d.getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'veri şimdi güncellendi';
  if (mins < 60) return `veri ${mins} dk önce güncellendi`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `veri ${hours} sa önce güncellendi`;
  return `veri ${d.toLocaleDateString('tr-TR', { day: '2-digit', month: 'short' })} tarihli`;
}
function updateBootstrapUI() {
  fillLeagues();
  $('#dateInput').value = state.date || state.boot?.today || '';
  $('#freshText').textContent = freshnessText();
  const counts = state.boot?.counts || {};
  $('#sideMeta').innerHTML = `${fmt0(counts.leagues)} lig · ${fmt0(counts.finished)} sonuç<br>${fmt0(counts.fixtures)} fikstür · ${fmt0(counts.with_corners)} kornerli maç`;
  const issues = [];
  if (!counts.with_1h) issues.push('İlk yarı korner kırılımı bu kaynak derlemesinde yok. Sayfa bunu açıkça belirtir.');
  if (counts.missing_corners) issues.push(`${fmt0(counts.missing_corners)} bitmiş maçta korner verisi yok; bu maçlar istatistiklere dahil edilmez.`);
  issues.push('API anahtarı, çerez veya üyelik kullanılmıyor. Kaynak: open-matchday açık CSV.');
  issues.push('Potansiyel puanı olasılık veya garanti değildir; geçmiş ortalamalara dayanır.');
  const badge = $('#notifBadge');
  if (badge) badge.hidden = issues.length < 2;
  $('#notifPanel').innerHTML = `<h4>Veri Bildirimleri</h4><ul>${issues.map((t) => `<li>${esc(t)}</li>`).join('')}</ul>`;
  $('#footSeason').textContent = state.boot?.season || '2026/27';
}
function fmt0(v) { return v === null || v === undefined ? '—' : nf0.format(v); }

function currentPage() {
  const raw = location.hash.replace(/^#\/?/, '').split('?')[0];
  return PAGES[raw] ? raw : 'overview';
}
function skeletonHTML() {
  return `<div class="page">
    <div class="page-head"><div><span class="skeleton" style="width:90px;height:9px;display:block;margin-bottom:8px"></span><span class="skeleton" style="width:260px;height:26px;display:block"></span><span class="skeleton" style="width:420px;max-width:80vw;height:12px;display:block;margin-top:10px"></span></div></div>
    <div class="kpi-grid">${Array.from({ length: 6 }, () => '<div class="kpi"><span class="skeleton" style="width:70%;height:10px;display:block"></span><span class="skeleton" style="width:50%;height:30px;display:block;margin-top:14px"></span><span class="skeleton" style="width:85%;height:9px;display:block;margin-top:10px"></span></div>').join('')}</div>
    <div class="grid-2"><div class="panel"><div class="panel-body">${'<span class="skeleton" style="height:220px;display:block"></span>'}</div></div><div class="panel"><div class="panel-body">${'<span class="skeleton" style="height:220px;display:block"></span>'}</div></div></div>
  </div>`;
}
async function loadPageData() {
  const league = state.league;
  const threshold = state.threshold;
  switch (state.page) {
    case 'overview': return api('overview', { league, threshold });
    case 'daily': return api('daily', { date: state.date || state.boot?.today, league, threshold });
    case 'league': return api('table', { league, threshold, scope: state.ui.scope });
    case 'home': return api('toplist', { league, threshold, scope: 'home', limit: 20 });
    case 'away': return api('toplist', { league, threshold, scope: 'away', limit: 20 });
    case 'potential': return api('potential', { league, threshold, limit: 200 });
    case 'over85': return api('over', { league, threshold, line: '8.5', limit: 200 });
    case 'over75': return api('over', { league, threshold, line: '7.5', limit: 200 });
    case 'firsthalf': return api('first-half', { league, threshold });
    case 'cards': return api('cards', { league, threshold });
    case 'combos': return api('combos', { league, threshold, limit: 60 });
    case 'trends': return api('trends', { league, threshold, limit: 120 });
    case 'performance': return api('performance');
    case 'sources': return api('sources');
    default: return api('overview', { league, threshold });
  }
}
async function renderPage(opts = {}) {
  const page = currentPage();
  const changed = page !== state.page;
  state.page = page;
  updateChrome();
  document.body.classList.remove('nav-open');
  $('#scrim').hidden = true;
  if (!state.boot) return;
  if (changed) window.scrollTo({ top: 0, behavior: 'instant' });
  view.innerHTML = skeletonHTML();
  try {
    const data = await loadPageData();
    state.data = data;
    view.innerHTML = `<div class="page">${renderCurrentPage(data)}</div>`;
    renderAllTables();
    if (opts.keepScroll) {
      // tab değişimlerinde kullanıcı konumunu koru
      requestAnimationFrame(() => window.scrollTo({ top: opts.keepScroll, behavior: 'instant' }));
    }
  } catch (err) {
    view.innerHTML = `<div class="page">${pageHead(PAGES[page].title, 'Veri yüklenemedi.', '')}<div class="panel"><div class="panel-body">${emptyState('Sunucuya ulaşılamadı', err.message, '<button class="chip" data-retry>Tekrar dene</button>')}</div></div></div>`;
  }
}
async function boot() {
  try {
    const data = await fetch('/api/bootstrap').then((r) => r.json());
    if (data.error) throw new Error(data.error);
    state.boot = data;
    state.date = data.today;
    updateBootstrapUI();
    if (!location.hash) history.replaceState(null, '', '#/overview');
    await renderPage();
  } catch (err) {
    view.innerHTML = `<div class="page">${emptyState('Sunucu hazır değil', 'Veritabanı veya API yanıt vermedi. baslat.bat dosyasını çalıştırın. ' + err.message)}</div>`;
  }
}

/* ============================================================
   ORTAK PARÇALAR
   ============================================================ */
function stamp(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString('tr-TR', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
}
function rankBadge(rank) {
  if (!rank) return '<span class="dim">—</span>';
  const cls = rank === 1 ? 'top1' : rank === 2 ? 'top2' : rank === 3 ? 'top3' : '';
  return `<span class="rank ${cls}">${rank}</span>`;
}
function scorePill(score) {
  if (score === null || score === undefined) return '<span class="dim tiny">—</span>';
  return `<span class="pill-score ${powerClass(score)}">${Math.round(score)}</span>`;
}
function signed(value) {
  if (value === null || value === undefined) return '—';
  return `${value > 0 ? '+' : ''}${fmt(value, 0)}`;
}
function leagueTag(row) {
  return `<span class="chip" title="${attr(row.country || '')}">${esc(row.league_name || row.country || '—')}</span>`;
}
function matchCell(row) {
  const home = row.home || '';
  const away = row.away || '';
  return `<span class="match-teams" style="min-width:190px">
    <span class="mt-line">${teamBadge(home, 'sm')}<span class="mt-name">${esc(home)}</span></span>
    <span class="mt-line">${teamBadge(away, 'sm')}<span class="mt-name">${esc(away)}</span></span>
  </span>`;
}
function matchCard(row) {
  const score = row.potential_score;
  const hasData = score !== null && score !== undefined;
  const cardCls = hasData ? 'has-data' : 'no-data';
  return `<article class="match-card ${cardCls}" data-match-id="${attr(row.id)}" title="Maç detayı">
    <div class="mc-top">
      <span class="mc-league">${esc(row.league_name || '')}</span>
      <span class="mc-date">${dateShort(row.date)}${row.time ? ' · ' + timeShort(row.time) : ''}</span>
    </div>
    <div class="mc-teams">
      <div class="mc-team">${teamBadge(row.home, 'sm')}<span>${esc(row.home)}</span></div>
      <div class="mc-vs">vs</div>
      <div class="mc-team away">${teamBadge(row.away, 'sm')}<span>${esc(row.away)}</span></div>
    </div>
    <div class="mc-metrics">
      <div><span>Beklenen korner</span><strong>${fmt(row.expected_total)}</strong></div>
      <div><span>Potansiyel</span>${hasData ? scorePill(score) : '<strong class="dim">yetersiz veri</strong>'}</div>
      <div><span>Güven</span>${hasData ? confChip(row.confidence) : '<span class="dim tiny">—</span>'}</div>
    </div>
    ${hasData ? `<div class="mc-foot"><span>Ev ${fmt(row.home_avg)} · Dep ${fmt(row.away_avg)}</span><span>Son 10: ${fmt(row.recent10_avg)} · n=${fmt0(row.sample)}</span></div>` : `<div class="mc-foot"><span class="dim">Bu maç için iki takımın yeterli saha örneklemi yok. Değer uydurulmadı.</span></div>`}
  </article>`;
}
function podiumCards(rows, valueKey, valueLabel, extraKey, extraLabel) {
  if (!rows || !rows.length) return '';
  return `<div class="podium">${rows.slice(0, 3).map((r, i) => `
    <article class="podium-card p${i + 1}">
      <div class="podium-glow"></div>
      <div class="podium-top">
        <span class="podium-rank">${i === 0 ? 'Lider' : i === 1 ? '2.' : '3.'}</span>
        <div style="min-width:0">${teamCell(r.team, r.folder, 'sm')}</div>
      </div>
      <div class="podium-sub">${esc(r.league_name || '')} · ${fmt0(r.sample)} maç</div>
      <div class="podium-metrics">
        <div><span>${valueLabel}</span><strong>${fmt(r[valueKey])}</strong></div>
        <div><span>${extraLabel}</span><strong>${fmt(r[extraKey])}</strong></div>
        <div><span>Eşik üstü</span><strong>${pctFmt(r.hit_pct)}</strong></div>
      </div>
    </article>`).join('')}</div>`;
}
function trendCardRows(rows, key) {
  if (key !== 'all') return rows.slice(0, 36);
  const perLabel = {};
  const picked = [];
  for (const row of rows) {
    const count = perLabel[row.label] || 0;
    if (count >= 3) continue;
    picked.push(row);
    perLabel[row.label] = count + 1;
    if (picked.length >= 36) break;
  }
  return picked;
}
function trendCard(t) {  const pctVal = t.pct || 0;
  return `<article class="trend-card">
    <div class="trend-top">
      <div class="trend-team">${teamBadge(t.team)}<div class="tt"><strong>${esc(t.team)}</strong><span>${esc(t.league_name)}</span></div></div>
      <span class="pill-score ${powerClass(pctVal)}">${fmt(pctVal)}%</span>
    </div>
    <div class="trend-label">${esc(t.label)}</div>
    <div class="trend-meta">
      ${trendDots(t.last5_hits, t.last5_sample)}
      <span class="tiny dim">${fmt0(t.hits)}/${fmt0(t.sample)} kez · son 5: ${fmt0(t.last5_hits)}/${fmt0(t.last5_sample)}</span>
    </div>
    <div class="trend-foot">
      <span>İç saha ${fmt0(t.home_hits)}/${fmt0(t.home_sample)} · Deplasman ${fmt0(t.away_hits)}/${fmt0(t.away_sample)}</span>
      <span>${dateShort(t.last_date)}</span>
    </div>
  </article>`;
}
function cornerColumns(threshold, showLeague = true) {
  return [
    { key: 'rank', label: '#', width: '38px', render: (r) => rankBadge(r.rank) },
    { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
    ...(showLeague ? [{ key: 'league_name', label: 'Lig', render: (r) => leagueTag(r), sortable: true, value: (r) => r.league_name || '' }] : []),
    { key: 'played', label: 'O', title: 'Oynanan maç', render: (r) => fmt0(r.played) },
    { key: 'sample', label: 'n', title: 'Korner verisi olan maç', render: (r) => fmt0(r.sample) },
    { key: 'points', label: 'Puan', render: (r) => `<strong>${fmt0(r.points)}</strong>` },
    { key: 'corners_for', label: 'Korner', render: (r) => fmt0(r.corners_for) },
    { key: 'avg_for', label: 'Ort.', title: 'Maç başına kazanılan korner', render: (r) => `<span class="val-good">${fmt(r.avg_for)}</span>` },
    { key: 'avg_against', label: 'Yenen', title: 'Maç başına rakibe verilen korner', render: (r) => fmt(r.avg_against) },
    { key: 'diff', label: 'Fark', render: (r) => `<span class="${(r.diff || 0) >= 0 ? 'val-good' : 'val-bad'}">${signed(r.diff)}</span>` },
    { key: 'over_threshold', label: `${threshold}+`, title: `Takım ${threshold}+ korner kaç kez kazandı`, render: (r) => fmt0(r.over_threshold) },
    { key: 'hit_pct', label: '%', title: 'Eşik üstü başarı', render: (r) => pctFmt(r.hit_pct) },
    { key: 'form10', label: 'Son 10', sortable: false, render: (r) => formDots(r.form10, threshold) },
  ];
}
function scopeTabs(active) {
  return `<div class="tabs" role="tablist">
    ${[['overall', 'Genel'], ['home', 'İç Saha'], ['away', 'Deplasman']].map(([k, l]) =>
      `<button data-scope="${k}" class="${active === k ? 'active' : ''}" role="tab">${l}</button>`).join('')}
  </div>`;
}
function dateNav(d) {
  const list = d.dates || [];
  const idx = list.indexOf(d.date);
  let near = [];
  if (idx >= 0) near = list.slice(Math.max(0, idx - 2), idx + 3);
  else near = [d.date, ...list.slice(0, 4)];
  near = Array.from(new Set(near)).sort();
  const prev = idx > 0 ? list[idx - 1] : null;
  const next = idx >= 0 && idx < list.length - 1 ? list[idx + 1] : null;
  return `<div class="date-nav">
    <button class="chip" data-date-value="${attr(prev || '')}" ${prev ? '' : 'disabled'}>‹ Önceki</button>
    ${near.map((x) => `<button class="chip ${x === d.date ? 'active' : ''}" data-date-value="${attr(x)}">${dateShort(x)}</button>`).join('')}
    <button class="chip" data-date-value="${attr(next || '')}" ${next ? '' : 'disabled'}>Sonraki ›</button>
    <button class="chip" data-date-today>Bugün</button>
  </div>`;
}

/* ============================================================
   SAYFA: GENEL BAKIŞ
   ============================================================ */
function renderOverview(d) {
  const k = d.kpis || {};
  const perf = d.performance || {};
  const overall = perf.overall || {};
  const w = perf.windows || {};
  const trendPoints = (d.trend7 || []).map((x) => ({ label: dateShort(x.date), value: x.avg_corners }));
  return `${pageHead('Genel Bakış',
    'Gerçek açık verilerle korner, kart ve trend görünümü. Tüm değerler oynanmış maçlardan veya kaynak fikstürlerinden hesaplanır; boş alan sıfır değildir.',
    `<span class="chip green"><span class="dot"></span>${fmt0(k.analyzed_matches)} kornerli maç</span>
     <span class="chip">${fmt0(k.total_finished)} bitmiş maç</span>
     <span class="chip purple">${esc(d.league_name || leagueName())}</span>
     <span class="chip">Eşik ${thresholdLabel()}</span>
     <span class="chip yellow">Güncelleme: ${stamp(k.last_update)}</span>`)}
  <div class="kpi-grid">
    ${kpi('Radar Maçı', fmt0(k.today_matches), dateLong(d.today_date_used || d.today), 'calendar', 'purple')}
    ${kpi('Yüksek Korner', fmt0(k.today_high_corner), 'potansiyel puanı ≥ 60', 'bolt', 'green')}
    ${kpi('Yüksek Kart', fmt0(k.today_high_card), 'kart puanı ≥ 60', 'card', 'yellow')}
    ${kpi('Model İsabeti', pctFmt(k.verified_accuracy), 'walk-forward · 8.5 üst', 'target', 'purple')}
    ${kpi('Korner Kapsamı', pctFmt(k.total_finished ? (k.analyzed_matches / k.total_finished) * 100 : null), `${fmt0(k.analyzed_matches)} / ${fmt0(k.total_finished)} maç`, 'ball', '')}
    ${kpi('Son Veri', stamp(k.source_build), 'kaynak derleme zamanı', 'clock', '')}
  </div>
  <div class="grid-2-1">
    ${panel('Son 7 Gün · Ortalama Korner',
      lineChart(trendPoints, { unit: ' korner', emptyText: 'Son 7 günde korner verisi bulunmuyor.' }),
      'Günlük oynanmış maçların toplam korner ortalaması',
      '<a class="panel-link" href="#/performance">Model doğrulama →</a>')}
    ${panel('8.5 Üst Modeli',
      `<div class="donut-wrap">${donut(overall.accuracy, 'isabet', { sub: `${fmt0(overall.correct)}/${fmt0(overall.total)}` })}
        <div style="flex:1;min-width:170px" class="stat-strip">
          <div class="stat-box"><span>Son 7 gün</span><strong>${pctFmt((w.last7 || {}).accuracy)}</strong><small>${fmt0((w.last7 || {}).total)} tahmin</small></div>
          <div class="stat-box"><span>Son 30 gün</span><strong>${pctFmt((w.last30 || {}).accuracy)}</strong><small>${fmt0((w.last30 || {}).total)} tahmin</small></div>
          <div class="stat-box"><span>Son 100</span><strong>${pctFmt((w.last100 || {}).accuracy)}</strong><small>${fmt0((w.last100 || {}).total)} tahmin</small></div>
        </div></div>
        <div class="note-line">Ortalama mutlak hata: <strong>${fmt(overall.avg_error)}</strong> korner · Yalnızca geçmişe dönük doğrulama.</div>`,
      'Walk-forward geri test · veri sızıntısı yok')}
  </div>
  <div class="grid-2-1 mt">
    ${panel(`Korner Ligi · İlk 10`,
      tableBlock({
        id: 'ov_table', rows: d.league_table || [],
        columns: [
          { key: 'rank', label: '#', width: '36px', render: (r) => rankBadge(r.rank) },
          { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
          { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
          { key: 'points', label: 'Puan', render: (r) => `<strong>${fmt0(r.points)}</strong>` },
          { key: 'avg_for', label: 'Ort.', render: (r) => `<span class="val-good">${fmt(r.avg_for)}</span>` },
          { key: 'diff', label: 'Fark', render: (r) => `<span class="${(r.diff || 0) >= 0 ? 'val-good' : 'val-bad'}">${signed(r.diff)}</span>` },
          { key: 'hit_pct', label: 'Eşik %', render: (r) => pctFmt(r.hit_pct) },
        ],
        pageSize: 10, search: false, compact: true,
        emptyText: 'Bu filtrede korner verisi olan takım yok.',
      }),
      `${fmt0(d.league_table_count)} takım · ${esc(leagueName())}`,
      '<a class="panel-link" href="#/league">Tüm tablo →</a>', true)}
    <div class="stack">
      ${panel('İç Saha Kralları',
        barList((d.home_top || []).slice(0, 6).map((r) => ({ label: r.team, value: r.avg_for })), { unit: '', digits: 2 }),
        'Maç başına kazanılan korner · iç saha',
        '<a class="panel-link" href="#/home">Top list →</a>', false)}
      ${panel('Deplasman Kralları',
        barList((d.away_top || []).slice(0, 6).map((r) => ({ label: r.team, value: r.avg_for })), { unit: '', digits: 2 }),
        'Maç başına kazanılan korner · deplasman',
        '<a class="panel-link" href="#/away">Top list →</a>', false)}
    </div>
  </div>
  <div class="mt">
    ${panel(`Radar Maçları · ${dateLong(d.today_date_used || d.today)}`,
      (d.today_matches || []).length
        ? `<div class="match-cards">${d.today_matches.map(matchCard).join('')}</div>`
        : emptyState('Bu tarihte radar maçı yok', 'Seçili ligde bu tarih için iki takımın da yeterli saha örneklemi bulunan fikstür yok. Günlük Bülten sayfasından başka bir tarih seçebilirsiniz.', '<a class="chip" href="#/daily">Günlük Bülten →</a>'),
      'Potansiyel puanı geçmiş ortalamalara dayanır; olasılık değildir',
      '<a class="panel-link" href="#/potential">Tüm potansiyel →</a>')}
  </div>
  <div class="grid-2 mt">
    ${panel('Kart Kralları',
      tableBlock({
        id: 'ov_cards', rows: d.card_top || [],
        columns: [
          { key: 'rank', label: '#', width: '36px', render: (r) => rankBadge(r.rank) },
          { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
          { key: 'cards_avg', label: 'Kart ort.', render: (r) => `<span class="val-mid">${fmt(r.cards_avg)}</span>` },
          { key: 'yellow_avg', label: 'Sarı', render: (r) => fmt(r.yellow_avg) },
          { key: 'red_avg', label: 'Kırmızı', render: (r) => fmt(r.red_avg) },
          { key: 'over35_pct', label: '3.5 üst', render: (r) => pctFmt(r.over35_pct) },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
        ],
        pageSize: 8, search: false, compact: true, emptyText: 'Kart verisi yok.',
      }),
      `Sarı + kırmızı · ${fmt0((d.card_top || []).length)} takım`,
      '<a class="panel-link" href="#/cards">Kart analizi →</a>', true)}
    ${panel('Tekrar Eden Trendler',
      (d.top_trends || []).length
        ? `<div class="trend-grid" style="grid-template-columns:1fr">${d.top_trends.slice(0, 4).map(trendCard).join('')}</div>`
        : `<div class="chart-empty">%50 üzeri tekrar eden trend bulunamadı.</div>`,
      'En az 5 geçerli maç · en az 3 tekrar',
      '<a class="panel-link" href="#/trends">Tüm trendler →</a>')}
  </div>
  <div class="mt">${callout((d.notes || []).map(esc).join('<br>'), '')}</div>`;
}
function thresholdLabel() { return `${state.threshold}+`; }

/* ============================================================
   SAYFA: GÜNLÜK BÜLTEN
   ============================================================ */
function renderDaily(d) {
  const fixtures = d.fixtures || [];
  const results = d.results || [];
  return `${pageHead(`Günlük Bülten · ${dateLong(d.date)}`,
    'Kaynak fikstürleri ve oynanmış sonuçlar. Potansiyel hesabı için iki takımın da yeterli saha örneklemi gerekir; yetersizse kart açıkça boş gösterilir.',
    `<span class="chip green">${fmt0(d.fixture_count)} fikstür</span>
     <span class="chip purple">${fmt0(d.result_count)} sonuç</span>
     <span class="chip">${esc(leagueName())}</span>`)}
  ${dateNav(d)}
  <div class="mt">
    ${panel('Fikstürler',
      fixtures.length
        ? `<div class="match-cards">${fixtures.map(matchCard).join('')}</div>`
        : emptyState('Bu tarihte fikstür yok', 'Seçilen tarihte ve ligde kaynakta fikstür bulunmuyor. Tarih şeridinden başka bir gün seçin.', ''),
      `${dateLong(d.date)} · ${fmt0(fixtures.length)} maç`)}
  </div>
  <div class="mt">
    ${panel('Oynanmış Sonuçlar',
      results.length
        ? tableBlock({
          id: 'daily_results', rows: results,
          columns: [
            { key: 'time', label: 'Saat', render: (r) => timeShort(r.time) },
            { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
            { key: 'home', label: 'Maç', render: (r) => `<span class="match-teams" style="min-width:200px"><span class="mt-line"><span class="mt-name">${esc(r.home)}</span></span><span class="mt-line"><span class="mt-name">${esc(r.away)}</span></span></span>` },
            { key: 'score', label: 'Skor', render: (r) => `<span class="score-pill">${esc(r.score)}</span>` },
            { key: 'corners', label: 'Korner', render: (r) => r.corners ? esc(r.corners) : '<span class="dim tiny">veri yok</span>' },
            { key: 'total_corners', label: 'Toplam', render: (r) => r.total_corners === null ? '<span class="dim tiny">—</span>' : `<strong>${fmt0(r.total_corners)}</strong>` },
            { key: 'total_cards', label: 'Kart', render: (r) => r.total_cards === null ? '<span class="dim tiny">—</span>' : fmt0(r.total_cards) },
          ],
          pageSize: 30, search: true, compact: true, emptyText: 'Bu tarihte sonuç yok.',
        })
        : emptyState('Bu tarihte oynanmış maç yok', 'Kaynakta bu tarih için bitmiş maç kaydı bulunmuyor.', ''),
      'Korner ve kart alanları yalnızca kaynakta doluysa gösterilir')}
  </div>
  <div class="mt">${callout('Tarih seçimi üst çubuktaki <strong>Tarih</strong> alanından da yapılabilir. Kaynakta maç olmayan günlerde tablo boş kalır; örnek veri üretilmez.', '')}</div>`;
}

/* ============================================================
   SAYFA: KORNER LİGİ
   ============================================================ */
function renderLeague(d) {
  const rows = d.rows || [];
  return `${pageHead(`Korner Ligi · ${esc(d.scope_label || 'Genel')}`,
    'Puan: takımın maç başına kazandığı korner eşiğin altında değilse 3 puan. Sıralama puan, averaj, toplam korner, ortalama ve eşik üstü yüzdesine göre yapılır.',
    `<span class="chip purple">${fmt0(d.count)} takım</span>
     <span class="chip">Eşik ${thresholdLabel()}</span>
     <span class="chip yellow">${fmt0(d.excluded_teams_no_corner_data)} takım korner verisiz</span>
     <span class="chip">${esc(leagueName())}</span>`,
    scopeTabs(d.scope || 'overall'))}
  ${podiumCards(rows, 'avg_for', 'Ortalama', 'corners_for', 'Korner')}
  ${panel('Puan Durumu',
    tableBlock({
      id: 'league_table', rows,
      columns: cornerColumns(state.threshold, state.league === 'all'),
      pageSize: 30, search: true, compact: false,
      emptyText: 'Bu ligde korner verisi olan takım bulunmuyor.',
    }),
    `${fmt0(d.count)} takım · ${esc(d.scope_label || '')}`, '', true)}
  <div class="mt">${callout(esc(d.note || ''), 'warn')}</div>`;
}

/* ============================================================
   SAYFA: İÇ SAHA / DEPLASMAN TOP LİST
   ============================================================ */
function renderToplist(d) {
  const rows = d.rows || [];
  const isHome = (d.scope || state.page) === 'home';
  return `${pageHead(`${isHome ? 'İç Saha' : 'Deplasman'} Top List · ${esc(d.scope_label || '')}`,
    d.note || 'En az 2 korner verili maçı olan takımlar sıralanır. Değerler yalnızca ilgili sahada oynanan maçlardan hesaplanır.',
    `<span class="chip purple">${fmt0(d.count)} takım</span>
     <span class="chip">Eşik ${thresholdLabel()}</span>
     <span class="chip">${esc(leagueName())}</span>`,
    `<a class="chip" href="#/${isHome ? 'away' : 'home'}">${isHome ? 'Deplasman listesi →' : 'İç saha listesi →'}</a>`)}
  ${podiumCards(rows, 'avg_for', 'Ortalama', 'corners_for', 'Korner')}
  <div class="grid-2">
    ${panel(isHome ? 'Ev Sahibi Korner Gücü' : 'Deplasman Korner Gücü',
      barList(rows.slice(0, 10).map((r) => ({ label: r.team, value: r.avg_for })), { digits: 2 }),
      'Maç başına kazanılan korner', '', false)}
    ${panel('Averaj ve Eşik Başarısı',
      barList(rows.slice(0, 10).map((r) => ({ label: r.team, value: r.hit_pct })), { unit: '%', digits: 1 }),
      `${thresholdLabel()} korner kazanma yüzdesi`, '', false)}
  </div>
  <div class="mt">
    ${panel('Sıralama Tablosu',
      tableBlock({
        id: `toplist_${d.scope || 'overall'}`, rows,
        columns: cornerColumns(state.threshold, state.league === 'all'),
        pageSize: 25, search: true, emptyText: 'Yeterli örnekleme sahip takım yok.',
      }), `${fmt0(d.count)} takım`, '', true)}
  </div>`;
}

/* ============================================================
   SAYFA: POTANSİYEL MAÇLAR
   ============================================================ */
function renderPotential(d) {
  const rows = d.rows || [];
  rows.forEach((r, i) => { r.rank = i + 1; });
  const high = rows.filter((r) => (r.potential_score || 0) >= 60).length;
  const avgExp = rows.length ? rows.reduce((s, r) => s + (r.expected_total || 0), 0) / rows.length : null;
  return `${pageHead('Potansiyel Maçlar',
    'Geçmiş iç saha / deplasman korner ortalamalarından beklenen toplam üretilir. Puan 0-100 ölçeğindedir; olasılık veya garanti değildir. Yetersiz örneklemde satır üretilmez.',
    `<span class="chip purple">${fmt0(rows.length)} maç</span>
     <span class="chip green">${fmt0(high)} yüksek puanlı</span>
     <span class="chip">Ort. beklenti ${fmt(avgExp)}</span>
     <span class="chip">Eşik ${thresholdLabel()}</span>
     <span class="chip">${esc(leagueName())}</span>`)}
  <div class="kpi-grid k4">
    ${kpi('Radar Maçı', fmt0(rows.length), 'yeterli örneklemli fikstür', 'search', 'purple')}
    ${kpi('≥ 60 Potansiyel', fmt0(high), 'yüksek ölçekli aday', 'bolt', 'green')}
    ${kpi('Ortalama Beklenti', fmt(avgExp), 'maç toplamı korner', 'up', '')}
    ${kpi('En Yüksek', fmt(rows[0]?.potential_score), rows[0] ? `${esc(rows[0].home)} – ${esc(rows[0].away)}` : 'aday yok', 'target', 'yellow')}
  </div>
  ${panel('Radar Tablosu',
    tableBlock({
      id: 'potential_table', rows,
      columns: [
        { key: 'rank', label: '#', width: '38px', render: (r) => rankBadge(r.rank) },
        { key: 'home', label: 'Maç', render: (r) => matchCell(r), value: (r) => `${r.home} ${r.away}` },
        { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
        { key: 'date', label: 'Tarih', render: (r) => `${dateShort(r.date)} ${timeShort(r.time)}` },
        { key: 'expected_total', label: 'Beklenen', render: (r) => `<strong class="val-good">${fmt(r.expected_total)}</strong>` },
        { key: 'potential_score', label: 'Puan', render: (r) => powerBar(r.potential_score, r.sample) },
        { key: 'confidence', label: 'Güven', render: (r) => confChip(r.confidence, r.confidence_tr) },
        { key: 'home_avg', label: 'Ev ort.', render: (r) => fmt(r.home_avg) },
        { key: 'away_avg', label: 'Dep. ort.', render: (r) => fmt(r.away_avg) },
        { key: 'recent5_avg', label: 'Son 5', render: (r) => fmt(r.recent5_avg) },
        { key: 'recent10_avg', label: 'Son 10', render: (r) => fmt(r.recent10_avg) },
        { key: 'card_expected', label: 'Kart bekl.', render: (r) => r.card_expected === null ? '<span class="dim">—</span>' : `<span class="val-mid">${fmt(r.card_expected)}</span>` },
        { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
      ],
      pageSize: 25, search: true, emptyText: 'Bu filtrede yeterli örnekleme sahip fikstür yok.',
      onRow: (r) => openMatch(r.id),
    }),
    `${fmt0(rows.length)} maç · potansiyel puanı sıralı`,
    '<button class="chip" data-retry>Yenile</button>', true)}
  <div class="mt">${callout(esc(rows[0]?.explanation || 'Beklenen ev korneri = (ev sahibinin iç saha korner ortalaması + deplasmanın deplasmanda verdiği korner ortalaması) / 2. Deplasman için tersi uygulanır.'), 'purple')}</div>
  <div class="note-line">${esc(d.note || '')}</div>`;
}

/* ============================================================
   SAYFA: 8.5 / 7.5 ÜST
   ============================================================ */
function renderOver(d) {
  const rows = d.rows || [];
  rows.forEach((r, i) => { r.rank = i + 1; });
  const avgRate = rows.length ? rows.reduce((s, r) => s + (r.line_rate || 0), 0) / rows.length : null;
  const avgExp = rows.length ? rows.reduce((s, r) => s + (r.expected_total || 0), 0) / rows.length : null;
  const strong = rows.filter((r) => (r.line_rate || 0) >= 70).length;
  return `${pageHead(`${d.line} Üst Korner`,
    `${d.line} üstü, maç toplamında en az ${Math.floor(d.line) + 1} korner anlamına gelir. Oran; ev sahibinin iç saha ve deplasmanın deplasman örneklemi ile iki takımın son 10 maçının birleşiminden hesaplanır.`,
    `<span class="chip purple">${fmt0(rows.length)} maç</span>
     <span class="chip green">${fmt0(strong)} aday ≥ %70</span>
     <span class="chip">Ort. oran ${pctFmt(avgRate)}</span>
     <span class="chip">Ort. beklenti ${fmt(avgExp)}</span>
     <span class="chip">${esc(leagueName())}</span>`)}
  ${panel(`${d.line} Üst Radar Tablosu`,
    tableBlock({
      id: `over_${String(d.line).replace('.', '')}`, rows,
      columns: [
        { key: 'rank', label: '#', width: '38px', render: (r) => rankBadge(r.rank) },
        { key: 'home', label: 'Maç', render: (r) => matchCell(r), value: (r) => `${r.home} ${r.away}` },
        { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
        { key: 'date', label: 'Tarih', render: (r) => `${dateShort(r.date)} ${timeShort(r.time)}` },
        { key: 'line_rate', label: 'Model oran', render: (r) => `<span class="pill-score ${powerClass(r.line_rate)}">${fmt(r.line_rate)}%</span>` },
        { key: 'venue_rate', label: 'Saha oranı', render: (r) => pctFmt(r.venue_rate) },
        { key: 'recent_rate', label: 'Form oranı', render: (r) => pctFmt(r.recent_rate) },
        { key: 'venue_sample', label: 'Saha n', render: (r) => `${fmt0(r.venue_hits)}/${fmt0(r.venue_sample)}` },
        { key: 'recent_sample', label: 'Form n', render: (r) => `${fmt0(r.recent_hits)}/${fmt0(r.recent_sample)}` },
        { key: 'expected_total', label: 'Beklenen', render: (r) => fmt(r.expected_total) },
        { key: 'confidence', label: 'Güven', render: (r) => confChip(r.confidence, r.confidence_tr) },
        { key: 'potential_score', label: 'Puan', render: (r) => scorePill(r.potential_score) },
      ],
      pageSize: 25, search: true, emptyText: 'Bu eşik için yeterli örneklemli maç yok.',
      onRow: (r) => openMatch(r.id),
    }), `${fmt0(rows.length)} maç · tarihsel gerçekleşme`, '', true)}
  <div class="mt">${callout(esc(d.note || ''), 'warn')}</div>`;
}

/* ============================================================
   SAYFA: İLK YARI KORNER
   ============================================================ */
function renderFirstHalf(d) {
  const rows = d.rows || [];
  const against = d.against_rows || [];
  const coverage = d.total_matches ? (d.coverage_matches / d.total_matches) * 100 : null;
  const header = pageHead('İlk Yarı Korner',
    'İlk yarı / ikinci yarı korner kırılımı yalnızca kaynağın sağladığı liglerde bulunur. Veri yoksa tablo boş kalır; sıfır varsayılmaz ve uydurma değer üretilmez.',
    `<span class="chip ${d.available ? 'green' : 'yellow'}">${fmt0(d.coverage_matches)} / ${fmt0(d.total_matches)} maç kapsam</span>
     <span class="chip">Kapsam ${pctFmt(coverage)}</span>
     <span class="chip">${esc(leagueName())}</span>`);
  if (!d.available) {
    return `${header}
    <div class="grid-2">
      ${panel('Veri Kapsamı',
        `<div class="stat-strip">
          <div class="stat-box"><span>Toplam bitmiş maç</span><strong>${fmt0(d.total_matches)}</strong><small>seçili kapsam</small></div>
          <div class="stat-box"><span>İlk yarı verili</span><strong>${fmt0(d.coverage_matches)}</strong><small>kaynakta dolu</small></div>
          <div class="stat-box"><span>Kapsam oranı</span><strong>${pctFmt(coverage)}</strong><small>kırılım mevcut</small></div>
        </div>
        <div class="note-line">Kaynak derlemesinde <code>home_corners_1h</code>, <code>away_corners_1h</code>, <code>home_corners_2h</code> ve <code>away_corners_2h</code> alanları boş. Bu sayfa, kaynak bu alanları doldurduğunda otomatik olarak tablo üretir.</div>`,
        'Gerçek kapsam · boş alan sıfır değildir')}
      ${panel('Neden Boş?',
        emptyState('İlk yarı korner verisi yok', 'open-matchday derlemesinde bu sezon için ilk yarı korner kırılımı bulunmuyor. Cornerstats hiçbir değeri tahminle doldurmaz; kapsam dışı veri gösterilmez.', '<a class="chip" href="#/sources">Veri kaynaklarını incele →</a>'),
        'Dürüst boş durum')}
    </div>
    <div class="mt">${callout(esc(d.note || ''), 'warn')}</div>`;
  }
  return `${header}
  <div class="grid-2">
    ${panel('İlk Yarıda En Çok Korner Kazananlar',
      tableBlock({
        id: 'fh_for', rows,
        columns: [
          { key: 'rank_for', label: '#', width: '36px', render: (r) => rankBadge(r.rank_for) },
          { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
          { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
          { key: 'fh_for_avg', label: '1Y korner', render: (r) => `<span class="val-good">${fmt(r.fh_for_avg)}</span>` },
          { key: 'fh_against_avg', label: '1Y yenen', render: (r) => fmt(r.fh_against_avg) },
          { key: 'fh_total_avg', label: '1Y toplam', render: (r) => fmt(r.fh_total_avg) },
          { key: 'fh_2plus_pct', label: '2+ %', render: (r) => pctFmt(r.fh_2plus_pct) },
          { key: 'fh_share_pct', label: 'Pay', render: (r) => pctFmt(r.fh_share_pct) },
        ],
        pageSize: 20, search: true, emptyText: 'İlk yarı verisi yok.',
      }), `${fmt0(rows.length)} takım`, '', true)}
    ${panel('İlk Yarıda En Çok Korner Verenler',
      tableBlock({
        id: 'fh_against', rows: against,
        columns: [
          { key: 'rank_against', label: '#', width: '36px', render: (r) => rankBadge(r.rank_against) },
          { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
          { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
          { key: 'fh_against_avg', label: '1Y yenen', render: (r) => `<span class="val-bad">${fmt(r.fh_against_avg)}</span>` },
          { key: 'fh_for_avg', label: '1Y korner', render: (r) => fmt(r.fh_for_avg) },
          { key: 'fh_total_avg', label: '1Y toplam', render: (r) => fmt(r.fh_total_avg) },
          { key: 'fh_3plus_pct', label: '3+ %', render: (r) => pctFmt(r.fh_3plus_pct) },
          { key: 'fh_share_pct', label: 'Pay', render: (r) => pctFmt(r.fh_share_pct) },
        ],
        pageSize: 20, search: true, emptyText: 'İlk yarı verisi yok.',
      }), `${fmt0(against.length)} takım`, '', true)}
  </div>
  <div class="mt">${callout(esc(d.note || ''), '')}</div>`;
}

/* ============================================================
   SAYFA: KART ANALİZİ
   ============================================================ */
function renderCards(d) {
  const rows = d.rows || [];
  const against = d.opponent_rows || [];
  const distItems = Object.entries(d.distribution || {}).map(([k, v]) => ({ label: `${k} kart`, value: v }));
  const totalMatches = distItems.reduce((s, x) => s + x.value, 0);
  const note = `<div class="note-line">${esc(d.note || '')}</div>`;
  if (!d.available) {
    return `${pageHead('Kart Analizi', 'Kaynakta kart alanları dolu değil.', `<span class="chip yellow">Kart verisi yok</span>`)}
      ${panel('Veri Yok', emptyState('Kart verisi bulunmuyor', 'Seçili kapsamda dört kart alanı da dolu olan maç yok. Değer uydurulmaz.', ''), 'Dürüst boş durum')}
      ${note}`;
  }
  return `${pageHead('Kart Analizi',
    'Sarı ve kırmızı kartlar birlikte sayılır. Kart oranları yalnızca dört kart alanı da dolu olan maçlardan hesaplanır; ilk yarı kart kırılımı kaynakta yoktur.',
    `<span class="chip purple">${fmt0(rows.length)} takım</span>
     <span class="chip green">${fmt0(totalMatches)} kart verili maç</span>
     <span class="chip yellow">1Y kart verisi yok</span>
     <span class="chip">${esc(leagueName())}</span>`)}
  <div class="grid-2-1">
    ${panel('Kart Dağılımı',
      barList(distItems, { unit: ' maç', digits: 0 }),
      `Maç toplamı kart dağılımı · ${fmt0(totalMatches)} maç`)}
    ${panel('İlk Yarı Kartı',
      emptyState('Kaynak sağlamıyor', d.first_half_cards_note || 'İlk yarı kart kırılımı yok; sıfır varsayılmadı.', ''),
      'Veri uydurulmaz')}
  </div>
  <div class="stack mt">
    ${panel('En Disiplinsiz Takımlar',      tableBlock({
        id: 'cards_table', rows,
        columns: [
          { key: 'rank', label: '#', width: '36px', render: (r) => rankBadge(r.rank) },
          { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
          { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
          { key: 'cards_avg', label: 'Kart ort.', render: (r) => `<span class="val-mid">${fmt(r.cards_avg)}</span>` },
          { key: 'yellow_avg', label: 'Sarı', render: (r) => fmt(r.yellow_avg) },
          { key: 'red_avg', label: 'Kırmızı', render: (r) => fmt(r.red_avg) },
          { key: 'match_cards_avg', label: 'Maç ort.', render: (r) => fmt(r.match_cards_avg) },
          { key: 'over25_pct', label: '2.5+', render: (r) => pctFmt(r.over25_pct) },
          { key: 'over35_pct', label: '3.5+', render: (r) => pctFmt(r.over35_pct) },
          { key: 'over45_pct', label: '4.5+', render: (r) => pctFmt(r.over45_pct) },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
        ],
        pageSize: 20, search: true, emptyText: 'Kart verisi yok.',
      }), 'Takımın kendi gördüğü kartlar', '', true)}
    ${panel('Rakibe En Çok Kart Verenler',
      tableBlock({
        id: 'cards_opp_table', rows: against,
        columns: [
          { key: 'rank_opp', label: '#', width: '36px', render: (r) => rankBadge(r.rank_opp) },
          { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
          { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
          { key: 'opp_cards_avg', label: 'Rakip kart', render: (r) => `<span class="val-bad">${fmt(r.opp_cards_avg)}</span>` },
          { key: 'cards_avg', label: 'Kendi', render: (r) => fmt(r.cards_avg) },
          { key: 'match_cards_avg', label: 'Maç ort.', render: (r) => fmt(r.match_cards_avg) },
          { key: 'over35_pct', label: '3.5+', render: (r) => pctFmt(r.over35_pct) },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
        ],
        pageSize: 20, search: true, emptyText: 'Kart verisi yok.',
      }), 'Takımın rakibine gördürdüğü kartlar', '', true)}
  </div>
  <div class="mt">${callout(esc(d.note || ''), '')}</div>`;
}

/* ============================================================
   SAYFA: GOL + KORNER + KART
   ============================================================ */
function renderCombos(d) {
  const history = d.history || [];
  const rows = d.rows || [];
  rows.forEach((r, i) => { r.rank = i + 1; });
  const definitions = d.definitions || {};
  const bestLabel = (key) => definitions[key] || key;
  return `${pageHead('Gol + Korner + Kart',
    'Tarihsel kombinasyon oranları ve fikstür bazlı tekrar eğilimleri. Satırlardaki oran, iki takımın son 10 maçındaki gerçek kombinasyon tekrarlarından hesaplanır; düşük örneklem güvenilir değildir.',
    `<span class="chip purple">${fmt0(rows.length)} fikstür</span>
     <span class="chip green">${fmt0(history[0]?.matches)} geçmiş maç</span>
     <span class="chip">${esc(leagueName())}</span>`)}
  ${panel('Tarihsel Kombinasyon Oranları',
    `<div class="combo-cards">${history.map((h) => `
      <div class="combo-card">
        <div class="cc-label">${esc(h.label)}</div>
        <div class="cc-val">${pctFmt(h.pct)}</div>
        <div class="cc-sub">${fmt0(h.hits)} / ${fmt0(h.matches)} maç</div>
        <div class="cc-bar"><i style="width:${Math.max(0, h.pct || 0)}%"></i></div>
      </div>`).join('')}</div>
    <div class="note-line">${history.map((h) => `${esc(h.label)}: ${esc(h.description)}`).join(' · ')}</div>`,
    'Tüm bitmiş maçlar · korner ve kart alanları dolu')}
  <div class="mt">
    ${panel('Fikstür Kombinasyon Tablosu',
      tableBlock({
        id: 'combos_table', rows,
        columns: [
          { key: 'rank', label: '#', width: '38px', render: (r) => rankBadge(r.rank) },
          { key: 'home', label: 'Maç', render: (r) => matchCell(r), value: (r) => `${r.home} ${r.away}` },
          { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
          { key: 'date', label: 'Tarih', render: (r) => `${dateShort(r.date)} ${timeShort(r.time)}` },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
          { key: 'all', label: 'Üçü birlikte', render: (r) => `<span class="pill-score ${powerClass(r.rates?.all)}">${pctFmt(r.rates?.all)}</span>`, value: (r) => r.rates?.all },
          { key: 'goal_corner', label: 'Gol+8K', render: (r) => pctFmt(r.rates?.goal_corner), value: (r) => r.rates?.goal_corner },
          { key: 'goal_card', label: 'Gol+3Kart', render: (r) => pctFmt(r.rates?.goal_card), value: (r) => r.rates?.goal_card },
          { key: 'corner_card', label: '8K+3Kart', render: (r) => pctFmt(r.rates?.corner_card), value: (r) => r.rates?.corner_card },
          { key: 'best', label: 'En güçlü', render: (r) => `<span class="chip purple">${esc(bestLabel(r.best))}</span>` },
          { key: 'confidence', label: 'Güven', render: (r) => confChip(r.confidence, r.confidence_tr) },
        ],
        pageSize: 25, search: true, emptyText: 'Yeterli kombinasyon örneklemi olan fikstür yok.',
        onRow: (r) => openMatch(r.id),
      }), `${fmt0(rows.length)} fikstür · en az 4 geçerli geçmiş maç`, '', true)}
  </div>
  <div class="mt">${callout(esc(d.note || ''), 'warn')}</div>`;
}

/* ============================================================
   SAYFA: TRENDLER
   ============================================================ */
function renderTrends(d) {
  const allRows = d.rows || [];
  const defs = d.definitions || [];
  const key = state.ui.trendKey;
  const rows = key === 'all' ? allRows : allRows.filter((r) => r.trend === key);
  const filter = `<div class="chip-row" style="margin-bottom:12px">
    <button class="chip ${key === 'all' ? 'active' : ''}" data-trend-key="all">Tümü (${fmt0(allRows.length)})</button>
    ${defs.map((t) => `<button class="chip ${key === t.key ? 'active' : ''}" data-trend-key="${attr(t.key)}" title="${attr(t.description)}">${esc(t.label)}</button>`).join('')}
  </div>`;
  return `${pageHead('Tekrar Eden Trendler',
    'Yalnızca en az 5 geçerli maçta en az 3 kez tekrarlanan ve %50 üzeri gerçekleşen eğilimler listelenir. Tek seferlik olaylar trend sayılmaz.',
    `<span class="chip purple">${fmt0(allRows.length)} trend</span>
     <span class="chip">${fmt0(rows.length)} filtreli</span>
     <span class="chip">${esc(leagueName())}</span>`)}
  ${filter}
  ${rows.length ? `<div class="trend-grid">${trendCardRows(rows, key).map(trendCard).join('')}</div>` : emptyState('Bu trend filtresinde kayıt yok', 'Seçili ligde ve trend türünde eşikleri geçen takım bulunmuyor. Filtreyi değiştirin veya ligi genişletin.', '')}
  <div class="mt">
    ${panel('Trend Tablosu',
      tableBlock({
        id: 'trends_table', rows,
        columns: [
          { key: 'team', label: 'Takım', render: (r) => teamCell(r.team, r.folder) },
          { key: 'league_name', label: 'Lig', render: (r) => leagueTag(r) },
          { key: 'label', label: 'Trend', render: (r) => `<span class="chip purple">${esc(r.label)}</span>` },
          { key: 'pct', label: 'Oran', render: (r) => `<span class="pill-score ${powerClass(r.pct)}">${fmt(r.pct)}%</span>` },
          { key: 'hits', label: 'Tekrar', render: (r) => `${fmt0(r.hits)}/${fmt0(r.sample)}` },
          { key: 'last5_hits', label: 'Son 5', render: (r) => `${fmt0(r.last5_hits)}/${fmt0(r.last5_sample)}` },
          { key: 'last10_hits', label: 'Son 10', render: (r) => `${fmt0(r.last10_hits)}/${fmt0(r.last10_sample)}` },
          { key: 'home_hits', label: 'İç saha', render: (r) => `${fmt0(r.home_hits)}/${fmt0(r.home_sample)}` },
          { key: 'away_hits', label: 'Deplasman', render: (r) => `${fmt0(r.away_hits)}/${fmt0(r.away_sample)}` },
          { key: 'last_date', label: 'Son maç', render: (r) => dateShort(r.last_date) },
        ],
        pageSize: 30, search: true, emptyText: 'Trend bulunamadı.',
      }), `${fmt0(rows.length)} kayıt`, '', true)}
  </div>
  <div class="mt">${callout(esc(d.note || ''), '')}
    <div class="note-line">${defs.map((t) => `<strong>${esc(t.label)}</strong>: ${esc(t.description)}`).join('<br>')}</div>
  </div>`;
}

/* ============================================================
   SAYFA: BAŞARI PERFORMANSI
   ============================================================ */
function windowBox(label, w) {
  return `<div class="stat-box"><span>${label}</span><strong>${pctFmt((w || {}).accuracy)}</strong><small>${fmt0((w || {}).correct)}/${fmt0((w || {}).total)} doğru</small></div>`;
}
function renderPerformance(d) {
  const overall = d.overall || {};
  const w = d.windows || {};
  const daily = (d.daily || []).map((x) => ({ label: dateShort(x.date), value: x.accuracy }));
  return `${pageHead('Başarı Performansı',
    'Walk-forward geri test: her tahmin yalnızca o maçtan önce oynanmış saha maçlarıyla üretilir. Aynı günün sonuçları tahmine sızdırılmaz. Bu geçmiş doğrulamadır; canlı bahis tavsiyesi değildir.',
    `<span class="chip green">8.5 üst · ${pctFmt(overall.accuracy)} isabet</span>
     <span class="chip">${fmt0(overall.total)} tahmin</span>
     <span class="chip yellow">Ort. hata ${fmt(overall.avg_error)}</span>
     <span class="chip">${stamp(d.generated_at)}</span>`)}
  <div class="kpi-grid">
    ${kpi('Genel İsabet', pctFmt(overall.accuracy), `${fmt0(overall.correct)} doğru · ${fmt0(overall.wrong)} yanlış`, 'target', 'green')}
    ${kpi('Tahmin Sayısı', fmt0(overall.total), '8.5 üst modeli', 'layers', 'purple')}
    ${kpi('Ortalama Hata', fmt(overall.avg_error), 'korner · mutlak', 'pulse', 'yellow')}
    ${kpi('Son 7 Gün', pctFmt((w.last7 || {}).accuracy), `${fmt0((w.last7 || {}).total)} tahmin`, 'calendar', '')}
    ${kpi('Son 30 Gün', pctFmt((w.last30 || {}).accuracy), `${fmt0((w.last30 || {}).total)} tahmin`, 'clock', '')}
    ${kpi('Son 100', pctFmt((w.last100 || {}).accuracy), `${fmt0((w.last100 || {}).total)} tahmin`, 'check', 'purple')}
  </div>
  <div class="grid-2">
    ${panel('Model Bazında Doğruluk',
      tableBlock({
        id: 'perf_kind', rows: d.by_kind || [],
        columns: [
          { key: 'label', label: 'Model' },
          { key: 'total', label: 'Tahmin', render: (r) => fmt0(r.total) },
          { key: 'correct', label: 'Doğru', render: (r) => `<span class="val-good">${fmt0(r.correct)}</span>` },
          { key: 'wrong', label: 'Yanlış', render: (r) => `<span class="val-bad">${fmt0(r.wrong)}</span>` },
          { key: 'accuracy', label: 'İsabet', render: (r) => `<span class="pill-score ${powerClass(r.accuracy)}">${pctFmt(r.accuracy)}</span>` },
        ],
        pageSize: 5, search: false, compact: true, emptyText: 'Tahmin yok.',
      }), 'Walk-forward · 3 model', '', true)}
    ${panel('Kalibrasyon',
      tableBlock({
        id: 'perf_cal', rows: d.calibration || [],
        columns: [
          { key: 'bucket', label: 'Potansiyel bandı' },
          { key: 'sample', label: 'n', render: (r) => fmt0(r.sample) },
          { key: 'hits', label: '8.5 üst', render: (r) => fmt0(r.hits) },
          { key: 'pct', label: 'Gerçekleşme', render: (r) => `<span class="pill-score ${powerClass(r.pct)}">${pctFmt(r.pct)}</span>` },
        ],
        pageSize: 6, search: false, compact: true, emptyText: 'Kalibrasyon verisi yok.',
      }), 'Puan bandına göre gerçekleşen 8.5 üst oranı', '', true)}
  </div>
  <div class="mt">
    ${panel('Son 30 Gün · Günlük İsabet',
      lineChart(daily, { unit: '%', emptyText: 'Son 30 günde tahmin üretilmedi.', maxY: 100 }),
      'Yalnızca tahmin yapılan günler gösterilir; boşluklar veri yokluğudur')}
  </div>
  <div class="mt">
    ${panel('Yöntem',
      `<div class="stat-strip">${windowBox('Son 7 gün', w.last7)}${windowBox('Son 30 gün', w.last30)}${windowBox('Son 100', w.last100)}</div>
       <div class="note-line">${esc(d.methodology || '')}</div>`,
      'Veri sızıntısını önleyen günlük walk-forward')}
  </div>
  <div class="mt">${callout('Doğruluk oranı geçmiş verinin modellenmesidir. Gelecek maçlar için garanti değildir; düşük örneklemli liglerde dalgalanma yüksektir.', 'warn')}</div>`;
}

/* ============================================================
   SAYFA: VERİ KAYNAKLARI
   ============================================================ */
function statusChip(status) {
  const map = { downloaded: ['ok', 'indirildi'], not_modified: ['ok', 'değişmedi'], failed: ['err', 'hata'], not_found: ['warn', 'yok'], blocked: ['err', 'engellendi'], cached: ['muted', 'önbellek'] };
  const [cls, label] = map[status] || ['muted', status || '—'];
  return `<span class="status ${cls}">${esc(label)}</span>`;
}
function renderSources(d) {
  const q = d.quality || {};
  const qq = q.quality || {};
  const run = d.last_run || {};
  const counts = d.counts || {};
  const entries = d.entries || [];
  const scraper = d.scraper || {};
  const qualityBoxes = [
    ['Keşfedilen lig', fmt0(q.leagues_discovered)],
    ['İndirilen dosya', fmt0(q.fixtures_downloaded)],
    ['Bitmiş maç', fmt0(q.finished_matches)],
    ['Kornerli maç', fmt0(q.finished_matches_with_corners)],
    ['Kart verili maç', fmt0(q.finished_matches_with_cards)],
    ['1Y kornerli maç', fmt0(q.finished_matches_with_1h_corners)],
    ['Korner verisiz', fmt0(q.missing_corner_matches)],
    ['Parse hatası', fmt0(q.parse_error_count)],
  ];
  return `${pageHead('Veri Kaynakları',
    'Tüm veri ücretsiz açık CSV deposundan gelir. API anahtarı, çerez, token, proxy veya üyelik kullanılmaz. Kaynak sağlamadığı alanlar boş gösterilir.',
    `<span class="chip green">open-matchday</span>
     <span class="chip">0 API anahtarı</span>
     <span class="chip purple">${fmt0(entries.length)} indirme kaydı</span>
     <span class="chip">Derleme ${stamp(d.build_generated_utc)}</span>`)}
  <div class="grid-2-1">
    ${panel('Kaynak ve Lisans',
      `<div class="kv"><span>Depo</span><strong><a href="${attr(d.repo || '')}" target="_blank" rel="noopener">${esc(d.repo || '—')}</a></strong></div>
       <div class="kv"><span>Ham CSV tabanı</span><strong style="font-size:10px">${esc(d.raw_base || '—')}</strong></div>
       <div class="kv"><span>Lisans / atıf</span><strong>${esc(d.license || '—')}</strong></div>
       <div class="kv"><span>İkinci kaynak</span><strong>${esc((d.second_source || {}).name || '—')}</strong></div>
       <div class="kv"><span>Kullanım</span><strong>${esc((d.second_source || {}).usage || '')}</strong></div>
       <div class="note-line">${esc(d.attribution || '')}</div>`,
      'Atıf ve sağlayıcı hakları')}
    ${panel('Scraper Politikası',
      `<div class="stat-strip">
        <div class="stat-box"><span>API anahtarı</span><strong>${scraper.api_key ? 'Var' : 'Yok'}</strong><small>ücretsiz</small></div>
        <div class="stat-box"><span>Çerez / token</span><strong>${scraper.cookies ? 'Var' : 'Yok'}</strong><small>oturum yok</small></div>
        <div class="stat-box"><span>Proxy</span><strong>${scraper.proxy ? 'Var' : 'Yok'}</strong><small>doğrudan</small></div>
        <div class="stat-box"><span>Login</span><strong>${scraper.login ? 'Var' : 'Yok'}</strong><small>üyelik yok</small></div>
      </div>
      <div class="note-line">${esc(scraper.mode || '')}<br>ETag / Last-Modified ile koşullu istek · 429'da Retry-After · 401/403'te kaynak durdurulur · mevcut geçerli veri silinmez.</div>`,
      'Nazik ve koşullu indirme')}
  </div>
  <div class="mt">
    ${panel('Veri Kalitesi ve Kapsam',
      `<div class="stat-strip">${qualityBoxes.map(([l, v]) => `<div class="stat-box"><span>${l}</span><strong>${v}</strong></div>`).join('')}</div>
       <div class="stat-strip" style="margin-top:9px">
         <div class="stat-box"><span>Lig</span><strong>${fmt0(counts.leagues)}</strong><small>SQLite</small></div>
         <div class="stat-box"><span>Takım</span><strong>${fmt0(counts.teams)}</strong><small>SQLite</small></div>
         <div class="stat-box"><span>Fikstür</span><strong>${fmt0(counts.fixtures)}</strong><small>bugün ve sonrası</small></div>
         <div class="stat-box"><span>Korner verili</span><strong>${fmt0(counts.with_corners)}</strong><small>bitmiş maç</small></div>
         <div class="stat-box"><span>Kart verili</span><strong>${fmt0(counts.with_cards)}</strong><small>bitmiş maç</small></div>
         <div class="stat-box"><span>1Y verili</span><strong>${fmt0(counts.with_1h)}</strong><small>bitmiş maç</small></div>
       </div>
       <div class="note-line">Korner invariant ihlali: <strong>${fmt0(qq.corner_invariant_violations)}</strong> · 0-0 kornerli maç: <strong>${fmt0(qq.matches_with_zero_zero_corners)}</strong> · parsersiz satır: <strong>${fmt0(q.parse_error_count)}</strong></div>`,
      'Kalite raporu ve SQLite sayaçları')}
  </div>
  <div class="grid-2 mt">
    ${panel('Devre Dışı Kaynaklar',
      `<ul class="dl-list">${(d.disabled_sources || []).map((s) => `<li><strong>${esc(s.name)}</strong><span>${esc(s.reason)}</span></li>`).join('')}</ul>`,
      'Varsayılan motora bağlı değil')}
    ${panel('Son İndirme Özeti',
      `<div class="stat-strip">
        <div class="stat-box"><span>Denenen</span><strong>${fmt0(run.attempted)}</strong></div>
        <div class="stat-box"><span>İndirilen</span><strong>${fmt0(run.downloaded)}</strong></div>
        <div class="stat-box"><span>Değişmeyen</span><strong>${fmt0(run.not_modified)}</strong></div>
        <div class="stat-box"><span>Hata</span><strong>${fmt0(run.failed)}</strong></div>
        <div class="stat-box"><span>404</span><strong>${fmt0(run.not_found)}</strong></div>
        <div class="stat-box"><span>Önbellek</span><strong>${nf0.format((q.bytes_downloaded || 0) / 1024)} KB</strong></div>
      </div>
      <div class="note-line">Son çalışma: ${stamp((d.entries || [])[0]?.checked_at)} · toplam süre ${fmt(d.elapsed_sec || 0)} sn</div>`,
      'Koşullu istek sonuçları')}
  </div>
  <div class="mt">
    ${panel('İndirme Kayıtları',
      tableBlock({
        id: 'sources_table', rows: entries,
        columns: [
          { key: 'file', label: 'Dosya', render: (r) => `<span title="${attr(r.url || '')}">${esc(r.file || '')}</span>` },
          { key: 'kind', label: 'Tür', render: (r) => `<span class="chip">${esc(r.kind || '—')}</span>` },
          { key: 'league', label: 'Lig', render: (r) => esc(r.league || '—') },
          { key: 'status', label: 'Durum', render: (r) => statusChip(r.status) },
          { key: 'http_status', label: 'HTTP', render: (r) => fmt0(r.http_status) },
          { key: 'bytes', label: 'Bayt', render: (r) => nf0.format(r.bytes || 0) },
          { key: 'etag', label: 'ETag', render: (r) => `<span class="tiny dim" title="${attr(r.etag || '')}">${r.etag ? 'var' : '—'}</span>` },
          { key: 'last_modified', label: 'Last-Modified', render: (r) => r.last_modified ? dateShort(String(r.last_modified).slice(0, 10)) : '<span class="dim">—</span>' },
          { key: 'checked_at', label: 'Kontrol', render: (r) => stamp(r.checked_at) },
        ],
        pageSize: 25, search: true, emptyText: 'İndirme kaydı yok.',
      }), `${fmt0(entries.length)} kayıt · tümü açık kaynak`, '<a class="panel-link" href="#/sources">Yenile →</a>', true)}
  </div>
  <div class="mt">${callout('Kaynak dosyalar <code>cache/raw/</code> altında saklanır. Ağ hatasında son geçerli kopya korunur; boş yanıt veritabanındaki dolu alanların üzerine yazılmaz.', '')}</div>`;
}

/* ============================================================
   SAYFA YÖNLENDİRİCİ
   ============================================================ */
function renderCurrentPage(d) {
  switch (state.page) {
    case 'overview': return renderOverview(d);
    case 'daily': return renderDaily(d);
    case 'league': return renderLeague(d);
    case 'home':
    case 'away': return renderToplist(d);
    case 'potential': return renderPotential(d);
    case 'over85':
    case 'over75': return renderOver(d);
    case 'firsthalf': return renderFirstHalf(d);
    case 'cards': return renderCards(d);
    case 'combos': return renderCombos(d);
    case 'trends': return renderTrends(d);
    case 'performance': return renderPerformance(d);
    case 'sources': return renderSources(d);
    default: return renderOverview(d);
  }
}

/* ============================================================
   MODAL ŞABLONLARI
   ============================================================ */
function scopeStatRow(label, r) {
  return `<tr>
    <td><strong>${label}</strong></td>
    <td class="num">${fmt0(r?.sample)}</td>
    <td class="num"><span class="val-good">${fmt(r?.avg_for)}</span></td>
    <td class="num">${fmt(r?.avg_against)}</td>
    <td class="num">${signed(r?.diff)}</td>
    <td class="num">${fmt0(r?.points)}</td>
    <td class="num">${pctFmt(r?.hit_pct)}</td>
    <td>${formDots(r?.form10, state.threshold)}</td>
  </tr>`;
}
function recentTable(samples, emptyText) {
  if (!samples || !samples.length) return `<div class="chart-empty">${esc(emptyText)}</div>`;
  return `<div class="table-scroll" style="max-height:300px"><table class="tbl sub-table"><thead><tr>
    <th>Tarih</th><th>Rakip</th><th>Saha</th><th class="num">Korner</th><th class="num">Yenen</th><th class="num">Toplam</th><th class="num">Kart</th>
  </tr></thead><tbody>${samples.map((s) => `<tr>
    <td>${dateShort(s.date)}</td><td>${esc(s.opponent)}</td>
    <td>${s.venue === 'home' ? 'İç' : 'Dep'}</td>
    <td class="num"><strong>${fmt0(s.corners_for)}</strong></td>
    <td class="num">${fmt0(s.corners_against)}</td>
    <td class="num">${fmt0(s.total)}</td>
    <td class="num">${s.cards === undefined || s.cards === null ? '<span class="dim">—</span>' : fmt0(s.cards)}</td>
  </tr>`).join('')}</tbody></table></div>`;
}
function teamModalHTML(data) {
  const overall = data.overall || {};
  const trends = data.trends || [];
  return `<div class="team-hero">
      ${teamBadge(data.team, 'xl')}
      <div style="flex:1;min-width:0">
        <div class="th-name">${esc(data.team)}</div>
        <div class="th-sub">${esc(data.league_name || '')} · ${esc(data.country || '')} · Eşik ${data.threshold}+</div>
      </div>
      <div style="text-align:right">
        <div class="eyebrow" style="margin:0">Genel ortalama</div>
        <div style="font-size:1.7rem;font-weight:800;letter-spacing:-.04em">${fmt(overall.avg_for)}</div>
      </div>
    </div>
    <div class="stat-strip">
      <div class="stat-box"><span>Korner verili maç</span><strong>${fmt0(overall.sample)}</strong><small>${fmt0(overall.played)} oynanan</small></div>
      <div class="stat-box"><span>Kazanılan korner</span><strong>${fmt0(overall.corners_for)}</strong><small>toplam</small></div>
      <div class="stat-box"><span>Verilen korner</span><strong>${fmt0(overall.corners_against)}</strong><small>toplam</small></div>
      <div class="stat-box"><span>Eşik üstü</span><strong>${pctFmt(overall.hit_pct)}</strong><small>${data.threshold}+ korner</small></div>
      <div class="stat-box"><span>Puan</span><strong>${fmt0(overall.points)}</strong><small>Tabloya göre</small></div>
    </div>
    <div class="section-title"><h4>Genel / İç Saha / Deplasman</h4><span class="tiny dim">Korner verili maçlar</span></div>
    <div class="table-scroll"><table class="tbl sub-table"><thead><tr>
      <th>Kapsam</th><th class="num">n</th><th class="num">Ort.</th><th class="num">Yenen</th><th class="num">Fark</th><th class="num">Puan</th><th class="num">Eşik %</th><th>Son 10</th>
    </tr></thead><tbody>
      ${scopeStatRow('Genel', data.overall)}
      ${scopeStatRow('İç saha', data.home)}
      ${scopeStatRow('Deplasman', data.away)}
    </tbody></table></div>
    <div class="section-title"><h4>Trendler</h4><span class="tiny dim">${fmt0(trends.length)} kayıt</span></div>
    ${trends.length ? `<div class="chip-row">${trends.slice(0, 10).map((t) => `<span class="chip purple">${esc(t.label)} · ${fmt(t.pct)}% (${fmt0(t.hits)}/${fmt0(t.sample)})</span>`).join('')}</div>` : '<div class="note-line">Eşikleri geçen trend yok.</div>'}
    <div class="section-title"><h4>Son Maçlar</h4><span class="tiny dim">En yeni 15 maç</span></div>
    ${recentTable(data.matches, 'Maç kaydı yok.')}
    <div class="section-title"><h4>İlk Yarı Korner</h4></div>
    ${data.first_half ? `<div class="stat-strip">
        <div class="stat-box"><span>1Y kazanılan</span><strong>${fmt(data.first_half.fh_for_avg)}</strong></div>
        <div class="stat-box"><span>1Y verilen</span><strong>${fmt(data.first_half.fh_against_avg)}</strong></div>
        <div class="stat-box"><span>2Y kazanılan</span><strong>${fmt(data.first_half.sh_for_avg)}</strong></div>
        <div class="stat-box"><span>1Y 2+ %</span><strong>${pctFmt(data.first_half.fh_2plus_pct)}</strong></div>
        <div class="stat-box"><span>1Y 3+ %</span><strong>${pctFmt(data.first_half.fh_3plus_pct)}</strong></div>
      </div>` : `<div class="lineup-note">${icon('warn')} Bu takım için ilk yarı korner kırılımı kaynakta yok. Değer uydurulmadı.</div>`}
    <div class="section-title"><h4>Kart Profili</h4></div>
    ${data.cards ? `<div class="stat-strip">
        <div class="stat-box"><span>Kart ort.</span><strong>${fmt(data.cards.cards_avg)}</strong><small>sarı + kırmızı</small></div>
        <div class="stat-box"><span>Sarı ort.</span><strong>${fmt(data.cards.yellow_avg)}</strong></div>
        <div class="stat-box"><span>Kırmızı ort.</span><strong>${fmt(data.cards.red_avg)}</strong></div>
        <div class="stat-box"><span>Maç 2.5+</span><strong>${pctFmt(data.cards.over25_pct)}</strong></div>
      </div>` : '<div class="note-line">Kart verisi yok.</div>'}
    <div class="section-title"><h4>Diziliş ve Kadro</h4></div>
    <div class="lineup-note">${icon('warn')} ${esc(data.data_note || '')}</div>`;
}
function matchModalHTML(data) {
  const actual = data.actual;
  const potential = data.potential;
  const isFinished = data.status === 'finished';
  const meta = `<div class="chip-row" style="margin-bottom:12px">
      <span class="chip purple">${esc(data.league_name || '')}</span>
      <span class="chip">${dateLong(data.date)} · ${timeShort(data.time)}</span>
      <span class="chip ${isFinished ? 'green' : 'yellow'}">${isFinished ? 'Oynandı' : 'Fikstür'}</span>
      ${data.country ? `<span class="chip">${esc(data.country)}</span>` : ''}
      ${data.source_url ? `<a class="chip" href="${attr(data.source_url)}" target="_blank" rel="noopener">Kaynak satırı ↗</a>` : ''}
    </div>`;
  const hero = `<div class="team-hero" style="justify-content:space-between">
      <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1">${teamBadge(data.home, 'lg')}<div style="min-width:0"><div class="th-name" style="font-size:1rem">${esc(data.home)}</div><div class="th-sub">Ev sahibi</div></div></div>
      <div class="score-pill" style="font-size:1.1rem;min-width:76px;justify-content:center">${actual ? esc(actual.score) : 'vs'}</div>
      <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1;justify-content:flex-end;text-align:right"><div style="min-width:0"><div class="th-name" style="font-size:1rem">${esc(data.away)}</div><div class="th-sub">Deplasman</div></div>${teamBadge(data.away, 'lg')}</div>
    </div>`;
  let body = meta + hero;
  if (actual) {
    body += `<div class="stat-strip" style="margin-top:12px">
      <div class="stat-box"><span>Korner</span><strong>${actual.corners ? `${fmt0(actual.corners.home)}–${fmt0(actual.corners.away)}` : '—'}</strong><small>${actual.corners ? 'toplam ' + fmt0(actual.corners.total) : 'veri yok'}</small></div>
      <div class="stat-box"><span>Kart</span><strong>${actual.cards === null ? '—' : fmt0(actual.cards)}</strong><small>sarı + kırmızı</small></div>
      <div class="stat-box"><span>İlk yarı korner</span><strong>${actual.first_half ? `${fmt0(actual.first_half.home)}–${fmt0(actual.first_half.away)}` : '—'}</strong><small>${actual.first_half ? 'toplam ' + fmt0(actual.first_half.total) : 'kaynakta yok'}</small></div>
      <div class="stat-box"><span>Skor</span><strong>${esc(actual.score)}</strong><small>bitmiş maç</small></div>
    </div>`;
  }
  if (potential) {
    body += `<div class="section-title"><h4>Potansiyel Analiz</h4><span class="tiny dim">Olasılık değil, geçmiş ortalaması</span></div>
    <div class="power" style="margin-bottom:10px">${powerBar(potential.potential_score, potential.sample)}<span style="margin-left:8px">${confChip(potential.confidence, potential.confidence_tr)}</span></div>
    <div class="stat-strip">
      <div class="stat-box"><span>Beklenen ev</span><strong>${fmt(potential.expected_home)}</strong><small>iç saha + rakip</small></div>
      <div class="stat-box"><span>Beklenen dep.</span><strong>${fmt(potential.expected_away)}</strong><small>deplasman + rakip</small></div>
      <div class="stat-box"><span>Beklenen toplam</span><strong>${fmt(potential.expected_total)}</strong><small>korner</small></div>
      <div class="stat-box"><span>Son 5 / 10</span><strong>${fmt(potential.recent5_avg)} / ${fmt(potential.recent10_avg)}</strong><small>iki takım birleşik</small></div>
      <div class="stat-box"><span>Kart beklentisi</span><strong>${potential.card_expected === null ? '—' : fmt(potential.card_expected)}</strong><small>${potential.card_expected === null ? 'veri yok' : 'sarı + kırmızı'}</small></div>
    </div>
    <div class="note-line">${esc(potential.explanation || '')}</div>`;
  } else {
    body += `<div class="lineup-note" style="margin-top:12px">${icon('warn')} ${isFinished ? 'Bu maç oynanmış olduğu için potansiyel analizi üretilmez; yalnızca gerçek sonuç gösterilir.' : 'Bu maç için iki takımın da yeterli saha örneklemi yok. Potansiyel puanı üretilmedi; değer uydurulmadı.'}</div>`;
  }
  body += `<div class="section-title"><h4>Son Maç Formu</h4><span class="tiny dim">Korner verili maçlar</span></div>
    <div class="modal-grid">
      <div><div class="eyebrow">${esc(data.home)}</div>${recentTable(data.home_recent, 'Ev sahibinin korner verisi yok.')}</div>
      <div><div class="eyebrow">${esc(data.away)}</div>${recentTable(data.away_recent, 'Deplasmanın korner verisi yok.')}</div>
    </div>
    <div class="section-title"><h4>Birleşik Trendler</h4></div>
    ${(data.combined_trends || []).length ? `<div class="table-scroll"><table class="tbl sub-table"><thead><tr><th>Trend</th><th class="num">Tekrar</th><th class="num">Oran</th></tr></thead><tbody>${data.combined_trends.map((t) => `<tr><td>${esc(t.label)}</td><td class="num">${fmt0(t.hits)}/${fmt0(t.sample)}</td><td class="num"><span class="pill-score ${powerClass(t.pct)}">${fmt(t.pct)}%</span></td></tr>`).join('')}</tbody></table></div>` : '<div class="note-line">Birleşik trend için yeterli örneklem yok.</div>'}
    <div class="section-title"><h4>Diziliş</h4></div>
    <div class="lineup-note">${icon('warn')} ${esc(data.lineup_note || '')}</div>`;
  return body;
}

/* ============================================================
   ETKİLEŞİM
   ============================================================ */
let searchTimer = null;
let searchSeq = 0;
let toastTimer = null;
function toast(message, isError = false) {
  const el = $('#toast');
  if (!el) return;
  el.textContent = message;
  el.classList.toggle('err', Boolean(isError));
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3600);
}
function hideSearchDrop() {
  const drop = $('#searchDrop');
  if (drop) drop.hidden = true;
}
function searchDropHTML(data, q) {
  const teams = data.teams || [];
  const matches = data.matches || [];
  if (!teams.length && !matches.length) {
    return `<div class="empty">“${esc(q)}” için takım veya yaklaşan maç bulunamadı.</div>`;
  }
  let html = '';
  if (teams.length) {
    html += `<div class="sd-head">Takımlar</div>`;
    html += teams.map((t) => `<button data-team="${attr(t.name)}" data-folder="${attr(t.folder)}">${teamBadge(t.name, 'sm')}<span>${esc(t.name)}</span><small>${esc(t.league_name || '')}</small></button>`).join('');
  }
  if (matches.length) {
    html += `<div class="sd-head">Yaklaşan maçlar</div>`;
    html += matches.map((m) => `<button data-match-id="${attr(m.id)}"><span>${esc(m.home)} – ${esc(m.away)}</span><small>${dateShort(m.date)} · ${esc(m.league_name || '')}</small></button>`).join('');
  }
  return html;
}
async function runSearch(q) {
  const drop = $('#searchDrop');
  if (!drop || q.length < 2) { if (drop) drop.hidden = true; return; }
  const seq = ++searchSeq;
  drop.hidden = false;
  drop.innerHTML = `<div class="empty"><span class="spinner" style="display:inline-block;vertical-align:-4px"></span> Aranıyor…</div>`;
  try {
    const data = await api('search', { q, league: state.league });
    if (seq !== searchSeq) return;
    drop.innerHTML = searchDropHTML(data, q);
  } catch (err) {
    if (seq !== searchSeq) return;
    drop.innerHTML = `<div class="empty">Arama başarısız: ${esc(err.message)}</div>`;
  }
}
async function refreshData() {
  const btn = $('#refreshBtn');
  if (btn) btn.classList.add('spin');
  try {
    state.cache.clear();
    const data = await fetch('/api/bootstrap', { cache: 'no-store' }).then((r) => r.json());
    if (data.error) throw new Error(data.error);
    state.boot = data;
    updateBootstrapUI();
    await renderPage({ keepScroll: window.scrollY });
    toast('Veriler sunucudan yenilendi.');
  } catch (err) {
    toast(`Yenileme başarısız: ${err.message}`, true);
  } finally {
    if (btn) btn.classList.remove('spin');
  }
}

/* -----------------------------------------------------------
   OTOMATİK YENİLEME VE ARKA PLAN KONTROLÜ
   ----------------------------------------------------------- */
function setAutoRefresh(enabled) {
  state.autoRefresh = enabled;
  const toggle = $('#autoRefreshToggle');
  if (toggle) toggle.checked = enabled;
  
  if (enabled) {
    // Otomatik kontrolü başlat: 6 saat sonra, en az 24 saat ara ile
    state.bgNextCheck = new Date(Date.now() + 6 * 60 * 60 * 1000); // 6 saat sonra
    checkBackgroundStatus();
  } else {
    state.bgStatus = 'idle';
    updateBgStatusUI();
  }
}

async function checkBackgroundStatus() {
  if (!state.autoRefresh) return;
  
  const now = Date.now();
  const nextCheck = state.bgNextCheck.getTime();
  
  // Henüz kontrol zamanı gelmedi
  if (now < nextCheck) {
    updateBgStatusUI('idle');
    return;
  }
  
  // Kontrol zamanı geldi - sunucudan durumu çek
  try {
    const res = await fetch('/api/auto-refresh-status', { cache: 'no-store' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    
    if (data.error) throw new Error(data.error);
    
    // Arka plan durumu güncelle
    state.bgStatus = data.status;
    state.bgNextCheck = data.next_check;
    
    updateBgStatusUI(data.status);
    
    // Eğer veri çekildiyse ve otomatik yenileme açık, sunucuda scraper çalıştırıldıysa
    if (data.status === 'fetched' && data.last_run_at) {
      toast(`Arka plan: Veri kontrol edildi (${stamp(data.last_run_at)})`, false);
      
      // Sonraki kontrolü 6 saat sonra ayarla (en az 24 saat aralıksa)
      const sixHours = new Date(Date.now() + 6 * 60 * 60 * 1000).getTime();
      state.bgNextCheck = sixHours;
    }
    
  } catch (err) {
    // Hata durumunda status'ü güncelle
    if (state.bgStatus !== 'failed') {
      updateBgStatusUI('idle');
    }
    console.warn('Arka plan kontrol hatası:', err.message);
  }
}

function updateBgStatusUI(status) {
  const el = $('#bgStatus');
  const icon = el?.querySelector('.status-icon');
  const text = el?.querySelector('.status-text');
  
  if (!el || !icon || !text) return;
  
  // Duruma göre CSS classlarını uygula
  icon.classList.remove('idle', 'checking', 'fetched', 'failed');
  icon.classList.add(status);
  text.classList.remove('idle', 'checking', 'fetched', 'failed');
  text.classList.add(status);
}

async function bindAutoRefreshEvents() {
  // Toggle event listener'ını ekle
  const toggle = $('#autoRefreshToggle');
  if (toggle) {
    toggle.addEventListener('change', async (ev) => {
      setAutoRefresh(ev.target.checked);
      
      if (ev.target.checked) {
        toast('Otomatik veri yenileme aktif edildi. 6 saat sonra ilk kontrol yapılacak.', false);
      } else {
        toast('Otomatik veri yenileme pasif edildi.', false);
      }
    });
  }
  
  // Arka plan durumu için periyodik kontrol (10 saniyede bir)
  setInterval(checkBackgroundStatus, 10000);
}

/* -----------------------------------------------------------
   BAŞLAT
   ----------------------------------------------------------- */
function bindGlobalEvents() {
  document.addEventListener('click', async (ev) => {
    const target = ev.target;

    if (target.closest('#collapseBtn')) {
      document.body.classList.toggle('collapsed');
      return;
    }
    if (target.closest('#menuBtn')) {
      document.body.classList.add('nav-open');
      $('#scrim').hidden = false;
      return;
    }
    if (target.closest('#scrim')) {
      document.body.classList.remove('nav-open');
      $('#scrim').hidden = true;
      return;
    }
    if (target.closest('#notifBtn')) {
      const panel = $('#notifPanel');
      const badge = $('#notifBadge');
      panel.hidden = !panel.hidden;
      if (badge) badge.hidden = true;
      $('#notifBtn').setAttribute('aria-expanded', String(!panel.hidden));
      return;
    }
    if (target.closest('#refreshBtn')) {
      await refreshData();
      return;
    }
    if (target.closest('#modalClose')) {
      closeModal();
      return;
    }
    if (target.id === 'modalBackdrop') {
      closeModal();
      return;
    }
    if (target.closest('[data-retry]')) {
      await renderPage();
      return;
    }
    if (target.closest('.nav-item')) {
      document.body.classList.remove('nav-open');
      $('#scrim').hidden = true;
      return;
    }

    const scopeBtn = target.closest('[data-scope]');
    if (scopeBtn) {
      state.ui.scope = scopeBtn.dataset.scope;
      await renderPage({ keepScroll: window.scrollY });
      return;
    }
    const trendBtn = target.closest('[data-trend-key]');
    if (trendBtn) {
      state.ui.trendKey = trendBtn.dataset.trendKey;
      await renderPage({ keepScroll: window.scrollY });
      return;
    }
    if (target.closest('[data-date-today]')) {
      state.date = state.boot?.today || state.date;
      $('#dateInput').value = state.date || '';
      await renderPage();
      return;
    }
    const dateBtn = target.closest('[data-date-value]');
    if (dateBtn) {
      const value = dateBtn.dataset.dateValue;
      if (value) {
        state.date = value;
        $('#dateInput').value = value;
        await renderPage();
      }
      return;
    }

    const teamEl = target.closest('[data-team]');
    if (teamEl) {
      hideSearchDrop();
      await openTeam(teamEl.dataset.folder, teamEl.dataset.team);
      return;
    }
    const matchEl = target.closest('[data-match-id]');
    if (matchEl) {
      hideSearchDrop();
      await openMatch(matchEl.dataset.matchId);
      return;
    }

    const th = target.closest('th[data-sort-key]');
    if (th) {
      const blockEl = th.closest('[data-table-id]');
      const b = blockEl && state.tables.get(blockEl.dataset.tableId);
      if (b) {
        const key = th.dataset.sortKey;
        if (b.sortKey === key) b.sortDir = b.sortDir === 'asc' ? 'desc' : 'asc';
        else { b.sortKey = key; b.sortDir = 'desc'; }
        renderTableBlock(b.id);
      }
      return;
    }
    const pageBtn = target.closest('[data-table-page]');
    if (pageBtn) {
      const blockEl = pageBtn.closest('[data-table-id]');
      const b = blockEl && state.tables.get(blockEl.dataset.tableId);
      if (b) {
        const p = Number(pageBtn.dataset.tablePage);
        if (Number.isFinite(p) && p >= 1) { b.page = p; renderTableBlock(b.id); }
      }
      return;
    }
    const row = target.closest('.table-block tbody tr');
    if (row) {
      const blockEl = row.closest('[data-table-id]');
      const b = blockEl && state.tables.get(blockEl.dataset.tableId);
      if (b && b.onRow) {
        const idx = Number(row.dataset.rowIndex);
        const absolute = (b.page - 1) * b.pageSize + idx;
        const dataRow = b.viewRows[absolute];
        if (dataRow) b.onRow(dataRow);
      }
      return;
    }

    if (!target.closest('#notifPanel')) {
      const panel = $('#notifPanel');
      if (panel && !panel.hidden) {
        panel.hidden = true;
        $('#notifBtn').setAttribute('aria-expanded', 'false');
      }
    }
    if (!target.closest('.search-wrap')) hideSearchDrop();
  });

  document.addEventListener('input', (ev) => {
    const t = ev.target;
    if (t.id === 'globalSearch') {
      clearTimeout(searchTimer);
      const q = t.value.trim();
      if (q.length < 2) { hideSearchDrop(); return; }
      searchTimer = setTimeout(() => runSearch(q), 280);
      return;
    }
    if (t.matches && t.matches('.table-search input')) {
      const blockEl = t.closest('[data-table-id]');
      const b = blockEl && state.tables.get(blockEl.dataset.tableId);
      if (!b) return;
      b.query = t.value;
      b.page = 1;
      renderTableBlock(b.id);
      const fresh = blockEl.querySelector('.table-search input');
      if (fresh) {
        fresh.focus();
        const end = fresh.value.length;
        try { fresh.setSelectionRange(end, end); } catch { /* yoksay */ }
      }
    }
  });

  document.addEventListener('focusin', (ev) => {
    if (ev.target.id === 'globalSearch' && ev.target.value.trim().length >= 2) {
      runSearch(ev.target.value.trim());
    }
  });

  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') {
      if (!modal.root.hidden) closeModal();
      hideSearchDrop();
      const notif = $('#notifPanel');
      if (notif) notif.hidden = true;
    }
  });

  $('#leagueSelect').addEventListener('change', (ev) => {
    state.league = ev.target.value;
    renderPage({ keepScroll: window.scrollY });
  });
  $('#thresholdSelect').addEventListener('change', (ev) => {
    state.threshold = Number(ev.target.value) || 4;
    renderPage({ keepScroll: window.scrollY });
  });
  $('#dateInput').addEventListener('change', (ev) => {
    const value = ev.target.value;
    if (!value) return;
    state.date = value;
    if (state.page !== 'daily') {
      if (location.hash === '#/daily') renderPage();
      else location.hash = '#/daily';
    } else {
      renderPage();
    }
  });
  window.addEventListener('hashchange', () => renderPage());
}

/* ============================================================
   BAŞLAT
   ============================================================ */
bindGlobalEvents();
bindAutoRefreshEvents();
boot();




