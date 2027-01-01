(function () {
'use strict';
var info = null, daily = {}, lastRun = null, drawn = [], tested = {};
var REPO = 'https://github.com/SamuelPasquale/futures-research-workbench';
var S = { size: {}, name: '', range: 'common', start: '', end: '', mode: 'build', source: 'portfolio', rules: '', fee: {}, evalSize: 1, fundSize: 1, accounts: 1, months: 12, tries: 0, metric: 'mean', from: 0, live: '', against: '', liveSize: 1, compare: null, plan: 'one', ownStop: 0, full: false, stopLast: false, haircut: 0, ownLimit: 1000, most: 3, share: 50, kept: 2, ownAgain: false, refill: false, growMonths: 24, bench: '', benchSize: 1, corr: 'day', liveRules: '', liveDay: '', liveMonth: '', pairs: {}, recent: 'recent' };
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
function link(text, url) { return el('a', { href: url, target: '_blank', rel: 'noopener', text: text }); }
function note(text) { return el('p', { class: 'note' }, text); }
function head(title, lead, more) { return el('div', { class: 'head' }, el('h1', { text: title }), el('p', { class: 'lead' }, lead), more); }
function part(title, about) { return el('div', { class: 'part' }, el('h2', { text: title }), about && note(about), Array.prototype.slice.call(arguments, 2)); }
function block(title, about) { return el('div', { class: 'block' }, el('h2', { text: title }), about && note(about), Array.prototype.slice.call(arguments, 2)); }
function group(title) { return el('div', { class: 'group' }, title && el('h3', { text: title }), Array.prototype.slice.call(arguments, 1)); }
function select(options, value, fn, label) { var s = el('select', { 'aria-label': label, onchange: function () { fn(s.value); } }, options.map(function one(o) { if (o.options) return el('optgroup', { label: o.label }, o.options.map(one)); var p = Array.isArray(o) ? o : [o, o]; return el('option', { value: p[0], text: p[1] }); })); s.value = value; return s; }
function field(label, input, wide) { return el('label', { class: 'field' + (wide ? ' wide' : '') }, el('span', {}, label), input); }
function switcher(options, value, fn, label) { return el('div', { class: 'switch', role: 'group', 'aria-label': label }, options.map(function (o) { return el('button', { type: 'button', 'aria-pressed': String(o[0] === value), text: o[1], onclick: function () { fn(o[0]); } }); })); }
/* A slider with its name and value. fn runs while it moves. */
function slider(label, o, fn, remove) {
  var r = el('input', { type: 'range', min: o.min, max: o.max, step: o.step, 'aria-label': o.aria || label }), out = el('output', {}), fmt = o.fmt || times;
  var hint = o.help && el('p', { class: 'hint' });
  function show() { if (hint) hint.textContent = o.help(+r.value); out.textContent = fmt(+r.value); r.style.setProperty('--f', (r.value - o.min) / (o.max - o.min)); r.setAttribute('aria-valuetext', fmt(+r.value)); }
  r.value = o.value; show(); r.addEventListener('input', function () { show(); fn(+r.value); });
  var line = el('label', { class: 'slide' + (remove ? ' rem' : '') }, el('span', { text: label }), r, out, remove && el('button', { type: 'button', class: 'x', 'aria-label': 'Remove ' + label, text: '\u00d7', onclick: function (e) { e.preventDefault(); remove(); } })); return hint ? el('div', { class: 'told' }, line, hint) : line;
}
/* A control with a sentence below it that says what the present choice means. */
function told(control, text) { return el('div', { class: 'told' }, control, el('p', { class: 'hint', text: text })); }
function times(v) { return v + '\u00d7'; }
function money(v) { return v == null ? '\u2013' : (v < -0.5 ? '\u2212' : '') + '$' + Math.abs(Math.round(v)).toLocaleString('en-US'); }
function short(v) { var a = Math.abs(v); return (v < 0 ? '\u2212$' : '$') + (a >= 1e6 ? +(a / 1e6).toFixed(1) + 'M' : a >= 1e3 ? +(a / 1e3).toFixed(1) + 'k' : Math.round(a)); }
function pct(v) { return v == null ? '\u2013' : v > 0 && v < 0.005 ? '<1%' : v < 1 && v > 0.995 ? '>99%' : Math.round(v * 100) + '%'; }
function f2(v) { return v == null || !isFinite(v) ? '\u2013' : v.toFixed(2).replace('-', '\u2212'); }
function days(v) { return v == null ? 'none' : Math.round(v) + ' trading days'; }
/* 21 trading days are one month. */
function inMonths(v) { var m = Math.round(v / 10.5) / 2; return m < 1 ? 'about ' + many(Math.max(1, Math.round(v / 5)), 'week') : 'about ' + many(m, 'month'); }
function of100(p) { return Math.round(p * 100) + ' of 100'; }
function monthOf(d) { return MONTHS[+d.slice(5, 7) - 1] + ' ' + d.slice(0, 4); }
function many(n, word) { return n.toLocaleString('en-US') + ' ' + word + (n === 1 ? '' : 's'); }
var MEANS = {
  'Sharpe ratio': 'The annualized return relative to the volatility of the daily results. A higher value is better, and a value above 1 is generally considered good.',
  'Maximum drawdown': 'The largest decline of the account from a previous peak to the lowest point that followed it.',
  'Profit factor': 'The gross profit of all winning trades divided by the gross loss of all losing trades. A value below 1 indicates a net loss.'
};
var SHORT = { 'Sharpe ratio': 'return relative to volatility, good above 1', 'Maximum drawdown': 'from a peak to the lowest point after it', 'Profit factor': 'gross profit for each $1 of gross loss' };
/* figs: [[label, value, small text, bad]] */
function figs(list) { return el('dl', { class: 'figs', style: '--n:' + list.length }, list.map(function (f) { return el('div', {}, el('dt', { text: f[0], title: MEANS[f[0]] }), el('dd', { class: f[3] ? 'bad' : '' }, f[1], (f[2] || SHORT[f[0]]) && el('small', { text: f[2] || SHORT[f[0]] }))); })); }
/* Numbers are right aligned. A heading that starts with ~ marks a text column. */
function table(heads, rows) {
  var text = heads.map(function (h, i) { return !i || h[0] === '~'; });
  return el('div', { class: 'scroll' }, el('table', {}, el('thead', {}, el('tr', {}, heads.map(function (h, i) { return el('th', { class: text[i] ? '' : 'n', scope: 'col', text: h.replace('~', '') }); }))),
    el('tbody', {}, rows.map(function (r) { return el('tr', {}, r.map(function (c, i) { return el('td', { class: text[i] ? '' : 'n' }, c); })); }))));
}
function say(text, bad) { var s = $('status'); s.hidden = !text; s.className = 'status' + (bad ? ' error' : ''); s.textContent = text || ''; }
function fail(e) { say(e.message || String(e), true); window.scrollTo(0, 0); }
function save(k, v) { try { localStorage.setItem('fwb.' + k, JSON.stringify(v)); } catch (e) { /* private window: settings last until the page closes */ } }
function load(k) { try { return JSON.parse(localStorage.getItem('fwb.' + k)); } catch (e) { return null; } }
function keep() { save('state', S); }
function later(fn, ms) { var t; return function () { clearTimeout(t); t = setTimeout(fn, ms); }; }

/* ---- the server, or the values stored in the demo page */
function installed() { dialog(el('h2', { id: 'dlgtitle', text: 'Available in the installed version' }), el('p', { class: 'note' }, 'The online demo uses sample data and does not save changes. The installed version is free and works with any price data and strategy.'), el('div', { class: 'actions' }, btn('Close', closeDialog), el('a', { class: 'btn primary', style: 'text-decoration:none', href: REPO + '#install', target: '_blank', rel: 'noopener', text: 'How to install it' }))); }
function live(fn) { return DEMO ? installed : fn; }
function api(path, body) {
  if (DEMO) { installed(); return new Promise(function () {}); }
  return fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined)
    .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.statusText); return j; }); }, function () { throw new Error('The application is not responding. Check that "fwb ui" is still running.'); });
}
function getDaily(key) {
  if (daily[key]) return Promise.resolve(daily[key]);
  if (DEMO) { var d = DEMO.daily[key]; daily[key] = { dates: DEMO.calendars[d.dates], net: d.net, low: d.low, high: d.high }; return Promise.resolve(daily[key]); }
  return api('/api/daily?key=' + encodeURIComponent(key)).then(function (d) { return daily[key] = d; });
}
function getAll(keys) { return Promise.all(keys.map(getDaily)); }
/* The profit through each day, where a result has it. The lowest point of a portfolio is then found minute by minute. */
var through = {};
function getPath(key) { var r = result(key); if (DEMO || !r || !r.path) return Promise.resolve(null); return through[key] ? Promise.resolve(through[key]) : api('/api/path?key=' + encodeURIComponent(key)).then(function (p) { return through[key] = p; }); }
function exact(book, list, d) {
  return Promise.all(list.map(function (i) { return getPath(i.key); })).then(function (paths) {
    if (paths.some(Boolean)) { var low = FWB.combinedLow(list.map(function (i, k) { return { size: i.size, data: d[k], paths: paths[k] }; }), book.dates); book.low = low.map(function (v, i) { return Math.min(Math.max(v, book.low[i]), book.total[i], 0); }); }
    return book;
  });
}
function refresh() {
  return (DEMO ? Promise.resolve(DEMO.info) : api('/api/info')).then(function (i) {
    info = i; var have = {}; i.results.forEach(function (r) { have[r.key] = 1; });
    Object.keys(S.size).forEach(function (k) { if (!have[k]) delete S.size[k]; });
    if (!i.rules[S.rules]) S.rules = (i.results.filter(function (r) { return r.role === 'live' && i.rules[r.rules]; })[0] || {}).rules || (i.rules['LucidFlex 50K'] ? 'LucidFlex 50K' : Object.keys(i.rules)[0]);
  });
}
function result(key) { return info.results.filter(function (r) { return r.key === key; })[0]; }
function component(r) { return r.role !== 'live' && r.role !== 'benchmark'; }
function statusOf(key) { return (info.notes[key] || {}).status || ''; }
/* Options for a menu, in groups by status once some of them have one. */
function grouped(rows) {
  if (!rows.some(function (r) { return statusOf(r.key); })) return rows.map(function (r) { return [r.key, r.key]; });
  return ['Running', 'Ready', 'Testing', 'Idea', '', 'Retired'].map(function (st) { return { label: st ? STATUS_TEXT[st] : 'No status', options: rows.filter(function (r) { return statusOf(r.key) === st; }).map(function (r) { return [r.key, r.key]; }) }; }).filter(function (g) { return g.options.length; });
}
function dataName(f) { var s = f.replace(/\.(csv\.gz|csv|parquet)$/, ''); return s === 'SYNES_1m' ? 'S&P 500 futures, sample prices' : s === 'SYNNQ_1m' ? 'Nasdaq-100 futures, sample prices' : s; }
function strategyName(n) { var s = info.strategies[n]; return s && s.title ? s.title : n; }
var LABELS = { k: 'Distance, share of the previous range', edge: 'Edge of the day, share of its range', min_range_atr: 'Smallest day, in average ranges', stop_atr: 'Stop, in average ranges', target_r: 'Target, multiple of the stop', atr_days: 'Days in the average range', entry_from: 'First entry', entry_until: 'Last entry', flat_at: 'Close by',
  range_minutes: 'Opening range, minutes', min_range_ticks: 'Smallest range, ticks', fast: 'Short average, minutes', slow: 'Long average, minutes', stop_ticks: 'Stop, ticks', target_ticks: 'Target, ticks', lookback: 'Days to look back', lookback_days: 'Days to look back', stop_range_mult: 'Stop, share of the average range' };
function words(k) { if (LABELS[k]) return LABELS[k]; var t = k.replace(/_/g, ' '); return t.charAt(0).toUpperCase() + t.slice(1); }

/* ---- charts (SVG, drawn to the width they have) */
var NS = 'http://www.w3.org/2000/svg';
function svg(tag, attrs, text) { var e = document.createElementNS(NS, tag); for (var k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; }
function chart(draw) { var host = el('div', { class: 'chart' }), c = { host: host, draw: draw }; drawn.push(c); host.redraw = function () { if (host.clientWidth) { host.textContent = ''; draw(host, host.clientWidth); } }; return host; }
function paint() { drawn = drawn.filter(function (c) { return document.contains(c.host); }); drawn.forEach(function (c) { c.host.redraw(); }); }
function scale(lo, hi, top, bottom, gap) {
  if (hi <= lo) hi = lo + 1; var step = FWB.niceStep((hi - lo) / Math.max(1, Math.floor((bottom - top) / (gap || 58)))), ticks = [];
  for (var v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  return { ticks: ticks, y: function (v) { return top + (hi - v) / (hi - lo) * (bottom - top); } };
}
function tipBox(host) { var t = el('div', { class: 'tip' }); host.appendChild(t); return { show: function (x, W, title, rows) { put(t, el('div', { class: 't', text: title }), rows.map(function (r) { return el('div', {}, r[2] && el('span', { class: 'key', style: 'background:' + r[2] }), r[0], el('b', { text: r[1] })); })); t.style.display = 'block'; t.style.top = '8px'; t.style.left = Math.max(0, Math.min(W - t.offsetWidth, x + 16 + t.offsetWidth > W ? x - 16 - t.offsetWidth : x + 16)) + 'px'; }, hide: function () { t.style.display = 'none'; } }; }
function gridLines(g, sc, L, R, W, fmt) { sc.ticks.forEach(function (v) { g.appendChild(svg('line', { x1: L, x2: W - R, y1: sc.y(v), y2: sc.y(v), stroke: v === 0 ? 'var(--axis)' : 'var(--grid)' })); g.appendChild(svg('text', { x: L - 10, y: sc.y(v) + 4, 'text-anchor': 'end' }, fmt(v))); }); }
function dateLabels(g, dates, X, W, H) {
  if (dates.length < 64) {
    var gap = Math.max(1, Math.ceil(dates.length / Math.max(1, Math.floor(W / 78)))); dates.forEach(function (d, i) { if (i % gap || X(i) > W - 38 || i && d === dates[i - 1]) return; g.appendChild(svg('text', { x: X(i), y: H - 5 }, MONTHS[+d.slice(5, 7) - 1] + ' ' + +d.slice(8))); }); return;
  }
  var len = dates.length < 380 ? 7 : 4, starts = [];
  dates.forEach(function (d, i) { if (!i && (len === 4 ? d.slice(5, 7) > '09' : d.slice(8) > '20') || i && d.slice(0, len) === dates[i - 1].slice(0, len)) return; starts.push(i); });
  var every = Math.max(1, Math.ceil(starts.length / Math.max(1, Math.floor(W / (len === 7 ? 74 : 50)))));
  starts.forEach(function (i, k) { var d = dates[i]; if (k % every || X(i) > W - 38) return; g.appendChild(svg('text', { x: X(i), y: H - 5 }, len === 7 ? MONTHS[+d.slice(5, 7) - 1] + ' ' + d.slice(2, 4) : d.slice(0, 4))); });
}
function path(values, X, y, step) { var p = ''; for (var i = 0; i < values.length; i += step) p += (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + y(values[i]).toFixed(1); return p + 'L' + X(values.length - 1).toFixed(1) + ' ' + y(values[values.length - 1]).toFixed(1); }
/* get() -> {dates | labels, lines: [{name, values, color, width, dash}], down: values, bands: [[lo, hi]], marks}. down is drawn below, on its own scale. */
function lines(get, H, label, fmt) {
  fmt = fmt || money;
  return chart(function (host, W) {
    var o = get(), L = 58, R = 4, B = 26, n = (o.dates || o.labels).length, lo = 0, hi = 0, h1 = o.down ? Math.round((H - B) * 0.7) : H - B, low = 0;
    o.lines.concat((o.bands || []).map(function (b) { return { values: b.lo.concat(b.hi) }; })).forEach(function (s) { s.values.forEach(function (v) { if (v == null) return; if (v < lo) lo = v; if (v > hi) hi = v; }); }); if (o.floorAt != null) { lo = o.floorAt; o.lines.forEach(function (s) { s.values.forEach(function (v) { if (v != null && v < lo) lo = v; }); }); }
    var X = function (i) { return L + i / Math.max(1, n - 1) * (W - L - R); }, g = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, height: H, role: 'img', 'aria-label': label }), sc = scale(lo, hi, 10, h1), step = Math.max(1, Math.floor(n / (W * 1.2))), sd;
    gridLines(g, sc, L, R, W, o.plain ? String : short);
    if (o.down) { low = Math.min(-1, Math.min.apply(0, o.down)); sd = scale(low, 0, h1 + 26, H - B, 44); gridLines(g, sd, L, R, W, short); }
    if (o.dates) dateLabels(g, o.dates, X, W, H); else { var gap = Math.ceil(n / Math.max(1, Math.floor((W - L) / 96))); o.labels.forEach(function (t, i) { if (i % gap === 0) g.appendChild(svg('text', { x: X(i), y: H - 5, 'text-anchor': i ? i > n - 2 ? 'end' : 'middle' : 'start' }, t)); }); }
    (o.bands || []).forEach(function (b) { var d = path(b.hi, X, sc.y, 1); for (var i = n - 1; i >= 0; i--) d += 'L' + X(i).toFixed(1) + ' ' + sc.y(b.lo[i]).toFixed(1); g.appendChild(svg('path', { d: d + 'Z', fill: b.color, opacity: b.opacity })); });
    o.lines.forEach(function (s) { if (s.values.some(function (v) { return v == null; })) { var run = []; s.values.concat([null]).forEach(function (v, i) { if (v != null) return run.push([i, v]); if (run.length) g.appendChild(svg('path', { d: 'M' + run.map(function (p) { return X(p[0]).toFixed(1) + ' ' + sc.y(p[1]).toFixed(1); }).join('L'), fill: 'none', stroke: s.color, 'stroke-width': s.width || 2, 'stroke-dasharray': s.dash || 'none' })); run = []; }); return; }
      g.appendChild(svg('path', { d: path(s.values, X, sc.y, step), fill: 'none', stroke: s.color, 'stroke-width': s.width || 2, 'stroke-linejoin': 'round', 'stroke-dasharray': s.dash || 'none' })); });
    if (o.down) { var d = path(o.down, X, sd.y, step); g.appendChild(svg('path', { d: d + 'L' + X(n - 1) + ' ' + sd.y(0) + 'L' + X(0) + ' ' + sd.y(0) + 'Z', fill: 'var(--orange)', opacity: 0.28 })); g.appendChild(svg('path', { d: d, fill: 'none', stroke: 'var(--orange)', 'stroke-width': 1.2 })); }
    (o.marks || []).forEach(function (m) { g.appendChild(svg('circle', { cx: X(m.i), cy: sc.y(m.v), r: 5, fill: m.color, stroke: 'var(--bg)', 'stroke-width': 2 })); });
    var hair = svg('line', { y1: 10, y2: H - B, stroke: 'var(--axis)', visibility: 'hidden' }); g.appendChild(hair); host.appendChild(g); var tip = tipBox(host);
    g.addEventListener('pointermove', function (e) { var i = Math.max(0, Math.min(n - 1, Math.round((e.clientX - g.getBoundingClientRect().left - L) / (W - L - R) * (n - 1)))), x = X(i); hair.setAttribute('x1', x); hair.setAttribute('x2', x); hair.setAttribute('visibility', 'visible');
      var rows = o.lines.filter(function (s) { return s.name && s.values[i] != null; }).map(function (s) { return [s.name, fmt(s.values[i]), s.color]; }); if (o.down) rows.push(['Below its previous peak', fmt(o.down[i]), 'var(--orange)']); (o.marks || []).forEach(function (m) { if (m.i === i) rows.push([m.text, '', m.color]); }); tip.show(x, W, o.dates ? o.dates[i] : o.titles ? o.titles[i] : o.labels[i], rows); });
    g.addEventListener('pointerleave', function () { hair.setAttribute('visibility', 'hidden'); tip.hide(); });
  });
}
/* bars: [{label, value, color, tip: [title, rows], text}] */
function bars(list, H, label, fmt) {
  return chart(function (host, W) {
    var L = 58, R = 4, B = 26, v = list.map(function (b) { return b.value; }), lo = Math.min.apply(0, v.concat(0)), hi = Math.max.apply(0, v.concat(0)), sc = scale(lo, hi, 20, H - B), w = (W - L - R) / list.length, bw = Math.min(46, Math.max(1, w - 2)), y0 = sc.y(0), last = -99, tip;
    var g = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, height: H, role: 'img', 'aria-label': label }); gridLines(g, sc, L, R, W, fmt);
    list.forEach(function (b, i) {
      var cx = L + w * (i + 0.5), y = sc.y(b.value), h = Math.abs(y - y0); g.appendChild(svg('rect', { x: cx - bw / 2, y: Math.min(y, y0), width: bw, height: h, fill: b.color, rx: Math.min(2, h / 2) }));
      if (b.text) g.appendChild(svg('text', { x: cx, y: b.value >= 0 ? y - 7 : y + 16, 'text-anchor': 'middle', class: 'val' }, b.text));
      if (b.label && cx - last > 52 && cx < W - 14) { last = cx; g.appendChild(svg('text', { x: cx, y: H - 5, 'text-anchor': 'middle' }, b.label)); }
      var hit = svg('rect', { x: L + w * i, y: 10, width: w, height: H - B, fill: 'transparent' }); hit.addEventListener('pointermove', function () { tip.show(cx, W, b.tip[0], b.tip[1]); }); hit.addEventListener('pointerleave', function () { tip.hide(); }); g.appendChild(hit);
    });
    host.appendChild(g); tip = tipBox(host);
  });
}
function legend(list) { return el('div', { class: 'legend' }, list.map(function (l) { return el('span', {}, el('i', { class: 'key', style: 'background:' + l[1] + (l[2] ? ';height:' + l[2] : '') }), l[0]); })); }
/* Profit in the text color and losses in orange, stronger for larger amounts. */
function tint(v) { var a = Math.min(1, Math.abs(v)); return 'background:color-mix(in srgb,var(' + (v < 0 ? '--orange' : '--ink') + ') ' + Math.round(6 + a * 62) + '%,var(--panel));color:' + (a > (v < 0 ? 0.72 : 0.65) ? '#121415' : 'var(--ink)'); }
function countBars(values, H, label, fmt, unit) {
  if (!values.length) return note('No cases to show.'); var lo = values[0], hi = values[values.length - 1], w = FWB.niceStep(Math.max(1, hi - lo) / 18), from = Math.floor(lo / w) * w, n = Math.floor((hi - from) / w) + 1, c = new Array(n).fill(0);
  values.forEach(function (v) { c[Math.min(n - 1, Math.floor((v - from) / w))]++; });
  return bars(c.map(function (k, i) { var a = from + i * w; return { label: fmt(a), value: k / values.length * 100, color: a + w / 2 < 0 ? 'var(--orange)' : 'var(--ink)', tip: [fmt(a) + ' to ' + fmt(a + w), [[unit, pct(k / values.length)]]] }; }), H, label, function (v) { return Math.round(v) + '%'; });
}

/* ---- portfolio */
function held() { return Object.keys(S.size).filter(function (k) { return S.size[k] > 0; }); }
function items() { return held().map(function (k) { return { key: k, size: S.size[k] }; }); }
function commonRange(d) { var w = FWB.windows(d); return w.common[0] <= w.common[1] ? w.common : w.all; }
function range(list) { if (S.range === 'custom') return [S.start, S.end]; var w = FWB.windows(list); return S.range === 'common' && w.common[0] <= w.common[1] ? w.common : w.all; }
function current() { return info.portfolios.filter(function (p) { return p.name === S.name; })[0]; }
function matches(p) { var a = items(); return !!p && p.items.length === a.length && p.items.every(function (i) { return S.size[i.key] === i.size; }); }
function openPortfolio(p) { S.name = p.name || ''; S.size = {}; p.items.forEach(function (i) { S.size[i.key] = i.size; }); keep(); }
function sample(kind) { say(kind === 'data' ? 'Generating two years of sample prices. This takes about half a minute.' : 'Making sample results...'); return api('/api/sample', { kind: kind }).then(refresh).then(function () { say(''); if (kind === 'results') openPortfolio(info.portfolios.filter(function (p) { return p.name === 'Sample portfolio'; })[0]); show(); }).catch(fail); }
/* items -> the combined daily figures on the chosen period */
function bookOf(list, whole) { return getAll(list.map(function (i) { return i.key; })).then(function (d) { var w = whole ? commonRange(d) : range(d); return exact(FWB.book(list.map(function (i, k) { return { key: i.key, size: i.size, data: d[k] }; }), w[0], w[1]), list, d); }); }
function about(r) {
  var span = r.first.slice(0, 4) === r.last.slice(0, 4) ? r.first.slice(0, 7) + ' to ' + r.last.slice(0, 7) : r.first.slice(0, 4) + ' to ' + r.last.slice(0, 4);
  return (r.kind === 'sample' ? 'Simulated sample trades' : r.kind === 'backtest' ? 'Backtest on ' + dataName(r.data) : 'Trade list from ' + r.source) + ', ' + span;
}
function viewPortfolio(host) {
  var top = head('Portfolio', 'Several strategies can be combined and evaluated as one portfolio. Each figure is updated as the size of a strategy is changed.',
    switcher([['build', 'Build a portfolio'], ['find', 'Find one for an account'], ['compare', 'Compare portfolios']], S.mode, function (m) { S.mode = m; keep(); show(); }, 'What to do'));
  if (!info.results.length) return put(host, top, el('div', { class: 'empty' }, 'A portfolio consists of saved results, which can come from a backtest or from a trade list exported by another program. Sample results are also available.',
    el('div', { class: 'row' }, btn('Run a backtest', function () { location.hash = 'backtest'; }, 'primary'), btn('Load a trade list', function () { addDialog('results'); }), btn('Use sample results', function () { sample('results'); }))));
  put(host, top, S.mode === 'find' ? findView() : S.mode === 'compare' ? compareView() : buildView());
}
function buildView() {
  var left = el('div', { class: 'controls' }), figBox = el('div'), below = el('div'), now = {}, hot = '', data = {}, book = null, base = null, marks = info.results.filter(function (r) { return r.role === 'benchmark'; }), moving = 0, dates = [], keyBox = el('div');
  function parts(b, sizes) { return b.parts.map(function (p) { var s = p.size ? (sizes[p.key] || 0) / p.size : 0; return { key: p.key, values: [0].concat(FWB.cumulative(p.net.map(function (v) { return v * s; }))) }; }); }
  var main = lines(function () {
    if (!book) return { labels: ['', ''], lines: [{ values: [0, 0], color: 'none' }] };
    var t = book.dates.map(function () { return 0; }); book.parts.forEach(function (p) { var s = p.size ? (now[p.key] || 0) / p.size : 0; p.net.forEach(function (v, i) { t[i] += v * s; }); });
    var each = parts(book, now), l = each.filter(function (p) { return p.key !== hot; }).map(function (p) { return { name: p.key, values: p.values, color: 'var(--gray)', width: 1 }; });
    l.push({ name: 'Portfolio', values: [0].concat(FWB.cumulative(t)), color: 'var(--ink)', width: 2.4 }); each.forEach(function (p) { if (p.key === hot) l.push({ name: p.key, values: p.values, color: 'var(--orange)', width: 1.8 }); });
    if (base) l.unshift({ name: S.bench + (S.benchSize === 1 ? '' : ', ' + times(S.benchSize)), values: base, color: 'var(--blue)', width: 1.6 });
    return { dates: dates, lines: l, down: [0].concat(FWB.drawdown(t)) };
  }, Math.max(380, Math.min(560, innerHeight * 0.58)), 'Profit of the portfolio and of each strategy over time, with the drawdown below');
  function redraw() { var far = false; book && book.parts.forEach(function (p) { var g = S.size[p.key] || 0, n = now[p.key] == null ? 0 : now[p.key]; if (Math.abs(g - n) > 0.01 && !matchMedia('(prefers-reduced-motion:reduce)').matches) { now[p.key] = n + (g - n) * 0.22; far = true; } else now[p.key] = g; }); main.redraw(); moving = far ? requestAnimationFrame(redraw) : 0; }
  function go() { if (!moving) moving = requestAnimationFrame(redraw); }
  function heat(k) { return function () { if (hot !== k) { hot = k; go(); } }; }
  var rest = later(function () { if (document.contains(below) && book) { details(); paint(); } }, 220);
  function calc() {
    var list = items(); keep(); state();
    if (!list.length) { book = null; put(figBox, el('p', { class: 'empty', text: 'Add a strategy to begin.' })); put(below); main.hidden = keyBox.hidden = true; return; }
    if (S.bench && !result(S.bench)) S.bench = '';
    getAll(list.map(function (i) { return i.key; }).concat(S.bench ? [S.bench] : [])).then(function (d) {
      var line = S.bench ? d.pop() : null, w = range(d), b = FWB.book(list.map(function (i, k) { return { key: i.key, size: i.size, data: d[k] }; }), w[0], w[1]); if (b.dates.length < 2) { put(figBox, note('There are no results in this period.')); put(below); main.hidden = true; return; }
      main.hidden = keyBox.hidden = false; book = b; dates = [b.dates[0]].concat(b.dates); var s = FWB.summary(b); base = null; if (line) { var at = {}, sofar = 0; line.dates.forEach(function (t, i) { at[t] = line.net[i]; }); base = [0].concat(b.dates.map(function (t) { return sofar += (at[t] || 0) * S.benchSize; })); }
      put(figBox, figs([['Profit per year', money(s.perYear), 'average, ' + money(s.net) + ' in total', s.perYear < 0], ['Sharpe ratio', f2(s.sharpe)], ['Maximum drawdown', money(-s.maxDrawdown)], ['Worst day', money(s.worstDay), 'on ' + longDate(s.worstDate)]]), el('p', { class: 'note', style: 'margin-top:18px' }, 'Results from ' + longDate(b.dates[0]) + ' to ' + longDate(b.dates[b.dates.length - 1]) + ' at the sizes selected. The rules and fees of a prop account are not included. The graph depicts the cumulative profit, and the area below it depicts the drawdown from the previous peak.')); go(); rest();
    }).catch(fail);
  }
  function details() {
    var b = book, s = FWB.summary(b), mo = FWB.monthly(b.dates, b.total), max = Math.max.apply(0, mo.map(function (m) { return Math.abs(m.net); })) || 1, by = {}, traded;
    mo.forEach(function (m) { (by[m.ym.slice(0, 4)] = by[m.ym.slice(0, 4)] || {})[+m.ym.slice(5)] = m.net; });
    traded = b.total.filter(function (_, i) { return b.parts.some(function (p) { return p.net[i] !== 0; }); });
    var bins = FWB.histogram(traded), c = FWB.correlation(S.corr === 'month' ? { dates: mo, parts: b.parts.map(function (p) { return { net: FWB.monthly(b.dates, p.net).map(function (m) { return m.net; }) }; }) } : b), many2 = b.parts.length > 1;
    put(below,
      part('Results by month', many(s.months, 'month') + ' from ' + longDate(b.dates[0]) + ' to ' + longDate(b.dates[b.dates.length - 1]) + '. ' + pct(s.positiveMonths) + ' of them were profitable.', el('div', { class: 'scroll' }, el('table', { class: 'heat' }, el('thead', {}, el('tr', {}, el('th'), MONTHS.concat('Year').map(function (m) { return el('th', { class: 'n', text: m }); }))),
        el('tbody', {}, Object.keys(by).map(function (y) { var t = 0; return el('tr', {}, el('td', { text: y }), MONTHS.map(function (_, i) { var v = by[y][i + 1]; if (v == null) return el('td'); t += v; return el('td', { class: 'n', style: tint(v / max), text: short(v) }); }), el('td', { class: 'n' + (t < 0 ? ' bad' : ''), text: short(t) })); }))))),
      part('Contribution of each strategy', 'All figures cover the same period as the chart. A strategy contributes the most when it is profitable on days when the others lose money. If the Sharpe ratio of the portfolio is higher without a strategy, that strategy has reduced the risk-adjusted return.', table(['Strategy', 'Size', 'Profit', 'Share of profit', 'Sharpe ratio', 'Maximum drawdown', 'Profit on the worst 5% of days', 'Portfolio Sharpe ratio without it'], FWB.components(b).map(function (p) { return [p.key, p.size + '\u00d7', money(p.net), p.share == null ? '\u2013' : pct(p.share), f2(p.sharpe), money(-p.maxDrawdown), money(p.onWorstDays), f2(p.sharpeWithout)]; }))),
      el('div', { class: 'part two' }, block('Distribution of daily results', pct(s.positiveDays) + ' of the days with a trade were profitable. Each bar represents the number of days with a profit or loss in that range.', bars(bins.map(function (x) { return { label: short(x.from), value: x.count, color: (x.from + x.to) / 2 < 0 ? 'var(--orange)' : 'var(--ink)', tip: [x.first ? 'below ' + money(x.to) : x.last ? money(x.from) + ' and above' : money(x.from) + ' to ' + money(x.to), [['Days', String(x.count)]]] }; }), 250, 'Number of days by profit', function (n) { return String(Math.round(n)); })),
        block('Correlation between strategies', 'The correlation is calculated from daily results. A value near 0 indicates that two strategies are independent, and a negative value indicates that they tend to offset each other.', many2 && switcher([['day', 'By day'], ['month', 'By month']], S.corr, function (v) { S.corr = v; keep(); details(); paint(); }, 'Compare results'), many2 ? el('div', { class: 'scroll', style: 'margin-top:14px' }, el('table', { class: 'heat' }, el('thead', {}, el('tr', {}, el('th'), b.parts.map(function (p, i) { return el('th', { class: 'n', title: p.key, text: String(i + 1) }); }))), el('tbody', {}, b.parts.map(function (p, i) { return el('tr', {}, el('td', { text: (i + 1) + '. ' + p.key }), c[i].map(function (v, j) { return i === j ? el('td', { class: 'n', style: 'color:var(--gray)', text: '1' }) : el('td', { class: 'n', style: tint(-v), text: f2(v) }); })); })))) : note('Add a second strategy to compare them.'))));
  }
  var stateBox = el('span', { class: 'tag' });
  function state() { stateBox.textContent = !held().length ? '' : matches(current()) ? '' : S.name ? 'Changed since it was saved' : 'Not saved'; }
  function rows() {
    var shown = Object.keys(S.size), g = group('Strategies and sizes'); shown.forEach(function (k) {
      var row = slider(k, { min: 0, max: Math.max(5, S.size[k]), step: 0.5, value: S.size[k], aria: k + ' size' }, function (v) { S.size[k] = v; hot = k; calc(); }, function () { delete S.size[k]; hot = ''; keep(); show(); });
      row.title = about(result(k)); row.addEventListener('pointerenter', heat(k)); row.addEventListener('pointerleave', heat('')); add(g, row);
    });
    var free = grouped(info.results.filter(function (r) { return S.size[r.key] == null && component(r); }));
    if (free.length) add(g, select([['', 'Add a strategy']].concat(free), '', function (v) { if (v) { S.size[v] = 1; keep(); show(); } }, 'Add a strategy'));
    return g;
  }
  put(left, rows(), group('Period', select([['common', 'When all of them have results'], ['all', 'All available results'], ['custom', 'Choose dates']], S.range, function (v) { S.range = v; if (v === 'custom' && !S.start && book) { S.start = book.dates[0]; S.end = book.dates[book.dates.length - 1]; } keep(); show(); }, 'Period'),
      S.range === 'custom' && el('div', { class: 'row', style: 'flex-wrap:nowrap' }, el('input', { type: 'date', value: S.start, 'aria-label': 'From', onchange: function (e) { S.start = e.target.value; calc(); } }), el('input', { type: 'date', value: S.end, 'aria-label': 'To', onchange: function (e) { S.end = e.target.value; calc(); } }))),
    marks.length > 0 && group('Compare to the market', select([['', 'No comparison']].concat(marks.map(function (m) { return m.key; })), S.bench, function (v) { S.bench = v; keep(); show(); }, 'Compare to the market'), S.bench && slider('Contracts', { min: 1, max: 10, step: 1, value: S.benchSize, fmt: String }, function (v) { S.benchSize = v; calc(); })),
    group('Saved portfolios', stateBox, info.portfolios.length > 0 && select([['', 'Open a portfolio']].concat(info.portfolios.map(function (p) { return p.name; })), current() ? S.name : '', function (v) { if (v) { openPortfolio(info.portfolios.filter(function (p) { return p.name === v; })[0]); show(); } }, 'Open a portfolio'),
      el('div', { class: 'row' }, btn('Save', live(savePortfolio), 'link'), !DEMO && current() && btn('Delete', function () { confirmBox('Delete "' + S.name + '"?', 'The results in it are not removed.', 'Delete', function () { return api('/api/portfolio/delete', { name: S.name }).then(function () { S.name = ''; keep(); return refresh(); }).then(show); }); }, 'link'), btn('Clear', function () { S.size = {}; S.name = ''; keep(); show(); }, 'link'), info.portfolios.length > 0 && btn('Export all', function () { download('portfolios.json', JSON.stringify(info.portfolios, null, 1), 'application/json'); }, 'link'), btn('Import', live(importPortfolios), 'link'), held().length > 0 && btn('Copy summary', copySummary, 'link')), current() && current().note && el('details', {}, el('summary', { text: 'Notes on this portfolio' }), el('p', { class: 'note', style: 'white-space:pre-wrap;margin-top:8px', text: current().note }))),
    el('div', { class: 'row' }, btn('Test in a prop account', function () { S.source = 'portfolio'; keep(); location.hash = 'account'; }, 'primary'), btn('Performance report', portfolioReport)));
  put(keyBox, legend([['Portfolio', 'var(--ink)', '3px'], ['Each strategy', 'var(--gray)']].concat(S.bench ? [[S.bench, 'var(--blue)', '3px']] : [], [['Drawdown from the previous peak', 'var(--orange)']])));
  setTimeout(calc); return [el('div', { class: 'split' }, left, el('div', {}, figBox, main, keyBox)), below];
}
function savePortfolio() {
  var name = el('input', { type: 'text', maxlength: 80, value: S.name, 'aria-label': 'Name' }), text = el('textarea', { class: 'plain', rows: 4, maxlength: 5000 }); text.value = (current() || {}).note || '';
  dialog(el('h2', { id: 'dlgtitle', text: 'Save this portfolio' }), el('div', { class: 'form' }, field('Name', name), field('Notes', text, true)), el('div', { class: 'actions' }, btn('Cancel', closeDialog), btn('Save', function () {
    var n = name.value.trim(); api('/api/portfolio/save', { name: n, items: items(), note: text.value }).then(function () { S.name = n; keep(); closeDialog(); return refresh(); }).then(show).catch(function (e) { closeDialog(); fail(e); }); }, 'primary')));
}
/* Portfolios from a file that "Export all" made. One that has the name of a saved portfolio replaces it. */
function importPortfolios() {
  var file = el('input', { type: 'file', accept: '.json', 'aria-label': 'File' }), err = el('p', { class: 'bad' });
  dialog(el('h2', { id: 'dlgtitle', text: 'Import portfolios' }), note('Select a file that was made with "Export all". A saved portfolio with the same name is replaced.'), file, err, el('div', { class: 'actions' }, btn('Cancel', closeDialog), btn('Import', function () {
    if (!file.files[0]) return; file.files[0].text().then(function (t) {
      var list; try { list = JSON.parse(t); } catch (e) { list = null; } if (!Array.isArray(list) || !list.every(function (p) { return p && p.name && Array.isArray(p.items); })) throw new Error('This file does not contain portfolios.');
      var missing = {}, good = list.filter(function (p) { var ok = true; p.items.forEach(function (i) { if (!result(i.key)) { missing[i.key] = 1; ok = false; } }); return ok; }), chain = Promise.resolve();
      good.forEach(function (p) { chain = chain.then(function () { return api('/api/portfolio/save', { name: p.name, items: p.items, note: p.note || '' }); }); });
      return chain.then(refresh).then(function () { closeDialog(); show(); say('Imported ' + many(good.length, 'portfolio') + '.' + (good.length < list.length ? ' ' + many(list.length - good.length, 'portfolio') + ' could not be imported, because these results are not in the library: ' + Object.keys(missing).join(', ') + '.' : '')); });
    }).catch(function (e) { err.textContent = e.message; }); }, 'primary')));
}
function copySummary() {
  bookOf(items()).then(function (b) {
    var s = FWB.summary(b), t = (S.name && matches(current()) ? S.name : 'Portfolio') + ', ' + b.dates[0] + ' to ' + b.dates[b.dates.length - 1] + '\n' + items().map(function (i) { return i.key + ' ' + times(i.size); }).join('\n') + '\nProfit ' + money(s.net) + ', per year ' + money(s.perYear) + '\nSharpe ratio ' + f2(s.sharpe) + '\nMaximum drawdown ' + money(-s.maxDrawdown) + '\nWorst day ' + money(s.worstDay) + ' (' + s.worstDate + ')\nProfitable months ' + pct(s.positiveMonths);
    return navigator.clipboard.writeText(t).then(function () { say('The summary was copied.'); }, function () { dialog(el('h2', { id: 'dlgtitle', text: 'Summary' }), el('pre', { text: t }), el('div', { class: 'actions' }, btn('Close', closeDialog))); });
  }).catch(fail);
}
function portfolioReport() {
  if (DEMO) { if (matches(current())) return showSheet(S.name, null, DEMO.sheets['portfolio ' + S.name]); return installed(); }
  getAll(held()).then(function (d) { var w = range(d); return api('/api/report', { items: items(), start: w[0], end: w[1], title: S.name || 'Portfolio' }); }).then(function (r) { showSheet(S.name || 'Portfolio', r.html); }).catch(fail);
}

/* ---- the automatic search */
/* How an account is traded in every simulation of this page and of the account page: for how long, and what follows a failure. */
function runText() { return S.tries === 1 ? 'only one evaluation bought' : S.tries ? 'at most ' + many(S.tries, 'evaluation') + ' bought' : 'a new evaluation bought after every failure'; }
function testGroup(changed, title) {
  return group(title || 'Length and failures', slider('Length', { min: 3, max: 36, step: 3, value: S.months, fmt: function (v) { return v + ' mo.'; }, help: function (v) { return 'The account is traded for ' + many(v, 'month') + ' in every simulation. All probabilities and amounts refer to this length.'; } }, function (v) { S.months = v; keep(); changed(); }),
    triesPicker(changed));
}
function triesPicker(changed) {
  var hint = el('p', { class: 'hint' }); function tell() { hint.textContent = S.tries ? 'Trading stops when ' + (S.tries === 1 ? 'the evaluation fails or its funded account ends' : S.tries + ' evaluations have been used') + ', even if time remains.' : 'A new evaluation is bought the next day when an evaluation fails or a funded account ends. Its price is included in all results.'; } tell();
  return el('div', { class: 'told' }, select([['0', 'Buy again after every failure'], ['1', 'Buy one evaluation only'], ['2', 'Buy at most 2 evaluations'], ['3', 'Buy at most 3 evaluations'], ['5', 'Buy at most 5 evaluations'], ['10', 'Buy at most 10 evaluations']], String(S.tries), function (v) { S.tries = +v; keep(); tell(); changed(); }, 'After a failure'), hint);
}
function findView() {
  var F = Object.assign({ loss: 25, pay: 50, days: 90, own: 1000, max: 3, most: 5, skip: {} }, load('find') || {}), out = el('div'), old = el('p', { class: 'hint', hidden: true, text: 'The settings were changed after this search. Search again to update the results.' }), go = btn('Find portfolios', run, 'primary'), stop = false;
  function keepF() { save('find', F); old.hidden = !out.querySelector('.pick'); }
  function pool() { return info.results.filter(component); }
  function usable() { return pool().filter(function (r) { return F.skip[r.key] === undefined ? (r.kind !== 'backtest' || !DEMO && r.net > 0) && statusOf(r.key) !== 'Retired' : !F.skip[r.key]; }); }
  function mark(test) { pool().forEach(function (r) { F.skip[r.key] = !test(r); }); keepF(); show(); }
  function run() {
    var rules = accountRules(), use = usable().map(function (r) { return r.key; }); if (rules.eval_fee == null) return put(out, el('p', { class: 'empty', text: 'Enter the evaluation price of this account first.' })); if (use.length < 1) return put(out, el('p', { class: 'empty', text: 'Select at least one strategy.' }));
    go.disabled = true; stop = false; old.hidden = true; var bar = el('progress', { max: 100, value: 0 }), text = el('p', { class: 'note' }); put(out, text, bar, el('div', { class: 'row', style: 'margin-top:16px' }, btn('Stop', function () { stop = true; }, 'link')));
    getAll(use).then(function (d) {
      function shared() { var w = FWB.windows(d); return FWB.book(use.map(function (k, i) { return { key: k, size: 1, data: d[i] }; }), w.common[0], w.common[1]); }
      var b = shared(), out2 = []; while (b.dates.length < 120 && use.length > 1) { var s0 = 0; d.forEach(function (x, i) { if (x.dates.length < d[s0].dates.length) s0 = i; }); out2.push(use[s0]); use.splice(s0, 1); d.splice(s0, 1); b = shared(); } /* a short history would shorten the test for all others */
      if (b.dates.length < 120) throw new Error('The selected strategies share only ' + many(b.dates.length, 'day') + ' of results. At least 120 are needed.');
      var at = {}; b.dates.forEach(function (x, i) { at[x] = i; });
      var list = use.map(function (k, j) { var x = { key: k, net: new Float64Array(b.dates.length), low: new Float64Array(b.dates.length), high: new Float64Array(b.dates.length) }; d[j].dates.forEach(function (t, i) { var p = at[t]; if (p == null) return; x.net[p] = d[j].net[i]; x.low[p] = d[j].low ? d[j].low[i] : Math.min(0, d[j].net[i]); x.high[p] = d[j].high ? d[j].high[i] : Math.max(0, d[j].net[i]); }); return x; });
      var sizes = []; for (var s = 1; s <= F.max; s++) sizes.push(s);
      var asked = { loss: F.loss / 100, pay: F.pay / 100, days: F.days, own: F.own, sizes: sizes, most: F.most, months: S.months, tries: S.tries }, how = runText(), step = FWB.search(list, rules, asked), total = 1;
      (function turn() { if (stop || !document.contains(out)) { go.disabled = false; put(out); return; } var r = step(40); if (!r.done) { total = Math.max(total, r.tried + r.left); bar.value = r.tried / total * 100; text.textContent = 'Tested ' + r.tried.toLocaleString('en-US') + ' portfolios in ' + rules.name + '.'; return setTimeout(turn); } go.disabled = false; put(out, answer(r, list, b, rules, asked, how), out2.length > 0 && note('Not included, because the history is too short to be tested with the others: ' + out2.join(', ') + '.')); paint(); })();
    }).catch(function (e) { go.disabled = false; put(out, el('p', { class: 'bad', text: e.message })); });
  }
  function answer(r, list, b, rules, asked, how) {
    var good = r.best.filter(function (x) { return x.inside; }), best = good.concat(r.best.filter(function (x) { return !x.inside; })), colors = ['var(--orange)', 'var(--ink)', 'var(--blue)'], length = many(asked.months, 'month');
    function mixOf(x) { return list.map(function (l, j) { return x.sizes[j] ? { key: l.key, size: x.sizes[j] } : null; }).filter(Boolean); }
    function total(x) { var c = 0; return [0].concat(b.dates.map(function (_, i) { list.forEach(function (l, j) { c += l.net[i] * x.sizes[j]; }); return c; })); }
    var worse = best[0] && best[0].late.mean < best[0].early.mean * 0.5, rows = [['Average result', function (s) { return money(s.mean); }, function (s) { return s.mean < 0; }], ['Probability of loss', function (s) { return pct(s.pLoss); }, function (s) { return s.pLoss > asked.loss; }], ['Probability of payout', function (s) { return pct(s.pPayout); }, function (s) { return s.pPayout < asked.pay; }],
      ['First payout after', function (s) { return s.daysToPayout == null ? 'none' : Math.round(s.daysToPayout) + ' days'; }, function (s) { return s.daysToPayout == null || s.daysToPayout > asked.days; }], ['Own money needed', function (s) { return money(s.ownHigh); }, function (s) { return s.ownHigh > asked.own; }], ['Evaluations passed', function (s) { return pct(s.passRate); }]];
    function column(name) { return el('td', { class: 'n tag', style: 'padding-left:14px', text: name }); }
    return [el('h2', { style: 'margin-bottom:8px', text: good.length ? 'Best portfolios for ' + rules.name : 'No portfolio met every limit in ' + rules.name }), note((good.length ? '' : 'These came closest. ') + 'Each result is for one account that is traded for ' + length + ', with ' + how + '. The search tested ' + r.tried.toLocaleString('en-US') + ' portfolios on the results from ' + monthOf(b.dates[0]) + ' to ' + monthOf(b.dates[r.cut - 1]) + '. The check period, ' + monthOf(b.dates[r.cut]) + ' to ' + monthOf(b.dates[b.dates.length - 1]) + ', was excluded from the search and serves as an out-of-sample test of each portfolio. ' + (good.length && good.length < best.length ? (good.length === 1 ? 'Option 1 met' : 'Options 1 to ' + good.length + ' met') + ' every limit in the search period. ' : '') + 'Orange figures are outside a limit.'),
      el('div', { class: 'pick' }, best.map(function (x, i) { return el('div', {}, el('h3', { text: 'Option ' + (i + 1) }), el('p', { class: 'note' }, mixOf(x).map(function (m) { return m.key + ' ' + m.size + '\u00d7'; }).join(', ')),
        el('table', { class: 'facts' }, el('tbody', {}, el('tr', {}, el('td', { class: 'tag', text: 'Over ' + length }), column('Search period'), column('Check period')), rows.map(function (q) { return el('tr', {}, el('td', { text: q[0] }), [x.early, x.late].map(function (s) { return el('td', { class: 'n' + (q[2] && q[2](s) ? ' bad' : ''), text: q[1](s) }); })); }))),
        el('div', { class: 'row' }, btn('Open this portfolio', function () { openPortfolio({ name: '', items: mixOf(x) }); S.mode = 'build'; keep(); show(); scrollTo(0, 0); }, 'link'), btn('Test in the account', function () { openPortfolio({ name: '', items: mixOf(x) }); S.source = 'portfolio'; S.evalSize = S.fundSize = S.accounts = 1; S.plan = 'one'; S.months = asked.months; S.tries = asked.tries; keep(); location.hash = 'account'; }, 'link'))); })),
      worse && el('p', { class: 'note', style: 'margin-top:22px' }, 'Option 1 performed much worse in the check period. A search over many combinations will always find some that performed well by chance, so the out-of-sample result of the check period is more reliable.'),
      part('Definitions of the figures', null, el('dl', { class: 'terms' }, [['Average result', 'The payouts received minus all fees paid after ' + length + ', as the average of 600 simulations.'], ['Probability of loss', 'The share of simulations in which the fees were larger than the payouts after ' + length + '.'], ['Probability of payout', 'The share of simulations that received at least one payout within ' + length + '.'], ['First payout after', 'The median number of trading days until the first payout, among the simulations that received one. The days of failed evaluations are included.'], ['Own money needed', 'The largest amount of fees paid by the trader that payouts had not yet recovered at any time. It did not exceed this figure in 19 of 20 simulations.'], ['Evaluations passed', 'The share of all purchased evaluations that reached the profit target.']].map(function (t) { return [el('dt', { text: t[0] }), el('dd', { text: t[1] })]; }))),
      part('Profit over time', 'The trading profit of the first ' + (best.length > 2 ? 'three options' : best.length > 1 ? 'two options' : 'option') + ' over the full history, before account rules and fees.', lines(function () { return { dates: [b.dates[0]].concat(b.dates), lines: best.slice(0, 3).map(function (x, i) { return { name: 'Option ' + (i + 1), values: total(x), color: colors[i], width: 2 }; }).reverse() }; }, 380, 'Profit over time of the best portfolios'), legend(best.slice(0, 3).map(function (_, i) { return ['Option ' + (i + 1), colors[i], '3px']; })))];
  }
  function limits() {
    var end = 'within ' + many(S.months, 'month'); put(limitBox, el('h3', { text: 'Limits' }), note('Portfolios that meet every limit are ranked by their average result.'),
      slider('Probability of loss', { min: 5, max: 60, step: 5, value: F.loss, fmt: function (v) { return 'max. ' + v + '%'; }, help: function (v) { return 'After ' + many(S.months, 'month') + ', the fees may be larger than the payouts in at most ' + v + ' of 100 simulations.'; } }, function (v) { F.loss = v; keepF(); }),
      slider('Probability of payout', { min: 10, max: 95, step: 5, value: F.pay, fmt: function (v) { return 'min. ' + v + '%'; }, help: function (v) { return 'At least ' + v + ' of 100 simulations must receive a payout ' + end + '.'; } }, function (v) { F.pay = v; keepF(); }),
      slider('First payout', { min: 20, max: 200, step: 10, value: F.days, fmt: function (v) { return v + ' days'; }, help: function (v) { return 'The median time to the first payout must be within ' + v + ' trading days, which is ' + inMonths(v) + '. Failed evaluations are included in this time.'; } }, function (v) { F.days = v; keepF(); }),
      slider('Own money', { min: 250, max: 5000, step: 250, value: F.own, fmt: money, help: function (v) { return 'Fees that payouts have not yet returned must stay below ' + money(v) + ' at all times during the ' + many(S.months, 'month') + ', in 19 of 20 simulations.'; } }, function (v) { F.own = v; keepF(); }));
  }
  var limitBox = el('div', { class: 'group' }), chosen = usable(); limits();
  return el('div', { class: 'split' }, el('div', { class: 'controls' }, accountPicker(show), testGroup(function () { limits(); keepF(); }), limitBox,
    group('Portfolio', slider('Largest size', { min: 1, max: 6, step: 1, value: F.max, help: function (v) { return v === 1 ? 'Every strategy trades at the size of its saved results.' : 'Each strategy may trade up to ' + v + ' times the size of its saved results.'; } }, function (v) { F.max = v; keepF(); }), slider('Most strategies', { min: 1, max: 12, step: 1, value: F.most, fmt: String, help: function (v) { return 'A portfolio may hold ' + (v === 1 ? 'one strategy.' : 'up to ' + v + ' strategies.'); } }, function (v) { F.most = v; keepF(); })),
    group('Strategies to choose from', pool().length > 8 && el('div', { class: 'row' }, btn('All', function () { mark(function () { return true; }); }, 'link'), btn('None', function () { mark(function () { return false; }); }, 'link'), held().length > 0 && btn('Current portfolio', function () { mark(function (r) { return S.size[r.key] > 0; }); }, 'link'), pool().some(function (r) { return statusOf(r.key) === 'Retired'; }) && btn('All except retired', function () { mark(function (r) { return statusOf(r.key) !== 'Retired'; }); }, 'link')), el('div', { class: pool().length > 12 ? 'long' : '' }, pool().sort(function (x, y) { return (chosen.indexOf(y) >= 0) - (chosen.indexOf(x) >= 0); }).map(function (r) { return el('label', { class: 'check' }, el('input', { type: 'checkbox', checked: chosen.indexOf(r) >= 0, onchange: function (e) { F.skip[r.key] = !e.target.checked; keepF(); } }), r.key); }))), el('div', { class: 'row' }, go), old), put(out, startText()) || out);
  function startText() { return el('div', { class: 'empty' }, el('p', { text: 'The search combines the selected strategies in different sizes and tests every combination under the rules of the account.' }), el('p', { text: 'One test consists of 600 simulations. Each simulation buys an evaluation and trades the account for the selected length, with five-day blocks of the history in a random order.' }), el('p', { text: 'The last 30% of the history is excluded from the search and reserved for out-of-sample validation of the best portfolios.' }), el('div', { class: 'row' }, btn('Find portfolios', run, 'primary'))); }
}

/* ---- comparing */
function compareView() {
  var options = info.portfolios.map(function (p) { return ['p:' + p.name, p.name]; }).concat(held().length ? [['now', 'Current portfolio']] : [], info.results.map(function (r) { return ['r:' + r.key, r.key]; })), names = {}, out = el('div'), colors = ['var(--ink)', 'var(--orange)', 'var(--blue)', 'var(--gray)'], dash = ['none', 'none', 'none', '7 5']; options.forEach(function (o) { names[o[0]] = o[1]; });
  var pick = (S.compare || []).filter(function (k) { return k === '' || names[k]; }); while (pick.length < 4) { var free = options.filter(function (o) { return pick.indexOf(o[0]) < 0; })[pick.length === 0 ? 0 : 0]; pick.push(pick.length < 2 && free ? free[0] : ''); }
  function of(k) { return k === 'now' ? items() : k[0] === 'r' ? [{ key: k.slice(2), size: 1 }] : info.portfolios.filter(function (p) { return p.name === k.slice(2); })[0].items; }
  function draw() {
    S.compare = pick; keep(); var use = pick.map(function (k, i) { return k && { key: k, color: colors[i], dash: dash[i] }; }).filter(Boolean); if (!use.length) return put(out);
    Promise.all(use.map(function (u) { return getAll(of(u.key).map(function (i) { return i.key; })).then(function (d) { return { list: of(u.key), d: d }; }); })).then(function (sets) {
      var w = FWB.windows([].concat.apply([], sets.map(function (s) { return s.d; }))).common, r = accountRules(); if (w[0] > w[1]) return put(out, note('The selected portfolios have no period in common.'));
      return Promise.all(sets.map(function (s) { return exact(FWB.book(s.list.map(function (i, k) { return { key: i.key, size: i.size, data: s.d[k] }; }), w[0], w[1]), s.list, s.d); })).then(function (books) { compare(books, w, r, use); });
    }).catch(fail);
  }
  function compare(books, w, r, use) {
      var all = {}; books.forEach(function (b) { b.dates.forEach(function (d) { all[d] = 1; }); }); var dates = Object.keys(all).sort();
      var series = books.map(function (b) { var at = {}; b.dates.forEach(function (d, i) { at[d] = b.total[i]; }); return dates.map(function (d) { return at[d] || 0; }); }), sums = books.map(FWB.summary), sims = books.map(function (b) { return r.eval_fee == null || b.dates.length < 20 ? null : FWB.simulate({ net: b.total, low: b.low, high: b.high }, r, FWB.paths(b.dates.length, 600, S.months * 21, 1), 1, 1, false, { tries: S.tries }); }), length = many(S.months, 'month');
      function row(t, f) { return [t].concat(books.map(function (_, i) { return f(sums[i], sims[i], books[i]); })); }
      put(out, note('Total trading profit from ' + longDate(w[0]) + ' to ' + longDate(w[1]) + ', the period in which all of them have results. Account rules and fees are not included.'), lines(function () { return { dates: [dates[0]].concat(dates), lines: use.map(function (u, i) { return { name: names[u.key], values: [0].concat(FWB.cumulative(series[i])), color: u.color, dash: u.dash, width: 2.2 }; }).reverse() }; }, 420, 'Profit over time'), legend(use.map(function (u) { return [names[u.key], u.color, '3px']; })),
        part('Declines', 'The amount by which each portfolio was below its previous peak.', lines(function () { return { dates: dates, lines: use.map(function (u, i) { return { name: names[u.key], values: FWB.drawdown(series[i]), color: u.color, dash: u.dash, width: 1.6 }; }).reverse() }; }, 240, 'Drawdown over time')),
        part('Side by side', 'All figures use the results from ' + longDate(w[0]) + ' to ' + longDate(w[1]) + '. The first five rows are trading results without account rules. The other rows are for ' + r.name + ', traded for ' + length + ' with ' + runText() + '.', table([''].concat(use.map(function (u) { return names[u.key]; })), [row('Profit per year', function (s) { return money(s.perYear); }), row('Sharpe ratio', function (s) { return f2(s.sharpe); }), row('Maximum drawdown', function (s) { return money(-s.maxDrawdown); }), row('Worst day', function (s) { return money(s.worstDay); }), row('Profitable months', function (s) { return pct(s.positiveMonths); }),
          row('Share of evaluations passed', function (_, m) { return m ? pct(m.passRate) : '\u2013'; }), row('Probability of payout in ' + length, function (_, m) { return m ? pct(m.pPayout) : '\u2013'; }), row('Average result after ' + length, function (_, m) { return m ? money(m.mean) : '\u2013'; }), row('Probability of loss in ' + length, function (_, m) { return m ? pct(m.pLoss) : '\u2013'; }), row('Own money needed in 19 of 20 simulations', function (_, m) { return m ? money(m.ownHigh) : '\u2013'; })])),
        use.length > 1 && part('Correlation between portfolios', 'The correlation is calculated from daily results. A value near 0 indicates that two portfolios are independent.', table([''].concat(use.map(function (u) { return names[u.key]; })), use.map(function (u, i) { return [names[u.key]].concat(use.map(function (_, j) { return i === j ? '1' : f2(FWB.correlation({ dates: dates, parts: [{ net: series[i] }, { net: series[j] }] })[0][1]); })); })))); paint();
  }
  setTimeout(draw); return el('div', { class: 'split' }, el('div', { class: 'controls' }, group('Compare', pick.map(function (k, i) { return select([['', 'None']].concat(options), k, function (v) { pick[i] = v; draw(); }, 'Portfolio or strategy ' + (i + 1)); })), accountPicker(show), testGroup(draw)), out);
}

/* ---- prop accounts */
function accountRules() { var r = info.rules[S.rules], fee = S.fee[S.rules]; return fee === undefined ? r : Object.assign({}, r, { eval_fee: fee }); }
function included(n) { return info.included_rules.indexOf(n) >= 0; }
function accountPicker(changed) {
  var all = Object.keys(info.rules).map(function (n) { return info.rules[n]; }), r = info.rules[S.rules], firmOf = function (x) { return x.firm || 'My own accounts'; }, planOf = function (x) { return x.plan || x.name; }, uniq = function (a) { return a.filter(function (v, i) { return a.indexOf(v) === i; }); };
  var mine = all.filter(function (x) { return firmOf(x) === firmOf(r); }), sizes = mine.filter(function (x) { return planOf(x) === planOf(r); });
  function set(list, like) { var hit = list.filter(function (x) { return x.account_size === like; })[0] || list[0]; S.rules = hit.name; keep(); changed(); }
  var fee = el('input', { type: 'number', min: 0, step: 'any', placeholder: 'Enter a price', value: accountRules().eval_fee, 'aria-label': 'Evaluation price' }); fee.addEventListener('change', function () { S.fee[S.rules] = fee.value === '' ? null : Math.max(0, +fee.value); keep(); changed(); });
  return group('Account', select(uniq(all.map(firmOf)), firmOf(r), function (v) { set(all.filter(function (x) { return firmOf(x) === v; }), r.account_size); }, 'Firm'),
    uniq(mine.map(planOf)).length > 1 && select(uniq(mine.map(planOf)), planOf(r), function (v) { set(mine.filter(function (x) { return planOf(x) === v; }), r.account_size); }, 'Plan'),
    sizes.length > 1 && select(sizes.map(function (x) { return [x.name, money(x.account_size) + ' account']; }), S.rules, function (v) { S.rules = v; keep(); changed(); }, 'Account size'),
    field('Evaluation price' + (r.eval_fee_monthly ? ', monthly' : ''), fee), r.fee_note && note(r.fee_note));
}
/* The choices that a trader makes inside the rules of a firm. */
function choices() { return { tries: S.plan === 'one' ? S.tries : 0, ownStop: S.ownStop || null, haircut: S.haircut / 100, full: S.full, stop: S.stopLast }; }
function choiceGroup(r, go) {
  return el('details', { open: !!(S.ownStop || S.haircut || S.full || S.stopLast) }, el('summary', { text: 'More settings' }), el('div', { class: 'group', style: 'margin-top:12px' },
    slider('Own daily stop', { min: 0, max: Math.ceil(r.max_drawdown / 100) * 100, step: 100, value: S.ownStop, fmt: function (v) { return v ? money(v) : 'none'; }, help: function (v) { return v ? 'Trading ends for the day when the account is down ' + money(v) + ', even if the firm allows more.' : 'No daily stop is used apart from the limit of the firm.'; } }, function (v) { S.ownStop = v; go(); }), slider('Lower profit by', { min: 0, max: 50, step: 5, value: S.haircut, fmt: function (v) { return v + '%'; }, help: function (v) { return v ? 'The mean daily profit is reduced by ' + v + '% to test performance that is weaker than the history.' : 'Future performance is assumed to match the history.'; } }, function (v) { S.haircut = v; go(); }),
    select([['', 'Request each payout as soon as possible'], ['1', 'Wait for the largest payout']], S.full ? '1' : '', function (v) { S.full = !!v; go(); }, 'Payouts'), r.max_payouts && S.plan === 'one' && select([['', 'Start again after the last payout'], ['1', 'Stop after the last payout']], S.stopLast ? '1' : '', function (v) { S.stopLast = !!v; go(); }, 'After the last payout')));
}
/* The most contracts held at once, from the entry and exit times of every trade. */
function positionNote(list, r) {
  var box = el('p', { class: 'note', style: 'margin-top:16px' }); if (DEMO || !list) return { box: box, draw: function () {} }; var got = null;
  function draw() {
    if (!got) return; var c = function (v) { return +(got.most * v).toFixed(1) + ''; }, over = r.max_contracts && got.most * Math.max(S.evalSize, S.fundSize) > r.max_contracts + 1e-9; if (!got.most) return;
    box.className = over ? 'bad' : 'note'; box.textContent = 'The largest position held at one time is ' + c(S.evalSize) + ' standard contracts in the evaluation and ' + c(S.fundSize) + ' in the funded account. A micro contract counts as one tenth.' + (r.max_contracts ? ' The account allows ' + r.max_contracts + '.' : '') + (got.unknown.length ? ' Not included, because the trade list has no entry times: ' + got.unknown.join(', ') + '.' : '');
  }
  api('/api/position', { items: list }).then(function (p) { got = p; draw(); }).catch(function () {}); return { box: box, draw: draw };
}
function viewAccount(host) {
  var list = items(), ran = lastRun && lastRun.metrics.trades && lastRun.days, sources = (list.length ? [['portfolio', 'Current portfolio' + (S.name && matches(current()) ? ': ' + S.name : '')]] : []).concat(ran ? [['run', 'Last backtest: ' + strategyName(lastRun.strategy)]] : [], grouped(info.results.filter(component)).map(function pre(o) { return o.options ? { label: o.label, options: o.options.map(pre) } : ['r:' + o[0], o[1]]; })), flat = [].concat.apply([], sources.map(function (o) { return o.options || [o]; }));
  var top = head('Prop accounts', 'Prop firms provide funded accounts to traders who pass an evaluation, which requires a profit target to be reached without exceeding a maximum loss. The application simulates a strategy many times under the published rules of an account. It estimates the probability of passing, the probability of receiving a payout, and the amount remaining after fees.',
    switcher([['one', 'One account'], ['several', 'Several accounts over time']], S.plan, function (v) { S.plan = v; keep(); show(); }, 'What to simulate'));
  if (!sources.length) return put(host, top, el('div', { class: 'empty' }, 'An account simulation requires a portfolio or a backtest.', el('div', { class: 'row' }, btn('Build a portfolio', function () { location.hash = 'portfolio'; }, 'primary'))));
  if (!flat.some(function (s) { return s[0] === S.source; })) S.source = flat[0][0];
  if (S.plan === 'several') return severalAccounts(host, top, sources, list);
  var r = accountRules(), pos = positionNote(S.source === 'run' ? null : S.source === 'portfolio' ? list : [{ key: S.source.slice(2), size: 1 }], r), data = null, figBox = el('div'), cashBox = el('div'), below = el('div'), sim = null, quickPaths, frame = 0, ready = r.eval_fee != null;
  var fan = lines(function () { var m = sim ? sim.months : [[0, 0, 0]], n = S.accounts, line = function (q) { return [0].concat(m.map(function (x) { return x[q] * n; })); }; return { labels: ['Start'].concat(m.map(function (_, i) { return 'Month ' + (i + 1); })), bands: [{ lo: line(0), hi: line(2), color: 'var(--ink)', opacity: 0.1 }], lines: [{ name: 'Favorable', values: line(2), color: 'var(--gray)', width: 1 }, { name: 'Median', values: line(1), color: 'var(--ink)', width: 2.4 }, { name: 'Unfavorable', values: line(0), color: 'var(--orange)', width: 1.4 }] }; }, 340, 'Profit or loss after fees, by month');
  function calc() {
    if (!data || !ready) return; quickPaths = FWB.paths(data.net.length, 500, S.months * 21, 1); sim = FWB.simulate(data, r, quickPaths, S.evalSize, S.fundSize, true, choices()); pos.draw(); var n = S.accounts;
    put(figBox, figs([['Probability of passing', pct(sim.passRate), sim.daysToPass == null ? 'never passed' : 'for each evaluation, with a median of ' + days(sim.daysToPass)], ['Probability of payout', pct(sim.pPayout), sim.daysToPayout == null ? 'none reached' : 'in ' + many(S.months, 'month') + ', with a median of ' + days(sim.daysToPayout)], ['Average after fees', money(sim.mean * n), 'payouts minus fees after ' + many(S.months, 'month'), sim.mean < 0], ['Probability of loss', pct(sim.pLoss), 'fees larger than payouts after ' + many(S.months, 'month'), sim.pLoss > 0.5], ['Own money needed', money(sim.own * n), 'median, and at most ' + money(sim.ownHigh * n) + ' in 19 of 20 simulations']]), el('p', { class: 'note', style: 'margin:18px 0 6px' }, 'These figures come from 500 simulations of ' + many(S.months, 'month') + ' in ' + r.name + ', with ' + runText() + '. Each simulation uses five-day blocks of the history in a random order. Own money is the largest amount of fees that payouts had not yet recovered. The graph depicts the payouts minus the fees after each month.')); fan.redraw(); slow(); keep();
  }
  function go() { if (!frame) frame = requestAnimationFrame(function () { frame = 0; calc(); }); }
  var slow = later(function () { if (document.contains(below) && sim) { more(); paint(); } }, 260);
  function more() {
    var E = [0.5, 1, 1.5, 2, 3, 4, 5], Fs = [0.5, 1, 1.5, 2, 3], some = quickPaths, get = { mean: ['Average after fees', function (s) { return s.mean * S.accounts; }, short], pLoss: ['Probability of loss', function (s) { return s.pLoss; }, pct], daysToPayout: ['Days to the first payout', function (s) { return s.daysToPayout; }, function (v) { return v == null ? 'none' : String(Math.round(v)); }], own: ['Own money needed', function (s) { return s.ownHigh * S.accounts; }, short] }[S.metric];
    var grid = E.map(function (e) { return Fs.map(function (f) { return get[1](FWB.simulate(data, r, some, e, f, false, choices())); }); }), flat = [].concat.apply([], grid).filter(function (v) { return v != null; }), top2 = Math.max.apply(0, flat.map(Math.abs)) || 1;
    function shade(v) { return S.metric === 'mean' ? v / top2 : S.metric === 'pLoss' ? (0.5 - v) * 2 : S.metric === 'own' ? 1 - 2 * v / top2 : v == null ? -1 : 1 - v / (top2 * 0.75); }
    put(below,
      part('Comparison of trade sizes', 'Each row is a trade size for the evaluation, and each column is a trade size for the funded account. A size is more reliable when the sizes next to it have similar results. A single favorable result among poor ones is usually statistical noise. Select a cell to use its sizes. Every figure is for ' + many(S.months, 'month') + ' with ' + runText() + '.', switcher([['mean', 'Average after fees'], ['pLoss', 'Probability of loss'], ['daysToPayout', 'Days to the first payout'], ['own', 'Own money, 19 of 20 cases']], S.metric, function (m) { S.metric = m; more(); keep(); paint(); }, 'Show'), el('div', { class: 'scroll', style: 'margin-top:14px' }, el('table', { class: 'heat' }, el('thead', {}, el('tr', {}, el('th', { text: 'Evaluation' }), Fs.map(function (f) { return el('th', { class: 'n', text: 'Funded ' + f + '\u00d7' }); }))),
        el('tbody', {}, E.map(function (e, i) { return el('tr', {}, el('td', { text: e + '\u00d7' }), Fs.map(function (f, j) { return el('td', { class: 'n' + (e === S.evalSize && f === S.fundSize ? ' on' : ''), style: tint(shade(grid[i][j])) }, el('button', { type: 'button', 'aria-label': 'Evaluation ' + e + ', funded ' + f, text: get[2](grid[i][j]), onclick: function () { S.evalSize = e; S.fundSize = f; keep(); var y = scrollY; viewAccount(host); setTimeout(function () { scrollTo(0, y); }, 400); } })); })); }))))),
      el('div', { class: 'part two three' }, block('Result after fees', 'The possible results of one account over ' + many(S.months, 'month') + '. The average can be positive even when most outcomes are losses, because a few large payouts offset many small losses.', countBars(sim.cash, 230, 'Result after fees', short, 'Share of outcomes')), block('Days to pass', 'The number of trading days that each passed evaluation took. Failed evaluations are not included.', countBars(sim.passDays, 230, 'Days to pass', function (v) { return String(Math.round(v)); }, 'Share of passes')), block('Days to the first payout', 'The number of trading days from the start to the first payout, including the days of failed evaluations.', countBars(sim.firstDays, 230, 'Days to the first payout', function (v) { return String(Math.round(v)); }, 'Share of outcomes'))),
      replayPart());
  }
  function replayPart() {
    var box = el('div'), rep = null, max = Math.max(0, data.dates.length - 30); S.from = Math.min(S.from, max);
    var c = lines(function () {
      var rows = rep.rows, size = r.account_size, seg = [], cur = null, acct = [], n = rows.length, marks = [];
      var bal = rows.map(function (x) { return x.bal; }), limit = rows.map(function (x) { return x.floor; });
      rep.events.forEach(function (e) { var i = e.i - rows[0].i; if (e.what === 'payout') marks.push({ i: i, v: bal[i], color: 'var(--ink)', text: 'Payout of ' + money(e.amount) }); else if (e.what === 'passed') marks.push({ i: i, v: bal[i], color: 'var(--blue)', text: 'Evaluation passed' }); else if (e.what !== 'finished') marks.push({ i: i, v: bal[i], color: 'var(--orange)', text: e.what === 'lost' ? 'Account lost' : 'Evaluation failed' }); });
      function gaps(v) { return v.map(function (x, i) { return i && (rows[i].stage !== rows[i - 1].stage || rows[i].account !== rows[i - 1].account && Math.abs(rows[i].floor - rows[i - 1].floor) > 1 && Math.abs(rows[i].bal - size) < r.max_drawdown * 3 && rep.events.some(function (e) { return e.i === rows[i - 1].i && e.what !== 'payout'; })) ? null : x; }); }
      return { dates: rows.map(function (x) { return data.dates[x.i]; }), floorAt: size - (r.funded_max_drawdown || r.max_drawdown) * 1.05, lines: [{ name: 'Account balance', values: gaps(bal), color: 'var(--ink)', width: 1.8 }, { name: 'Loss limit', values: gaps(limit), color: 'var(--orange)', width: 1.4 }], marks: marks };
    }, 360, 'Balance of the account and its loss limit, day by day');
    function draw() { rep = FWB.replay(data, r, S.from, S.evalSize, S.fundSize, S.months * 21, S.tries); var count = function (w) { return rep.events.filter(function (e) { return e.what === w; }).length; }; put(box, figs([['Evaluations passed', count('passed') + ' of ' + (count('passed') + count('failed'))], ['Payouts', String(count('payout')), money(rep.paid) + ' after the share of the firm'], ['Fees', money(rep.fees), 'evaluations, resets and activation'], ['After fees', money(rep.paid - rep.fees), 'payouts minus fees', rep.paid < rep.fees]])); c.redraw(); keep(); }
    setTimeout(draw); rep = FWB.replay(data, r, S.from, S.evalSize, S.fundSize, S.months * 21, S.tries);
    return part('Day by day', 'One account over ' + many(S.months, 'month') + ' under the same rules, with the trading results in the order they occurred and ' + runText() + '. The start date can be moved to see how much the result depends on it.', el('div', { style: 'max-width:560px;margin-bottom:22px' }, slider('Start date', { min: 0, max: max, step: 1, value: S.from, fmt: function (v) { return MONTHS[+data.dates[v].slice(5, 7) - 1] + ' ' + data.dates[v].slice(0, 4); } }, function (v) { S.from = v; draw(); })), box, c, legend([['Account balance', 'var(--ink)', '3px'], ['Loss limit', 'var(--orange)', '3px'], ['Evaluation passed', 'var(--blue)', '8px'], ['Failed or lost', 'var(--orange)', '8px'], ['Payout', 'var(--ink)', '8px']]));
  }
  put(host, top, el('div', { class: 'split' }, el('div', { class: 'controls' }, group('What to test', select(sources, S.source, function (v) { S.source = v; keep(); viewAccount(host); }, 'What to test')), accountPicker(function () { viewAccount(host); }),
    group('Trade size', slider('Evaluation', { min: 0.5, max: 6, step: 0.5, value: S.evalSize, help: function (v) { return 'During the evaluation, every trade is ' + (v === 1 ? 'made at its saved size.' : v + ' times its saved size.'); } }, function (v) { S.evalSize = v; go(); }), slider('Funded', { min: 0.5, max: 6, step: 0.5, value: S.fundSize, help: function (v) { return 'After the evaluation is passed, every trade is ' + (v === 1 ? 'made at its saved size.' : v + ' times its saved size.'); } }, function (v) { S.fundSize = v; go(); })),
    testGroup(go), group('Number of accounts', slider('Accounts', { min: 1, max: 10, step: 1, value: S.accounts, fmt: String, help: function (v) { return v === 1 ? 'One account is traded.' : v + ' accounts take the same trades, so they pass and fail together. All amounts are for the ' + v + ' accounts combined.'; } }, function (v) { S.accounts = v; go(); })), choiceGroup(r, go)), el('div', {}, ready ? [figBox, fan, legend([['Median result', 'var(--ink)', '3px'], ['Favorable, 1 in 10', 'var(--gray)'], ['Unfavorable, 1 in 10', 'var(--orange)', '3px']]), pos.box] : el('p', { class: 'empty', text: r.name + ' has no confirmed evaluation price. Enter a price to run the simulation.' }))), ready && below, rulesPart(info.rules[S.rules]));
  var got = S.source === 'run' ? Promise.resolve(lastRun.days) : bookOf(S.source === 'portfolio' ? list : [{ key: S.source.slice(2), size: 1 }]).then(function (b) { return { dates: b.dates, net: b.total, low: b.low, high: b.high }; }), used = S.source === 'run' ? [] : (S.source === 'portfolio' ? list : [{ key: S.source.slice(2) }]).map(function (i) { return result(i.key); });
  if (used.some(function (x) { return x.highs === false; }) && [r.drawdown_type, r.funded_drawdown_type].indexOf('trailing_intraday') >= 0) host.insertBefore(el('p', { class: 'status' }, 'The loss limit of this account follows the highest balance during the day. Some of these results do not record that point, so the probability of passing is overstated.'), host.children[1]);
  got.then(function (d) { if (d.net.length < 20) return put(figBox, note('At least 20 days of results are needed.')); data = d; calc(); }).catch(fail);
}
/* One portfolio on several accounts that copy the same trades. Later accounts are bought from the payouts of the first. */
function severalAccounts(host, top, sources, list) {
  var r = accountRules(), out = el('div'), below = el('div'), data = null, plans = null, frame = 0, ready = r.eval_fee != null, src = S.source === 'run' ? null : S.source === 'portfolio' ? list : [{ key: S.source.slice(2), size: 1 }], pos = positionNote(src, r), wait = later(run, 180);
  function opt(n, refill) { return Object.assign(choices(), { accounts: n, share: S.share / 100, kept: S.kept, ownLimit: S.ownLimit, ownAgain: S.ownAgain, refill: refill }); }
  function go() { keep(); wait(); }
  function month(d) { return d == null ? 'none' : 'month ' + Math.max(1, Math.ceil(d / 21)); }
  function run() {
    if (!data || !ready || !document.contains(out)) return; pos.draw();
    var p = FWB.paths(data.net.length, 400, S.growMonths * 21, 1), n = S.most, main = FWB.plan(data, r, p, S.evalSize, S.fundSize, opt(n, S.refill)), tries = [], labels = ['Start'], price = r.eval_fee; for (var k = 1; k <= n; k++) tries.push(k === n ? main : FWB.plan(data, r, p, S.evalSize, S.fundSize, opt(k, S.refill)));
    main.months.forEach(function (_, i) { labels.push('Month ' + (i + 1)); }); var col = function (q, zero) { return [zero].concat(main.months.map(function (m) { return m[q]; })); };
    put(out, figs([['Average result', money(main.mean), 'received minus own money after ' + many(S.growMonths, 'month'), main.mean < 0], ['First payout', month(main.daysToPayout), 'median, and ' + pct(main.pPayout) + ' of simulations receive one'], ['Own money used', money(main.own), 'on average, and at most ' + money(main.ownHigh) + ' in 19 of 20 simulations'], ['Probability of loss', pct(main.pLoss), 'own money larger than what was received', main.pLoss > 0.5], ['Trading had to wait', pct(main.waited), 'of simulations, because a fee could not be paid', main.waited > 0.25]]), el('p', { class: 'note', style: 'margin:18px 0 6px' }, 'These figures come from 400 simulations of ' + many(S.growMonths, 'month') + ' in ' + r.name + ' with up to ' + many(n, 'account') + '. The graph depicts the money received minus own money after each month.'),
      lines(function () { return { labels: labels, bands: [{ lo: col(0, 0), hi: col(2, 0), color: 'var(--ink)', opacity: 0.1 }], lines: [{ name: 'Favorable', values: col(2, 0), color: 'var(--gray)', width: 1 }, { name: 'Median', values: col(1, 0), color: 'var(--ink)', width: 2.4 }, { name: 'Unfavorable', values: col(0, 0), color: 'var(--orange)', width: 1.4 }] }; }, 340, 'Money paid to the trader minus own money, by month'), legend([['Median result', 'var(--ink)', '3px'], ['Favorable, 1 in 10', 'var(--gray)'], ['Unfavorable, 1 in 10', 'var(--orange)', '3px']]), pos.box);
    put(below,
      part('How the plan works', null, el('p', { style: 'max-width:72ch' }, 'The first evaluation costs ' + money(price) + ' and is paid with own money, which is limited to ' + money(S.ownLimit) + '. A share of ' + S.share + '% of each payout is kept in a reserve until the reserve holds ' + money(price * (1 + n * S.kept)) + ', and the rest is paid to the trader. Every later fee is taken from the reserve.' + (n > 1 ? ' A second account is purchased when the reserve reaches ' + money(price * (1 + 2 * S.kept)) + (n > 2 ? ', and a third at ' + money(price * (1 + 3 * S.kept)) : '') + '.' : ''))),
      el('div', { class: 'part two' }, block('Reserve', 'The median amount in the reserve at the end of each month.', lines(function () { return { labels: labels, lines: [{ name: 'Reserve', values: col(3, 0), color: 'var(--ink)', width: 2 }] }; }, 220, 'Reserve by month')), block('Accounts in use', 'The average number of accounts that are open and paid for at the end of each month.', lines(function () { return { labels: labels, plain: true, lines: [{ name: 'Accounts', values: col(4, 1), color: 'var(--ink)', width: 2 }] }; }, 220, 'Accounts by month', function (v) { return v.toFixed(1); }))),
      n > 1 && part('Value of an additional account', 'The same plan with a different limit on the number of accounts, tested on the same simulated days for ' + many(S.growMonths, 'month') + '.', table([''].concat(tries.map(function (_, i) { return many(i + 1, 'account'); })), [['Average result', function (x) { return money(x.mean); }], ['Median result', function (x) { return money(x.median); }], ['Probability of loss', function (x) { return pct(x.pLoss); }], ['Own money used, average', function (x) { return money(x.own); }], ['Left in the reserve', function (x) { return money(x.reserve); }], ['Fees paid', function (x) { return money(x.fees); }], ['Last account added', function (x, i) { var a = x.added[i - 1]; return !i ? '\u2013' : a.share ? month(a.days) + ', ' + pct(a.share) + ' of simulations' : 'never'; }], ['Accounts in use at the end', function (x) { return x.months[x.months.length - 1][4].toFixed(1); }]].map(function (q) { return [q[0]].concat(tries.map(q[1])); })))); paint();
  }
  put(host, top, el('div', { class: 'split' }, el('div', { class: 'controls' }, group('What to test', select(sources, S.source, function (v) { S.source = v; keep(); show(); }, 'What to test')), accountPicker(show),
    group('Trade size', slider('Evaluation', { min: 0.5, max: 6, step: 0.5, value: S.evalSize, help: function (v) { return 'During the evaluation, every trade is ' + (v === 1 ? 'made at its saved size.' : v + ' times its saved size.'); } }, function (v) { S.evalSize = v; go(); }), slider('Funded', { min: 0.5, max: 6, step: 0.5, value: S.fundSize, help: function (v) { return 'After the evaluation is passed, every trade is ' + (v === 1 ? 'made at its saved size.' : v + ' times its saved size.'); } }, function (v) { S.fundSize = v; go(); })),
    group('Plan', slider('Most accounts', { min: 1, max: 5, step: 1, value: S.most, fmt: String, help: function (v) { return v === 1 ? 'Only one account is traded.' : 'The plan starts with one account and adds others, up to ' + v + ', when the reserve can pay for them.'; } }, function (v) { S.most = v; go(); }), slider('Length', { min: 6, max: 36, step: 3, value: S.growMonths, fmt: function (v) { return v + ' mo.'; }, help: function (v) { return 'The plan runs for ' + many(v, 'month') + ' in every simulation. All probabilities and amounts refer to this length.'; } }, function (v) { S.growMonths = v; go(); }), slider('Own money', { min: 250, max: 5000, step: 250, value: S.ownLimit, fmt: money, help: function (v) { return 'The trader pays at most ' + money(v) + ' in fees from own money over the whole plan. When it is used up, trading waits until the reserve can pay.'; } }, function (v) { S.ownLimit = v; go(); }), slider('Payouts kept', { min: 0, max: 100, step: 25, value: S.share, fmt: function (v) { return v + '%'; }, help: function (v) { return v ? v + '% of each payout goes into a reserve for later fees until the reserve is full.' : 'All payouts go to the trader, so nothing is saved for later fees.'; } }, function (v) { S.share = v; go(); }), slider('Evaluations kept', { min: 0, max: 4, step: 1, value: S.kept, fmt: String, help: function (v) { return 'The reserve is full when it can pay for ' + many(v, 'evaluation') + ' for each account, plus the next account.'; } }, function (v) { S.kept = v; go(); }), r.max_payouts && select([['', 'An account ends after its last payout'], ['1', 'Replace an account after its last payout']], S.refill ? '1' : '', function (v) { S.refill = !!v; go(); }, 'After the last payout'), select([['', 'Own money only until the first payout'], ['1', 'Own money also when no account is left']], S.ownAgain ? '1' : '', function (v) { S.ownAgain = !!v; go(); }, 'Use of own money')), choiceGroup(r, go)),
    ready ? put(out, note('Calculating...')) : el('p', { class: 'empty', text: r.name + ' has no confirmed evaluation price. Enter a price to run the simulation.' })), ready && below, note('All accounts take the same trades on the same days. Taxes, platform fees and the live accounts that some firms offer after the last payout are not included.'));
  (src ? bookOf(src).then(function (b) { return { net: b.total, low: b.low, high: b.high }; }) : Promise.resolve(lastRun.days)).then(function (d) { if (d.net.length < 20) return put(out, note('At least 20 days of results are needed.')); data = d; setTimeout(run); }).catch(fail);
}
function rulesPart(r) {
  var kind = { static: 'fixed', trailing_eod: 'rises with the end-of-day balance', trailing_intraday: 'rises with the highest balance during the day' };
  function stop(l) { return l == null ? '' : ', until it reaches ' + (l ? money(l) + ' above' : '') + (l ? ' the starting balance' : 'the starting balance'); }
  function daily(v) { return v == null ? 'None' : money(v) + (r.daily_loss_fails ? ', and the account is lost' : ', then trading stops for the day'); }
  var e = [['Profit target', money(r.profit_target)], ['Loss limit', money(r.max_drawdown) + ', ' + kind[r.drawdown_type] + (r.drawdown_type === 'static' ? '' : stop(r.drawdown_lock))], ['Daily loss limit', daily(r.daily_loss_limit)], ['Shortest time', r.min_trading_days ? many(r.min_trading_days, 'trading day') : 'None'], ['Consistency', r.consistency ? 'The best day can be at most ' + pct(r.consistency) + ' of the profit' : 'None'], r.eval_max_days && ['Time limit', many(r.eval_max_days, 'trading day')],
    ['Price', (r.eval_fee == null ? 'Not confirmed' : '$' + r.eval_fee.toLocaleString('en-US')) + (r.eval_fee_monthly ? ' a month' : '') + (r.reset_fee != null ? ', $' + r.reset_fee.toLocaleString('en-US') + ' to reset' : '')]];
  var f = [r.activation_fee ? ['Activation fee', money(r.activation_fee)] : null, ['Loss limit', money(r.funded_max_drawdown || r.max_drawdown) + ', ' + kind[r.funded_drawdown_type || r.drawdown_type] + stop(r.funded_drawdown_lock != null ? r.funded_drawdown_lock : r.drawdown_lock)], ['Daily loss limit', daily(r.funded_daily_loss_limit != null ? r.funded_daily_loss_limit : r.daily_loss_limit)],
    ['Before a payout', [r.payout_min_winning_days ? many(r.payout_min_winning_days, 'day') + ' with a profit of ' + money(r.winning_day_amount) + ' or more' : '', r.payout_interval_days ? many(r.payout_interval_days, 'trading day') : '', r.payout_min_profit ? money(r.payout_min_profit) + ' of profit in the account' : '', r.payout_min_cycle_profit ? money(r.payout_min_cycle_profit) + ' of new profit' : '', r.payout_consistency ? 'best day at most ' + pct(r.payout_consistency) + ' of the new profit' : ''].filter(Boolean).join(', ') || 'No condition'],
    ['Size of a payout', [r.payout_share < 1 ? pct(r.payout_share) + ' of the profit' : '', r.payout_cycle_multiple ? r.payout_cycle_multiple + '\u00d7 the new profit' : '', r.payout_caps && r.payout_caps.length ? 'up to ' + r.payout_caps.map(money).join(', ') + ' for each payout in turn' : r.payout_cap ? 'up to ' + money(r.payout_cap) : '', r.payout_min_amount ? 'at least ' + money(r.payout_min_amount) : ''].filter(Boolean).join(', ') || 'All of the profit'], r.payout_buffer ? ['Must stay in the account', money(r.payout_buffer)] : null, r.payout_moves_limit != null ? ['After a payout', 'The loss limit moves to ' + (r.payout_moves_limit ? money(r.payout_moves_limit) + ' above ' : '') + 'the starting balance'] : null, r.max_payouts ? ['Number of payouts', 'Up to ' + r.max_payouts] : null, ['Your share', pct(r.profit_split)]];
  function facts(l) { return el('table', { class: 'facts' }, el('tbody', {}, l.filter(Boolean).map(function (x) { return el('tr', {}, el('td', { text: x[0] }), el('td', { text: x[1] })); }))); }
  var pages = r.links && r.links.length ? r.links : /^https?:/.test(r.source) ? [r.source] : [];
  return el('div', { class: 'part' }, el('h2', { text: 'Rules of ' + r.name }), el('p', { class: 'note' }, r.firm ? 'These rules were read on ' + r.firm + '\u2019s website on ' + longDate(r.as_of) + '. Firms change their rules often, so the source should be checked before a result is relied on. ' : 'Entered by you' + (r.as_of ? ' on ' + longDate(r.as_of) : '') + '. ', pages.map(function (u, i) { return [i ? ', ' : 'Source: ', link('page ' + (i + 1), u)]; }), pages.length ? '.' : '', r.max_contracts ? ' The largest position is ' + r.max_contracts + ' standard contracts.' : ''),
    r.notes && note(r.notes), el('div', { class: 'two', style: 'margin-top:26px' }, el('div', {}, el('h3', { text: 'Evaluation' }), facts(e)), el('div', {}, el('h3', { text: 'Funded account' }), facts(f))), el('div', { class: 'row', style: 'margin-top:22px' }, btn('Change these rules', function () { rulesDialog(r); }), btn('Load rules from a file', live(function () { addDialog('rules'); }), 'link'), !DEMO && !included(r.name) && btn('Remove', function () { confirmBox('Remove "' + r.name + '"?', 'The file is moved to the "removed" folder.', 'Remove', function () { return api('/api/remove', { kind: 'rules', key: r.name }).then(refresh).then(show); }); }, 'link')));
}
function longDate(d) { var m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(d || ''); return m ? ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][m[2] - 1] + ' ' + +m[3] + ', ' + m[1] : d; }
/* Every rule as a form. The result is a new account, so the published rules stay as they were read. */
var RULE_FIELDS = [['The account', [['name', 'Name', 'text'], ['account_size', 'Account size'], ['eval_fee', 'Evaluation price'], ['eval_fee_monthly', 'Charged every month', 'yes'], ['reset_fee', 'Reset price', 'opt'], ['activation_fee', 'Activation fee']]],
  ['Evaluation', [['profit_target', 'Profit target'], ['max_drawdown', 'Loss limit'], ['drawdown_type', 'The loss limit', 'kind'], ['drawdown_lock', 'Stops rising at start plus', 'opt'], ['daily_loss_limit', 'Daily loss limit', 'opt'], ['daily_loss_fails', 'Daily limit ends the account', 'yes'], ['min_trading_days', 'Shortest time, trading days'], ['consistency', 'Best day, % of profit', 'pct'], ['eval_max_days', 'Time limit, trading days', 'opt']]],
  ['Funded account', [['funded_max_drawdown', 'Loss limit, if different', 'opt'], ['funded_drawdown_type', 'The loss limit', 'kind2'], ['funded_drawdown_lock', 'Stops rising at start plus', 'opt'], ['funded_daily_loss_limit', 'Daily loss limit, if different', 'opt'], ['payout_min_winning_days', 'Winning days before a payout'], ['winning_day_amount', 'Smallest winning day'], ['payout_interval_days', 'Trading days between payouts'], ['payout_min_profit', 'Profit needed'], ['payout_min_cycle_profit', 'New profit needed'], ['payout_consistency', 'Best day, % of new profit', 'pct'], ['payout_buffer', 'Must stay in the account'], ['payout_share', 'Payout, % of the profit', 'pct'], ['payout_cap', 'Largest payout', 'opt'], ['payout_min_amount', 'Smallest payout'], ['max_payouts', 'Number of payouts', 'opt'], ['payout_moves_limit', 'A payout moves the limit to start plus', 'opt'], ['profit_split', 'Your share, %', 'pct']]]];
function rulesDialog(r) {
  var inputs = {}, kinds = [['static', 'stays fixed'], ['trailing_eod', 'follows the end-of-day balance'], ['trailing_intraday', 'follows the highest balance']], err = el('p', { class: 'bad' });
  dialog(el('h2', { id: 'dlgtitle', text: 'Change the rules' }), note('The changes are saved as a new account. Leave a field empty when the firm has no such rule.'), RULE_FIELDS.map(function (g) { return el('div', { class: 'form' }, el('h3', { text: g[0] }), g[1].map(function (f) {
    var v = r[f[0]], t = f[2], i = t === 'yes' ? select([['true', 'Yes'], ['false', 'No']], String(!!v), function () {}, f[1]) : t === 'kind' ? select(kinds, v, function () {}, f[1]) : t === 'kind2' ? select([['', 'same as the evaluation']].concat(kinds), v || '', function () {}, f[1]) : el('input', { type: t === 'text' ? 'text' : 'number', step: 'any', min: 0, value: f[0] === 'name' ? (included(r.name) ? 'My ' : '') + v : v == null ? '' : t === 'pct' ? Math.round(v * 1000) / 10 : v });
    inputs[f[0]] = [i, t]; return field(f[1], i); })); }), err, el('div', { class: 'actions' }, btn('Cancel', closeDialog), btn('Save account', function () {
    var o = Object.assign({}, r, { firm: '', plan: '', as_of: new Date().toISOString().slice(0, 10), source: r.source, fee_note: '', notes: '' });
    Object.keys(inputs).forEach(function (k) { var v = inputs[k][0].value, t = inputs[k][1]; o[k] = t === 'text' ? v.trim() : t === 'yes' ? v === 'true' : t === 'kind' ? v : t === 'kind2' ? v || null : v === '' ? (t || k === 'eval_fee' ? null : 0) : t === 'pct' ? +v / 100 : +v; });
    if (o.payout_cap !== r.payout_cap) o.payout_caps = [];
    if (DEMO) { if (!o.name || info.rules[o.name]) { err.textContent = 'Choose another name.'; return; } info.rules[o.name] = o; S.rules = o.name; closeDialog(); return show(); }
    api('/api/rules', { rules: o }).then(function (a) { S.rules = a.added[0]; keep(); closeDialog(); return refresh(); }).then(show).catch(function (e) { err.textContent = e.message; }); }, 'primary'))).classList.add('wide');
  $('dialog').addEventListener('close', function () { $('dialog').classList.remove('wide'); }, { once: true });
}

/* ---- strategies */
var ENTRIES = { 'opening range': 'Price leaves the opening range', 'new high or low': 'Price makes a new high or low', 'average cross': 'A fast average crosses a slow one', 'stretched price': 'Price is unusually far from its average', 'time of day': 'At a set time' };
var CHOICES = { entry: 'opening range', direction: 'both', minutes: 15, fast_minutes: 10, stretch: 2, start: '09:30', entry_until: '11:00', exit_at: '15:55', days: 'Mon Tue Wed Thu Fri', stop: 10, stop_unit: 'points', target_r: 2, max_minutes: 0, trades_a_day: 1, trend_days: 0 };
var STATUS_TEXT = { Idea: 'Idea', Testing: 'Being tested', Ready: 'Ready to use', Running: 'Running', Retired: 'Retired' };
var code = null;                                             /* the open builder or editor: {kind, name, choices, file, source} */
function describe(s) {                                      /* the same text as describe() in strategies/builder.py */
  var n = s.minutes, tod = s.entry === 'time of day', side = tod ? (s.direction === 'short' ? 'short' : 'long') : { both: 'in either direction', long: 'long only', short: 'short only' }[s.direction];
  var how = { 'opening range': 'Enters when a 1-minute bar closes outside the range of the first ' + n + ' minutes after ' + s.start + ', with entries', 'new high or low': 'Enters when a 1-minute bar closes above the high or below the low of the last ' + n + ' minutes, from ' + s.start, 'average cross': 'Enters when the ' + s.fast_minutes + '-minute average crosses the ' + n + '-minute average, from ' + s.start,
    'stretched price': 'Enters against a move of ' + s.stretch + ' standard deviations from the ' + n + '-minute average, from ' + s.start, 'time of day': 'Enters at ' + s.start }[s.entry];
  return how + (tod ? '' : ' until ' + s.entry_until) + ' ET, ' + side + '. The stop is ' + s.stop + (s.stop_unit === 'points' ? ' points away' : '% of the average daily range away') + (s.target_r ? ' and the target is ' + s.target_r + ' times as far.' : ' and there is no target.') + (s.max_minutes ? ' Closes after ' + s.max_minutes + ' minutes, or at ' + s.exit_at + '.' : ' Closes at ' + s.exit_at + '.')
    + ' At most ' + s.trades_a_day + ' trade' + (s.trades_a_day === 1 ? '' : 's') + ' a day.' + (s.trend_days ? ' Trades only in the direction of the ' + s.trend_days + '-day trend.' : '') + (s.days.split(' ').length < 5 ? ' Trades on ' + s.days.split(' ').join(', ') + ' only.' : '');
}
function viewStrategies(host) {
  put(host, head('Strategies', 'A strategy consists of precise, quantifiable criteria for entering and exiting trades. It can be assembled from menus, written in Python or uploaded as a file, and is then tested on the Backtest page.', el('div', { class: 'row', style: 'margin-top:26px' }, btn('Build from menus', function () { code = { kind: 'build', name: '', choices: Object.assign({}, CHOICES) }; show(); }, code ? '' : 'primary'), btn('Write code', function () { code = { kind: 'edit', file: '', source: TEMPLATE }; show(); }), btn('Upload a file', live(function () { addDialog('strategies'); })), btn('Note an idea', live(function () { noteDialog('', true); })))),
    code && (code.kind === 'build' ? buildPanel() : editPanel()), strategyList());
}
function buildPanel() {
  var c = code.choices, words2 = el('p', { style: 'font-size:1.12rem;max-width:58ch' }), left = el('div', { class: 'controls' }), name = el('input', { type: 'text', maxlength: 60, value: code.name, placeholder: 'For example, Morning breakout', disabled: !!code.replace }), err = el('p', { class: 'bad' });
  name.addEventListener('input', function () { code.name = name.value; });
  function tell() { words2.textContent = describe(c); }
  function sl(label, k, min, max, step, fmt, help) { return slider(label, { min: min, max: max, step: step, value: c[k], fmt: fmt || String, help: help }, function (v) { c[k] = v; tell(); }); }
  function time(label, k) { return field(label, el('input', { type: 'time', value: c[k], onchange: function (e) { if (e.target.value) c[k] = e.target.value; tell(); } })); }
  function sel(options, k, label, redraw) { return select(options, String(c[k]), function (v) { c[k] = v; if (redraw) draw(); tell(); }, label); }
  var min = function (v) { return v + ' min'; };
  function draw() {
    var e = c.entry; if (e === 'time of day' && c.direction === 'both') c.direction = 'long'; if (c.fast_minutes >= c.minutes) c.fast_minutes = Math.max(1, Math.floor(c.minutes / 3));
    put(left, group('Name', name),
      group('When to enter', sel(Object.keys(ENTRIES).map(function (k) { return [k, ENTRIES[k]]; }), 'entry', 'Entry', true), e !== 'time of day' && sl({ 'opening range': 'Length of the range', 'new high or low': 'Look back', 'average cross': 'Slow average', 'stretched price': 'Average' }[e], 'minutes', 5, 240, 5, min), e === 'average cross' && sl('Fast average', 'fast_minutes', 1, 120, 1, min), e === 'stretched price' && sl('Distance', 'stretch', 1, 5, 0.25, function (v) { return v + ' sd'; }, function (v) { return 'The price must be ' + v + ' standard deviations from its average before a trade is opened.'; }),
        sel(e === 'time of day' ? [['long', 'Buy'], ['short', 'Sell short']] : [['both', 'Buy or sell short'], ['long', 'Only buy'], ['short', 'Only sell short']], 'direction', 'Direction')),
      group('Hours, US Eastern time', time(e === 'time of day' ? 'Enter at' : 'Start', 'start'), e !== 'time of day' && time('Last entry', 'entry_until'), time('Close by', 'exit_at')),
      group('Risk', sel([['points', 'Stop in points'], ['percent', 'Stop as a share of the daily range']], 'stop_unit', 'Stop unit', true), sl('Stop', 'stop', 1, 100, 1, function (v) { return v + (c.stop_unit === 'points' ? ' pts' : '%'); }, function (v) { return c.stop_unit === 'points' ? 'The trade is closed at a loss when the price moves ' + many(v, 'point') + ' against it.' : 'The trade is closed at a loss when the price moves against it by ' + v + '% of the average daily range.'; }), sl('Target', 'target_r', 0, 6, 0.25, function (v) { return v ? v + '\u00d7' : 'none'; }, function (v) { return v ? 'The trade is closed at a profit of ' + v + ' times the distance of the stop.' : 'The trade has no profit target and is closed by the stop or by the time.'; })),
      group('Limits', sl('Trades a day', 'trades_a_day', 1, 10, 1, null, function (v) { return 'No new trade is opened after ' + many(v, 'trade') + ' on the same day.'; }), sl('Longest trade', 'max_minutes', 0, 360, 15, function (v) { return v ? v + ' min' : 'none'; }, function (v) { return v ? 'A trade that is still open after ' + v + ' minutes is closed.' : 'A trade can stay open until the closing time above.'; }), sl('Only with the trend', 'trend_days', 0, 50, 5, function (v) { return v ? v + ' days' : 'off'; }, function (v) { return v ? 'Buys only when the last close is above the average close of the last ' + v + ' days, and sells short only when it is below.' : 'No trend filter is applied.'; }),
        el('div', { class: 'row' }, ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'].map(function (d) { return el('label', { class: 'check', style: 'gap:7px' }, el('input', { type: 'checkbox', checked: c.days.split(' ').indexOf(d) >= 0, onchange: function (ev) { var on = c.days.split(' ').filter(Boolean); c.days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'].filter(function (x) { return x === d ? ev.target.checked : on.indexOf(x) >= 0; }).join(' '); tell(); } }), d); }))));
  }
  draw(); tell();
  return el('div', { style: 'margin-bottom:72px' }, el('div', { class: 'split' }, left, el('div', {}, el('h2', { text: 'Summary of the strategy', style: 'margin-bottom:14px' }), words2, err, el('div', { class: 'row', style: 'margin-top:28px' }, btn(code.replace ? 'Save changes' : 'Create strategy', live(function () {
    err.textContent = ''; api('/api/strategy/build', { name: code.name.trim(), choices: c, replace: code.replace }).then(function (r) { save('strategy', r.added[0]); code = null; return refresh().then(function () { delete $('view-backtest').dataset.stamp; location.hash = 'backtest'; }); }).catch(function (e) { err.textContent = e.message; }); }), 'primary'), btn('Close', function () { code = null; show(); }, 'link')),
    note('The strategy is saved as a short Python file that can be changed later.'))));
}
var TEMPLATE = ['from dataclasses import dataclass', 'import numpy as np', 'from futures_workbench import engine, strategies', '', '', '@dataclass', 'class MyStrategy:', '    """Describes the strategy in one sentence."""', '    stop_ticks: int = 40', '    target_ticks: int = 80', '    name: str = "my_strategy"', '', '    @property', '    def params(self):', '        return {"stop_ticks": self.stop_ticks, "target_ticks": self.target_ticks}', '', '    def orders(self, bars):', '        # bars has one row per minute: ts, session, open, high, low, close, volume', '        minute = strategies.et_minute(bars)          # 9:30 in New York = 570', '        close = bars["close"].to_numpy()', '        rows = []', '        for i in np.flatnonzero(minute == 600):      # the bar that starts at 10:00', '            if i < 30:', '                continue', '            side = 1 if close[i] > close[i - 30] else -1', '            rows.append({"bar": int(i), "side": side, "stop_ticks": float(self.stop_ticks), "target_ticks": float(self.target_ticks)})', '        return engine.make_orders(rows)', ''].join('\n');
function editPanel() {
  var file = el('input', { type: 'text', maxlength: 60, value: code.file, placeholder: 'my_strategy.py', disabled: !!code.replace }), box = el('textarea', { rows: 26, spellcheck: 'false', wrap: 'off', 'aria-label': 'Code' }), err = el('p', { class: 'bad' }); box.value = code.source;
  box.addEventListener('input', function () { code.source = box.value; }); file.addEventListener('input', function () { code.file = file.value; });
  box.addEventListener('keydown', function (e) { if (e.key === 'Tab' && !e.shiftKey && !e.ctrlKey) { e.preventDefault(); box.setRangeText('    ', box.selectionStart, box.selectionEnd, 'end'); code.source = box.value; } });
  return el('div', { style: 'margin-bottom:72px' }, el('div', { style: 'max-width:420px;margin-bottom:16px' }, field('File name', file)), box, err, el('div', { class: 'row', style: 'margin-top:20px' }, btn('Save strategy', live(function () {
    err.textContent = ''; api('/api/strategy/write', { file: code.file || 'my_strategy.py', source: box.value, replace: code.replace }).then(function (r) { save('strategy', r.added[0]); code = null; return refresh().then(function () { delete $('view-backtest').dataset.stamp; show(); say('Saved ' + r.added.join(', ') + '.'); }); }).catch(function (e) { err.textContent = e.message; }); }), 'primary'), btn('Close', function () { code = null; show(); }, 'link'), link('How to write a strategy', REPO + '/blob/main/docs/writing-a-strategy.md')), note('A strategy file is a program that runs on this computer. Only code from a trusted source should be saved.'));
}
function openCode(name, file) {
  var s = info.strategies[name];
  if (DEMO) return s && DEMO.sources && DEMO.sources[name] ? showCode(name, DEMO.sources[name]) : installed();
  if (s && s.built) { var c = {}; s.params.forEach(function (p) { c[p.name] = p.default; }); code = { kind: 'build', name: name, choices: c, replace: true }; show(); return scrollTo(0, 0); }
  api('/api/strategy?' + (s ? 'name=' + encodeURIComponent(name) : 'file=' + encodeURIComponent(file))).then(function (r) { if (!r.file) return showCode(name, r.source); code = { kind: 'edit', file: r.file, source: r.source, replace: true }; show(); scrollTo(0, 0); }).catch(fail);
}
function showCode(name, source) { dialog(el('h2', { id: 'dlgtitle', text: strategyName(name) }), el('pre', { style: 'max-height:62vh', text: source }), el('div', { class: 'actions' }, btn('Close', closeDialog), btn('Copy to a new strategy', function () { closeDialog(); code = { kind: 'edit', file: '', source: 'import datetime as dt\nfrom dataclasses import asdict, dataclass\n\nimport numpy as np\nimport pandas as pd\n\nfrom futures_workbench import engine\nfrom futures_workbench.strategies import et_minute, signal_prices\nfrom futures_workbench.strategies.examples import RTH_CLOSE, RTH_OPEN, _hhmm, _tick\nfrom futures_workbench.strategies.shared import _regular_days, _sessions, short_day\n\n\n' + source.replace(/(name: str = ")([^"]+)"/, '$1my_$2"') }; show(); scrollTo(0, 0); }, 'primary'))).classList.add('wide'); $('dialog').addEventListener('close', function () { $('dialog').classList.remove('wide'); }, { once: true }); }
function strategyList() {
  var names = Object.keys(info.strategies), ideas = Object.keys(info.notes).filter(function (n) { return !info.strategies[n] && !result(n); }), own = names.filter(function (n) { return info.strategies[n].file; }), broken = info.strategy_files.filter(function (f) { return f.error; });
  function row(n) {
    var s = info.strategies[n], k = info.notes[n] || {}, st = select([['', 'No status']].concat(info.statuses.map(function (x) { return [x, STATUS_TEXT[x]]; })), k.status || '', function (v) { if (DEMO) { info.notes[n] = { status: v, note: k.note || '' }; return; } api('/api/note', v || k.note ? { name: n, status: v || 'Testing', note: k.note || '' } : { name: n, remove: true }).then(refresh).then(show).catch(fail); }, 'Status of ' + n);
    return el('div', { class: 'item' }, el('div', {}, el('h3', { text: strategyName(n) }), s && s.file && !s.built && el('span', { class: 'tag', text: s.file })), el('div', {}, s && el('p', { text: (s.doc || '').replace(/`/g, '') }), k.note && el('p', { style: 'white-space:pre-wrap;color:var(--ink)', text: k.note })), st,
      el('div', { class: 'row' }, s && btn('Backtest', function () { save('strategy', n); delete $('view-backtest').dataset.stamp; location.hash = 'backtest'; }, 'link'), s && btn(s.file ? 'Edit' : 'See the code', function () { openCode(n); }, 'link'), btn('Notes', live(function () { noteDialog(n); }), 'link'), s && s.file && btn('Remove', function () { confirmBox('Remove "' + n + '"?', 'The file is moved to the "removed" folder of the workspace.', 'Remove', function () { return api('/api/remove', { kind: 'strategies', key: s.file }).then(refresh).then(show); }); }, 'link')));
  }
  var loaded = DEMO ? [] : info.results.filter(function (r) { return r.kind === 'import' && !r.role; }), rank = { Running: 0, Ready: 1 }, use = loaded.filter(function (r) { return statusOf(r.key) in rank; }).sort(function (a, b) { return rank[statusOf(a.key)] - rank[statusOf(b.key)]; }), shown = use.length ? use.slice(0, 30) : loaded.slice(0, 10);
  return [loaded.length ? part('Strategies with loaded results', 'These strategies run in another program, and their trades were loaded into this application.' + (loaded.length > shown.length ? (use.length ? ' Only the strategies in use are listed here.' : '') + ' The Library lists all ' + loaded.length + '.' : ''), table(['Name', '~Status', 'Trades', 'Profit', '~'], shown.map(function (r) { return [r.key, el('span', { class: 'tag', text: STATUS_TEXT[statusOf(r.key)] || '' }), r.trades.toLocaleString('en-US'), money(r.net), el('span', { class: 'row', style: 'gap:4px 16px;flex-wrap:nowrap' }, btn('Report', function () { openSheet(r.key); }, 'link'), btn('Notes', live(function () { noteDialog(r.key); }), 'link'))]; })), loaded.length > shown.length && el('div', { class: 'row', style: 'margin-top:14px' }, btn('See all in the Library', function () { location.hash = 'library'; }, 'link'))) : null,
    own.length || broken.length ? part('Your strategies', null, own.map(row), broken.map(function (f) { return el('div', { class: 'item' }, el('h3', { text: f.file }), el('p', { class: 'bad', text: f.error }), el('span'), el('div', { class: 'row' }, btn('Edit', function () { openCode('', f.file); }, 'link'))); })) : null,
    ideas.length ? part('Ideas to work on', null, ideas.map(row)) : null, part('Included strategies', 'Four strategies are based on published trading books and papers, and three are textbook examples. The complete logic and source code of each one are included.', names.filter(function (n) { return !info.strategies[n].file; }).map(row))];
}
function noteDialog(n, fresh) {
  var k = info.notes[n] || {}, name = el('input', { type: 'text', maxlength: 60, value: n, disabled: !fresh }), text = el('textarea', { class: 'plain', rows: 7, maxlength: 5000 }), err = el('p', { class: 'bad' }), st = select(info.statuses.map(function (x) { return [x, STATUS_TEXT[x]]; }), k.status || (fresh ? 'Idea' : 'Testing'), function () {}, 'Status'); text.value = k.note || '';
  dialog(el('h2', { id: 'dlgtitle', text: fresh ? 'Note an idea' : 'Notes on ' + strategyName(n) }), el('div', { class: 'form' }, field('Name', name), field('Status', st), field('Notes', text, true)), err, el('div', { class: 'actions' }, info.notes[n] && btn('Delete', function () { closeDialog(); api('/api/note', { name: n, remove: true }).then(refresh).then(show).catch(fail); }), btn('Cancel', closeDialog), btn('Save', function () { api('/api/note', { name: name.value.trim(), status: st.value, note: text.value }).then(function () { closeDialog(); return refresh(); }).then(show).catch(function (e) { err.textContent = e.message; }); }, 'primary')));
}

/* ---- backtest */
function viewBacktest(host) {
  var top = head('Backtest', 'The application runs a strategy on historical prices, deducts commissions and slippage, and records every trade. Slippage is the difference between the expected price of an order and the price at which it was filled.');
  if (!info.datasets.length) return put(host, top, el('div', { class: 'empty' }, 'A backtest requires price data. A file can be loaded, or sample prices can be created to try the software.', el('div', { class: 'row' }, btn('Load price data', function () { addDialog('data'); }, 'primary'), btn('Make sample prices', function () { sample('data'); }))));
  if (host.firstChild && host.dataset.stamp === stamp()) return; host.dataset.stamp = stamp();
  var params = el('div', { class: 'group' }), doc = note(''), names = Object.keys(info.strategies), d = info.defaults, inputs = {}, first = load('strategy') || (DEMO ? 'volatility_breakout' : names[0]), sweepBox = el('div'), reportBox = el('div');
  var data = select(info.datasets.map(function (x) { return [x, dataName(x)]; }), info.datasets.indexOf(load('data')) >= 0 ? load('data') : info.datasets[0], function (v) { save('data', v); if (DEMO) run(); }, 'Price data'), strat = select(names.map(function (n) { return [n, strategyName(n)]; }), names.indexOf(first) >= 0 ? first : names[0], function (v) { save('strategy', v); fields(); put(sweepBox, vary()); if (DEMO) run(); }, 'Strategy');
  function num(value, step) { return el('input', { type: 'number', value: value, step: step, min: 0, disabled: !!DEMO }); }
  var com = num(d.commission, '0.01'), slip = num(d.slip, '0.25'), go = btn(DEMO ? 'Show result' : 'Run backtest', run, 'primary'), out = el('div', { id: 'btout' }, el('p', { class: 'empty', text: 'Select a strategy and price data to run a backtest.' }));
  function fields() {
    var s = info.strategies[strat.value]; doc.textContent = s.doc.replace(/`/g, ''); inputs = {}; put(params, el('h3', { text: 'Settings' }));
    if (s.built) return put(params, btn('Change its logic', function () { openCode(strat.value); location.hash = 'strategies'; }, 'link'));
    s.params.forEach(function (p) {
      var i = typeof p.default === 'boolean' ? el('select', { disabled: !!DEMO }, el('option', { value: 'true', text: 'yes' }), el('option', { value: 'false', text: 'no' })) : el('input', { type: typeof p.default === 'number' ? 'number' : 'text', step: 'any', disabled: !!DEMO });
      i.value = p.default == null ? '' : String(p.default); inputs[p.name] = i; add(params, field(words(p.name), i)); }); params.hidden = !s.params.length;
  }
  function body() { var b = { data: data.value, strategy: strat.value, params: {}, commission: com.value, slip: slip.value, check_causal: true }; Object.keys(inputs).forEach(function (k) { b.params[k] = inputs[k].value; }); return b; }
  function run() {
    var b = body(); go.disabled = true; say(''); go.textContent = 'Running...';
    (DEMO ? Promise.resolve(DEMO.runs[b.data + '|' + b.strategy]) : api('/api/run', b)).then(function (r) { return r.key ? getDaily(r.key).then(function (x) { r.days = x; return r; }) : r; }).then(function (r) { lastRun = r; put(out, runResult(r)); put(reportBox, reportPart(r)); paint(); }).catch(fail).then(function () { go.disabled = false; go.textContent = DEMO ? 'Show result' : 'Run backtest'; });
  }
  function vary() {
    var ps = info.strategies[strat.value].params.filter(function (p) { return typeof p.default === 'number'; }), done = DEMO && DEMO.sweeps && DEMO.sweeps[strat.value], res = el('div', { style: 'margin-top:26px' });
    if (DEMO && !done) return null; if (!ps.length) return null;
    var pick = [ps[0].name, ps[1] ? ps[1].name : ''], vals = [el('input', { type: 'text', 'aria-label': 'Values of the first setting' }), el('input', { type: 'text', 'aria-label': 'Values of the second setting' })];
    function guess(k) { var v = ps.filter(function (p) { return p.name === k; })[0].default, whole = v === Math.round(v) && v >= 4; return v ? [0.5, 0.75, 1, 1.5, 2].map(function (m) { var g = whole ? v >= 10 ? 5 : 1 : v >= 1 ? 0.25 : 0.05; return +Math.max(g, Math.round(v * m / g) * g).toFixed(2); }).filter(function (x, i, a) { return a.indexOf(x) === i; }).join(', ') : '0, 1, 2'; }
    pick.forEach(function (k, i) { if (k) vals[i].value = guess(k); });
    function draw(r) {
      var keys = Object.keys(r.vary), a = keys[0], b = keys[1], top2 = Math.max.apply(0, r.rows.map(function (x) { return Math.abs(x.net); })) || 1, best = r.rows[r.best];
      var cell = function (x) { return el('td', { class: 'n' + (x === best ? ' on' : ''), style: tint(x.net / top2), title: many(x.trades, 'trade') + ', Sharpe ' + f2(x.sharpe), text: short(x.net) }); };
      put(res, el('div', { class: 'scroll' }, el('table', { class: 'heat', style: 'max-width:' + (b ? 760 : 300) + 'px' }, el('thead', {}, el('tr', {}, el('th', { text: words(a) }), b ? r.vary[b].map(function (v) { return el('th', { class: 'n', text: words(b) + ' ' + v }); }) : el('th', { class: 'n', text: 'Profit' }))), el('tbody', {}, r.vary[a].map(function (v) { return el('tr', {}, el('td', { text: String(v) }), r.rows.filter(function (x) { return x[a] === v; }).map(cell)); })))),
        el('p', { style: 'max-width:72ch;margin-top:18px' }, verdict(r)), !DEMO && btn('Use the best settings', function () { keys.forEach(function (k) { if (inputs[k]) inputs[k].value = best[k]; }); scrollTo(0, 0); run(); }, 'link', { hidden: info.strategies[strat.value].built }));
    }
    var goV = btn('Test variations', function () { goV.disabled = true; goV.textContent = 'Testing...'; var b = body(); b.vary = {}; pick.forEach(function (k, i) { if (k) b.vary[k] = vals[i].value; }); api('/api/vary', b).then(draw).catch(function (e) { put(res, el('p', { class: 'bad', text: e.message })); }).then(function () { goV.disabled = false; goV.textContent = 'Test variations'; }); }, 'primary');
    if (done) setTimeout(function () { draw(done); });
    return part('Parameter variations', 'Many variations of a strategy can be tested at once to determine whether the result depends on one exact setting. The application records the number of variations, because some will perform well by chance, and adjusts the statistics accordingly. The table shows the net profit of each variation over the whole period.',
      !DEMO && el('div', { class: 'two', style: 'gap:14px 32px;max-width:860px;margin-bottom:18px' }, [0, 1].map(function (i) { return el('div', { class: 'group' }, select((i ? [['', 'No second setting']] : []).concat(ps.map(function (p) { return [p.name, words(p.name)]; })), pick[i], function (v) { pick[i] = v; vals[i].value = v ? guess(v) : ''; }, 'Setting ' + (i + 1)), vals[i]); })), !DEMO && goV, res);
  }
  fields(); put(sweepBox, vary());
  put(host, top, el('div', { class: 'split' }, el('div', { class: 'controls' }, group('Strategy', strat, doc, el('div', { class: 'row' }, btn('Make a strategy', function () { code = code || { kind: 'build', name: '', choices: Object.assign({}, CHOICES) }; location.hash = 'strategies'; }, 'link'))), group('Price data', data, el('div', { class: 'row' }, btn('Load price data', live(function () { addDialog('data'); }), 'link')), info.holdout_start && note('Prices from ' + longDate(info.holdout_start) + ' on are reserved for a final out-of-sample test and are not used here.')), params,
    group('Trading costs', field('Commission per side, $', com), field('Slippage, ticks', slip), el('p', { class: 'hint' }, 'The commission is charged for each contract when a trade is opened and again when it is closed. A tick is the smallest price step of the market. Slippage is deducted from every fill except limit orders and profit targets.')), el('div', { class: 'row' }, go)), out), sweepBox, reportBox); if (DEMO) run();
}
function verdict(r) {
  if (r.real == null) return 'The best variation is ' + (r.rows[r.best].net > 0 ? 'profitable' : 'not profitable') + '.'; var p = pct(r.real), n = many(r.trials, 'variation');
  return (r.rows[r.best].net <= 0 ? 'None of these variations were profitable.' : r.real >= 0.95 ? 'The result of the best variation is statistically significant. After accounting for all ' + n + ' tested so far, the probability that it exceeds chance is ' + p + '.' : 'The result of the best variation could be due to chance. After accounting for all ' + n + ' tested so far, the probability that it exceeds chance is ' + p + ', and 95% is the conventional threshold.')
    + (r.overfit == null ? '' : ' The settings that performed best in one part of the history ranked below the median in the other part ' + pct(r.overfit) + ' of the time.');
}
function reportPart(r) {
  if (!r.metrics.trades) return null; var frame = el('iframe', { title: 'Performance report', sandbox: 'allow-scripts allow-popups allow-downloads' });
  if (r.tearsheet_file) frame.src = r.tearsheet_file; else frame.srcdoc = r.tearsheet; return part('Performance report', 'The full report, also known as a tear sheet, can be saved as one file or image.', frame);
}
function runResult(r) {
  var base = (strategyName(r.strategy) + ', ' + dataName(r.data).replace(/ futures.*/, '')).replace(/[^A-Za-z0-9 ._+()&,-]/g, ''), m = r.metrics, name = el('input', { type: 'text', maxlength: 80, value: base + (info.results.some(function (x) { return x.key === base; }) ? ' ' + r.trial : ''), 'aria-label': 'Name for this result' }), look = r.lookahead;
  if (!m.trades) return el('p', { class: 'empty', text: 'This strategy made no trades on these prices.' });
  var x = r.days, cum = [0].concat(FWB.cumulative(x.net)), years = x.net.length / 252;
  return [figs([['Profit', money(m.net), money(m.net / years) + ' a year, after costs', m.net < 0], ['Sharpe ratio', f2(m.sharpe)], ['Maximum drawdown', money(-m.max_drawdown)], ['Profit factor', f2(m.profit_factor)], ['Winning trades', pct(m.win_rate), 'of ' + m.trades.toLocaleString('en-US') + ' trades']]), el('p', { class: 'note', style: 'margin:18px 0 6px' }, 'Results from ' + longDate(x.dates[0]) + ' to ' + longDate(x.dates[x.dates.length - 1]) + ' in ' + dataName(r.data) + ', with the number of contracts set by the strategy, which is one unless its logic specifies otherwise. The graph depicts the cumulative profit, and the area below it depicts the drawdown from the previous peak.'), lines(function () { return { dates: [x.dates[0]].concat(x.dates), lines: [{ name: 'Profit', values: cum, color: 'var(--ink)', width: 2.2 }], down: [0].concat(FWB.drawdown(x.net)) }; }, 400, 'Profit over time with the drawdown below'),
    DEMO && el('p', { class: 'note', style: 'margin-top:20px' }, 'These prices are randomly generated, so any profit is statistical noise and a loss after costs is the expected result.'),
    el('p', { style: 'margin-top:18px', class: look && look.length ? 'bad' : 'note' }, look == null ? '' : look.length ? 'The strategy has lookahead bias, which means that it used future prices, so the result is not valid. ' + look[0] : 'The strategy was tested for lookahead bias, which occurs when future prices influence a decision, and none was detected.'),
    el('div', { class: 'row', style: 'margin-top:22px' }, !DEMO && el('div', { style: 'flex:0 1 300px' }, name), !DEMO && btn('Save result', function () { api('/api/save_run', { trial: r.trial, name: name.value }).then(function (s) { S.size[s.key] = 1; keep(); return refresh().then(function () { $('view-backtest').dataset.stamp = stamp(); say('Saved "' + s.key + '" and added it to the current portfolio.'); scrollTo(0, 0); }); }).catch(fail); }, 'primary'), btn('Test in a prop account', function () { S.source = 'run'; location.hash = 'account'; }), !DEMO && btn('Download the report', function () { download(name.value + '.html', r.tearsheet, 'text/html'); }))];
}

/* ---- live results: the days, months and account of the trades that were made. The comparison to the backtest is on the Monitor page. */
var tradeLists = {}, FULL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
function monthName(m) { return FULL[+m.slice(5, 7) - 1] + ' ' + m.slice(0, 4); }
function total(a) { return a.reduce(function (s, v) { return s + v; }, 0); }
function signed(v) { return el('span', { class: v < 0 ? 'bad' : '', text: money(v) }); }
/* The trades of a result. Fills that belong to one entry count as one trade. */
function getTrades(key) {
  if (tradeLists[key]) return Promise.resolve(tradeLists[key]);
  return (DEMO ? Promise.resolve({ trades: (DEMO.trades || {})[key] || [] }) : api('/api/trades?key=' + encodeURIComponent(key))).then(function (t) {
    var by = {}, out = [];
    t.trades.forEach(function (x, i) {
      var id = x.entry_time ? [x.day, x.strategy, x.side, x.entry_time].join('|') : 'row ' + i, p = by[id]; if (!p) return out.push(by[id] = Object.assign({}, x));
      var q = (p.qty || 0) + (x.qty || 0); ['entry', 'exit'].forEach(function (k) { p[k] = p[k] == null || x[k] == null || !q ? p[k] : (p[k] * p.qty + x[k] * x.qty) / q; }); p.qty = q || null; p.net += x.net; if (x.exit_time > p.exit_time) p.exit_time = x.exit_time;
    });
    return tradeLists[key] = out;
  });
}
/* The results that hold actual trades, with the one in use made valid. */
function trackedResults() {
  var list = info.results.filter(function (r) { return r.role === 'live'; }).concat(info.results.filter(function (r) { return r.kind === 'import' && component(r); }));
  if (!result(S.live)) { var first = list[0] || info.results[0]; S.live = first ? first.key : ''; S.liveSize = first && first.tracks_size || 1; S.against = ''; } return list;
}
function pickActual(draw) { return group('Actual trades', select(grouped(info.results), S.live, function (v) { S.live = v; S.liveDay = S.liveMonth = ''; S.liveSize = result(v).tracks_size || 1; S.against = ''; keep(); draw(); }, 'Actual trades'), el('div', { class: 'row' }, btn('Load actual trades', live(function () { addDialog('results'); }), 'link'))); }
function noTrades(host, top) { return put(host, top, el('div', { class: 'empty' }, 'This page requires a list of actual trades. It can be exported from NinjaTrader or from any program that saves exit times and profits.', el('div', { class: 'row' }, btn('Load actual trades', live(function () { addDialog('results'); }), 'primary')))); }
/* The days from the first one with a trade. */
function actualDays(d) { var f = Math.max(0, d.net.findIndex(function (v) { return v !== 0; })), cut = function (a) { return a.slice(f); }; return { dates: cut(d.dates), net: cut(d.net), low: cut(d.low), high: cut(d.high) }; }
function meter(label, value, share, text, bad) { return el('div', { class: 'meter' }, el('span', { text: label }), el('b', { class: bad ? 'bad' : '', text: value }), el('i', { style: '--f:' + Math.max(0, Math.min(1, share || 0)) }), text && el('small', { text: text })); }
/* The account under real rules, with the days in the order they happened. */
function accountPart(d, res) {
  var r = info.rules[S.liveRules], rep = FWB.replay(d, r.eval_fee == null ? Object.assign({}, r, { eval_fee: 0 }) : r, 0, 1, 1), rows = rep.rows, end = rows[rows.length - 1], funded = end.stage === 'funded', cur = rows.filter(function (x) { return x.stage === end.stage && x.account === end.account; });
  var from = cur[0].i, net = d.net.slice(from), profit = end.bal - r.account_size, low = d.low.slice(from), worst = Math.min.apply(0, low), best = Math.max(0, Math.max.apply(0, net)), room = funded && r.funded_max_drawdown || r.max_drawdown, kind = funded && r.funded_drawdown_type || r.drawdown_type;
  var daily = funded && r.funded_daily_loss_limit != null ? r.funded_daily_loss_limit : r.daily_loss_limit, limit = funded ? r.payout_consistency : r.consistency, count = function (w) { return rep.events.filter(function (e) { return e.what === w; }).length; }, lost = count('failed') + count('lost'), left = end.bal - end.floor, traded = net.filter(Boolean).length;
  var base = funded ? Math.max(profit, 0) : Math.max(r.profit_target, profit), on = function (i) { return longDate(d.dates[from + i]); }, gaps = function (k) { return rows.map(function (x, i) { return i && rep.events.some(function (e) { return e.i === rows[i - 1].i && e.what !== 'payout'; }) ? null : x[k]; }); };
  return { end: end, lost: lost, box: el('div', { class: 'part two' },
    el('div', {}, el('h2', { text: (funded ? 'Funded account' : 'Evaluation') + ', ' + S.liveRules }), note((lost ? many(lost, 'account') + ' reached the loss limit, and a new one was started after each. ' : '') + 'The trades are checked against the published rules of this account from the first day on.'), el('div', { class: 'meters' },
      funded ? meter('Payouts so far', money(rep.paid), count('payout') ? 1 : 0, count('payout') ? many(count('payout'), 'payout') : 'No payout was possible yet under the rules') : meter('Profit toward the target', money(profit) + ' of ' + money(r.profit_target), profit / r.profit_target, money(Math.max(0, r.profit_target - profit)) + ' remaining'),
      meter('Room above the loss limit', money(left) + (left > room ? '' : ' of ' + money(room)), left / room, 'The account is lost at ' + money(end.floor) + '. ' + (kind === 'static' ? 'This limit does not move.' : r.drawdown_lock != null && end.floor >= r.account_size + r.drawdown_lock ? 'This limit no longer moves.' : 'This limit rises with the highest ' + (kind === 'trailing_intraday' ? 'balance during the day.' : 'closing balance.')), left < room * 0.25),
      daily != null && meter('Worst day and the daily loss limit', money(worst) + ' of ' + money(-daily), -worst / daily, worst < 0 ? on(low.indexOf(worst)) + (worst <= -daily ? ', outside the rule' : '') : 'No losing day', worst <= -daily * 0.9),
      limit ? meter('Best day and the consistency rule', money(best) + (base ? ' of ' + money(limit * base) : ''), base ? best / (limit * base) : 0, 'One day may make at most ' + pct(limit) + (funded ? ' of the profit when a payout is requested.' : ' of the profit when the target is reached.'), base > 0 && best > limit * base) : null,
      !funded && r.min_trading_days > 0 ? meter('Days with a trade', traded + ' of ' + r.min_trading_days, traded / r.min_trading_days, 'The fewest days before the evaluation can be passed') : null),
      res.intraday === false && note('The trade list has only closed trades. A loss that was open during the day could break a rule without being shown here.')),
    el('div', {}, el('h2', { text: 'Balance' }), note('The balance at the end of each day, and the balance at which the account is lost.' + (lost ? ' A gap marks the start of a new account.' : '')), lines(function () { return { dates: rows.map(function (x) { return d.dates[x.i]; }), floorAt: Math.min.apply(0, rows.map(function (x) { return x.floor; })) - r.max_drawdown * 0.1, lines: [{ name: 'Account balance', values: gaps('bal'), color: 'var(--ink)', width: 2.2 }, { name: 'Loss limit', values: gaps('floor'), color: 'var(--orange)', width: 1.4 }] }; }, 330, 'Balance of the account and its loss limit'), legend([['Account balance', 'var(--ink)', '3px'], ['Loss limit', 'var(--orange)', '3px']]))) };
}
function tradeTable(list) {
  var clock = function (t) { return t ? new Date(t.replace(' ', 'T') + 'Z').toLocaleTimeString('en-US', { timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit' }) : '\u2013'; }, price = function (v) { return v == null ? '\u2013' : v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
  var cols = [['Strategy', function (t) { return t.strategy || 'Trade'; }], ['~Side', function (t) { return t.side || ''; }, 'side'], ['Contracts', function (t) { return t.qty == null ? '\u2013' : String(t.qty); }, 'qty'], ['Entry', function (t) { return clock(t.entry_time); }, 'entry_time'], ['Exit', function (t) { return clock(t.exit_time); }, 'exit_time'], ['Entry price', function (t) { return price(t.entry); }, 'entry'], ['Exit price', function (t) { return price(t.exit); }, 'exit'], ['Profit', function (t) { return signed(t.net); }], ['~Exit reason', function (t) { return t.reason || ''; }, 'reason']].filter(function (c) { return !c[2] || list.some(function (t) { return t[c[2]] != null; }); });
  return table(cols.map(function (c) { return c[0]; }), list.map(function (t) { return cols.map(function (c) { return c[1](t); }); }));
}
function viewLive(host) {
  var top = head('Live results', 'Actual trades are displayed in a calendar with the profit and loss of each day, week and month. The page also tracks the distance of the account from its profit target and its maximum loss.'), out = el('div'); trackedResults();
  if (!info.results.length) return noTrades(host, top);
  function draw() {
    var res = result(S.live), key = S.live; if (!info.rules[S.liveRules]) S.liveRules = info.rules[res.rules] ? res.rules : S.rules;
    Promise.all([getDaily(key), getTrades(key)]).then(function (x) {
      if (key !== S.live) return; var d = actualDays(x[0]), list = x[1], n = d.dates.length, last = d.dates[n - 1]; if (!d.net.some(Boolean)) return put(out, note('There are no trades in these results.'));
      list = list.filter(function (t) { return t.day >= d.dates[0]; });
      var months = [], at = {}, on = {}, acc = accountPart(d, res), run = info.rules[S.liveRules].account_size; d.dates.forEach(function (t, i) { var m = t.slice(0, 7); if (months.indexOf(m) < 0) months.push(m); at[t] = i; }); list.forEach(function (t) { (on[t.day] = on[t.day] || []).push(t); });
      if (months.indexOf(S.liveMonth) < 0) S.liveMonth = months[months.length - 1]; if (at[S.liveDay] == null) S.liveDay = '';
      var inMonth = function (m) { return d.dates.filter(function (t) { return t.slice(0, 7) === m; }); }, sum = function (days) { return total(days.map(function (t) { return d.net[at[t]]; })); }, all = total(d.net), won = list.filter(function (t) { return t.net > 0; }).length, upDays = d.net.filter(function (v) { return v > 0; }).length, traded = d.net.filter(Boolean).length, now = last.slice(0, 7), cal = el('div');
      function calendar() {
        var m = S.liveMonth, k = months.indexOf(m), y = +m.slice(0, 4), mo = +m.slice(5, 7), size = new Date(Date.UTC(y, mo, 0)).getUTCDate(), max = Math.max.apply(0, d.net.map(Math.abs)) || 1, day = S.liveDay || (m === now ? last : ''), cells = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Week'].map(function (t) { return el('span', { class: 'hd', text: t }); }), week = 0, any = false, slot = 0, from = 0, to = 0;
        function close() { while (slot < 5) { cells.push(el('div', { class: 'off' })); slot++; } cells.push(el('div', { class: 'wk' }, el('small', { text: from ? from === to ? String(from) : from + ' to ' + to : '' }), any && el('b', { class: week < 0 ? 'bad' : '' }, amount(week)))); week = slot = from = 0; any = false; }
        function amount(v) { return [el('span', { class: 'long-n', text: money(v) }), el('span', { class: 'short-n', text: short(v) })]; }
        for (var i = 1; i <= size; i++) (function (id, wd, i) {
          var v = at[id] == null ? null : d.net[at[id]], c = on[id] ? on[id].length : 0; if (v != null) { week += v; any = true; } if (wd > 4) { if (wd === 6 && slot) close(); return; } if (i === 1 || !slot) while (slot < wd) { cells.push(el('div', { class: 'off' })); slot++; }
          slot++; from = from || i; to = i; cells.push(v == null ? el('div', { class: 'off' }, el('small', { text: String(i) })) : el('button', { type: 'button', 'aria-pressed': String(day === id), 'aria-label': longDate(id) + ', ' + money(v), style: v ? tint(v / max) : '', onclick: function () { S.liveDay = id; keep(); calendar(); var b = cal.querySelector('[aria-pressed=true]'); if (b) b.focus({ preventScroll: true }); } }, el('small', { text: String(i) }), el('b', {}, amount(v)), list.length ? el('small', { class: 'n-tr', text: many(c, 'trade') }) : null));
        })(m + '-' + String(i).padStart(2, '0'), (new Date(Date.UTC(y, mo - 1, i)).getUTCDay() + 6) % 7, i);
        if (slot) close(); var step = function (by) { return function () { S.liveMonth = months[k + by]; S.liveDay = ''; keep(); calendar(); }; };
        put(cal, el('div', { class: 'calhead' }, el('h2', {}, monthName(m) + ', ', signed(sum(inMonth(m)))), el('div', { class: 'row' }, btn('Previous', step(-1), '', { disabled: k <= 0, 'aria-label': 'Previous month' }), btn('Next', step(1), '', { disabled: k >= months.length - 1, 'aria-label': 'Next month' }))),
          note('Each day shows its profit or loss after commissions. A stronger color marks a larger amount, and orange marks a loss.' + (list.length ? ' Select a day to see its trades.' : '')), el('div', { class: 'cal' }, cells),
          day && list.length && el('div', { style: 'margin-top:28px' }, el('h3', {}, longDate(day) + ', ', signed(d.net[at[day]])), on[day] ? [on[day].some(function (t) { return t.exit_time; }) && el('p', { class: 'note', text: 'Times are in US Eastern time.' }), tradeTable(on[day])] : note('No trades were closed on this day.')));
      }
      calendar(); var by = {}; list.forEach(function (t) { var s = t.strategy || 'All trades'; (by[s] = by[s] || []).push(t.net); });
      put(out, figs([['Total profit', money(all), 'since ' + longDate(d.dates[0]), all < 0], [monthName(now), money(sum(inMonth(now))), 'this month so far', sum(inMonth(now)) < 0], ['Last trading day', money(d.net[n - 1]), longDate(last), d.net[n - 1] < 0], ['Balance', money(acc.end.bal), 'the account started at ' + money(run)], list.length ? ['Winning trades', pct(won / list.length), won + ' of ' + list.length] : ['Winning days', pct(upDays / traded), upDays + ' of ' + traded]]),
        acc.box, el('div', { class: 'part' }, cal),
        part('Months', acc.lost ? null : 'The closing balance is the balance of the account on the last trading day of the month.', table(['Month', 'Profit', list.length ? 'Trades' : 'Days traded', 'Days up', 'Days down', 'Best day', 'Worst day'].concat(acc.lost ? [] : ['Closing balance']), months.map(function (m) { var days = inMonth(m), nets = days.map(function (t) { return d.net[at[t]]; }); run += total(nets); return [monthName(m), signed(total(nets)), String(list.length ? total(days.map(function (t) { return on[t] ? on[t].length : 0; })) : nets.filter(Boolean).length), String(nets.filter(function (v) { return v > 0; }).length), String(nets.filter(function (v) { return v < 0; }).length), signed(Math.max.apply(0, nets)), signed(Math.min.apply(0, nets))].concat(acc.lost ? [] : [money(acc.end.stage === 'funded' ? null : run)]); }).reverse())),
        Object.keys(by).length > 1 && part('Strategies', ['The Monitor page compares each strategy to its backtest. ', el('a', { href: '#monitor', text: 'Open Monitor' })], table(['Strategy', 'Trades', 'Profit', 'Winning trades', 'Average trade', 'Best trade', 'Worst trade'], Object.keys(by).sort(function (a, b) { return total(by[b]) - total(by[a]); }).map(function (s) { var v = by[s]; return [s, String(v.length), signed(total(v)), pct(v.filter(function (x) { return x > 0; }).length / v.length), signed(total(v) / v.length), signed(Math.max.apply(0, v)), signed(Math.min.apply(0, v))]; })))); paint();
    }).catch(fail);
  }
  put(host, top, el('div', { class: 'two picks' }, pickActual(function () { S.liveRules = ''; draw(); }), group('Account rules', select(Object.keys(info.rules), info.rules[S.liveRules] ? S.liveRules : info.rules[(result(S.live) || {}).rules] ? result(S.live).rules : S.rules, function (v) { S.liveRules = v; keep(); draw(); }, 'Account rules'), note('The account in which the trades were made.'))), out); draw();
}

/* ---- monitor: actual results beside the range that the backtest makes likely, in total and for each strategy */
var FEWEST = 5;                                                    /* trades before a strategy gets a verdict */
function plainName(s) { return s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim(); }
/* The backtest a traded strategy follows: the one chosen here, the one named by the import, or the one with the same name. */
function pairOf(name, res) {
  var chosen = (S.pairs[S.live] || {})[name]; if (chosen != null) return result(chosen) ? chosen : ''; var given = (res.pairs || {})[name]; if (given && result(given)) return given; var p = plainName(name);
  var hit = info.results.filter(function (r) { return component(r) && r.key !== S.live && plainName(r.key) === p; })[0] || info.results.filter(function (r) { return component(r) && r.key !== S.live && (' ' + plainName(r.key) + ' ').indexOf(' ' + p + ' ') >= 0; })[0]; return hit ? hit.key : '';
}
function against(net, base) {
  var e = FWB.expected(base, net.length, 1000, 5), cum = FWB.cumulative(net), end = cum[cum.length - 1], band = function (q) { return [0].concat(e.bands.map(function (b) { return b[q]; })); };
  return { end: end, cum: [0].concat(cum), typical: FWB.quantile(e.ends, 0.5), lo: FWB.quantile(e.ends, 0.05), hi: FWB.quantile(e.ends, 0.95), below: e.ends.filter(function (v) { return v < end; }).length / e.ends.length, band: band };
}
/* The days of a backtest that are used: all of them, or the last two years, when they hold enough. */
function since(dates) { var last = dates[dates.length - 1]; return S.recent === 'all' ? '' : +last.slice(0, 4) - 2 + last.slice(4); }
/* The actual trades of one strategy beside random draws of the same number of trades from its backtest. A result without a trade list counts
   each day with a profit or loss as one trade. */
function byTrades(nets, d, list, size) {
  var from = since(d.dates), rows = list.length ? list.map(function (t) { return [t.day, t.net]; }) : d.dates.map(function (t, i) { return [t, d.net[i]]; }).filter(function (x) { return x[1]; }), late = rows.filter(function (x) { return x[0] > from; }), used = (late.length >= 30 ? late : rows).map(function (x) { return x[1] * size; }), n = Math.max(1, nets.length), count = 4000;
  if (!used.length) return null; var rnd = FWB.random(17), walks = [], i, k; for (k = 0; k < count; k++) { var c = 0, w = new Float64Array(n); for (i = 0; i < n; i++) w[i] = c += used[Math.floor(rnd() * used.length)]; walks.push(w); }
  var at = function (i) { return walks.map(function (w) { return w[i]; }).sort(function (a, b) { return a - b; }); }, ends = at(n - 1), end = total(nets), bands = []; for (i = 0; i < n; i++) { var row = i === n - 1 ? ends : at(i); bands.push([0.05, 0.25, 0.5, 0.75, 0.95].map(function (q) { return FWB.quantile(row, q); })); }
  return { end: end, cum: [0].concat(FWB.cumulative(nets)), typical: FWB.quantile(ends, 0.5), lo: FWB.quantile(ends, 0.05), hi: FWB.quantile(ends, 0.95), below: ends.filter(function (v) { return v < end; }).length / count, band: function (q) { return [0].concat(bands.map(function (b) { return b[q]; })); } };
}
function rangeChart(dates, a, H, label) { return lines(function () { return { dates: dates && [dates[0]].concat(dates), labels: dates ? null : a.cum.map(function (_, i) { return i ? 'Trade ' + i : 'Start'; }), bands: [{ lo: a.band(0), hi: a.band(4), color: 'var(--ink)', opacity: 0.08 }, { lo: a.band(1), hi: a.band(3), color: 'var(--ink)', opacity: 0.1 }], lines: [{ name: 'Expected', values: a.band(2), color: 'var(--gray)', width: 1.2 }, { name: 'Actual', values: a.cum, color: 'var(--orange)', width: 2.4 }] }; }, H, label); }
function viewMonitor(host) {
  var top = head('Monitor', 'The actual results are compared to the backtest, in total and for each strategy. A result outside the expected range indicates that a strategy may no longer perform as it did in the backtest.'), out = el('div'), each = el('div'), books = info.portfolios.map(function (p) { return ['p:' + p.name, p.name]; }), own = (info.pages || []).filter(function (p) { return p.id === 'monitor'; })[0]; trackedResults();
  if (info.results.length < 2) return noTrades(host, top);
  var have = function (k) { return k && (k.slice(0, 2) === 'p:' ? books.some(function (b) { return b[0] === k; }) : result(k) && k !== S.live); };
  function target() { if (!have(S.against)) { var t = result(S.live).tracks; S.against = have(t) ? t : (info.results.filter(function (r) { return r.key !== S.live && component(r); })[0] || info.results.filter(function (r) { return r.key !== S.live; })[0]).key; } return S.against; }
  function draw() {
    var to = target(), key = S.live, book = to.slice(0, 2) === 'p:' && info.portfolios.filter(function (p) { return p.name === to.slice(2); })[0], items = book ? book.items : [{ key: to, size: 1 }]; keep();
    Promise.all([getDaily(key), book ? bookOf(items, true).then(function (b) { return { dates: b.dates, net: b.total }; }) : getDaily(to), getTrades(key)]).then(function (x) {
      if (key !== S.live || to !== S.against) return; var d = actualDays(x[0]); if (d.net.length < 2 || !d.net.some(Boolean)) { put(each); return put(out, note('There are no trades in the actual results.')); }
      var from = since(x[1].dates), base = x[1].net.filter(function (_, i) { return x[1].dates[i] > from; }), a = against(d.net, (base.length >= 120 ? base : x[1].net).map(function (v) { return v * S.liveSize; }));
      put(out, figs([['Actual profit', money(a.end), 'in ' + many(d.net.length, 'trading day'), a.end < 0], ['Expected', money(a.typical), 'median of the backtest over the same time'], ['Maximum drawdown', money(-FWB.maxDrawdown(d.net))], ['Better than', pct(a.below), 'of the simulated results', a.below < 0.05]]),
        el('p', { style: 'margin-top:22px;max-width:66ch' }, a.below < 0.05 ? 'The results are worse than 95% of the outcomes expected from the backtest. The trades should be compared to the backtest before the strategy continues.' : a.below > 0.95 ? 'The results are better than 95% of the outcomes expected from the backtest. The market may have changed since the backtest.' : 'The results are within the range expected from the backtest.'), el('p', { class: 'note' }, 'The actual trades cover ' + longDate(d.dates[0]) + ' to ' + longDate(d.dates[d.dates.length - 1]) + '. They are compared to 1,000 simulations of the same length, which use five-day blocks of the backtest in a random order.'),
        rangeChart(d.dates, a, 420, 'Actual results and the range expected from the backtest'), legend([['Actual', 'var(--orange)', '3px'], ['Expected', 'var(--gray)'], ['Expected range, 9 in 10', 'color-mix(in srgb,var(--ink) 22%,transparent)', '10px']]));
      strategies(d, x[2].filter(function (t) { return t.day >= d.dates[0]; }), items, key); paint();
    }).catch(fail);
  }
  function strategies(d, list, items, key) {
    var res = result(key), by = {}; list.forEach(function (t) { if (!t.strategy) return; var b = by[t.strategy] = by[t.strategy] || { name: t.strategy, nets: [] }; b.nets.push(t.net); });
    var rows = Object.keys(by).map(function (k) { by[k].pair = pairOf(k, res); return by[k]; }); if (!rows.length) return put(each, part('Strategies', 'The list of actual trades does not name the strategy of each trade, so only the total can be compared.'));
    items.forEach(function (i) { if (i.key !== S.against && !rows.some(function (r) { return r.pair === i.key; })) rows.push({ name: i.key, nets: [], pair: i.key, quiet: true }); });
    Promise.all(rows.map(function (r) { return r.pair ? Promise.all([getDaily(r.pair), getTrades(r.pair)]) : null; })).then(function (base) {
      if (key !== S.live) return; rows.forEach(function (r, i) { if (!base[i]) return; var item = items.filter(function (x) { return x.key === r.pair; })[0], size = (item ? item.size : 1) * S.liveSize, days = base[i][0], from = since(days.dates), span = days.dates.filter(function (t) { return t > from; }).length, made = base[i][1].length ? base[i][1].filter(function (t) { return t.day > from; }).length : days.net.filter(function (v, k) { return v && days.dates[k] > from; }).length; r.a = byTrades(r.nets, days, base[i][1], size); r.trades = made / span * d.net.length; r.size = size; });
      var state = function (r) { return !r.a ? 'No backtest selected' : r.quiet ? 'No trades yet' : r.nets.length < FEWEST ? 'Too few trades' : r.a.below < 0.05 ? 'Below the range' : r.a.below > 0.95 ? 'Above the range' : 'Within the range'; }, bad = function (r) { return state(r) === 'Below the range'; };
      rows.sort(function (x, y) { return bad(y) - bad(x) || total(y.nets) - total(x.nets); }); var usual = function (v) { return v == null || !isFinite(v) ? '\u2013' : v < 1 ? 'under 1' : 'about ' + Math.round(v); };
      put(each, part('Strategies', 'Each strategy is compared to 4,000 random draws of the same number of trades from its own backtest. The range holds 9 of 10 of these draws. A strategy is judged after ' + FEWEST + ' trades. A result below the range warrants a review of the trades but is not proof that the strategy has stopped working, because one of several strategies can fall outside its range by chance.',
        table(['Strategy', '~Status', 'Trades', 'Usual trades', 'Profit', 'Expected', 'Range', 'Better than'], rows.map(function (r) { var a = r.a; return [r.name, el('span', { class: 'tag' + (bad(r) ? ' bad' : ''), style: 'white-space:nowrap', text: state(r) }), String(r.nets.length), a ? usual(r.trades) : '\u2013', signed(total(r.nets)), a ? money(a.typical) : '\u2013', a ? money(a.lo) + ' to ' + money(a.hi) : '\u2013', a && !r.quiet ? pct(a.below) : '\u2013']; })),
        el('div', { class: 'pick wide' }, rows.map(function (r) { return el('div', {}, el('h3', { text: r.name }), el('p', { class: 'hint' + (bad(r) ? ' bad' : ''), text: state(r) + (r.a ? ', at ' + times(+r.size.toFixed(2)) + ' the size of the backtest' : '') }), r.a && !r.quiet ? rangeChart(null, r.a, 200, r.name + ', actual results and expected range') : null,
          r.quiet ? null : select([['', 'Select a backtest']].concat(grouped(info.results.filter(function (x) { return component(x) && x.key !== key; }))), r.pair, function (v) { (S.pairs[key] = S.pairs[key] || {})[r.name] = v; keep(); strategies(d, list, items, key); }, 'Backtest of ' + r.name)); })))); paint();
    }).catch(fail);
  }
  var opts = grouped(info.results); put(host, top, el('div', { class: 'split' }, el('div', { class: 'controls' }, pickActual(function () { show(); }), group('Backtest to compare to', select(books.length ? [{ label: 'Portfolios', options: books }].concat(opts[0] && opts[0].options ? opts : [{ label: 'Results', options: opts }]) : opts, target(), function (v) { S.against = v; draw(); }, 'Backtest'), slider('Traded size', { min: 0.5, max: 10, step: 0.5, value: S.liveSize, help: function (v) { return v === 1 ? 'The backtest is used at its own size.' : 'The backtest is multiplied by ' + v + ' to match the size of the actual trades.'; } }, function (v) { S.liveSize = v; draw(); })), group('Part of the backtest', select([['recent', 'Last two years'], ['all', 'All of it']], S.recent, function (v) { S.recent = v; draw(); }, 'Part of the backtest'), note('Recent years are more representative of present volatility. The full backtest is used where the last two years have too few trades.'))), out), each, own && el('div', { class: 'part' }, ownFrame(own, true))); draw();
}

/* ---- library */
var filter = { text: '', status: 'any', all: false };
function resultList(remove) {
  var box = el('div'), rows = info.results, some = rows.some(function (r) { return statusOf(r.key); }), LIMIT = 40, search = el('input', { type: 'search', value: filter.text, placeholder: 'Search by name or note', 'aria-label': 'Search' });
  function draw() {
    var t = filter.text.toLowerCase(), hit = rows.filter(function (r) { var n = info.notes[r.key] || {}; return (filter.status === 'any' || (n.status || '') === filter.status) && (!t || (r.key + ' ' + (n.note || '')).toLowerCase().indexOf(t) >= 0); }), shown = filter.all ? hit : hit.slice(0, LIMIT);
    put(box, table(['Name', '~Status', '~Source', 'Trades', 'Profit', '~'], shown.map(function (r) { return [r.key, el('span', { class: 'tag', text: STATUS_TEXT[statusOf(r.key)] || '' }), el('span', {}, about(r), r.lookahead_failed && el('span', { class: 'tag bad', text: ', lookahead bias' }), !r.intraday && r.role !== 'benchmark' && el('span', { class: 'tag', text: ', closed profit only' })), r.trades.toLocaleString('en-US'), money(r.net), el('span', { class: 'row', style: 'gap:4px 16px;flex-wrap:nowrap' }, btn('Report', function () { openSheet(r.key); }, 'link'), btn('Notes', live(function () { noteDialog(r.key); }), 'link'), remove('results', r.key))]; })),
      hit.length > shown.length ? el('div', { class: 'row', style: 'margin-top:14px' }, btn('Show all ' + hit.length, function () { filter.all = true; draw(); }, 'link')) : !hit.length && note('No result matches.'));
  }
  search.addEventListener('input', function () { filter.text = search.value; draw(); }); draw();
  return [rows.length > 8 && el('div', { class: 'row', style: 'margin-bottom:14px' }, el('div', { style: 'flex:0 1 320px' }, search), some && el('div', { style: 'flex:0 1 220px' }, select([['any', 'Any status']].concat(info.statuses.map(function (x) { return [x, STATUS_TEXT[x]]; }), [['', 'No status']]), filter.status, function (v) { filter.status = v; draw(); }, 'Status'))), box];
}
function viewLibrary(host) {
  function remove(kind, key) { return DEMO ? '' : btn('Remove', function () { confirmBox('Remove "' + key + '"?', 'The file is moved to the "removed" folder of the workspace.', 'Remove', function () { return api('/api/remove', { kind: kind, key: key }).then(function () { delete daily[key]; return refresh(); }).then(show); }); }, 'link'); }
  var made = info.datasets.indexOf('SYNES_1m.csv.gz') >= 0 && info.datasets.indexOf('SYNNQ_1m.csv.gz') >= 0, box = el('div');
  put(host, head('Library', DEMO ? 'The price data and results used in the demo are simulated.' : 'All price data and saved results are stored on this computer in ' + info.workspace + '.'),
    block('Saved results', 'Portfolios are built from these results, which include saved backtests and lists of trades from other programs. The profit is the total of the period shown under Source, at the size of the original trades.', el('div', { class: 'row', style: 'margin-bottom:12px' }, btn('Load a trade list', live(function () { addDialog('results'); }), 'primary'), !info.results.some(function (r) { return r.kind === 'sample'; }) && btn('Use sample results', function () { sample('results'); })),
      info.results.length ? resultList(remove) : note('No saved results yet.')),
    part('Price data', 'One-minute prices from NinjaTrader, Databento or a CSV file.', el('div', { class: 'row', style: 'margin-bottom:12px' }, btn('Load price data', live(function () { addDialog('data'); }), 'primary'), !made && btn('Make sample prices', function () { sample('data'); })), info.datasets.length ? table(['Name', '~File', '~'], info.datasets.map(function (d) { return [dataName(d), d, el('span', { class: 'row', style: 'gap:4px 16px' }, !DEMO && btn('Use as a comparison', function () { api('/api/benchmark', { data: d }).then(function (b) { return refresh().then(function () { S.bench = b.key; keep(); show(); say('Added "' + b.key + '". It can be selected on the Portfolio page under "Compare to the market".'); }); }).catch(fail); }, 'link'), info.own_datasets.indexOf(d) >= 0 && remove('data', d))]; })) : note('No price data yet.')), box);
  (DEMO ? Promise.resolve(DEMO.ledger) : api('/api/ledger')).then(function (l) {
    if (!l.entries) return; put(box, part('Test history', 'Every backtest is recorded, because the number of variations tested affects the statistical significance of a result. The latest tests are listed first.' + (l.intact ? '' : ' An entry in this history was changed or removed.'),
      table(['Strategy', 'Test', 'Trades', 'Profit', 'Sharpe ratio', '~Settings'], l.recent.slice(0, 12).map(function (e) { return [strategyName(e.family), e.seq, e.trades == null ? '\u2013' : e.trades.toLocaleString('en-US'), money(e.net), e.sharpe == null ? '\u2013' : f2(e.sharpe * Math.sqrt(252)), el('span', { class: 'tag', text: Object.keys(e.params).filter(function (k) { return e.params[k] !== null; }).map(function (k) { return words(k) + ': ' + e.params[k]; }).join('; ') })]; }))));
  }).catch(fail);
}

/* ---- dialogs */
function dialog() { var d = $('dialog'); put.apply(null, [d].concat(Array.prototype.slice.call(arguments))); if (!d.open) d.showModal(); return d; }
function showSheet(name, html, file) {
  var f = el('iframe', { title: 'Performance report of ' + name, sandbox: 'allow-scripts allow-popups allow-downloads' }); if (file) f.src = file; else f.srcdoc = html;
  var d = dialog(el('div', { class: 'row', style: 'margin-bottom:10px' }, el('h2', { id: 'dlgtitle', style: 'margin:0', text: name }), el('span', { style: 'margin-left:auto' }), !file && btn('Download', function () { download(name + '.html', html, 'text/html'); }, 'primary'), btn('Close', closeDialog)), f);
  d.classList.add('wide'); d.addEventListener('close', function () { d.classList.remove('wide'); }, { once: true });
}
function openSheet(key) { if (DEMO) return showSheet(key, null, DEMO.sheets[key]); api('/api/tearsheet', { key: key }).then(function (r) { showSheet(key, r.html); }).catch(fail); }
function closeDialog() { $('dialog').close(); }
function confirmBox(title, text, label, fn) { dialog(el('h2', { id: 'dlgtitle', text: title }), note(text), el('div', { class: 'actions' }, btn('Cancel', closeDialog), btn(label, function () { closeDialog(); fn().catch(fail); }, 'primary'))); }
function download(name, text, type) { var u = URL.createObjectURL(new Blob([text], { type: type })), a = el('a', { href: u, download: name }); document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 2000); }
var KINDS = {
  data: { title: 'Load price data', accept: '.csv,.txt,.gz,.parquet,.dbn,.zst', about: 'The file must contain one-minute prices. It is checked for common problems before it is added, and it remains on this computer.', add: 'Add price data' },
  strategies: { title: 'Upload a strategy', accept: '.py', about: 'A Python file with a strategy class. The format is explained in the guide linked from the code editor.', add: 'Add and run this file' },
  results: { title: 'Load a trade list', accept: '.csv,.txt', about: 'A NinjaTrader Strategy Analyzer export (Trades tab, right click, Export), a list saved by this program, or any CSV with an exit time and a profit column.', add: 'Add result' },
  rules: { title: 'Load account rules', accept: '.json', about: 'A JSON file with the rules of one account, as described in docs/rule-sets.md.', add: 'Add account' }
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
    put(form); put(out, note('Reading ' + f.name + '...'));
    fetch('/api/upload?name=' + encodeURIComponent(f.name), { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: f }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error); return j; }); }).then(function (j) { up = j; fields(); preview(); }).catch(function (e) { put(out, el('p', { class: 'bad', text: e.message })); });
  });
  function preview() {
    if (!up) return; var mine = ++turn; go.disabled = true; o.anyway = false;
    api('/api/preview', { token: up.token, kind: kind, options: o }).then(function (p) {
      if (mine !== turn) return; if (kind === 'data' && p.needs_spec && !form.dataset.spec) { form.dataset.spec = p.symbol; fields(p.symbol); } else if (kind === 'data' && !p.needs_spec && form.dataset.spec && p.symbol !== form.dataset.spec) { delete form.dataset.spec; fields(); }
      var lines = []; if (kind === 'data') lines = [el('p', {}, el('b', { text: p.symbol }), ': ' + p.bars.toLocaleString() + ' bars, ' + p.first + ' to ' + p.last + ', ' + p.contracts + ' contract' + (p.contracts === 1 ? '' : 's')), table(['Start (UTC)', 'Open', 'High', 'Low', 'Close', 'Volume'], p.head)];
      if (kind === 'strategies') lines = [p.classes.length ? el('p', {}, 'Strategies found: ', el('b', { text: p.classes.join(', ') })) : null, el('pre', { text: p.source }), el('p', { class: 'finding' }, 'This file is a program that will run on this computer. It has not been run yet. Only files from a trusted source should be added.')];
      if (kind === 'results') lines = [el('p', {}, p.trades.toLocaleString() + ' trades, ' + p.first + ' to ' + p.last + ', net ' + money(p.net))];
      if (kind === 'rules') lines = [el('p', {}, el('b', { text: p.rules.name }), ', as of ' + (p.rules.as_of || 'no date') + ': ' + money(p.rules.account_size) + ' account, ' + money(p.rules.max_drawdown) + ' maximum loss, ' + money(p.rules.profit_target) + ' target')];
      put(out, lines, p.findings.map(function (f) { return el('p', { class: 'finding' }, el('span', { class: 'tag' + (f.level === 'error' ? ' bad' : ''), text: { error: 'Error', warning: 'Warning', info: 'Note' }[f.level] || f.level }), f.message); }), kind === 'data' && !p.findings.length ? el('p', { class: 'finding' }, 'No problems were found in this file.') : null,
        !p.ok && kind === 'data' ? el('label', { class: 'row' }, el('input', { type: 'checkbox', onchange: function (e) { o.anyway = e.target.checked; go.disabled = !o.anyway || p.needs_spec; } }), 'Add this file even though it has errors') : null);
      go.disabled = !p.ok || p.needs_spec;
    }).catch(function (e) { if (mine === turn) put(out, el('p', { class: 'bad', text: e.message })); });
  }
  function submit() {
    go.disabled = true; api('/api/add', { token: up.token, kind: kind, options: o }).then(function (r) { return refresh().then(function () {
      closeDialog(); if (kind === 'data') save('data', r.added[0]); if (kind === 'strategies') save('strategy', r.added[0]); if (kind === 'rules') { S.rules = r.added[0]; keep(); } if (kind === 'results') { if (location.hash === '#live' || location.hash === '#monitor') { S.live = r.added[0]; S.against = S.liveRules = ''; } else S.size[r.added[0]] = 1; keep(); }
      show(); say('Added ' + r.added.join(', ') + '.'); }); }).catch(function (e) { go.disabled = false; put(out, el('p', { class: 'bad', text: e.message })); });
  }
  delete form.dataset.spec; dialog(el('h2', { id: 'dlgtitle', text: K.title }), note(K.about), file, form, out, el('div', { class: 'actions' }, btn('Cancel', closeDialog), go));
}

/* ---- navigation */
/* A page from the pages folder of the workspace, shown as it is. It can use the functions of this page's server. */
function ownFrame(p, fit) {
  var f = el('iframe', { class: 'own', title: p.title, src: '/pages/' + p.id + '/index.html' }); if (!fit) return f;
  f.addEventListener('load', function () { var b = f.contentDocument.body, size = function () { f.style.height = b.scrollHeight + 24 + 'px'; }; f.style.minHeight = 0; size(); new ResizeObserver(size).observe(b); }); return f;
}
function ownPage(p) { return function (host) { if (!host.firstChild) put(host, ownFrame(p)); }; }
function addPages() {
  var nav = document.querySelector('.bar nav'); (info.pages || []).forEach(function (p) {
    var v = 'my-' + p.id; if (VIEWS[v] || p.id === 'monitor') return; VIEWS[v] = ownPage(p);        /* a page called monitor is part of the Monitor page */
    document.querySelector('main').appendChild(el('section', { id: 'view-' + v, hidden: true })); nav.appendChild(el('a', { href: '#' + v, text: p.title }));
  });
}
var VIEWS = { strategies: viewStrategies, backtest: viewBacktest, portfolio: viewPortfolio, account: viewAccount, live: viewLive, monitor: viewMonitor, library: viewLibrary };
function stamp() { return JSON.stringify([info.datasets, info.strategies]); }
function show() {
  addPages();
  var v = location.hash.slice(1); if (!VIEWS[v]) v = info.results.length ? 'portfolio' : 'strategies';
  Object.keys(VIEWS).forEach(function (k) { $('view-' + k).hidden = k !== v; });
  document.querySelectorAll('.bar nav a').forEach(function (a) { if (a.getAttribute('href') === '#' + v) { a.setAttribute('aria-current', 'page'); a.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } else a.removeAttribute('aria-current'); });
  VIEWS[v]($('view-' + v)); paint();
}
var timer, wide = 0; window.addEventListener('resize', function () { if (innerWidth === wide) return; wide = innerWidth; clearTimeout(timer); timer = setTimeout(paint, 80); });
window.addEventListener('hashchange', function () { say(''); show(); scrollTo(0, 0); });
refresh().then(function () {
  put($('foot'), DEMO ? ['The demo uses simulated sample data to show how the software works. The results are not from real trading. ', link('Install the software', REPO + '#install'), ' to use other data. Version ' + VERSION + '.'] : 'Version ' + VERSION + '. Past results do not guarantee future results.');
  var kept = load('state'); if (kept) { Object.keys(kept).forEach(function (k) { S[k] = kept[k]; }); return refresh().then(show); }
  if (info.portfolios.length) openPortfolio(info.portfolios[0]); show();
}).catch(fail);
document.fonts && document.fonts.ready.then(paint);
})();
