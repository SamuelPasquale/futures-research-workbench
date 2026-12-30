(function () {
'use strict';
var info = null, daily = {}, account = null, lastRun = null, hidden = {}, slots = {}, tables = {};
var S = { on: {}, size: {}, range: 'common', start: '', end: '', name: '', rules: '', limit: 30, source: 'portfolio' };
var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function $(id) { return document.getElementById(id); }

/* ---- small helpers: every text from a file or a name goes in as text, never as markup */
function el(tag, attrs) {
  var e = document.createElement(tag), k;
  for (k in attrs || {}) {
    var v = attrs[k];
    if (k === 'text') e.textContent = v; else if (k.slice(0, 2) === 'on') e.addEventListener(k.slice(2), v);
    else if (k === 'style') e.style.cssText = v; else if (v === true) e.setAttribute(k, ''); else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (var i = 2; i < arguments.length; i++) add(e, arguments[i]);
  return e;
}
function add(e, child) { if (child == null || child === false) return; if (Array.isArray(child)) child.forEach(function (c) { add(e, c); }); else e.appendChild(typeof child === 'object' ? child : document.createTextNode(String(child))); }
function put(host) { host.textContent = ''; for (var i = 1; i < arguments.length; i++) add(host, arguments[i]); return host; }
function btn(text, fn, cls, more) { return el('button', Object.assign({ type: 'button', class: 'btn ' + (cls || ''), text: text, onclick: fn }, more || {})); }
function card(title, right) { return el('div', { class: 'card' }, title && el('h2', {}, title, right && el('span', { class: 'sp' }, right)), Array.prototype.slice.call(arguments, 2)); }
function hint(text) { return el('p', { class: 'hint', text: text }); }
function chip(text, cls) { return el('span', { class: 'chip ' + (cls || ''), text: text }); }
function select(options, value, fn, label) { var s = el('select', { 'aria-label': label, onchange: function () { fn(s.value); } }, options.map(function (o) { var p = Array.isArray(o) ? o : [o, o]; return el('option', { value: p[0], text: p[1] }); })); s.value = value; return s; }
function money(v) { return v == null ? '-' : (v < -0.5 ? '-' : '') + '$' + Math.abs(Math.round(v)).toLocaleString('en-US'); }
function short(v) { var a = Math.abs(v); return (v < 0 ? '-' : '') + (a >= 1e6 ? (a / 1e6).toFixed(1) + 'M' : a >= 1e4 ? Math.round(a / 1e3) + 'K' : a >= 1e3 ? (a / 1e3).toFixed(1).replace('.0', '') + 'K' : Math.round(a)); }
function pct(v) { return v == null ? '-' : v > 0 && v < 0.005 ? '<1%' : v < 1 && v > 0.995 ? '>99%' : Math.round(v * 100) + '%'; }
function f2(v) { return v == null || !isFinite(v) ? '-' : v.toFixed(2); }
function sign(v) { return v < 0 ? 'neg' : v > 0 ? 'pos' : ''; }
function tile(k, v, d, cls) { return el('div', { class: 'tile' }, el('div', { class: 'k', text: k }), el('div', { class: 'v num ' + (cls || ''), text: v }), d && el('div', { class: 'd', text: d })); }
function tiles(cols, list) { return el('div', { class: 'tiles', style: '--cols:' + cols }, list); }
/* Numbers are right aligned. A heading that starts with ~ marks a text column. */
function table(head, rows, cls) {
  var text = head.map(function (h, i) { return !i || h[0] === '~'; });
  return el('div', { class: 'scroll' }, el('table', { class: cls }, el('thead', {}, el('tr', {}, head.map(function (h, i) { return el('th', { class: text[i] ? '' : 'n', scope: 'col', text: h.replace('~', '') }); }))),
    el('tbody', {}, rows.map(function (r) { return el('tr', { class: r.cls }, (r.cells || r).map(function (c, i) { return el('td', { class: text[i] ? '' : 'n' }, c); })); }))));
}
function say(text, bad) { var s = $('status'); s.hidden = !text; s.className = 'status' + (bad ? ' error' : ''); s.textContent = text || ''; }
function fail(e) { say(e.message || String(e), true); window.scrollTo(0, 0); }
function save(k, v) { try { localStorage.setItem('fwb.' + k, JSON.stringify(v)); } catch (e) { /* private window: settings last until the page closes */ } }
function load(k) { try { return JSON.parse(localStorage.getItem('fwb.' + k)); } catch (e) { return null; } }

/* ---- the server, or the values stored in the demo page */
function api(path, body) {
  if (DEMO) return Promise.reject(new Error('This is the read-only demo. Install the package to use this part.'));
  return fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined)
    .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.statusText); return j; }); }, function () { throw new Error('The workbench is not answering. Check that "fwb ui" is still running.'); });
}
function getDaily(key) {
  if (daily[key]) return Promise.resolve(daily[key]);
  if (DEMO) { var d = DEMO.daily[key]; daily[key] = { dates: DEMO.calendars[d.dates], net: d.net }; return Promise.resolve(daily[key]); }
  return api('/api/daily?key=' + encodeURIComponent(key)).then(function (d) { return daily[key] = d; });
}
function refresh() {
  return (DEMO ? Promise.resolve(DEMO.info) : api('/api/info')).then(function (i) {
    info = i; var have = {}; i.results.forEach(function (r) { have[r.key] = 1; if (S.size[r.key] == null) S.size[r.key] = 1; });
    Object.keys(S.on).forEach(function (k) { if (!have[k]) delete S.on[k]; });
    if (!i.rules[S.rules]) S.rules = Object.keys(i.rules)[0];
  });
}

/* ---- charts (SVG, drawn to the width they have) */
var NS = 'http://www.w3.org/2000/svg', drawn = [];
function svg(tag, attrs, text) { var e = document.createElementNS(NS, tag); for (var k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; }
function chart(draw) { var host = el('div', { class: 'chart' }); drawn.push({ host: host, draw: draw }); return host; }
function paint() { drawn = drawn.filter(function (c) { return document.contains(c.host); }); drawn.forEach(function (c) { if (c.host.clientWidth) { c.host.textContent = ''; c.draw(c.host, c.host.clientWidth); } }); }
function scale(lo, hi, H, t, b) {
  if (hi <= lo) hi = lo + 1; var step = FWB.niceStep((hi - lo) / Math.max(2, Math.floor((H - t - b) / 46))); lo = Math.floor(lo / step + 1e-9) * step; hi = Math.ceil(hi / step - 1e-9) * step;
  var ticks = []; for (var v = lo; v <= hi + step / 2; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  return { ticks: ticks, y: function (v) { return t + (hi - v) / (hi - lo) * (H - t - b); } };
}
function tipBox(host) { var t = el('div', { class: 'tip' }); host.appendChild(t); return { show: function (x, W, title, rows) { put(t, el('div', { class: 'num', style: 'color:var(--muted)', text: title }), rows.map(function (r) { return el('div', {}, r[2] && el('span', { class: 'key', style: 'background:' + r[2] }), r[0], el('b', { class: 'num', text: r[1] })); })); t.style.display = 'block'; t.style.top = '8px'; t.style.left = Math.max(0, x + 14 + t.offsetWidth > W ? x - 14 - t.offsetWidth : x + 14) + 'px'; }, hide: function () { t.style.display = 'none'; } }; }
function lineChart(dates, series, H, label) {
  return chart(function (host, W) {
    var L = 52, R = 10, T = 8, B = 22, n = dates.length, lo = 0, hi = 0;
    series.forEach(function (s) { s.values.forEach(function (v) { if (v < lo) lo = v; if (v > hi) hi = v; }); });
    var sc = scale(lo, hi, H, T, B), X = function (i) { return L + i / Math.max(1, n - 1) * (W - L - R); }, g = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, height: H, role: 'img', 'aria-label': label });
    sc.ticks.forEach(function (v) { g.appendChild(svg('line', { x1: L, x2: W - R, y1: sc.y(v), y2: sc.y(v), stroke: v === 0 ? 'var(--axis)' : 'var(--grid)' })); g.appendChild(svg('text', { x: L - 6, y: sc.y(v) + 4, 'text-anchor': 'end' }, short(v))); });
    var byMonth = n < 400, last = -99;
    dates.forEach(function (d, i) { var len = byMonth ? 7 : 4; if (i && d.slice(0, len) === dates[i - 1].slice(0, len)) return; var x = X(i); if (x - last < 58 || x > W - R - 26) return; last = x; g.appendChild(svg('text', { x: x, y: H - 5, 'text-anchor': i ? 'middle' : 'start' }, d.slice(0, len))); });
    var step = Math.max(1, Math.floor(n / (W * 1.5)));
    series.forEach(function (s) {
      var p = []; for (var i = 0; i < n; i += step) p.push(X(i).toFixed(1) + ',' + sc.y(s.values[i]).toFixed(1)); p.push(X(n - 1).toFixed(1) + ',' + sc.y(s.values[n - 1]).toFixed(1));
      if (s.fill) g.appendChild(svg('polygon', { points: X(0) + ',' + sc.y(0) + ' ' + p.join(' ') + ' ' + X(n - 1) + ',' + sc.y(0), fill: s.color, opacity: 0.13 }));
      g.appendChild(svg('polyline', { points: p.join(' '), fill: 'none', stroke: s.color, 'stroke-width': s.width || 2, 'stroke-linejoin': 'round' }));
    });
    var hair = svg('line', { y1: T, y2: H - B, stroke: 'var(--muted)', visibility: 'hidden' }); g.appendChild(hair); host.appendChild(g); var tip = tipBox(host);
    g.addEventListener('pointermove', function (e) { var i = Math.max(0, Math.min(n - 1, Math.round((e.clientX - g.getBoundingClientRect().left - L) / (W - L - R) * (n - 1)))), x = X(i); hair.setAttribute('x1', x); hair.setAttribute('x2', x); hair.setAttribute('visibility', 'visible'); tip.show(x, W, dates[i], series.map(function (s) { return [s.name, money(s.values[i]), s.color]; })); });
    g.addEventListener('pointerleave', function () { hair.setAttribute('visibility', 'hidden'); tip.hide(); });
  });
}
/* bars: [{label, value, color, tip: [title, rows], text}]. mark: a horizontal limit {value}. */
function barChart(bars, H, label, fmt, mark) {
  return chart(function (host, W) {
    var L = 46, R = 8, T = 18, B = 22, vals = bars.map(function (b) { return b.value; }).concat([0], mark ? [mark.value] : []), low = Math.min.apply(0, vals), sc = scale(bars[0].text ? low * 1.15 : low, Math.max.apply(0, vals), H, T, B), w = (W - L - R) / bars.length, bw = Math.min(44, Math.max(1, w - 2)), y0 = sc.y(0);
    var g = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, height: H, role: 'img', 'aria-label': label });
    sc.ticks.forEach(function (v) { g.appendChild(svg('line', { x1: L, x2: W - R, y1: sc.y(v), y2: sc.y(v), stroke: v === 0 ? 'var(--axis)' : 'var(--grid)' })); g.appendChild(svg('text', { x: L - 6, y: sc.y(v) + 4, 'text-anchor': 'end' }, fmt(v))); });
    var tip, last = -99, hits = [];
    bars.forEach(function (b, i) {
      var cx = L + w * (i + 0.5), y = sc.y(b.value), h = Math.abs(y - y0), r = Math.min(4, h, bw / 2), up = b.value >= 0, x = cx - bw / 2, d = up ? 1 : -1;
      g.appendChild(svg('path', { d: 'M' + x + ' ' + y0 + 'V' + (y + d * r) + 'Q' + x + ' ' + y + ' ' + (x + r) + ' ' + y + 'H' + (x + bw - r) + 'Q' + (x + bw) + ' ' + y + ' ' + (x + bw) + ' ' + (y + d * r) + 'V' + y0 + 'Z', fill: b.color }));
      if (b.text) g.appendChild(svg('text', { x: cx, y: up ? y - 5 : y + 14, 'text-anchor': 'middle', class: 'val' }, b.text));
      if (b.label && cx - last > 44) { last = cx; g.appendChild(svg('text', { x: cx, y: H - 5, 'text-anchor': 'middle' }, b.label)); }
      var hit = svg('rect', { x: L + w * i, y: T, width: w, height: H - T - B, fill: 'transparent' }); hit.addEventListener('pointermove', function () { tip.show(cx, W, b.tip[0], b.tip[1]); }); hit.addEventListener('pointerleave', function () { tip.hide(); }); hits.push(hit);
    });
    if (mark) { g.appendChild(svg('line', { x1: L, x2: W - R, y1: sc.y(mark.value), y2: sc.y(mark.value), stroke: 'var(--ink-2)', 'stroke-dasharray': '4 3' })); }
    g.querySelectorAll('.val').forEach(function (t) { g.appendChild(t); }); hits.forEach(function (h) { g.appendChild(h); }); host.appendChild(g); tip = tipBox(host);
  });
}
function heat(v) { var a = Math.min(1, Math.abs(v)); return 'background:color-mix(in srgb,var(' + (v < 0 ? '--neg' : '--pos') + ') ' + Math.round(a * 85) + '%,var(--mid));color:' + (a > 0.62 ? '#fff' : 'var(--ink)'); }

/* ---- portfolio */
function chosen() { return info.results.filter(function (r) { return S.on[r.key]; }); }
function items() { return chosen().map(function (r) { return { key: r.key, size: S.size[r.key] }; }); }
/* A result keeps its color while it is in the portfolio, whatever else is switched on or off. */
function color(key) { return slots[key] ? 'var(--s' + slots[key] + ')' : 'var(--other)'; }
function assignSlots() { Object.keys(slots).forEach(function (k) { if (!S.on[k]) delete slots[k]; }); chosen().forEach(function (r) { if (slots[r.key]) return; for (var i = 1; i <= 8; i++) if (!Object.keys(slots).some(function (k) { return slots[k] === i; })) { slots[r.key] = i; return; } }); }
function range(list) {
  if (S.range === 'custom') return [S.start, S.end]; var w = FWB.windows(list);
  return S.range === 'common' && w.common[0] <= w.common[1] ? w.common : w.all;
}
function current() { return info.portfolios.filter(function (p) { return p.name === S.name; })[0]; }
function matches(p) { var a = items(); return !!p && p.items.length === a.length && p.items.every(function (i) { return S.on[i.key] && S.size[i.key] === i.size; }); }
function openPortfolio(name) { S.name = name; S.on = {}; var p = current(); if (p) p.items.forEach(function (i) { S.on[i.key] = true; S.size[i.key] = i.size; }); keep(); }
function keep() { account = account && account.source === 'portfolio' ? null : account; save('portfolio', { on: S.on, size: S.size, name: S.name, range: S.range, start: S.start, end: S.end }); }
function sample(kind) { say(kind === 'data' ? 'Making synthetic bars...' : 'Making sample results...'); return api('/api/sample', { kind: kind }).then(refresh).then(function () { say(''); if (kind === 'results') openPortfolio('Sample portfolio'); show(); }).catch(fail); }
function describe(r) {
  if (r.kind === 'sample') return 'random trades';
  return (r.kind === 'backtest' ? r.strategy + ' on ' + r.data.replace(/\.(csv\.gz|csv|parquet)$/, '') : 'trade list ' + r.source) + ', ' + r.first.slice(0, 7) + ' to ' + r.last.slice(0, 7);
}
function viewPortfolio(host) {
  if (!info.results.length) return put(host, card('Portfolio', null, el('div', { class: 'empty' }, 'A portfolio combines saved results. Run a backtest and save it, or load a trade list from another program.',
    el('div', { class: 'row' }, btn('Run a backtest', function () { location.hash = 'backtest'; }, 'primary'), btn('Load a trade list', function () { addDialog('results'); }), btn('Use sample results', function () { sample('results'); })))));
  put(host, el('div', { class: 'side' }, builder(), el('div', { class: 'stack', id: 'pfout' }))); drawPortfolio();
}
function builder() {
  var box = el('aside', { class: 'card' }), saved = info.portfolios.map(function (p) { return p.name; }), nameBox = el('input', { type: 'text', class: 'grow', 'aria-label': 'Portfolio name', placeholder: 'Portfolio name', maxlength: 80, value: S.name });
  put(box, el('h2', {}, 'Portfolio', el('span', { class: 'sp hint', style: 'margin-bottom:0', id: 'pfstate' })));
  if (saved.length) add(box, el('div', { class: 'row' }, select([['', 'Saved portfolios']].concat(saved.map(function (n) { return [n, n]; })), saved.indexOf(S.name) >= 0 ? S.name : '', function (v) { if (v) { openPortfolio(v); show(); } }, 'Saved portfolios'),
    !DEMO && current() && btn('Delete', function () { confirmBox('Delete the portfolio "' + S.name + '"?', 'The saved results in it are kept.', 'Delete', function () { return api('/api/portfolio/delete', { name: S.name }).then(function () { S.name = ''; keep(); return refresh(); }).then(show); }); }, 'small')));
  [['sample', 'Sample results'], ['backtest', 'Saved backtests'], ['import', 'Loaded trade lists']].forEach(function (g) {
    var list = info.results.filter(function (r) { return r.kind === g[0]; }); if (!list.length) return;
    add(box, el('div', { class: 'lbl', text: g[1] })); list.forEach(function (r) { add(box, sizeRow(r)); });
  });
  add(box, el('p', { class: 'hint', style: 'margin-top:10px' }, 'Size multiplies the saved result. A result saved at 1 contract and set to 2 is held at 2 contracts.'));
  if (!DEMO) add(box, el('div', { class: 'row' }, nameBox, btn('Save', function () {
    var name = nameBox.value.trim(); api('/api/portfolio/save', { name: name, items: items() }).then(function () { S.name = name; keep(); return refresh(); }).then(function () { show(); say('Saved "' + name + '".'); }).catch(fail); }, 'primary')));
  add(box, el('div', { class: 'row', style: 'margin-top:8px' }, !DEMO && btn('Load a trade list', function () { addDialog('results'); }, 'small'), btn('Clear', function () { S.on = {}; S.name = ''; keep(); show(); }, 'small')));
  return box;
}
function sizeRow(r) {
  var row = el('div', { class: 'srow' + (S.on[r.key] ? '' : ' off') }), box = el('input', { type: 'checkbox', id: 'on-' + r.key, checked: !!S.on[r.key] }), sw = el('span', { class: 'swatch' }), size = el('input', { type: 'number', min: '0.1', step: 'any', value: S.size[r.key], 'aria-label': r.key + ' size' });
  function changed() { row.classList.toggle('off', !S.on[r.key]); box.checked = !!S.on[r.key]; size.value = S.size[r.key]; keep(); drawPortfolio(); }
  function set(v) { if (!isFinite(v) || v <= 0 || v > 1000) { size.value = S.size[r.key]; return; } S.size[r.key] = Math.round(v * 100) / 100; S.on[r.key] = true; changed(); }
  function step(d) { return btn(d < 0 ? '\u2212' : '+', function () { var v = S.size[r.key]; set(d < 0 ? (v <= 1 ? v / 2 : Math.ceil(v) - 1) : (v < 1 ? Math.min(1, v * 2) : Math.floor(v) + 1)); }, '', { 'aria-label': (d < 0 ? 'Decrease ' : 'Increase ') + r.key, class: '' }); }
  box.addEventListener('change', function () { if (box.checked) S.on[r.key] = true; else delete S.on[r.key]; changed(); });
  size.addEventListener('change', function () { set(+size.value); }); row.dataset.key = r.key;
  add(row, [box, sw, el('label', { class: 'sname', for: 'on-' + r.key }, el('b', { text: r.key }), r.lookahead_failed && ' ', r.lookahead_failed && chip('lookahead', 'bad'), el('small', { text: describe(r), title: describe(r) })), el('span', { class: 'stepper' }, step(-1), size, step(1))]);
  return row;
}
function drawPortfolio() {
  assignSlots(); document.querySelectorAll('.srow').forEach(function (r) { r.querySelector('.swatch').style.background = S.on[r.dataset.key] ? color(r.dataset.key) : 'var(--grid)'; });
  var out = $('pfout'), list = items(), state = $('pfstate'); state.textContent = !list.length ? '' : matches(current()) ? S.name : S.name ? S.name + ' (changed)' : 'not saved';
  if (!list.length) return put(out, card(null, null, el('div', { class: 'empty', text: 'Select at least one result on the left.' })));
  Promise.all(list.map(function (i) { return getDaily(i.key); })).then(function (d) {
    var w = range(d), wide = FWB.windows(d), b = FWB.book(list.map(function (i, k) { return { key: i.key, size: i.size, data: d[k] }; }), w[0], w[1]); if (!$('pfout')) return;
    if (b.dates.length < 2) return put(out, periodCard(w), card(null, null, el('div', { class: 'empty', text: 'There are no results in this period.' })));
    var m = FWB.summary(b), uneven = wide.common[0] !== wide.all[0] || wide.common[1] !== wide.all[1];
    put(out, periodCard(w, uneven && (wide.common[0] > wide.common[1] ? 'These results have no period in common, so the full period is shown.' : S.range === 'all' ? 'Not every result covers this whole period. The missing days count as zero, which understates the risk on those dates.' : null)),
      tiles(4, [tile('Net per year', money(m.perYear), money(m.net) + ' in total', sign(m.perYear)), tile('Sharpe ratio', f2(m.sharpe), 'daily, annualized', sign(m.sharpe)), tile('Max drawdown', money(-m.maxDrawdown), money(-m.sumOfDrawdowns) + ' if held separately', 'neg'), tile('Average correlation', f2(m.meanCorrelation), list.length > 1 ? 'between pairs, daily' : 'one result only'),
        tile('Worst day', money(m.worstDay), m.worstDate, 'neg'), tile('Best day', money(m.bestDay), m.bestDate), tile('Positive days', pct(m.positiveDays), 'of ' + m.tradedDays.toLocaleString() + ' days with a trade'), tile('Positive months', pct(m.positiveMonths), 'of ' + m.months + (m.months === 1 ? ' month' : ' months'))]),
      equityCard(b), card('Drawdown', null, lineChart(b.dates, [{ name: 'Drawdown', color: 'var(--neg)', values: FWB.drawdown(b.total), width: 1.5, fill: true }], 150, 'Distance below the highest cumulative net profit')),
      monthCard(b), componentCard(b), el('div', { class: 'two' }, histCard(b), corrCard(b)));
    paint();
  }).catch(fail);
}
function periodCard(w, note) {
  var a = el('input', { type: 'date', value: w[0], 'aria-label': 'Start' }), z = el('input', { type: 'date', value: w[1], 'aria-label': 'End' });
  function custom() { if (a.value && z.value && a.value <= z.value) { S.range = 'custom'; S.start = a.value; S.end = z.value; keep(); drawPortfolio(); } }
  a.addEventListener('change', custom); z.addEventListener('change', custom);
  return el('div', {}, el('div', { class: 'row' }, el('span', { class: 'lbl', style: 'margin:0', text: 'Period' }), select([['common', 'Covered by every result'], ['all', 'Full period'], ['custom', 'Dates']], S.range, function (v) { S.range = v; S.start = w[0]; S.end = w[1]; keep(); drawPortfolio(); }, 'Period'), a, z,
    el('span', { style: 'margin-left:auto' }), (!DEMO || (S.name && matches(current()) && DEMO.sheets['portfolio ' + S.name])) && btn('Tear sheet', function () { if (DEMO) return showSheet(S.name, null, DEMO.sheets['portfolio ' + S.name]); api('/api/report', { items: items(), start: w[0], end: w[1], title: S.name || 'Portfolio' }).then(function (r) { showSheet(S.name || 'Portfolio', r.html); }).catch(fail); }, 'small'), btn('Prop account', function () { S.source = 'portfolio'; location.hash = 'account'; }, 'small primary')), note && el('p', { class: 'hint', style: 'margin:8px 0 0', text: note }));
}
function equityCard(b) {
  var box = el('div'), all = [{ key: ' total', name: 'Portfolio', color: 'var(--ink)', values: FWB.cumulative(b.total), width: 2.5 }];
  if (b.parts.length > 1) b.parts.forEach(function (p) { all.unshift({ key: p.key, name: p.key + (p.size === 1 ? '' : ' \u00d7' + p.size), color: color(p.key), values: FWB.cumulative(p.net), width: 1.5 }); });
  function draw() {
    put(box, all.length > 1 && el('div', { class: 'legend' }, all.slice().reverse().map(function (s) { return el('button', { type: 'button', 'aria-pressed': String(!hidden[s.key]), onclick: function () { hidden[s.key] = !hidden[s.key]; draw(); paint(); } }, el('span', { class: 'key', style: 'background:' + s.color }), s.name); })),
      lineChart(b.dates, all.filter(function (s) { return !hidden[s.key]; }), 300, 'Cumulative net profit of the portfolio and each result'));
  }
  draw(); return card('Equity', 'cumulative net profit, after costs', box);
}
function monthCard(b) {
  var by = {}, top = 1; FWB.monthly(b.dates, b.total).forEach(function (m) { var y = m.ym.slice(0, 4); (by[y] = by[y] || {})[+m.ym.slice(5) - 1] = m.net; top = Math.max(top, Math.abs(m.net)); });
  return card('Monthly net', null, el('div', { class: 'scroll' }, el('table', { class: 'heat' }, el('thead', {}, el('tr', {}, el('th', { text: 'Year' }), MONTHS.concat('Total').map(function (m) { return el('th', { class: 'n', text: m }); }))),
    el('tbody', {}, Object.keys(by).sort().map(function (y) { var t = 0; return el('tr', {}, el('td', { class: 'num', text: y }), MONTHS.map(function (m, i) { var v = by[y][i]; if (v == null) return el('td', { class: 'n' }); t += v; return el('td', { class: 'n', style: heat(v / top), title: m + ' ' + y + ': ' + money(v), text: short(v) }); }), el('td', { class: 'n' }, el('b', { text: money(t) }))); })))));
}
function componentCard(b) {
  return card('Contribution of each result', null, table(['Result', 'Size', 'Net', 'Sharpe', 'Max drawdown', 'Share of net', 'Corr. to rest', 'On worst 5% of days', 'Sharpe without it'], FWB.components(b).map(function (c) {
    return [el('span', { class: 'nowrap' }, el('span', { class: 'swatch', style: 'display:inline-block;margin-right:7px;background:' + color(c.key) }), c.key), String(c.size), money(c.net), f2(c.sharpe), money(-c.maxDrawdown), c.share == null ? '-' : pct(c.share), f2(c.corrToRest), money(c.onWorstDays), f2(c.sharpeWithout)]; })));
}
function histCard(b) {
  var v = b.total.filter(function (_, i) { return b.parts.some(function (p) { return p.net[i] !== 0; }); }), bins = FWB.histogram(v);
  return card('Daily net', 'days with a trade', barChart(bins.map(function (x) { var mid = (x.from + x.to) / 2; return { label: short(x.from), value: x.count, color: mid < 0 ? 'var(--neg)' : 'var(--pos)', tip: [x.first ? 'below ' + money(x.to) : x.last ? money(x.from) + ' and above' : money(x.from) + ' to ' + money(x.to), [['days', String(x.count)]]] }; }), 220, 'Number of days by net profit', function (n) { return String(Math.round(n)); }));
}
function corrCard(b) {
  var c = FWB.correlation(b); if (b.parts.length < 2) return card('Correlation', null, el('div', { class: 'empty', text: 'Add a second result to see how they move together.' }));
  return card('Correlation', 'daily net, days with a trade', el('div', { class: 'scroll' }, el('table', { class: 'heat' }, el('thead', {}, el('tr', {}, el('th'), b.parts.map(function (p, i) { return el('th', { class: 'n', title: p.key, text: String(i + 1) }); }))),
    el('tbody', {}, b.parts.map(function (p, i) { return el('tr', {}, el('td', { text: (i + 1) + '. ' + p.key }), c[i].map(function (v, j) { return i === j ? el('td', { class: 'n', style: 'color:var(--muted)', text: '1' }) : el('td', { class: 'n', style: heat(v), text: v.toFixed(2) }); })); })))));
}

/* ---- backtest */
function viewBacktest(host) {
  if (!info.datasets.length) return put(host, card('Backtest', null, el('div', { class: 'empty' }, 'A backtest needs price bars. Load a file you have, or make synthetic bars to try the software.',
    el('div', { class: 'row' }, btn('Load bar data', function () { addDialog('data'); }, 'primary'), btn('Make synthetic bars', function () { sample('data'); })))));
  if (host.firstChild && host.dataset.stamp === stamp()) return; host.dataset.stamp = stamp();
  var f = el('form', { class: 'card form' }), params = el('div'), doc = hint(''), names = Object.keys(info.strategies), d = info.defaults, inputs = {};
  var data = select(info.datasets, info.datasets.indexOf(load('data')) >= 0 ? load('data') : info.datasets[0], function (v) { save('data', v); if (DEMO) run(); }, 'Bar data'), strat = select(names.map(function (n) { return [n, info.strategies[n].file ? n + ' (' + info.strategies[n].file + ')' : n]; }), names.indexOf(load('strategy')) >= 0 ? load('strategy') : names[0], function (v) { save('strategy', v); fields(); if (DEMO) run(); }, 'Strategy');
  function num(label, value, step) { var i = el('input', { type: 'number', value: value, step: step, min: 0, disabled: !!DEMO }); return [i, el('label', {}, label, i)]; }
  var com = num('Commission per side, $', d.commission, '0.01'), slip = num('Slippage, ticks', d.slip, '0.25'), look = el('input', { type: 'checkbox', checked: true, disabled: !!DEMO }), go = el('button', { type: 'submit', class: 'btn primary', style: 'width:100%', text: DEMO ? 'Show result' : 'Run backtest' }), out = el('div', { class: 'stack', id: 'btout' }, card(null, null, el('div', { class: 'empty', text: 'Select a strategy and run a backtest.' })));
  function fields() {
    var s = info.strategies[strat.value]; doc.textContent = s.doc.replace(/`/g, ''); params.textContent = ''; inputs = {};
    s.params.forEach(function (p) {
      var i = typeof p.default === 'boolean' ? el('select', { disabled: !!DEMO }, el('option', { value: 'true', text: 'yes' }), el('option', { value: 'false', text: 'no' })) : el('input', { type: typeof p.default === 'number' ? 'number' : 'text', step: 'any', disabled: !!DEMO });
      i.value = p.default == null ? '' : String(p.default); inputs[p.name] = i; add(params, el('label', {}, p.name.replace(/_/g, ' '), i)); });
  }
  function run() {
    var body = { data: data.value, strategy: strat.value, params: {}, commission: com[0].value, slip: slip[0].value, check_causal: look.checked }; Object.keys(inputs).forEach(function (k) { body.params[k] = inputs[k].value; });
    go.disabled = true; say(''); go.textContent = 'Running...';
    (DEMO ? Promise.resolve(DEMO.runs[body.data + '|' + body.strategy]) : api('/api/run', body)).then(function (r) { lastRun = r; if (account && account.source === 'run') account = null; put(out, runResult(r)); }).catch(fail).then(function () { go.disabled = false; go.textContent = DEMO ? 'Show result' : 'Run backtest'; });
  }
  f.addEventListener('submit', function (e) { e.preventDefault(); run(); });
  put(f, el('h2', { text: 'Backtest' }), el('div', { class: 'lbl', style: 'margin-top:0' }, 'Bar data'), el('label', { class: 'wide' }, data), !DEMO && btn('Load bar data', function () { addDialog('data'); }, 'link'), info.holdout_start && hint('Sessions from ' + info.holdout_start + ' are held out and are not used here.'),
    el('div', { class: 'lbl' }, 'Strategy'), el('label', { class: 'wide' }, strat), !DEMO && btn('Load a strategy file', function () { addDialog('strategies'); }, 'link'), doc, params,
    el('div', { class: 'lbl' }, 'Costs'), com[1], slip[1], el('label', { class: 'check', style: 'margin:12px 0' }, look, 'Test the strategy for lookahead'), go, el('p', { class: 'hint', style: 'margin:10px 0 0', text: DEMO ? 'Parameters and costs are fixed in this demo.' : 'Every run is recorded in ' + info.ledger + ' and counted in the report card.' }));
  fields(); put(host, el('div', { class: 'side' }, f, out)); if (DEMO) run();
}
function runResult(r) {
  var m = r.metrics, frame = el('iframe', { title: 'Tear sheet', sandbox: 'allow-scripts allow-popups allow-downloads' }), name = el('input', { type: 'text', class: 'grow', maxlength: 80, value: r.strategy.replace(/[^A-Za-z0-9 ._+()-]/g, '') + ' ' + r.data.split(/[_.]/)[0] + ' ' + r.trial, 'aria-label': 'Name for this result' });
  if (r.tearsheet_file) frame.src = r.tearsheet_file; else frame.srcdoc = r.tearsheet;
  var look = r.lookahead == null ? chip('lookahead not tested') : r.lookahead.length ? chip('failed the lookahead test', 'bad') : chip('passed the lookahead test', 'good');
  return [card('Trial ' + r.trial, look, r.lookahead && r.lookahead.length ? el('div', {}, hint('The strategy used data from after its signal, so this result cannot be relied on.'), el('pre', { text: r.lookahead.join('\n') })) : null,
    m.trades ? el('div', { class: 'row' }, !DEMO && name, !DEMO && btn('Save result', function () { api('/api/save_run', { trial: r.trial, name: name.value }).then(function (s) { S.on[s.key] = true; S.size[s.key] = 1; keep(); return refresh().then(function () { $('view-backtest').dataset.stamp = stamp(); say('Saved "' + s.key + '" and added it to the current portfolio.'); }); }).catch(fail); }, 'primary'),
      btn('Prop account', function () { S.source = 'run'; location.hash = 'account'; }), !DEMO && btn('Download tear sheet', function () { download(name.value + '.html', r.tearsheet, 'text/html'); }), DEMO && el('span', { class: 'hint', style: 'margin:0', text: 'This result is also available on the Portfolio page.' })) : hint('This run has no trades.')), frame];
}

/* ---- prop account */
function viewAccount(host) {
  var runOk = lastRun && lastRun.metrics.trades, list = items(); if (S.source === 'run' && !runOk) S.source = 'portfolio'; if (S.source === 'portfolio' && !list.length && runOk) S.source = 'run';
  var isRun = S.source === 'run', r = info.rules[S.rules], sizes = el('input', { type: 'text', value: S.sizes || info.defaults.sizes, disabled: !!DEMO }), months = el('input', { type: 'number', min: 1, max: 60, value: S.months || info.defaults.months, disabled: !!DEMO }), limit = el('input', { type: 'number', min: 0, max: 100, value: S.limit });
  var out = el('div', { class: 'stack', id: 'acout' }), go = btn('Run simulation', run, 'primary', { style: 'width:100%' }), names = Object.keys(info.rules);
  limit.addEventListener('input', function () { S.limit = +limit.value; draw(); });
  function key() { return isRun ? 'trial ' + lastRun.trial : S.name; }
  function draw() { put(out, account && account.source === S.source ? accountResult(account.data) : card(null, null, el('div', { class: 'empty', text: !isRun && !list.length ? 'Select results on the Portfolio page, or run a backtest first.' : DEMO && !isRun && !matches(current()) ? 'The demo only includes this simulation for the saved sample portfolio. The installed version runs it for any portfolio.' : 'Run the simulation to see how this would do under the selected rules.' }))); paint(); }
  function run() {
    S.sizes = sizes.value; S.months = months.value; var src = S.source, done = function (d) { account = { source: src, data: d }; draw(); };
    if (DEMO) { var a = !isRun && !matches(current()) ? null : DEMO.accounts[key()]; account = null; if (a) done(a[S.rules]); else draw(); return; }
    var body = { rules: S.rules, sizes: sizes.value, months: months.value }; go.disabled = true; go.textContent = 'Simulating...'; say('');
    (isRun ? Promise.resolve([]) : Promise.all(list.map(function (i) { return getDaily(i.key); }))).then(function (d) { if (isRun) body.trial = lastRun.trial; else { var w = range(d); body.items = list; body.start = w[0]; body.end = w[1]; } return api('/api/account', body); }).then(done).catch(fail).then(function () { go.disabled = false; go.textContent = 'Run simulation'; });
  }
  if (!isRun && !list.length) go.disabled = true;
  put(host, el('div', { class: 'side' }, el('div', { class: 'stack' }, el('div', { class: 'card form' }, el('h2', { text: 'Prop account' }),
    el('div', { class: 'lbl', style: 'margin-top:0' }, 'Test'), el('label', { class: 'wide' }, select([['portfolio', 'Current portfolio' + (S.name && matches(current()) ? ': ' + S.name : '')]].concat(runOk ? [['run', 'Last backtest: ' + lastRun.strategy + ', trial ' + lastRun.trial]] : []), S.source, function (v) { S.source = v; account = null; viewAccount(host); if (DEMO) $('acgo').click(); }, 'What to test')),
    !isRun && list.length ? hint(list.map(function (i) { return i.key + (i.size === 1 ? '' : ' \u00d7' + i.size); }).join(', ')) : null,
    el('div', { class: 'lbl' }, 'Rules'), el('label', { class: 'wide' }, select(names, S.rules, function (v) { S.rules = v; account = null; viewAccount(host); if (DEMO) $('acgo').click(); }, 'Rule set')), !DEMO && btn('Load a rule set', function () { addDialog('rules'); }, 'link'),
    el('div', { class: 'lbl' }, 'Simulation'), el('label', {}, 'Sizes to compare', sizes), el('label', {}, 'Months', months), el('label', {}, 'Highest acceptable chance of a net loss, %', limit), el('p', { class: 'hint', text: 'Sizes multiply the whole portfolio.' }), go), rulesCard(r)), out));
  go.id = 'acgo'; draw(); if (DEMO && !account && !go.disabled) run();
}
function rulesCard(r) {
  var kind = { static: 'fixed', trailing_eod: 'trails the end-of-day balance', trailing_intraday: 'trails the intraday peak' }[r.drawdown_type];
  var rows = [['Account size', money(r.account_size)], ['Profit target', money(r.profit_target)], ['Maximum loss', money(r.max_drawdown) + ', ' + kind], ['Daily loss limit', r.daily_loss_limit ? money(r.daily_loss_limit) + (r.daily_loss_fails ? ', loses the account' : ', stops the day') : 'none'], ['Consistency', r.consistency ? 'largest day at most ' + pct(r.consistency) : 'none'],
    ['Evaluation fee', money(r.eval_fee) + (r.eval_fee_monthly ? ' a month' : '')], ['Payout', 'from ' + money(r.payout_min_profit) + ' profit' + (r.payout_cap ? ', up to ' + money(r.payout_cap) : '')], ['Profit split', pct(r.profit_split)]];
  return card('Rules', info.example_rules.indexOf(r.name) >= 0 ? chip('example', 'warn') : null, el('table', {}, el('tbody', {}, rows.map(function (x) { return el('tr', {}, el('td', { style: 'color:var(--muted)', text: x[0] }), el('td', { text: x[1] })); }))),
    el('p', { class: 'hint', style: 'margin:10px 0 4px', text: info.example_rules.indexOf(r.name) >= 0 ? 'This is an illustrative example and not the rules of any firm. To test a real account, download it, enter the current rules of your firm with the date and source, and load the file.' : 'As of ' + r.as_of + '. Source: ' + r.source }),
    btn('Download as a template', function () { download(r.name + '.json', JSON.stringify(Object.assign({}, r, info.example_rules.indexOf(r.name) >= 0 ? { name: 'my_firm', as_of: '', source: '' } : {}), null, 1), 'application/json'); }, 'link'));
}
function accountResult(a) {
  var cap = S.limit / 100, ok = a.rows.filter(function (r) { return r.p_net_loss <= cap && r.cash_median > 0; }), best = ok.sort(function (x, y) { return y.cash_median - x.cash_median; })[0], base = best || a.rows.filter(function (r) { return r.size === 1; })[0] || a.rows[0];
  function rows(r) { return [['Median cash', money(r.cash_median)], ['Average cash', money(r.cash_mean)], ['Chance of a net loss', pct(r.p_net_loss)]]; }
  return [card(best ? 'Best size within the limit: ' + best.size + '\u00d7' : 'No size meets the limit', a.rules, hint(best ? 'This size has the highest median cash among those with a chance of a net loss of ' + S.limit + '% or less. The figures below are for this size.' : 'Every size tested has a chance of a net loss above ' + S.limit + '% or a median result below zero. The figures below are for ' + base.size + '\u00d7.'),
      tiles(3, [tile('Median cash, ' + a.months + ' months', money(base.cash_median), 'after fees and profit split', sign(base.cash_median)), tile('Chance of a net loss', pct(base.p_net_loss), 'fees exceed payouts'), tile('Evaluations passed', pct(base.pass_rate), base.median_days_to_pass == null ? 'none passed' : 'median ' + Math.round(base.median_days_to_pass) + ' trading days'), tile('Chance of a payout', pct(base.p_payout), base.median_days_to_first_payout == null ? '' : 'first after ' + Math.round(base.median_days_to_first_payout) + ' trading days'), tile('Bad year', money(base.cash_p10), '10th percentile of cash', sign(base.cash_p10)), tile('Average fees', money(base.mean_fees), 'evaluations and activation')])),
    el('div', { class: 'two' }, card('Median cash by size', null, barChart(a.rows.map(function (r) { return { label: r.size + '\u00d7', value: r.cash_median, text: short(r.cash_median), color: r.cash_median < 0 ? 'var(--neg)' : 'var(--pos)', tip: [r.size + '\u00d7', rows(r)] }; }), 220, 'Median cash after fees by size', short)),
      card('Chance of a net loss by size', 'dashed line: ' + S.limit + '% limit', barChart(a.rows.map(function (r) { return { label: r.size + '\u00d7', value: r.p_net_loss * 100, text: pct(r.p_net_loss), color: 'var(--s1)', tip: [r.size + '\u00d7', rows(r)] }; }), 220, 'Chance of a net loss by size', function (v) { return Math.round(v) + '%'; }, { value: S.limit }))),
    card('All sizes', null, table(['Size', 'Pass rate', 'Days to pass', 'Funded lost', 'Payout', 'Days to payout', 'Average cash', 'Median cash', '10th pct', 'Net loss', 'Fees'], a.rows.map(function (r) {
      return { cls: r === best ? 'best' : r.p_net_loss > cap ? 'over' : '', cells: [el('span', { class: 'num' }, r.size + '\u00d7 ', r === best ? chip('best', 'good') : r.p_net_loss > cap ? chip('over limit', 'bad') : null), pct(r.pass_rate), r.median_days_to_pass == null ? '-' : Math.round(r.median_days_to_pass), pct(r.funded_loss_rate), pct(r.p_payout), r.median_days_to_first_payout == null ? '-' : Math.round(r.median_days_to_first_payout), money(r.cash_mean), money(r.cash_median), money(r.cash_p10), pct(r.p_net_loss), money(r.mean_fees)] }; })),
      el('p', { class: 'hint', style: 'margin:10px 0 0', text: a.paths.toLocaleString() + ' simulated periods of ' + a.months + ' months, drawn from ' + a.days.toLocaleString() + ' days of history in blocks of 5. The simulation assumes that future days resemble past days. Average cash can be positive with no edge, since a few lucky periods can cover the cost of cheap evaluations, so the median and the chance of a net loss are more reliable.' + (S.source === 'portfolio' ? ' For intraday limits, all results are assumed to reach their worst point of the day at the same time.' : '') }))];
}

/* ---- library */
function viewLibrary(host) {
  function remove(kind, key) { return DEMO ? '' : btn('Remove', function () { confirmBox('Remove "' + key + '"?', 'The file is moved to the "removed" folder of the workspace.', 'Remove', function () { return api('/api/remove', { kind: kind, key: key }).then(function () { delete daily[key]; return refresh(); }).then(show); }); }, 'link'); }
  function block(title, about, kind, label, head, rows, empty, extra) { return card(title, null, hint(about), !DEMO && el('div', { class: 'row', style: 'margin-bottom:8px' }, btn(label, function () { addDialog(kind); }, 'small primary'), extra), rows.length ? table(head, rows) : el('div', { class: 'empty', text: empty })); }
  var made = info.datasets.indexOf('SYNES_1m.csv.gz') >= 0 && info.datasets.indexOf('SYNNQ_1m.csv.gz') >= 0, rows = [];
  info.strategy_files.forEach(function (f) { rows.push([el('span', {}, f.strategies.join(', ') || f.file, ' ', f.error && chip('error', 'bad'), f.error && el('div', { class: 'hint neg', style: 'margin:4px 0 0', text: f.error })), f.file, remove('strategies', f.file)]); });
  Object.keys(info.strategies).forEach(function (n) { if (!info.strategies[n].file) rows.push([n, 'built-in example', '']); });
  put(host, el('div', { class: 'stack' },
    !DEMO && hint('Everything below is stored on this computer in ' + info.workspace),
    el('div', { class: 'two' },
      block('Bar data', 'One-minute price bars from NinjaTrader, Databento or a CSV file.', 'data', 'Load bar data', ['File', '~'], info.datasets.map(function (d) { return [d, info.own_datasets.indexOf(d) >= 0 ? remove('data', d) : '']; }), 'No bar data yet.', !made && btn('Make synthetic bars', function () { sample('data'); }, 'small')),
      block('Strategies', 'Python files with a class that turns bars into orders.', 'strategies', 'Load a strategy file', ['Strategy', '~File', '~'], rows, '')),
    block('Saved results', 'Backtests saved from the Backtest page, and trade lists from other programs. These are the building blocks of a portfolio.', 'results', 'Load a trade list', ['Result', '~Source', '~Period', 'Trades', 'Net at size 1', '~'], info.results.map(function (r) {
      return [el('span', {}, r.key, ' ', r.kind === 'sample' && chip('sample', 'warn'), r.lookahead_failed && chip('failed lookahead test', 'bad'), !r.intraday && chip('closed profit only')), r.kind === 'backtest' ? r.strategy + ', trial ' + r.trial : r.kind === 'sample' ? 'random trades' : r.source, r.first + ' to ' + r.last, r.trades.toLocaleString(), money(r.net), el('span', { style: 'white-space:nowrap' }, btn('Tear sheet', function () { openSheet(r.key); }, 'link'), ' ', remove('results', r.key))]; }), 'No saved results yet.', !info.results.some(function (r) { return r.kind === 'sample'; }) && btn('Use sample results', function () { sample('results'); }, 'small')),
    block('Prop account rules', 'The built-in sets are examples. The rules of a real firm are entered by you, with the date and source.', 'rules', 'Load a rule set', ['Rule set', '~As of', 'Maximum loss', 'Profit target', '~'], Object.keys(info.rules).map(function (n) { var r = info.rules[n], ex = info.example_rules.indexOf(n) >= 0; return [el('span', {}, n, ' ', ex && chip('example', 'warn')), r.as_of, money(r.max_drawdown), money(r.profit_target), ex ? '' : remove('rules', n)]; }), '')));
}

/* ---- ledger */
function viewLedger(host) {
  (DEMO ? Promise.resolve(DEMO.ledger) : api('/api/ledger')).then(function (l) {
    if (!l.entries) return put(host, card('Trial ledger', null, el('div', { class: 'empty', text: 'No trials yet. Every backtest run from this page is recorded here.' })));
    var fam = l.trials_by_family;
    put(host, card('Trial ledger', l.intact ? chip('chain intact', 'good') : chip('chain broken: an entry was changed or removed', 'bad'), hint('Every backtest is recorded, and the number of trials of a strategy is used to correct its statistics. The mix and sizes of a portfolio are not counted, so a portfolio selected from many combinations will look better than it is.'),
      el('div', { class: 'row', style: 'margin-bottom:10px' }, Object.keys(fam).map(function (k) { return chip(k + ': ' + fam[k]); })),
      table(['Strategy', '#', 'Trades', 'Net', 'Sharpe', '~Parameters'], l.recent.map(function (e) { return [e.family + (e.kind === 'trial' ? '' : ' (' + e.kind + ')'), e.seq, e.trades == null ? '-' : e.trades.toLocaleString(), money(e.net), e.sharpe == null ? '-' : f2(e.sharpe * Math.sqrt(252)), el('span', { class: 'mono', style: 'font-size:12px;white-space:normal', text: Object.keys(e.params).map(function (k) { return k + ' ' + e.params[k]; }).join(', ') })]; }))));
  }).catch(fail);
}

/* ---- dialogs */
function dialog() { var d = $('dialog'); put.apply(null, [d].concat(Array.prototype.slice.call(arguments))); if (!d.open) d.showModal(); return d; }
function showSheet(name, html, file) {
  var f = el('iframe', { title: 'Tear sheet of ' + name, sandbox: 'allow-scripts allow-popups allow-downloads' }); if (file) f.src = file; else f.srcdoc = html;
  var d = dialog(el('div', { class: 'row', style: 'margin-bottom:10px' }, el('h2', { id: 'dlgtitle', style: 'margin:0', text: 'Tear sheet' }), el('span', { style: 'margin-left:auto' }), !file && btn('Download', function () { download(name + '.html', html, 'text/html'); }, 'small primary'), btn('Close', closeDialog, 'small')), f);
  d.classList.add('sheet'); d.addEventListener('close', function () { d.classList.remove('sheet'); }, { once: true });
}
function openSheet(key) { if (DEMO) return showSheet(key, null, DEMO.sheets[key]); api('/api/tearsheet', { key: key }).then(function (r) { showSheet(key, r.html); }).catch(fail); }
function closeDialog() { $('dialog').close(); }
function confirmBox(title, text, label, fn) { dialog(el('h2', { id: 'dlgtitle', text: title }), hint(text), el('div', { class: 'actions' }, btn('Cancel', closeDialog), btn(label, function () { closeDialog(); fn().catch(fail); }, 'primary'))); }
function download(name, text, type) { var u = URL.createObjectURL(new Blob([text], { type: type })), a = el('a', { href: u, download: name }); document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 2000); }
var KINDS = {
  data: { title: 'Load bar data', accept: '.csv,.txt,.gz,.parquet,.dbn,.zst', about: 'One-minute bars that you already have. The file is checked for common problems before it is added, and it stays on this computer.', add: 'Add bar data' },
  strategies: { title: 'Load a strategy file', accept: '.py', about: 'A Python file with a class that has a name, a params dict and an orders(bars) method. The guide is docs/writing-a-strategy.md in the repository.', add: 'Add and run this file' },
  results: { title: 'Load a trade list', accept: '.csv,.txt', about: 'A NinjaTrader Strategy Analyzer export (Trades tab, right click, Export), a list saved by "fwb backtest --trades", or any CSV with an exit time and a profit column.', add: 'Add result' },
  rules: { title: 'Load a rule set', accept: '.json', about: 'A JSON file with the rules of one account. Download an example from the Prop account page to use as a template.', add: 'Add rule set' }
};
function addDialog(kind) {
  var K = KINDS[kind], up = null, turn = 0, o = { name: '', format: 'csv', symbol: '', tz: 'UTC', stamp: '', front: false, tick: '', point_value: '' }, file = el('input', { type: 'file', accept: K.accept, 'aria-label': K.title, style: 'width:100%' }), form = el('div', { class: 'form' }), out = el('div', { 'aria-live': 'polite' }), go = btn(K.add, submit, 'primary', { disabled: true });
  function field(label, input) { return el('label', {}, label, input); }
  function text(k, more) { var i = el('input', Object.assign({ type: 'text', value: o[k] }, more || {})); i.addEventListener('change', function () { o[k] = i.value.trim(); if (k !== 'name') preview(); }); i.addEventListener('input', function () { o[k] = i.value.trim(); }); return i; }
  function fields(spec) {
    put(form); if (kind === 'data') {
      var stamp = o.stamp || (o.format === 'ninjatrader' ? 'end' : 'start'), front = el('input', { type: 'checkbox', checked: o.front }); front.addEventListener('change', function () { o.front = front.checked; preview(); });
      add(form, [field('Format', select([['csv', 'CSV with a header'], ['ninjatrader', 'NinjaTrader export'], ['databento', 'Databento'], ['table', 'Workbench table']], o.format, function (v) { o.format = v; o.stamp = ''; fields(); preview(); }, 'Format'))]);
      if (o.format !== 'table') add(form, field('Symbol', text('symbol', { placeholder: o.format === 'csv' ? 'for example ES' : 'from the file' })));
      if (o.format === 'csv' || o.format === 'ninjatrader') add(form, [field('Time zone of the file', select(['UTC', 'America/New_York', 'America/Chicago', 'Europe/London', 'Europe/Berlin', 'Asia/Tokyo'], o.tz, function (v) { o.tz = v; preview(); }, 'Time zone')), field('Each time marks', select([['start', 'the start of the bar'], ['end', 'the end of the bar']], stamp, function (v) { o.stamp = v; preview(); }, 'Bar stamp'))]);
      if (o.format !== 'table') add(form, el('label', { class: 'check' }, front, 'The file has several contracts: use the one with the most volume the day before'));
      if (spec) add(form, [field('Tick size of ' + spec, text('tick', { inputmode: 'decimal' })), field('Dollars per point', text('point_value', { inputmode: 'decimal' }))]);
      add(form, field('Save as', text('name')));
    } else if (kind === 'results') add(form, [field('Name', text('name')), field('Time zone of the file', select(['UTC', 'America/New_York', 'America/Chicago', 'Europe/London', 'Europe/Berlin', 'Asia/Tokyo'], o.tz, function (v) { o.tz = v; preview(); }, 'Time zone'))]);
  }
  file.addEventListener('change', function () {
    var f = file.files[0]; if (!f) return; up = null; go.disabled = true; var low = f.name.toLowerCase();
    o.name = f.name.replace(/\.(csv\.gz|csv|txt|parquet|dbn\.zst|dbn|json)$/i, '').replace(/[^A-Za-z0-9 ._+()-]/g, '_').slice(0, 70); o.format = /\.dbn(\.zst)?$/.test(low) ? 'databento' : /\.txt$/.test(low) ? 'ninjatrader' : /\.parquet$/.test(low) ? 'table' : 'csv';
    put(form); put(out, hint('Reading ' + f.name + '...'));
    fetch('/api/upload?name=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error); return j; }); }).then(function (j) { up = j; fields(); preview(); }).catch(function (e) { put(out, el('p', { class: 'neg', text: e.message })); });
  });
  function preview() {
    if (!up) return; var mine = ++turn; go.disabled = true; o.anyway = false;
    api('/api/preview', { token: up.token, kind: kind, options: o }).then(function (p) {
      if (mine !== turn) return; if (kind === 'data' && p.needs_spec && !form.dataset.spec) { form.dataset.spec = p.symbol; fields(p.symbol); } else if (kind === 'data' && !p.needs_spec && form.dataset.spec && p.symbol !== form.dataset.spec) { delete form.dataset.spec; fields(); }
      var lines = []; if (kind === 'data') lines = [el('p', {}, el('b', { text: p.symbol }), ': ' + p.bars.toLocaleString() + ' bars, ' + p.first + ' to ' + p.last + ', ' + p.contracts + ' contract' + (p.contracts === 1 ? '' : 's')), table(['Start (UTC)', 'Open', 'High', 'Low', 'Close', 'Volume'], p.head)];
      if (kind === 'strategies') lines = [p.classes.length ? el('p', {}, 'Strategies found: ', el('b', { text: p.classes.join(', ') })) : null, el('pre', { text: p.source }), el('p', { class: 'finding' }, chip('note', 'warn'), 'This file is a program and will run on this computer with your permissions. It has not been run yet. Only add files you wrote or have read.')];
      if (kind === 'results') lines = [el('p', {}, p.trades.toLocaleString() + ' trades, ' + p.first + ' to ' + p.last + ', net ' + money(p.net))];
      if (kind === 'rules') lines = [el('p', {}, el('b', { text: p.rules.name }), ', as of ' + (p.rules.as_of || 'no date') + ': ' + money(p.rules.account_size) + ' account, ' + money(p.rules.max_drawdown) + ' maximum loss, ' + money(p.rules.profit_target) + ' target')];
      put(out, lines, p.findings.map(function (f) { return el('p', { class: 'finding' }, chip(f.level, f.level === 'error' ? 'bad' : f.level === 'warning' ? 'warn' : ''), f.message); }), kind === 'data' && !p.findings.length ? el('p', { class: 'finding' }, chip('ok', 'good'), 'No problems found.') : null,
        !p.ok && kind === 'data' ? el('label', { class: 'row' }, el('input', { type: 'checkbox', onchange: function (e) { o.anyway = e.target.checked; go.disabled = !o.anyway || p.needs_spec; } }), 'Add this file with its errors') : null);
      go.disabled = !p.ok || p.needs_spec;
    }).catch(function (e) { if (mine === turn) put(out, el('p', { class: 'neg', text: e.message })); });
  }
  function submit() {
    go.disabled = true; api('/api/add', { token: up.token, kind: kind, options: o }).then(function (r) { return refresh().then(function () {
      closeDialog(); if (kind === 'data') save('data', r.added[0]); if (kind === 'strategies') save('strategy', r.added[0]); if (kind === 'rules') { S.rules = r.added[0]; account = null; } if (kind === 'results') { S.on[r.added[0]] = true; S.size[r.added[0]] = 1; keep(); }
      show(); say('Added ' + r.added.join(', ') + '.'); }); }).catch(function (e) { go.disabled = false; put(out, el('p', { class: 'neg', text: e.message })); });
  }
  delete form.dataset.spec; dialog(el('h2', { id: 'dlgtitle', text: K.title }), hint(K.about), file, form, out, el('div', { class: 'actions' }, btn('Cancel', closeDialog), go));
}

/* ---- navigation */
var VIEWS = { portfolio: viewPortfolio, backtest: viewBacktest, account: viewAccount, library: viewLibrary, ledger: viewLedger };
function stamp() { return JSON.stringify([info.datasets, info.strategies]); }
function show() {
  var v = location.hash.slice(1); if (!VIEWS[v]) v = 'portfolio';
  Object.keys(VIEWS).forEach(function (k) { $('view-' + k).hidden = k !== v; });
  document.querySelectorAll('nav.tabs a').forEach(function (a) { if (a.getAttribute('href') === '#' + v) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  VIEWS[v]($('view-' + v)); paint();
}
var theme = load('theme') || 'auto';
function setTheme() { if (theme === 'auto') document.documentElement.removeAttribute('data-theme'); else document.documentElement.dataset.theme = theme; $('theme').textContent = 'Theme: ' + theme; }
$('theme').addEventListener('click', function () { theme = { auto: 'light', light: 'dark', dark: 'auto' }[theme] || 'auto'; save('theme', theme); setTheme(); });
var timer; window.addEventListener('resize', function () { clearTimeout(timer); timer = setTimeout(paint, 80); });
window.addEventListener('hashchange', function () { say(''); show(); });
setTheme();
refresh().then(function () {
  $('mode').textContent = DEMO ? 'read-only demo' : 'on this computer';
  if (DEMO) { $('banner').hidden = false; $('banner').textContent = 'Demo. ' + DEMO.note; }
  var kept = DEMO ? null : load('portfolio'); if (kept) { Object.assign(S, kept); info.results.forEach(function (r) { if (!(S.size[r.key] > 0)) S.size[r.key] = 1; }); refresh().then(show); return; }
  if (info.portfolios.length) openPortfolio(info.portfolios[0].name); show();
}).catch(fail);
})();
