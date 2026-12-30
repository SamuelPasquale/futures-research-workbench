"""Tear sheet: one self-contained HTML file for a backtest result or a portfolio. No external scripts, fonts or data."""
from __future__ import annotations

import html
import json

import numpy as np
import pandas as pd

from . import engine, portfolio as _portfolio, stats

_CSS = """
.ts{color-scheme:light;--surface:#ffffff;--page:#f6f6f4;--text:#191919;--muted:#666666;--grid:#e4e4e0;--line:#257de0;--fill:rgba(37,125,224,.12);--dd:#ec4647;--ddfill:rgba(236,70,71,.14);
--s1:#257de0;--s2:#f47230;--s3:#00b894;--s4:#f2a600;--s5:#ee7fac;--s6:#008a17;--s7:#6a4ce2;--s8:#ec4647}
@media (prefers-color-scheme:dark){.ts{color-scheme:dark;--surface:#191919;--page:#101010;--text:#efefef;--muted:#9c9c9c;--grid:#303030;--line:#338ced;--fill:rgba(51,140,237,.16);--dd:#eb6263;--ddfill:rgba(235,98,99,.18);
--s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05;--s5:#e24d8b;--s6:#0aac23;--s7:#9887ef;--s8:#eb6263}}
body{margin:0}.ts{background:var(--page);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:28px 18px 48px}
.ts .wrap{max-width:980px;margin:0 auto}.ts h1{font-size:1.5rem;margin:0 0 2px}.ts .sub{color:var(--muted);margin:0 0 20px;font-size:.92rem}
.ts h2{font-size:.8rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:30px 0 10px;font-weight:600}
.ts .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(max(140px,22%),1fr));gap:10px}
.ts .tile{background:var(--surface);border-radius:8px;padding:12px 14px}.ts .tile b{display:block;font-size:1.35rem;font-weight:600;font-variant-numeric:tabular-nums}.ts .tile span{color:var(--muted);font-size:.82rem}
.ts .card{background:var(--surface);border-radius:8px;padding:14px 14px 8px;position:relative}.ts svg{display:block;width:100%;height:auto}
.ts .axis{fill:var(--muted);font-size:11px}.ts .gridline{stroke:var(--grid);stroke-width:1}.ts .tip{position:absolute;pointer-events:none;background:var(--text);color:var(--surface);border-radius:6px;padding:6px 9px;font-size:12px;white-space:nowrap;display:none;font-variant-numeric:tabular-nums}
.ts table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:.86rem}.ts th,.ts td{text-align:right;padding:5px 8px;border-bottom:1px solid var(--grid)}
.ts th:first-child,.ts td:first-child{text-align:left}.ts th{color:var(--muted);font-weight:500}.ts .scroll{overflow-x:auto;background:var(--surface);border-radius:8px;padding:6px 8px}
.ts pre{background:var(--surface);border-radius:8px;padding:14px;overflow-x:auto;font-size:.82rem;margin:0}.ts .note{color:var(--muted);font-size:.82rem;margin-top:26px}
.ts .legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:.82rem;color:var(--muted);margin:0 0 6px}.ts .legend i{display:inline-block;width:14px;height:2px;vertical-align:middle;margin-right:6px}
.ts .neg{color:var(--muted)}.ts .two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,400px),1fr));gap:0 14px;align-items:start}.ts .two>div{min-width:0}
.ts td{white-space:nowrap}.ts .heat td.m{color:var(--text);border:2px solid var(--surface);border-radius:5px}.ts .bar{fill:var(--line)}.ts .bar.down{fill:var(--dd)}.ts .val{fill:var(--text);font-size:11px}
@media print{.ts{padding:0}.ts .card,.ts .scroll,.ts .tile{break-inside:avoid}}
"""

_JS = """
document.querySelectorAll('.ts .card[data-chart]').forEach(function(card){
  var d=JSON.parse(card.dataset.chart),svg=card.querySelector('svg'),tip=card.querySelector('.tip'),hair=svg.querySelector('.hair');
  svg.addEventListener('pointermove',function(e){
    var r=svg.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*d.w,i=Math.round((x-d.l)/(d.w-d.l-d.r)*(d.x.length-1));
    i=Math.max(0,Math.min(d.x.length-1,i));var px=d.l+i/(Math.max(1,d.x.length-1))*(d.w-d.l-d.r);
    hair.setAttribute('x1',px);hair.setAttribute('x2',px);hair.style.display='';
    tip.textContent='';var b=document.createElement('b');b.textContent=d.x[i];tip.appendChild(b);
    d.series.forEach(function(s){var row=document.createElement('div');row.textContent=s.v[i].toLocaleString(undefined,{maximumFractionDigits:d.digits})+'  '+s.name;tip.appendChild(row);});
    tip.style.display='block';var left=px/d.w*r.width+14;if(left+tip.offsetWidth>r.width)left=px/d.w*r.width-tip.offsetWidth-14;
    tip.style.left=(left+14)+'px';tip.style.top='18px';});
  svg.addEventListener('pointerleave',function(){tip.style.display='none';hair.style.display='none';});
});
"""


def _nice_ticks(lo: float, hi: float, n: int = 4) -> list[float]:
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / n
    mag = 10 ** np.floor(np.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    first = np.ceil(lo / step) * step
    return [float(first + k * step) for k in range(int((hi - first) / step) + 1)]


def _short(v: float) -> str:
    a = abs(v)
    text = f"{a / 1e6:.1f}M" if a >= 1e6 else f"{a / 1e3:.0f}k" if a >= 1e4 else f"{a / 1e3:.1f}k" if a >= 1e3 else f"{a:.0f}"
    return ("-" if v < 0 else "") + text


def _chart(dates: list[str], series: list[tuple[str, np.ndarray, str]], height: int = 240, area: str | None = None, label: str = "", width: int = 940,
           digits: int = 0) -> str:
    """Line chart as inline SVG. series: (name, values, css colour variable). area: fill variable for a single series."""
    w, l, r, t, b = width, 52, 14, 10, 24
    allv = np.concatenate([v for _, v, _ in series] + [np.zeros(1)])
    ticks = _nice_ticks(float(allv.min()), float(allv.max()))
    lo, hi = min(ticks[0], float(allv.min())), max(ticks[-1], float(allv.max()))
    n = len(dates)

    def X(i):
        return l + (i / max(1, n - 1)) * (w - l - r)

    def Y(v):
        return t + (hi - v) / (hi - lo) * (height - t - b)

    parts = [f'<svg viewBox="0 0 {w} {height}" role="img" aria-label="{html.escape(label)}">']
    for tk in ticks:
        parts.append(f'<line class="gridline" x1="{l}" x2="{w - r}" y1="{Y(tk):.1f}" y2="{Y(tk):.1f}"/><text class="axis" x="{l - 8}" y="{Y(tk) + 4:.1f}" text-anchor="end">{_short(tk) if not digits else f"{tk:.{digits}f}"}</text>')
    years = [d[:4] for d in dates]
    marks = [i for i in range(n) if i == 0 or years[i] != years[i - 1]]
    if len(marks) < 3:                                        # short history: label months instead
        marks = [i for i in range(n) if i == 0 or dates[i][:7] != dates[i - 1][:7]]
        labels = [dates[i][:7] for i in marks]
    else:
        labels = [years[i] for i in marks]
    last_x = -1e9
    for i, text in zip(marks, labels):
        if X(i) - last_x < (80 if last_x == X(0) and len(text) > 4 else 56):
            continue
        last_x = X(i)
        parts.append(f'<text class="axis" x="{X(i):.1f}" y="{height - 6}" text-anchor="{"start" if i == 0 else "middle"}">{text}</text>')
    step = max(1, n // 900)                                   # at most about 900 points per line
    idx = list(range(0, n, step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    for name, v, colour in series:
        pts = " ".join(f"{X(i):.1f},{Y(v[i]):.1f}" for i in idx)
        if area and len(series) == 1:
            parts.append(f'<polygon points="{X(0):.1f},{Y(0):.1f} {pts} {X(n - 1):.1f},{Y(0):.1f}" fill="var({area})"/>')
        parts.append(f'<polyline points="{pts}" fill="none" stroke="var({colour})" stroke-width="2" stroke-linejoin="round"/>')
    parts.append(f'<line class="hair" y1="{t}" y2="{height - b}" stroke="var(--muted)" stroke-width="1" style="display:none"/></svg>')
    payload = {"w": w, "l": l, "r": r, "digits": digits, "x": dates, "series": [{"name": name, "v": [round(float(x), digits) if digits else round(float(x)) for x in v]} for name, v, _ in series]}
    return f'<div class="card" data-chart="{html.escape(json.dumps(payload, separators=(",", ":")), quote=True)}">{"".join(parts)}<div class="tip"></div></div>'


def _table(df: pd.DataFrame, formats: dict | None = None) -> str:
    formats = formats or {}
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = []
    for row in df.itertuples(index=False):
        cells = []
        for c, v in zip(df.columns, row):
            if isinstance(v, (float, np.floating)):
                text = "" if np.isnan(v) else formats.get(c, "{:,.0f}").format(v)
                cells.append(f'<td{" class=neg" if v < 0 else ""}>{text}</td>')
            else:
                cells.append(f"<td>{html.escape(str(v))}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def monthly_table(daily: pd.Series) -> pd.DataFrame:
    """Net P&L by year (rows) and month (columns), with a year total."""
    idx = pd.to_datetime(pd.Index(daily.index))
    m = daily.groupby([idx.year, idx.month]).sum().unstack(fill_value=np.nan)
    m = m.reindex(columns=range(1, 13))
    m.columns = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    m["Year"] = m.sum(axis=1)
    m.insert(0, "", [str(y) for y in m.index])
    return m.reset_index(drop=True)


def _heat(table: pd.DataFrame) -> str:
    """The monthly table with each month shaded by its size: blue above zero, red below. The numbers stay readable without the colour."""
    months = list(table.columns[1:-1])
    top = float(np.nanmax(np.abs(table[months].to_numpy(float)))) or 1.0
    rows = []
    for row in table.itertuples(index=False):
        cells = [f"<td>{html.escape(str(row[0]))}</td>"]
        for v in row[1:-1]:
            shade = "" if np.isnan(v) else f' style="background:color-mix(in srgb,var({"--line" if v >= 0 else "--dd"}) {8 + 42 * abs(v) / top:.0f}%,var(--surface))"'
            cells.append(f'<td class="m"{shade}>{"" if np.isnan(v) else f"{v:,.0f}"}</td>')
        rows.append("<tr>" + "".join(cells) + f"<td><strong>{row[-1]:,.0f}</strong></td></tr>")
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in table.columns)
    return f'<div class="scroll"><table class="heat"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _bars(labels: list[str], values, tips: list[str], label: str = "", show: bool = True, colours=None, width: int = 460, height: int = 210) -> str:
    """Bar chart as inline SVG, blue above zero and red below. show: print the value on each bar."""
    values = [float(v) for v in values]
    l, r, t, b = 48, 10, 20, 26
    ticks = _nice_ticks(min(0.0, *values), max(0.0, *values))
    lo, hi = min(ticks[0], *values), max(ticks[-1], *values)
    if show and lo < 0:
        lo -= (hi - lo) * 0.08                                # room for the value under the lowest bar
    slot = (width - l - r) / len(values)
    thick = min(44.0, slot * 0.72) if show else max(1.0, slot - 2)

    def Y(v):
        return t + (hi - v) / (hi - lo) * (height - t - b)

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(label)}">']
    parts += [f'<line class="gridline" x1="{l}" x2="{width - r}" y1="{Y(k):.1f}" y2="{Y(k):.1f}"/><text class="axis" x="{l - 8}" y="{Y(k) + 4:.1f}" text-anchor="end">{_short(k)}</text>' for k in ticks]
    every, last = max(1, int(np.ceil(46 / slot))), len(values) - 1
    for i, (text, v, tip) in enumerate(zip(labels, values, tips)):
        x, down = l + slot * (i + 0.5), (colours[i] if colours is not None else v) < 0
        parts.append(f'<rect class="bar{" down" if down else ""}" x="{x - thick / 2:.1f}" y="{min(Y(v), Y(0)):.1f}" width="{thick:.1f}" height="{abs(Y(v) - Y(0)):.1f}" rx="{2 if show else 1}"><title>{html.escape(tip)}</title></rect>')
        if show and v:
            parts.append(f'<text class="val" x="{x:.1f}" y="{Y(v) + (14 if v < 0 else -5):.1f}" text-anchor="middle">{_short(v)}</text>')
        if text and (show or i % every == 0 or (i == last and i % every > every / 2)):
            parts.append(f'<text class="axis" x="{x:.1f}" y="{height - 8}" text-anchor="middle">{html.escape(text)}</text>')
    return f'<div class="card">{"".join(parts)}</svg></div>'


def _histogram(values: np.ndarray, label: str, unit: str) -> str:
    """Distribution of the outcomes in about 25 equal bins with an edge at zero. The outer bins hold everything beyond the 1st and 99th percentile."""
    lo, hi = (float(x) for x in np.percentile(values, [1, 99]))
    lo, hi = min(lo, 0.0), max(hi, 0.0)
    step = _nice_ticks(lo, hi, 25)
    width = step[1] - step[0] if len(step) > 1 else 1.0
    edges = np.arange(np.floor(lo / width), np.ceil(hi / width) + 1) * width
    if len(edges) < 2:
        edges = np.array([0.0, width])
    counts = np.histogram(np.clip(values, edges[0], edges[-1]), edges)[0]
    ends = [("up to " if i == 0 else "") + (f"{a:,.0f} to {b:,.0f}" if 0 < i < len(counts) - 1 else f"{b:,.0f}" if i == 0 else f"{a:,.0f} and above") for i, (a, b) in enumerate(zip(edges[:-1], edges[1:]))]
    return _bars([_short(a) for a in edges[:-1]], counts, [f"{e}: {c:,} {unit}" for e, c in zip(ends, counts)], label, show=False, colours=edges[:-1])


def yearly_table(daily: pd.Series) -> pd.DataFrame:
    """Per calendar year: net, Sharpe, largest drawdown within the year, best and worst day, and the share of traded days that made money."""
    rows = []
    for year, d in daily.groupby(pd.to_datetime(pd.Index(daily.index)).year):
        traded = d[d != 0]
        rows.append({"year": str(year), "net": float(d.sum()), "sharpe": stats.sharpe(d) * np.sqrt(252), "max_drawdown": _portfolio.max_drawdown(d),
                     "best_day": float(d.max()), "worst_day": float(d.min()), "winning_days": float((traded > 0).mean()) if len(traded) else float("nan")})
    return pd.DataFrame(rows)


def drawdown_table(daily: pd.Series, top: int = 5) -> pd.DataFrame:
    """The deepest drawdowns: when each began, its low, when the loss was recovered, its depth and its length in sessions."""
    equity = daily.cumsum().to_numpy(float)
    under = equity - np.maximum(np.maximum.accumulate(equity), 0.0) < -1e-9
    edges = np.flatnonzero(np.diff(np.r_[False, under, False].astype(int)))
    peaks, rows = np.maximum(np.maximum.accumulate(equity), 0.0), []
    for a, b in zip(edges[::2], edges[1::2]):                 # sessions a to b-1 are below the previous peak
        low = a + int(np.argmin((equity - peaks)[a:b]))
        rows.append({"start": str(daily.index[a]), "low": str(daily.index[low]), "recovered": str(daily.index[b]) if b < len(equity) else "not yet",
                     "depth": float(peaks[low] - equity[low]), "sessions": int(b - a)})
    table = pd.DataFrame(rows, columns=["start", "low", "recovered", "depth", "sessions"])
    return table.sort_values("depth", ascending=False).head(top).reset_index(drop=True)


def _two(*blocks) -> str:
    return '<div class="two">' + "".join(f"<div>{b}</div>" for b in blocks if b) + "</div>"


def _performance(daily: pd.Series, what: str = "") -> list[str]:
    """The sections every tear sheet shares. All of them only need the net P&L per session."""
    dates, equity, dd = _curves(daily)
    out = [f"<h2>{what}Equity, net of costs</h2>" + _chart(dates, [("net equity", equity, "--line")], area="--fill", label="Cumulative net profit and loss by session"),
           f"<h2>{what}Drawdown</h2>" + _chart(dates, [("drawdown", dd, "--dd")], height=150, area="--ddfill", label="Drawdown from the equity peak by session"),
           "<h2>Monthly net P&amp;L</h2>" + _heat(monthly_table(daily)),
           "<h2>By year</h2>" + _table(yearly_table(daily).rename(columns={"year": "", "net": "net P&L", "sharpe": "Sharpe", "max_drawdown": "max drawdown", "best_day": "best day", "worst_day": "worst day",
                                                                            "winning_days": "winning days"}), {"Sharpe": "{:.2f}", "winning days": "{:.0%}"})]
    window, traded, rolling = 126, daily[daily != 0].to_numpy(float), ""
    if len(daily) >= 2 * window:
        roll = daily.astype(float).rolling(window)
        ratio = (roll.mean() / roll.std().where(lambda s: s > 1e-9) * np.sqrt(252)).iloc[window - 1:].fillna(0.0)
        rolling = "<h2>Rolling Sharpe, 126 sessions</h2>" + _chart([str(d) for d in ratio.index], [("Sharpe", ratio.to_numpy(float), "--line")], height=210, label="Annualised Sharpe over the previous 126 sessions", width=460, digits=1)
    spread = "<h2>Distribution of daily P&amp;L</h2>" + _histogram(traded, "Number of days by net profit and loss", "days") if len(traded) else ""
    out.append(_two(rolling, spread))
    day = pd.to_datetime(pd.Index(daily.index)).day_of_week.to_numpy()
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    used = [k for k in range(7) if (day == k).any()]
    nets = [float(daily.to_numpy(float)[day == k].sum()) for k in used]
    weekdays = "<h2>Net P&amp;L by weekday</h2>" + _bars([names[k] for k in used], nets, [f"{names[k]}: {v:,.0f}" for k, v in zip(used, nets)], "Net profit and loss by weekday")
    worst = drawdown_table(daily)
    worst["sessions"] = worst["sessions"].astype(str)
    out.append(_two(weekdays, "<h2>Largest drawdowns</h2>" + _table(worst.rename(columns={"start": "began"})) if len(worst) else ""))
    return out


def _tiles(items) -> str:
    return '<div class="tiles">' + "".join(f'<div class="tile"><b>{html.escape(v)}</b><span>{html.escape(k)}</span></div>' for k, v in items) + "</div>"


def _page(title: str, sub: str, body: list[str]) -> str:
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{html.escape(title)}</title><style>{_CSS}</style></head><body><div class="ts"><div class="wrap"><h1>{html.escape(title)}</h1>'
            f'<p class="sub">{html.escape(sub)}</p>{"".join(body)}'
            f'<p class="note">Made with futures-workbench. A backtest is a simulation under stated assumptions, not a forecast. Not trading advice.</p>'
            f'</div></div><script>{_JS}</script></body></html>')


def _curves(daily: pd.Series) -> tuple[list[str], np.ndarray, np.ndarray]:
    equity = daily.cumsum()
    dd = equity - equity.cummax().clip(lower=0)
    return [str(d) for d in daily.index], equity.to_numpy(float), dd.to_numpy(float)


def render(result: engine.Result, title: str | None = None, card_text: str | None = None) -> str:
    """Tear sheet of one backtest result. card_text: the report card from research.card_text, shown verbatim."""
    m, daily, t = result.metrics(), result.daily, result.trades
    title = title or str(result.meta.get("strategy", "Backtest"))
    c = result.costs
    sub = (f"{result.instrument.symbol}, {daily.index[0]} to {daily.index[-1]}, {len(daily):,} sessions. Costs: {c.commission_per_side:g} per side, "
           f"{c.market_slip_ticks:g} tick(s) slippage on market fills, {c.stop_slip_ticks:g} on stops.")
    if result.instrument.symbol in ("SYNES", "SYNNQ"):
        sub = "Synthetic prices with no edge. This is not market data or a result of the strategy on a real market. " + sub
    params = {k: v for k, v in (result.meta.get("params") or {}).items() if v is not None}
    if params:
        sub += " Parameters: " + ", ".join(f"{str(k).replace('_', ' ')} {v}" for k, v in params.items()) + "."
    body = []
    if not m["trades"]:
        return _page(title, sub, ["<p>No trades.</p>"])
    body.append(_tiles([("Net P&L", f"{m['net']:,.0f}"), ("Sharpe (annual)", f"{m['sharpe']:.2f}"), ("Max drawdown", f"{m['max_drawdown']:,.0f}"),
                        ("Profit factor", f"{m['profit_factor']:.2f}"),
                        ("Trades", f"{m['trades']:,}"), ("Win rate", f"{m['win_rate']:.0%}"), ("Average trade", f"{m['avg_trade']:,.2f}"), ("Worst day", f"{m['worst_day']:,.0f}")]))
    body += _performance(daily)
    hour = pd.to_datetime(t["entry_ts"], utc=True).dt.tz_convert("America/New_York").dt.hour
    by_hour = t.groupby(hour)["net"].agg(["sum", "size"])
    hours = "<h2>Net P&amp;L by entry hour, ET</h2>" + _bars([f"{h:02d}" for h in by_hour.index], by_hour["sum"], [f"{h:02d}:00 to {h:02d}:59: {v:,.0f} from {k:,} trades" for h, v, k in by_hour.itertuples()],
                                                             "Net profit and loss by hour of entry", show=len(by_hour) <= 8)
    costs = pd.DataFrame([{"": "Gross (before costs)", "amount": m["gross"], "per trade": m["gross"] / m["trades"]},
                          {"": "Slippage", "amount": -m["slippage"], "per trade": -m["slippage"] / m["trades"]},
                          {"": "Commission", "amount": -m["commission"], "per trade": -m["commission"] / m["trades"]},
                          {"": "Net", "amount": m["net"], "per trade": m["net"] / m["trades"]}])
    cost_table = "<h2>Costs</h2>" + _table(costs, {"per trade": "{:,.2f}"})
    by = t.groupby("reason").agg(trades=("net", "size"), net=("net", "sum"), average=("net", "mean"), win_rate=("net", lambda s: float((s > 0).mean()))).reset_index()
    by["trades"] = by["trades"].astype(str)
    body.append(_two(cost_table, "<h2>Exits</h2>" + _table(by.rename(columns={"reason": "", "win_rate": "win rate"}), {"average": "{:,.2f}", "win rate": "{:.0%}"})))
    side = t.assign(side=t["side"].map({1: "long", -1: "short"})).groupby("side").agg(trades=("net", "size"), net=("net", "sum"), average=("net", "mean")).reset_index()
    side["trades"] = side["trades"].astype(str)
    sides = "<h2>Long and short</h2>" + _table(side.rename(columns={"side": ""}), {"average": "{:,.2f}"})
    if len(t) > (daily != 0).sum():                           # with one trade a day this repeats the chart of daily P&L
        body += [_two("<h2>Distribution of trades</h2>" + _histogram(t["net"].to_numpy(float), "Number of trades by net profit and loss", "trades"), hours), sides]
    else:
        body.append(_two(hours, sides))
    if card_text:
        body.append("<h2>Report card</h2><pre>" + html.escape(card_text) + "</pre>")
    if result.open_at_end:
        body.append(f"<p class='note'>{result.open_at_end} trade(s) still open at the end of the data were dropped.</p>")
    return _page(title, sub, body)


def render_daily(daily: pd.Series, title: str = "Result", sub: str = "", trades: int | None = None) -> str:
    """Tear sheet from the net P&L per session alone, for a trade list made in another program (see portfolio.load_trades)."""
    daily = daily.astype(float)
    traded = daily[daily != 0]
    won, lost = float(traded[traded > 0].sum()), -float(traded[traded < 0].sum())
    span = f"{daily.index[0]} to {daily.index[-1]}, {len(daily):,} sessions." if len(daily) else ""
    if traded.empty:
        return _page(title, span, ["<p>No trades.</p>"])
    items = [("Net P&L", f"{daily.sum():,.0f}"), ("Sharpe (annual)", f"{stats.sharpe(daily) * np.sqrt(252):.2f}"), ("Max drawdown", f"{_portfolio.max_drawdown(daily):,.0f}"),
             ("Profit factor (days)", f"{won / lost:.2f}" if lost else "no losing days")]
    items += [("Trades", f"{trades:,}")] if trades else [("Days traded", f"{len(traded):,}")]
    items += [("Winning days", f"{(traded > 0).mean():.0%}"), ("Best day", f"{daily.max():,.0f}"), ("Worst day", f"{daily.min():,.0f}")]
    return _page(title, f"{span} {sub}".strip(), [_tiles(items)] + _performance(daily))


def render_portfolio(book: _portfolio.Portfolio, title: str = "Portfolio") -> str:
    """Tear sheet of a portfolio: the book's curve, each component's, and how they move together."""
    s, total = book.summary(), book.total
    dates = [str(d) for d in total.index]
    names = list(book.daily.columns)
    sub = f"{len(names)} components, {total.index[0]} to {total.index[-1]}, {len(total):,} sessions. Sizes: " + ", ".join(f"{n} x{book.sizes[n]:g}" for n in names)
    many = len(names) > 1
    body = [_tiles([("Net P&L", f"{s['net']:,.0f}"), ("Sharpe (annual)", f"{s['sharpe']:.2f}"), ("Max drawdown", f"{s['max_drawdown']:,.0f}"), ("Best day", f"{s['best_day']:,.0f}"), ("Worst day", f"{s['worst_day']:,.0f}"),
                    ("Losing days", f"{s['losing_days']:.0%}")]
                   + ([("Mean correlation", f"{s['mean_pairwise_correlation']:.2f}"), ("Drawdown reduction", f"{1 - 1 / s['drawdown_diversification']:.0%}" if s["drawdown_diversification"] > 0 else "-")] if many else []))]
    shared = _performance(total, "Portfolio ")
    body += shared[:2]
    shown = names[:8]
    legend = '<div class="legend">' + "".join(f'<span><i style="background:var(--s{k + 1})"></i>{html.escape(n)}</span>' for k, n in enumerate(shown)) + "</div>"
    lines = [(n, book.daily[n].cumsum().to_numpy(float), f"--s{k + 1}") for k, n in enumerate(shown)]
    more = f"<p class='note'>The first 8 of {len(names)} components are drawn; all are in the table below.</p>" if len(names) > 8 else ""
    body.append("<h2>Component equity</h2>" + legend + _chart(dates, lines, label="Cumulative net profit and loss of each component") + more)
    comp = book.components().rename(columns={"component": "", "max_drawdown": "max drawdown", "share_of_net": "share of net", "corr_to_rest": "corr. to rest",
                                             "net_on_worst_days": "net on book's worst 5% days", "book_sharpe_without": "book Sharpe without it"})
    body.append("<h2>Components</h2>" + _table(comp, {"size": "{:g}", "sharpe": "{:.2f}", "share of net": "{:.0%}", "corr. to rest": "{:.2f}", "book Sharpe without it": "{:.2f}"}))
    corr = book.correlation()
    corr.insert(0, "", corr.index)
    body.append("<h2>Correlation of daily P&amp;L</h2>" + _table(corr.reset_index(drop=True), {n: "{:.2f}" for n in names}))
    if many:
        body.append("<p class='note'>Drawdown reduction compares the drawdown of the portfolio to the sum of the drawdowns of its components.</p>")
    return _page(title, sub, body + shared[2:])
