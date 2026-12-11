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
.ts .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}
.ts .tile{background:var(--surface);border-radius:8px;padding:12px 14px}.ts .tile b{display:block;font-size:1.35rem;font-weight:600;font-variant-numeric:tabular-nums}.ts .tile span{color:var(--muted);font-size:.82rem}
.ts .card{background:var(--surface);border-radius:8px;padding:14px 14px 8px;position:relative}.ts svg{display:block;width:100%;height:auto}
.ts .axis{fill:var(--muted);font-size:11px}.ts .gridline{stroke:var(--grid);stroke-width:1}.ts .tip{position:absolute;pointer-events:none;background:var(--text);color:var(--surface);border-radius:6px;padding:6px 9px;font-size:12px;white-space:nowrap;display:none;font-variant-numeric:tabular-nums}
.ts table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:.86rem}.ts th,.ts td{text-align:right;padding:5px 8px;border-bottom:1px solid var(--grid)}
.ts th:first-child,.ts td:first-child{text-align:left}.ts th{color:var(--muted);font-weight:500}.ts .scroll{overflow-x:auto;background:var(--surface);border-radius:8px;padding:6px 8px}
.ts pre{background:var(--surface);border-radius:8px;padding:14px;overflow-x:auto;font-size:.82rem;margin:0}.ts .note{color:var(--muted);font-size:.82rem;margin-top:26px}
.ts .legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:.82rem;color:var(--muted);margin:0 0 6px}.ts .legend i{display:inline-block;width:14px;height:2px;vertical-align:middle;margin-right:6px}
.ts .neg{color:var(--muted)}
"""

_JS = """
document.querySelectorAll('.ts .card[data-chart]').forEach(function(card){
  var d=JSON.parse(card.dataset.chart),svg=card.querySelector('svg'),tip=card.querySelector('.tip'),hair=svg.querySelector('.hair');
  svg.addEventListener('pointermove',function(e){
    var r=svg.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*d.w,i=Math.round((x-d.l)/(d.w-d.l-d.r)*(d.x.length-1));
    i=Math.max(0,Math.min(d.x.length-1,i));var px=d.l+i/(Math.max(1,d.x.length-1))*(d.w-d.l-d.r);
    hair.setAttribute('x1',px);hair.setAttribute('x2',px);hair.style.display='';
    tip.textContent='';var b=document.createElement('b');b.textContent=d.x[i];tip.appendChild(b);
    d.series.forEach(function(s){var row=document.createElement('div');row.textContent=s.v[i].toLocaleString(undefined,{maximumFractionDigits:0})+'  '+s.name;tip.appendChild(row);});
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


def _chart(dates: list[str], series: list[tuple[str, np.ndarray, str]], height: int = 240, area: str | None = None, label: str = "") -> str:
    """Line chart as inline SVG. series: (name, values, css colour variable). area: fill variable for a single series."""
    w, l, r, t, b = 940, 52, 14, 10, 24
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
        parts.append(f'<line class="gridline" x1="{l}" x2="{w - r}" y1="{Y(tk):.1f}" y2="{Y(tk):.1f}"/><text class="axis" x="{l - 8}" y="{Y(tk) + 4:.1f}" text-anchor="end">{_short(tk)}</text>')
    years = [d[:4] for d in dates]
    marks = [i for i in range(n) if i == 0 or years[i] != years[i - 1]]
    if len(marks) < 3:                                        # short history: label months instead
        marks = [i for i in range(n) if i == 0 or dates[i][:7] != dates[i - 1][:7]]
        labels = [dates[i][:7] for i in marks]
    else:
        labels = [years[i] for i in marks]
    last_x = -1e9
    for i, text in zip(marks, labels):
        if X(i) - last_x < 56:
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
    payload = {"w": w, "l": l, "r": r, "x": dates, "series": [{"name": name, "v": [round(float(x), 2) for x in v]} for name, v, _ in series]}
    return f'<div class="card" data-chart="{html.escape(json.dumps(payload), quote=True)}">{"".join(parts)}<div class="tip"></div></div>'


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
           f"{c.market_slip_ticks:g} tick(s) slippage on market fills, {c.stop_slip_ticks:g} on stops. Parameters: {result.meta.get('params', {})}")
    dates, equity, dd = _curves(daily)
    body = []
    if not m["trades"]:
        return _page(title, sub, ["<p>No trades.</p>"])
    body.append(_tiles([("Net P&L", f"{m['net']:,.0f}"), ("Sharpe (annual)", f"{m['sharpe']:.2f}"), ("Max drawdown", f"{m['max_drawdown']:,.0f}"),
                        ("Trades", f"{m['trades']:,}"), ("Win rate", f"{m['win_rate']:.0%}"), ("Profit factor", f"{m['profit_factor']:.2f}")]))
    body.append("<h2>Equity, net of costs</h2>" + _chart(dates, [("net equity", equity, "--line")], area="--fill", label="Cumulative net profit and loss by session"))
    body.append("<h2>Drawdown</h2>" + _chart(dates, [("drawdown", dd, "--dd")], height=150, area="--ddfill", label="Drawdown from the equity peak by session"))
    body.append("<h2>Monthly net P&amp;L</h2>" + _table(monthly_table(daily)))
    costs = pd.DataFrame([{"": "Gross (before costs)", "amount": m["gross"], "per trade": m["gross"] / m["trades"]},
                          {"": "Slippage", "amount": -m["slippage"], "per trade": -m["slippage"] / m["trades"]},
                          {"": "Commission", "amount": -m["commission"], "per trade": -m["commission"] / m["trades"]},
                          {"": "Net", "amount": m["net"], "per trade": m["net"] / m["trades"]}])
    body.append("<h2>Where the money went</h2>" + _table(costs, {"per trade": "{:,.2f}"}))
    by = t.groupby("reason").agg(trades=("net", "size"), net=("net", "sum"), average=("net", "mean"), win_rate=("net", lambda s: float((s > 0).mean()))).reset_index()
    by["trades"] = by["trades"].astype(str)
    body.append("<h2>Exits</h2>" + _table(by.rename(columns={"reason": "", "win_rate": "win rate"}), {"average": "{:,.2f}", "win rate": "{:.0%}"}))
    side = t.assign(side=t["side"].map({1: "long", -1: "short"})).groupby("side").agg(trades=("net", "size"), net=("net", "sum"), average=("net", "mean")).reset_index()
    side["trades"] = side["trades"].astype(str)
    body.append("<h2>Long and short</h2>" + _table(side.rename(columns={"side": ""}), {"average": "{:,.2f}"}))
    if card_text:
        body.append("<h2>Report card</h2><pre>" + html.escape(card_text) + "</pre>")
    if result.open_at_end:
        body.append(f"<p class='note'>{result.open_at_end} trade(s) still open at the end of the data were dropped.</p>")
    return _page(title, sub, body)


def render_portfolio(book: _portfolio.Portfolio, title: str = "Portfolio") -> str:
    """Tear sheet of a portfolio: the book's curve, each component's, and how they move together."""
    s, total = book.summary(), book.total
    dates, equity, dd = _curves(total)
    names = list(book.daily.columns)
    sub = f"{len(names)} components, {total.index[0]} to {total.index[-1]}, {len(total):,} sessions. Sizes: " + ", ".join(f"{n} x{book.sizes[n]:g}" for n in names)
    body = [_tiles([("Net P&L", f"{s['net']:,.0f}"), ("Sharpe (annual)", f"{s['sharpe']:.2f}"), ("Max drawdown", f"{s['max_drawdown']:,.0f}"),
                    ("Worst day", f"{s['worst_day']:,.0f}"), ("Mean pairwise correlation", f"{s['mean_pairwise_correlation']:.2f}"),
                    ("Drawdown diversification", f"{s['drawdown_diversification']:.2f}x")])]
    body.append("<h2>Book equity, net of costs</h2>" + _chart(dates, [("book", equity, "--line")], area="--fill", label="Cumulative net profit and loss of the portfolio"))
    body.append("<h2>Book drawdown</h2>" + _chart(dates, [("drawdown", dd, "--dd")], height=150, area="--ddfill", label="Portfolio drawdown"))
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
    body.append("<h2>Monthly net P&amp;L</h2>" + _table(monthly_table(total)))
    return _page(title, sub, body)
