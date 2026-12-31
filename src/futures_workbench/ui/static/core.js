/* Portfolio and prop account arithmetic for the page, so that moving a slider is instant. It follows portfolio.py, stats.py
   and account.py, and tests/test_workspace.py and tests/test_account.py compare them. Results are {dates, net, low, high};
   sizes multiply the daily figures. */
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
    var total = dates.map(function () { return 0; }), low = total.slice(), high = total.slice();
    var parts = items.map(function (it) {
      var net = dates.map(function () { return 0; });
      it.data.dates.forEach(function (d, i) {
        var k = at[d]; if (k === undefined) return; net[k] = it.data.net[i] * it.size;
        low[k] += (it.data.low ? it.data.low[i] : Math.min(0, it.data.net[i])) * it.size; high[k] += (it.data.high ? it.data.high[i] : Math.max(0, it.data.net[i])) * it.size;
      });
      net.forEach(function (v, i) { total[i] += v; });
      return { key: it.key, size: it.size, net: net };
    });
    return { dates: dates, total: total, low: low, high: high, parts: parts };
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
  /* ---- prop accounts, as in account.py. A path is a list of positions in the daily figures. */
  function or(a, b) { return a == null ? b : a; }
  function Stage(size, kind, max, lock, dll, fails) { this.size = this.bal = this.peak = size; this.kind = kind; this.max = max; this.dll = dll; this.fails = fails; this.lock = lock == null || kind === 'static' ? null : size + lock; this.floor = size - max; }
  Stage.prototype.raise = function (level) { if (level > this.peak) { this.peak = level; var f = level - this.max; if (this.lock !== null && f > this.lock) f = this.lock; if (f > this.floor) this.floor = f; } };
  Stage.prototype.day = function (net, low, high) {
    if (this.dll != null && low <= -this.dll) { if (this.fails) { this.bal -= this.dll; return true; } net = low = -this.dll; }
    var start = this.bal;
    if (start + low <= this.floor) { this.bal = this.floor; return true; }
    if (this.kind === 'trailing_intraday') { this.raise(start + high); if (start + net <= this.floor) { this.bal = this.floor; return true; } }
    this.bal = start + net; if (this.kind === 'trailing_eod') this.raise(this.bal); return false;
  };
  function evaluate(d, path, from, to, size, r, again, log) {
    var st = new Stage(r.account_size, r.drawdown_type, r.max_drawdown, r.drawdown_lock, r.daily_loss_limit, r.daily_loss_fails), traded = 0, best = 0, fees = again && r.reset_fee != null ? r.reset_fee : r.eval_fee;
    for (var i = from; i < to; i++) {
      var k = i - from + 1, p = path[i], before = st.bal; if (r.eval_fee_monthly && k > 1 && (k - 1) % 21 === 0) fees += r.eval_fee;
      var lost = st.day(d.net[p] * size, d.low[p] * size, d.high[p] * size); if (log) log(i, 'evaluation', st, 0);
      if (lost) return { outcome: 'fail', days: k, fees: fees, profit: st.bal - r.account_size };
      if (d.net[p] || d.low[p] || d.high[p]) traded++; if (st.bal - before > best) best = st.bal - before;
      var profit = st.bal - r.account_size;
      if (profit >= r.profit_target && traded >= r.min_trading_days && (r.consistency == null || best <= r.consistency * profit)) return { outcome: 'pass', days: k, fees: fees + r.activation_fee, profit: profit };
      if (r.eval_max_days != null && k >= r.eval_max_days) return { outcome: 'fail', days: k, fees: fees, profit: profit };
    }
    return { outcome: 'unfinished', days: to - from, fees: fees, profit: st.bal - r.account_size };
  }
  function payout(r, profit, cycle, best, wins, since, done, full) {
    if (profit < r.payout_min_profit || cycle < r.payout_min_cycle_profit || wins < r.payout_min_winning_days || since < r.payout_interval_days || (r.payout_consistency != null && best > r.payout_consistency * cycle)) return 0;
    var a = Math.min(profit - r.payout_buffer, profit * r.payout_share), caps = r.payout_caps, cap = caps && caps.length ? caps[Math.min(done, caps.length - 1)] : r.payout_cap;
    if (cap != null) { if (full && a < cap) return 0; a = Math.min(a, cap); } if (r.payout_cycle_multiple != null) a = Math.min(a, r.payout_cycle_multiple * cycle);
    return a > 0 && a >= r.payout_min_amount ? a : 0;
  }
  function funded(d, path, from, to, size, r, log, paidOn, full) {
    var st = new Stage(r.account_size, r.funded_drawdown_type || r.drawdown_type, r.funded_max_drawdown || r.max_drawdown, or(r.funded_drawdown_lock, r.drawdown_lock), or(r.funded_daily_loss_limit, r.daily_loss_limit), r.daily_loss_fails);
    var paid = 0, n = 0, first = null, wins = 0, since = 0, best = 0, base = st.bal;
    for (var i = from; i < to; i++) {
      var p = path[i], before = st.bal, lost = st.day(d.net[p] * size, d.low[p] * size, d.high[p] * size);
      if (lost) { if (log) log(i, 'funded', st, 0); return { lost: true, finished: false, days: i - from + 1, paid: paid, payouts: n, first_payout_day: first }; }
      var got = st.bal - before; since++; if (got >= r.winning_day_amount && got > 0) wins++; if (got > best) best = got;
      var a = payout(r, st.bal - r.account_size, st.bal - base, best, wins, since, n, full), limit = r.payout_moves_limit == null ? st.floor : Math.max(st.floor, r.account_size + r.payout_moves_limit), take = 0;
      if (a && st.bal - a > limit) {
        st.bal -= a; st.floor = limit; if (r.payout_moves_limit != null) st.kind = 'static'; take = a * r.profit_split; paid += take; n++; if (first === null) first = i - from + 1; wins = since = best = 0; base = st.bal; if (paidOn) paidOn(i, take);
      }
      if (log) log(i, 'funded', st, take);
      if (take && r.max_payouts != null && n >= r.max_payouts) return { lost: false, finished: true, days: i - from + 1, paid: paid, payouts: n, first_payout_day: first };
    }
    return { lost: false, finished: false, days: to - from, paid: paid, payouts: n, first_payout_day: first };
  }
  /* The same paths are used for every size and every account, so that two settings differ by the setting and not by luck. */
  function random(seed) { var a = seed >>> 0; return function () { a = a + 0x6D2B79F5 | 0; var t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function paths(n, count, days, seed) {
    var rnd = random(seed || 1), out = [];
    for (var k = 0; k < count; k++) { var p = new Int32Array(days); for (var i = 0; i < days; i += 5) { var s = Math.floor(rnd() * n); for (var j = 0; j < 5 && i + j < days; j++) p[i + j] = (s + j) % n; } out.push(p); }
    return out;
  }
  function quantile(sorted, q) { if (!sorted.length) return null; var x = (sorted.length - 1) * q, i = Math.floor(x); return sorted[i] + (x - i) * ((i + 1 < sorted.length ? sorted[i + 1] : sorted[i]) - sorted[i]); }
  function sorted(a) { return a.slice().sort(function (x, y) { return x - y; }); }
  /* The daily figures at one size, with a daily stop of the trader's own (o.ownStop) and a worse future (o.haircut), as _prepare() in account.py. */
  function prepare(d, size, o) {
    var n = d.net.length, net = new Float64Array(n), low = new Float64Array(n), high = new Float64Array(n), m = sum(d.net) / n, h = o.haircut && m > 0 ? o.haircut * m : 0;
    for (var i = 0; i < n; i++) { var x = (d.net[i] - h) * size, l = (d.low[i] - h) * size; if (o.ownStop != null && l <= -o.ownStop) x = l = -o.ownStop; net[i] = x; low[i] = Math.min(l, 0); high[i] = Math.max((d.high[i] - h) * size, 0); }
    return { net: net, low: low, high: high };
  }
  /* d: {net, low, high}. Buys an evaluation, buys another after a failure, trades the funded account after a pass, starts over when it ends.
     o: {full: wait for the largest payout, stop: do not start over after the last payout, ownStop, haircut, tries: the most evaluations that are bought} */
  function simulate(d, r, list, evalSize, fundedSize, detail, o) {
    o = o || {}; var own = [], de = d, df = d; if (o.ownStop != null || o.haircut) { de = prepare(d, evalSize, o); df = prepare(d, fundedSize, o); evalSize = fundedSize = 1; }
    var days = list[0].length, cash = [], first = [], tries = 0, passes = 0, passDays = [], lost = 0, fundedN = 0, payouts = [], feesAll = [], months = detail ? [] : null, m, monthsN = Math.ceil(days / 21);
    for (var k = 0; k < list.length; k++) {
      var p = list[k], t = 0, money = 0, fees = 0, one = null, n = 0, again = false, most = 0, bought = 0, flow = detail ? new Float64Array(monthsN) : null;
      while (t < days && (!o.tries || bought < o.tries)) {
        bought++; var e = evaluate(de, p, t, days, evalSize, r, again); fees += e.fees; if (fees - money > most) most = fees - money; if (flow) flow[Math.floor(t / 21)] -= e.fees;
        if (e.outcome === 'unfinished') break; tries++; t += e.days; again = e.outcome === 'fail'; if (again) continue;
        passes++; passDays.push(e.days); if (t >= days) break;
        var f = funded(df, p, t, days, fundedSize, r, null, flow && function (i, v) { flow[Math.floor(i / 21)] += v; }, o.full); fundedN++; if (f.lost) lost++; money += f.paid; n += f.payouts;
        if (one === null && f.first_payout_day !== null) one = t + f.first_payout_day; t += f.days; if (f.finished && o.stop) break;
      }
      cash.push(money - fees); feesAll.push(fees); own.push(most); payouts.push(n); if (one !== null) first.push(one);
      if (flow) { for (m = 1; m < monthsN; m++) flow[m] += flow[m - 1]; months.push(flow); }
    }
    var ow = sorted(own), c = sorted(cash), fp = sorted(first), pd = sorted(passDays);
    var out = { attempts: tries / list.length, passRate: tries ? passes / tries : 0, daysToPass: quantile(pd, 0.5), lostRate: fundedN ? lost / fundedN : null, pPayout: first.length / list.length, daysToPayout: quantile(fp, 0.5),
      payouts: sum(payouts) / list.length, fees: sum(feesAll) / list.length, mean: sum(cash) / list.length, median: quantile(c, 0.5), low: quantile(c, 0.1), high: quantile(c, 0.9), pLoss: c.filter(function (v) { return v < 0; }).length / list.length, own: quantile(ow, 0.5), ownHigh: quantile(ow, 0.95) };
    if (detail) {
      out.cash = c; out.ownAll = ow; out.passDays = pd; out.firstDays = fp; out.payoutCounts = payouts; out.months = [];
      for (m = 0; m < monthsN; m++) { var row = sorted(months.map(function (f) { return f[m]; })); out.months.push([quantile(row, 0.1), quantile(row, 0.5), quantile(row, 0.9)]); }
    }
    return out;
  }
  /* ---- several accounts that copy the same trades, as plan() in account.py */
  function Slot(r, full, due) { this.r = r; this.full = full; this.ended = false; this.buy(due); }
  Slot.prototype.buy = function (due) { var r = this.r; this.due = due; this.isFunded = false; this.st = new Stage(r.account_size, r.drawdown_type, r.max_drawdown, r.drawdown_lock, r.daily_loss_limit, r.daily_loss_fails); this.k = this.traded = this.best = 0; };
  Slot.prototype.fund = function () { var r = this.r; this.isFunded = true; this.st = new Stage(r.account_size, r.funded_drawdown_type || r.drawdown_type, r.funded_max_drawdown || r.max_drawdown, or(r.funded_drawdown_lock, r.drawdown_lock), or(r.funded_daily_loss_limit, r.daily_loss_limit), r.daily_loss_fails); this.wins = this.since = this.best = this.payouts = 0; this.base = r.account_size; };
  Slot.prototype.day = function (e, f, p, pay) {
    var r = this.r, st = this.st, again = or(r.reset_fee, r.eval_fee), before = st.bal;
    if (this.due) { if (!pay(this.due)) return 0; this.due = 0; }
    if (!this.isFunded) {
      this.k++; if (r.eval_fee_monthly && this.k > 1 && (this.k - 1) % 21 === 0) { this.due = r.eval_fee; if (!pay(this.due)) { this.buy(r.eval_fee); return 0; } this.due = 0; }
      if (st.day(e.net[p], e.low[p], e.high[p])) { this.buy(again); return 0; }
      if (e.net[p] || e.low[p] || e.high[p]) this.traded++; if (st.bal - before > this.best) this.best = st.bal - before; var profit = st.bal - r.account_size;
      if (profit >= r.profit_target && this.traded >= r.min_trading_days && (r.consistency == null || this.best <= r.consistency * profit)) { this.fund(); this.due = r.activation_fee; if (this.due && pay(this.due)) this.due = 0; }
      else if (r.eval_max_days != null && this.k >= r.eval_max_days) this.buy(again);
      return 0;
    }
    if (st.day(f.net[p], f.low[p], f.high[p])) { this.buy(r.eval_fee); return 0; }
    var got = st.bal - before; this.since++; if (got >= r.winning_day_amount && got > 0) this.wins++; if (got > this.best) this.best = got;
    var a = payout(r, st.bal - r.account_size, st.bal - this.base, this.best, this.wins, this.since, this.payouts, this.full), limit = r.payout_moves_limit == null ? st.floor : Math.max(st.floor, r.account_size + r.payout_moves_limit);
    if (!a || st.bal - a <= limit) return 0;
    st.bal -= a; st.floor = limit; if (r.payout_moves_limit != null) st.kind = 'static'; this.payouts++; this.wins = this.since = this.best = 0; this.base = st.bal; this.ended = r.max_payouts != null && this.payouts >= r.max_payouts;
    return a * r.profit_split;
  };
  /* e, f: the daily figures at the evaluation size and at the funded size, from prepare(). o: {accounts, share, kept, ownLimit, ownAgain, refill, full} */
  function planPath(e, f, path, r, o) {
    var price = r.eval_fee, most = price * (1 + o.accounts * o.kept), slots = [new Slot(r, o.full, price)], reserve = 0, own = 0, yours = 0, fees = 0, paid = 0, first = null, added = [], waited = false, rows = [], i, open;
    function none() { return slots.every(function (s) { return s.ended || s.due; }); }
    function pay(fee) { var gap = Math.max(0, fee - reserve); if (gap > 1e-9 && !((first === null || o.ownAgain && none()) && own + gap <= o.ownLimit + 1e-9)) { waited = true; return false; } reserve = Math.max(0, reserve - fee); if (gap > 1e-9) own += gap; fees += fee; return true; }
    for (var j = 0; j < path.length; j++) {
      for (i = 0; i < slots.length; i++) { if (slots[i].ended) continue; var got = slots[i].day(e, f, path[j], pay); if (got) { var put = Math.min(o.share * got, Math.max(0, most - reserve)); reserve += put; yours += got - put; paid += got; if (first === null) first = j + 1; } }
      open = 0; for (i = 0; i < slots.length; i++) if (!slots[i].ended) open++;
      if ((o.refill ? open : slots.length) < o.accounts && reserve >= price * (1 + (open + 1) * o.kept) - 1e-9 && pay(price)) { slots.push(new Slot(r, o.full, 0)); added.push(j + 1); }
      if ((j + 1) % 21 === 0) { var on = 0; for (i = 0; i < slots.length; i++) if (!slots[i].ended && !slots[i].due) on++; rows.push([yours - own, reserve, on]); }
    }
    return { reserve: reserve, own: own, yours: yours, fees: fees, paid: paid, first: first, added: added, waited: waited, stuck: slots.some(function (s) { return s.due && !s.ended; }), months: rows };
  }
  function plan(d, r, list, evalSize, fundedSize, o) {
    var e = prepare(d, evalSize, o), f = prepare(d, fundedSize, o), all = list.map(function (p) { return planPath(e, f, p, r, o); }), n = all.length, avg = function (g) { return sum(all.map(g)) / n; }, share = function (g) { return all.filter(g).length / n; };
    var cash = sorted(all.map(function (a) { return a.yours - a.own; })), own = sorted(all.map(function (a) { return a.own; })), first = sorted(all.filter(function (a) { return a.first !== null; }).map(function (a) { return a.first; })), months = [];
    for (var m = 0; m < all[0].months.length; m++) { var row = sorted(all.map(function (a) { return a.months[m][0]; })); months.push([quantile(row, 0.1), quantile(row, 0.5), quantile(row, 0.9), quantile(sorted(all.map(function (a) { return a.months[m][1]; })), 0.5), sum(all.map(function (a) { return a.months[m][2]; })) / n]); }
    var add = []; for (var k = 1; k < o.accounts; k++) { var at = sorted(all.filter(function (a) { return a.added.length >= k; }).map(function (a) { return a.added[k - 1]; })); add.push({ share: at.length / n, days: quantile(at, 0.5) }); }
    return { mean: sum(cash) / n, median: quantile(cash, 0.5), low: quantile(cash, 0.1), high: quantile(cash, 0.9), pLoss: share(function (a) { return a.yours - a.own < 0; }), own: sum(own) / n, ownHigh: quantile(own, 0.95), reserve: avg(function (a) { return a.reserve; }), paid: avg(function (a) { return a.paid; }), fees: avg(function (a) { return a.fees; }),
      waited: share(function (a) { return a.waited; }), stuck: share(function (a) { return a.stuck; }), pPayout: first.length / n, daysToPayout: quantile(first, 0.5), months: months, added: add };
  }
  /* The lowest point of each day for several strategies held together, minute by minute, as combined_low() in account.py.
     parts: [{size, data: {dates, low}, paths: {minutes, days} or null}] */
  function combinedLow(parts, dates) {
    var at = parts.map(function (p) { var m = {}; if (p.data.low) p.data.dates.forEach(function (d, i) { m[d] = p.data.low[i]; }); return m; }), buf = new Float64Array(2880);
    return dates.map(function (day) {
      var base = 0, start = 0, end = 0, a = Infinity, b = -Infinity, curves = [], i, k, low;
      parts.forEach(function (p, j) {
        var row = p.paths && p.paths.days[day]; if (!row) { base += p.size * (at[j][day] || 0); return; } start += p.size * row[1]; end += p.size * row[3];
        if (row[4].length) { var from = row[0] * p.paths.minutes; curves.push([p.size, from, p.paths.minutes, row]); a = Math.min(a, from); b = Math.max(b, from + p.paths.minutes * row[4].length); } else base += p.size * Math.min(0, row[1], row[3]);
      });
      low = Math.min(0, start, end); if (!curves.length) return base + low;
      if (buf.length < b - a) buf = new Float64Array(b - a); buf.fill(0, 0, b - a);
      curves.forEach(function (c) { var s = c[0], n = c[2], r = c[3], pos = c[1] - a, v = 0; for (i = 0; i < pos; i++) buf[i] += s * r[1]; for (k = 0; k < r[4].length; k++) { v += r[4][k]; for (i = 0; i < n; i++) buf[pos++] += s * v; } for (i = pos; i < b - a; i++) buf[i] += s * r[2]; });
      for (i = 0; i < b - a; i++) if (buf[i] < low) low = buf[i]; return base + low;
    });
  }
  /* What would have happened from one day on, in the order the days came. */
  function replay(d, r, from, evalSize, fundedSize, length, tries) {
    var n = Math.min(d.net.length, from + (length || d.net.length)), path = new Int32Array(n), i, t = from, rows = [], events = [], fees = 0, paid = 0, again = false, bought = 0; for (i = 0; i < n; i++) path[i] = i;
    function log(k, stage, st, take) { rows.push({ i: k, stage: stage, bal: st.bal, floor: st.floor, account: events.length }); if (take) { paid += take; events.push({ i: k, what: 'payout', amount: take }); } }
    while (t < n && (!tries || bought < tries)) {
      bought++;
      var e = evaluate(d, path, t, n, evalSize, r, again, log); fees += e.fees; if (e.outcome === 'unfinished') break; t += e.days; again = e.outcome === 'fail'; events.push({ i: t - 1, what: e.outcome === 'pass' ? 'passed' : 'failed' }); if (again) continue; if (t >= n) break;
      var f = funded(d, path, t, n, fundedSize, r, log); t += f.days; if (f.lost) events.push({ i: t - 1, what: 'lost' }); else if (f.finished) events.push({ i: t - 1, what: 'finished' }); else break;
    }
    return { rows: rows, events: events, fees: fees, paid: paid };
  }
  /* Range of results the backtest makes likely over the same number of days. */
  function expected(net, days, count, seed) {
    var list = paths(net.length, count, days, seed), walks = list.map(function (p) { var c = 0, w = new Float64Array(days); for (var i = 0; i < days; i++) w[i] = c += net[p[i]]; return w; }), bands = [];
    for (var i = 0; i < days; i++) { var row = sorted(walks.map(function (w) { return w[i]; })); bands.push([quantile(row, 0.05), quantile(row, 0.25), quantile(row, 0.5), quantile(row, 0.75), quantile(row, 0.95)]); }
    return { bands: bands, ends: sorted(walks.map(function (w) { return w[days - 1]; })) };
  }

  /* ---- automatic portfolios: which results, at which sizes, suit one account. The search sees only the first part of the
     history; the rest is kept back and shown beside the result. */
  function mix(items, sizes, from, to) {
    var n = to - from, net = new Float64Array(n), low = new Float64Array(n), high = new Float64Array(n);
    sizes.forEach(function (s, j) { if (!s) return; var x = items[j]; for (var i = 0; i < n; i++) { net[i] += x.net[from + i] * s; low[i] += x.low[from + i] * s; high[i] += x.high[from + i] * s; } });
    return { net: net, low: low, high: high };
  }
  /* Average cash, minus a penalty that puts every portfolio outside the limits behind every one inside them. */
  function rate(s, limits) { var over = Math.max(0, s.pLoss - limits.loss) * 100 + (limits.own == null ? 0 : Math.max(0, s.ownHigh - limits.own) / limits.own * 50) + Math.max(0, limits.pay - s.pPayout) * 100 + (s.daysToPayout === null ? 100 : Math.max(0, s.daysToPayout - limits.days) / 2); return over > 0 ? -1e7 * (1 + over) + s.mean : s.mean; }
  /* items: [{key, net, low, high}] on one calendar. limits: {loss, pay, days, own, sizes, most, months, tries}, where months and tries say
     how the account is traded in the test. Returns a function that does one slice of work: {done, tried, best}. */
  function search(items, r, limits) {
    var n = items[0].net.length, cut = Math.floor(n * 0.7), choices = limits.sizes, long = limits.months * 21, how = { tries: limits.tries }, quick = paths(cut, 150, long, 11), full = paths(cut, 600, long, 12), late = paths(n - cut, 600, long, 13);
    var seen = {}, tried = 0, all = [], beam = [items.map(function () { return 0; })], queue = [], round = 0, final = null, out = [];
    function test(sizes) { var s = simulate(mix(items, sizes, 0, cut), r, quick, 1, 1, false, how); tried++; return { sizes: sizes, score: rate(s, limits) }; }
    /* With many strategies only the additions that help the average profit per unit of risk the most are simulated. */
    var many = items.length > 20, avg = [], cov = [];
    if (many) { items.forEach(function (x, i) { var t = 0; for (var k = 0; k < cut; k++) t += x.net[k]; avg[i] = t / cut; }); items.forEach(function (x, i) { cov[i] = new Float64Array(items.length); for (var j = 0; j <= i; j++) { var t = 0, y = items[j].net; for (var k = 0; k < cut; k++) t += (x.net[k] - avg[i]) * (y[k] - avg[j]); cov[i][j] = cov[j][i] = t / cut; } }); }
    function helpful(b) {
      var m = 0, q = 0, with_ = new Float64Array(items.length), out = [];
      b.forEach(function (s, i) { if (!s) return; m += s * avg[i]; items.forEach(function (_, j) { with_[j] += s * cov[i][j]; }); }); b.forEach(function (s, i) { q += s * with_[i]; });
      b.forEach(function (was, j) { if (!was) choices.forEach(function (s) { out.push([j, s, (m + s * avg[j]) / Math.sqrt(q + 2 * s * with_[j] + s * s * cov[j][j] || 1)]); }); });
      var keep = {}; out.sort(function (x, y) { return y[2] - x[2]; }).slice(0, round ? 40 : 200).forEach(function (x) { keep[x[0] + ':' + x[1]] = 1; }); return keep;
    }
    function grow() { queue = []; beam.forEach(function (b) { var keep = many && helpful(b); b.forEach(function (was, j) { [0].concat(choices).forEach(function (s) {
      if (s === was || keep && !was && !keep[j + ':' + s]) return; var v = b.slice(); v[j] = s; var id = v.join(), held = v.filter(Boolean).length; if (!held || held > limits.most || seen[id]) return; seen[id] = 1; queue.push(v); }); }); }); }
    grow();
    return function step(ms) {
      var end = Date.now() + ms;
      while (Date.now() < end) {
        if (final === null) {
          if (queue.length) { all.push(test(queue.pop())); continue; }
          all.sort(function (a, b) { return b.score - a.score; }); all.length = Math.min(all.length, 400); round++;
          var next = all.slice(0, 12).map(function (a) { return a.sizes; }), same = next.map(String).join('|') === beam.map(String).join('|'); beam = next; grow();
          if (same || !queue.length || round > 12) final = all.slice(0, 30);
          continue;
        }
        if (final.length) {                                  /* a portfolio is judged by how it does at slightly smaller and larger sizes too */
          var c = final.shift(), d = mix(items, c.sizes, 0, cut), runs = [0.8, 1, 1.25].map(function (x) { return simulate(d, r, full, x, x, false, how); });
          out.push({ sizes: c.sizes, score: Math.min(rate(runs[1], limits), sum(runs.map(function (x) { return rate(x, limits); })) / 3), early: runs[1] }); continue;
        }
        out.sort(function (a, b) { return b.score - a.score; });
        var kept = {}, best = out.filter(function (o) { var id = o.sizes.map(Boolean).join(); if (kept[id]) return false; return kept[id] = true; }).slice(0, 5);
        best.forEach(function (b) { b.late = simulate(mix(items, b.sizes, cut, n), r, late, 1, 1, false, how); b.inside = b.early.pLoss <= limits.loss && b.early.daysToPayout !== null && b.early.pPayout >= limits.pay && b.early.daysToPayout <= limits.days && (limits.own == null || b.early.ownHigh <= limits.own); });
        return { done: true, tried: tried, best: best, cut: cut };
      }
      return { done: false, tried: tried, left: queue.length + (final ? final.length : 0) };
    };
  }

  return { sum: sum, sharpe: sharpe, cumulative: cumulative, drawdown: drawdown, maxDrawdown: maxDrawdown, windows: windows, book: book, monthly: monthly, summary: summary,
    correlation: correlation, components: components, histogram: histogram, niceStep: niceStep,
    evaluate: evaluate, funded: funded, paths: paths, simulate: simulate, prepare: prepare, plan: plan, planPath: planPath, combinedLow: combinedLow, replay: replay, expected: expected, search: search, quantile: quantile, random: random };
})();
if (typeof module !== 'undefined') module.exports = FWB;
