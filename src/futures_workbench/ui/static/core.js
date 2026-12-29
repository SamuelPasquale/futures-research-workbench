/* Portfolio arithmetic for the page, so that changing a size is instant. It follows portfolio.py and stats.py exactly, and
   tests/test_core_js.py compares the two. Results are {dates: [...], net: [...]}; sizes multiply the daily figures. */
var FWB = (function () {
  'use strict';
  function sum(a) { var s = 0; for (var i = 0; i < a.length; i++) s += a[i]; return s; }
  function sharpe(a) {
    var n = a.length; if (n < 2) return 0;
    var m = sum(a) / n, v = 0; for (var i = 0; i < n; i++) v += (a[i] - m) * (a[i] - m);
    var sd = Math.sqrt(v / (n - 1)); return sd > 0 ? m / sd * Math.sqrt(252) : 0;
  }
  function cumulative(a) { var c = 0; return a.map(function (v) { return c += v; }); }
  function drawdown(a) { var c = 0, peak = 0; return a.map(function (v) { c += v; if (c > peak) peak = c; return c - peak; }); }
  function maxDrawdown(a) { var m = 0; drawdown(a).forEach(function (v) { if (-v > m) m = -v; }); return m; }
  function corr(a, b, use) {
    var n = 0, ma = 0, mb = 0, i; for (i = 0; i < a.length; i++) if (use[i]) { n++; ma += a[i]; mb += b[i]; }
    if (!n) return 0; ma /= n; mb /= n;
    var ab = 0, aa = 0, bb = 0; for (i = 0; i < a.length; i++) if (use[i]) { ab += (a[i] - ma) * (b[i] - mb); aa += (a[i] - ma) * (a[i] - ma); bb += (b[i] - mb) * (b[i] - mb); }
    return aa > 0 && bb > 0 ? ab / Math.sqrt(aa * bb) : 0;
  }
  /* The period every result covers, and the period any result covers. */
  function windows(list) {
    var first = list.map(function (d) { return d.dates[0]; }).sort(), last = list.map(function (d) { return d.dates[d.dates.length - 1]; }).sort();
    return { all: [first[0], last[last.length - 1]], common: [first[first.length - 1], last[0]] };
  }
  /* items: [{key, size, data}]. Days a result has no row for count as zero, as in portfolio.combine. */
  function book(items, start, end) {
    var seen = {}; items.forEach(function (it) { it.data.dates.forEach(function (d) { if ((!start || d >= start) && (!end || d <= end)) seen[d] = 1; }); });
    var dates = Object.keys(seen).sort(), at = {}; dates.forEach(function (d, i) { at[d] = i; });
    var total = dates.map(function () { return 0; });
    var parts = items.map(function (it) {
      var net = dates.map(function () { return 0; });
      it.data.dates.forEach(function (d, i) { if (at[d] !== undefined) net[at[d]] = it.data.net[i] * it.size; });
      net.forEach(function (v, i) { total[i] += v; });
      return { key: it.key, size: it.size, net: net };
    });
    return { dates: dates, total: total, parts: parts };
  }
  function extreme(a, sign) { var k = 0; a.forEach(function (v, i) { if (sign * v > sign * a[k]) k = i; }); return k; }
  function monthly(dates, net) {
    var out = [], last = null; dates.forEach(function (d, i) { var ym = d.slice(0, 7); if (ym !== last) { out.push({ ym: ym, net: 0 }); last = ym; } out[out.length - 1].net += net[i]; }); return out;
  }
  function summary(b) {
    var t = b.total, n = t.length, dd = maxDrawdown(t), alone = sum(b.parts.map(function (p) { return maxDrawdown(p.net); }));
    var worst = extreme(t, -1), best = extreme(t, 1), traded = t.filter(function (_, i) { return b.parts.some(function (p) { return p.net[i] !== 0; }); });
    var mo = monthly(b.dates, t), c = correlation(b), off = 0, k = b.parts.length;
    c.forEach(function (r, i) { r.forEach(function (v, j) { if (i !== j) off += v; }); });
    return { net: sum(t), perYear: n ? sum(t) / n * 252 : 0, sharpe: sharpe(t), maxDrawdown: dd, sumOfDrawdowns: alone, worstDay: t[worst], worstDate: b.dates[worst], bestDay: t[best], bestDate: b.dates[best],
      sessions: n, tradedDays: traded.length, positiveDays: traded.length ? traded.filter(function (v) { return v > 0; }).length / traded.length : 0,
      months: mo.length, positiveMonths: mo.length ? mo.filter(function (m) { return m.net > 0; }).length / mo.length : 0, meanCorrelation: k > 1 ? off / (k * (k - 1)) : null };
  }
  function correlation(b) {
    var active = b.dates.map(function (_, i) { return b.parts.some(function (p) { return p.net[i] !== 0; }); });
    return b.parts.map(function (p, i) { return b.parts.map(function (q, j) { return i === j ? 1 : corr(p.net, q.net, active); }); });
  }
  function components(b) {
    var order = b.total.map(function (v, i) { return [v, i]; }).sort(function (x, y) { return x[0] - y[0] || x[1] - y[1]; }).slice(0, Math.max(1, Math.floor(b.total.length / 20)));
    var net = sum(b.total), many = b.parts.length > 1;
    return b.parts.map(function (p) {
      var rest = b.total.map(function (v, i) { return v - p.net[i]; }), use = rest.map(function (v, i) { return p.net[i] !== 0 || Math.abs(v) > 1e-9; });
      return { key: p.key, size: p.size, net: sum(p.net), sharpe: sharpe(p.net), maxDrawdown: maxDrawdown(p.net), share: net ? sum(p.net) / net : null,
        corrToRest: many ? corr(p.net, rest, use) : null, onWorstDays: sum(order.map(function (o) { return p.net[o[1]]; })), sharpeWithout: many ? sharpe(rest) : null };
    });
  }
  function niceStep(raw) { var mag = Math.pow(10, Math.floor(Math.log10(raw))); return [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).filter(function (s) { return s >= raw * 0.9999; })[0]; }
  /* Days with a trade, in about 24 equal bins between the 1st and 99th percentile; the end bins collect the tails. */
  function histogram(values) {
    if (!values.length) return [];
    var v = values.slice().sort(function (a, b) { return a - b; }), lo = v[Math.floor((v.length - 1) * 0.01)], hi = v[Math.ceil((v.length - 1) * 0.99)];
    var w = niceStep(Math.max(1, hi - lo) / 24), b0 = Math.floor(lo / w) * w, n = Math.ceil((hi - b0) / w) + 1, bins = [];
    for (var i = 0; i < n; i++) bins.push({ from: b0 + i * w, to: b0 + (i + 1) * w, count: 0, first: i === 0, last: i === n - 1 });
    v.forEach(function (x) { bins[Math.max(0, Math.min(n - 1, Math.floor((x - b0) / w)))].count++; });
    return bins;
  }
  return { sum: sum, sharpe: sharpe, cumulative: cumulative, drawdown: drawdown, maxDrawdown: maxDrawdown, windows: windows, book: book, monthly: monthly, summary: summary,
    correlation: correlation, components: components, histogram: histogram, niceStep: niceStep };
})();
if (typeof module !== 'undefined') module.exports = FWB;
