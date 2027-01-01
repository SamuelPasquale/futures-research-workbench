"""Tear sheets: one page per strategy or portfolio, as a self-contained HTML file with a button that saves it as an image.

Every sheet is drawn from a plain dict (see `render_summary`), so results calculated in another program can use the same
design. `render`, `render_daily` and `render_portfolio` build that dict from a backtest, a daily P&L series and a portfolio.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import json
from functools import lru_cache
from importlib import resources

import numpy as np
import pandas as pd

from . import engine, portfolio as _portfolio, stats

BG, PANEL, SHADE, HOLD = "#121415", "#191c1e", "#1a1d1f", "#16303f"
LINE, FALL, LOSS = "#5aa9e6", "#ff6a3d", "#ff6a3d"
TEXT, SUB, GRID, ZERO = "#efe4cd", "#c2bba9", "#24292c", "#454c50"
HOLD_TEXT, GOOD, BAD = "#a9d3f2", "#5aa9e6", "#ff6a3d"
HEAD = "font-weight:500;font-stretch:125%;letter-spacing:-.02em"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

_CSS = """
body{margin:0;background:#121415}.ts{color-scheme:dark;color:#efe4cd;max-width:1200px;margin:0 auto;position:relative}
.ts svg{display:block;width:100%;height:auto;font-family:Archivo,"Helvetica Neue",Arial,sans-serif;font-kerning:normal}
.ts .narrow{display:none}@media screen and (max-width:700px){.ts .wide{display:none}.ts .narrow{display:block}}
.ts button,.ts summary{font:400 15px Archivo,"Helvetica Neue",Arial,sans-serif;color:#efe4cd;background:none;border:1px solid #454c50;border-radius:99px;padding:8px 17px;cursor:pointer}
.ts button:hover,.ts summary:hover{border-color:#efe4cd}.ts button{position:absolute;top:14px;right:16px}.ts button:focus-visible,.ts summary:focus-visible{outline:2px solid #ff6a3d;outline-offset:2px}
.ts details{padding:0 0 40px}.ts summary{display:block;width:max-content;margin:6px auto 0;list-style:none}.ts summary::-webkit-details-marker{display:none}
.ts .tip{position:absolute;pointer-events:none;display:none;background:#efe4cd;color:#121415;border-radius:6px;padding:7px 10px;font:13px/1.45 Archivo,"Helvetica Neue",Arial,sans-serif;white-space:nowrap}
.ts h2{font-weight:500;font-stretch:125%;font-size:21px;font-family:Archivo,"Helvetica Neue",Arial,sans-serif;margin:0 5% 12px}
.ts pre{color:#efe4cd;background:#191c1e;border-radius:8px;padding:16px;margin:0 5% 24px;overflow-x:auto;font-size:13px;line-height:1.5}
@media screen and (max-width:700px){.ts button{top:10px;right:12px;padding:5px 11px;font-size:13px}}
@media print{*{-webkit-print-color-adjust:exact;print-color-adjust:exact}.ts button,.ts details:not([open]),.ts summary{display:none}}
"""

_JS = """
(function(){
var root=document.querySelector('.ts'),data=JSON.parse(document.getElementById('curve').textContent),tip=root.querySelector('.tip');
function usd(v){return (v<0?'-$':'$')+Math.abs(Math.round(v)).toLocaleString('en-US');}
root.querySelectorAll('.plot').forEach(function(p){
  var svg=p.ownerSVGElement,hair=svg.querySelector('.hair'),x0=+p.dataset.x0,x1=+p.dataset.x1,n=data.x.length;
  p.addEventListener('pointermove',function(e){
    var r=svg.getBoundingClientRect(),w=svg.viewBox.baseVal.width,x=(e.clientX-r.left)/r.width*w,t=data.x[0]+(x-x0)/(x1-x0)*(data.x[n-1]-data.x[0]),a=0,b=n-1;
    while(b-a>1){var m=(a+b)>>1;if(data.x[m]<t)a=m;else b=m;}
    var i=Math.abs(data.x[a]-t)<Math.abs(data.x[b]-t)?a:b,px=x0+(data.x[i]-data.x[0])/Math.max(1,data.x[n-1]-data.x[0])*(x1-x0);
    hair.setAttribute('x1',px);hair.setAttribute('x2',px);hair.setAttribute('visibility','visible');
    tip.textContent='';[new Date(data.x[i]*864e5).toISOString().slice(0,10),'Net '+usd(data.e[i]),'Drawdown '+usd(data.d[i])].forEach(function(s,k){var d=document.createElement('div');if(!k)d.style.fontWeight=700;d.textContent=s;tip.appendChild(d);});
    tip.style.display='block';var o=root.getBoundingClientRect(),left=r.left-o.left+px/w*r.width+14;if(left+tip.offsetWidth>o.width)left-=tip.offsetWidth+28;
    tip.style.left=left+'px';tip.style.top=(e.clientY-o.top-tip.offsetHeight-12)+'px';});
  p.addEventListener('pointerleave',function(){tip.style.display='none';hair.setAttribute('visibility','hidden');});
});
root.querySelector('button').addEventListener('click',function(){
  var svg=root.querySelector('.wide').cloneNode(true),box=svg.viewBox.baseVal,ns=svg.namespaceURI,st=document.createElementNS(ns,'style'),img=new Image();
  st.textContent=document.getElementById('fonts').textContent+'svg{font-family:Archivo,"Helvetica Neue",Arial,sans-serif}';svg.insertBefore(st,svg.firstChild);
  svg.setAttribute('xmlns',ns);svg.setAttribute('width',box.width*2);svg.setAttribute('height',box.height*2);
  img.onload=function(){var c=document.createElement('canvas');c.width=box.width*2;c.height=box.height*2;var g=c.getContext('2d');
    setTimeout(function(){g.drawImage(img,0,0);c.toBlob(function(b){var a=document.createElement('a'),u=URL.createObjectURL(b);a.href=u;a.download=document.title.replace(/[^A-Za-z0-9 ._-]/g,'').trim().replace(/ +/g,'_')+'.png';document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(u);},4000);},'image/png');},60);};
  img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(svg));
});
})();
"""


# ----------------------------------------------------------------------------------------------- numbers and text
def money(v, cents: bool = False) -> str:
    if v is None or not np.isfinite(v):
        return "n/a"
    text = f"${abs(v):,.2f}" if cents else f"${abs(v):,.0f}"
    return ("-" if v < 0 and text.strip("$0.,") else "") + text


def _short(v: float) -> str:
    a = abs(v)
    text = f"{a / 1e6:.2f}M" if a >= 999_950 else f"{a / 1e3:.1f}k" if a >= 1000 else f"{a:.0f}"
    return ("-" if v < 0 and text != "0" else "") + text


def _pretty(name: str) -> str:
    text = str(name).replace("_", " ").strip()
    return text[:1].upper() + text[1:]


@lru_cache(maxsize=1)
def _assets() -> tuple[dict, str]:
    folder = resources.files("futures_workbench").joinpath("assets")
    font = base64.b64encode(resources.files("futures_workbench").joinpath("ui", "static", "archivo.woff2").read_bytes()).decode()
    faces = f'@font-face{{font-family:Archivo;src:url(data:font/woff2;base64,{font}) format("woff2");font-weight:400 600;font-stretch:100% 125%}}'
    return json.loads(folder.joinpath("archivo-widths.json").read_text(encoding="utf-8")), faces


def _width(text: str, size: float, bold: bool = False) -> float:
    """Width of a line of text in the sheet's font."""
    table = _assets()[0]["head" if bold else "text"]
    return sum(table[ord(c) - 32] if 32 <= ord(c) < 127 else 620 for c in text) * size / 1000


def _fit(text: str, size: float, room: float, bold: bool = False) -> str:
    if _width(text, size, bold) <= room:
        return text
    while text and _width(text + "\u2026", size, bold) > room:
        text = text[:-1]
    return text.rstrip() + "\u2026"


def _wrap(text: str, size: float, room: float, bold: bool = False) -> list[str]:
    lines = []
    for paragraph in str(text).split("\n"):
        line = ""
        for word in paragraph.split():
            if line and _width(f"{line} {word}", size, bold) > room:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        lines.append(_fit(line, size, room, bold))
    return lines


def _nice_ticks(lo: float, hi: float, n: int = 4) -> list[float]:
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / n
    mag = 10 ** np.floor(np.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    first = np.ceil(lo / step) * step
    return [float(first + k * step) + 0.0 for k in range(int((hi - first) / step + 1e-9) + 1)]


def _thin(values: np.ndarray, points: int) -> np.ndarray:
    """Positions that keep the shape of a long line: the ends of each stretch, and its highest and lowest point."""
    n = len(values)
    if n <= points:
        return np.arange(n)
    keep = {0, n - 1}
    for block in np.array_split(np.arange(n), points // 3):
        keep.update((int(block[0]), int(block[np.argmax(values[block])]), int(block[np.argmin(values[block])])))
    return np.array(sorted(keep))


def _days(dates) -> np.ndarray:
    return np.array([(pd.Timestamp(d) - pd.Timestamp("1970-01-01")).days for d in dates], dtype=int)


# ------------------------------------------------------------------------------------------------------- drawing
class _Sheet:
    """A dark page drawn from top to bottom as one SVG. `y` is the position of the next element."""

    def __init__(self, narrow: bool = False):
        self.narrow, self.w = narrow, 640 if narrow else 1200
        self.left, self.right = (74, 622) if narrow else (138, 1144)
        self.size = 17.5 if narrow else 20.8                  # axis labels and tables
        self.y, self.parts = (92.0 if narrow else 70.0), []

    def text(self, x, y, text, size, colour=TEXT, anchor="start", bold=False, extra=""):
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size:g}" fill="{colour}"{"" if anchor == "start" else f" text-anchor={chr(34)}{anchor}{chr(34)}"}'
                          f'{" style=" + chr(34) + HEAD + chr(34) if bold else ""}{extra}>{html.escape(str(text))}</text>')

    def rect(self, x, y, w, h, fill, extra="", inside=""):
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{max(h, 0):.1f}" fill="{fill}"{extra}' + (f">{inside}</rect>" if inside else "/>"))

    def rule(self, x1, y1, x2, y2, colour=GRID, width=1.0):
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{colour}" stroke-width="{width:g}"/>')

    def paragraph(self, text, size, colour=SUB, spacing=1.5, width=None):
        for line in _wrap(text, size, (width or self.right - self.margin)):
            self.text(self.margin, self.y + size, line, size, colour)
            self.y += size * spacing

    @property
    def margin(self):
        return 18 if self.narrow else 56

    def heading(self, text):
        size = 19 if self.narrow else 23
        for line in _wrap(text, size, self.right - self.margin, bold=True):
            self.text(self.margin, self.y + size, line, size, TEXT, bold=True)
            self.y += size * 1.25
        self.y += 20 - size * 0.25

    def _axis(self, top, height, lo, hi, ticks, fmt=lambda v: f"{v:,.0f}"):
        """Horizontal grid lines with their values."""
        def Y(v):
            return top + (hi - v) / (hi - lo) * height
        if self.narrow and max(_width(fmt(t), self.size) for t in ticks) > self.left - 12:
            fmt = _short
        for tick in ticks:
            if lo - 1e-9 <= tick <= hi + 1e-9:
                self.rule(self.left, Y(tick), self.right, Y(tick), GRID, 1.3)
                self.text(self.left - 7, Y(tick) + self.size * 0.36, fmt(tick), self.size, SUB, "end")
        return Y

    def _date_marks(self, x, X, y):
        first, last = (pd.Timestamp("1970-01-01") + pd.Timedelta(days=int(d)) for d in (x[0], x[-1]))
        epoch = pd.Timestamp("1970-01-01")
        marks = [(pd.Timestamp(year, 1, 1), str(year)) for year in range(first.year, last.year + 1)]
        marks = [(max(d, first), t) for d, t in marks if d >= first or (first - d).days <= 10]
        if len(marks) < 2:                                    # a short history: label the months
            marks = [(d, d.strftime("%b %Y")) for d in pd.date_range(first.normalize().replace(day=1), last, freq="MS") if d >= first or (first - d).days <= 5]
            marks = [(max(d, first), t) for d, t in marks]
        gap = max([_width(t, self.size) for _, t in marks] or [0]) + 22
        spots = [X((d - epoch).days) for d, _ in marks]
        every = next((k for k in range(1, len(marks) + 1) if len(marks) < 2 or min(b - a for a, b in zip(spots[::k], spots[k::k])) >= gap), 1) if len(marks) > 1 else 1
        for spot, (_, text) in list(zip(spots, marks))[::every]:
            half = _width(text, self.size) / 2
            self.text(min(max(spot, self.left + half - 20), self.right - half + 12), y, text, self.size, SUB, "middle")

    def curves(self, days, equity, drawdown, windows, ylabel):
        """The equity curve with its marked windows, and the drawdown below it on the same dates."""
        inner0, inner1 = self.left + (0 if self.narrow else 8), self.right
        span = max(1, days[-1] - days[0])

        def X(d):
            return inner0 + (d - days[0]) / span * (inner1 - inner0)
        # equity
        self.heading(ylabel)
        height, top = (330 if self.narrow else 440), self.y
        lo, hi = min(float(equity.min()), 0.0), max(float(equity.max()), 0.0)
        room = (hi - lo) or 1.0
        lo, hi = lo - room * 0.06, hi + room * 0.12
        for win in windows:
            a, b = (float(np.clip(_days([win[k]])[0], days[0], days[-1])) for k in ("start", "end"))
            if win.get("holdout") or win.get("shade", True):
                self.rect(X(a), top, X(b) - X(a), height, HOLD if win.get("holdout") else SHADE)
        Y = self._axis(top, height, lo, hi, _nice_ticks(lo + room * 0.06, hi - room * 0.12, 5 if not self.narrow else 4))
        self.rule(self.left, Y(0), self.right, Y(0), ZERO, 1.4)
        small, spots = self.size * 0.88, {}
        for win in windows:
            text, a, b = str(win.get("label", "")), X(max(_days([win["start"]])[0], days[0])), X(min(_days([win["end"]])[0], days[-1]))
            low, wide = bool(win.get("holdout")), _width(str(win.get("label", "")), small)
            x = min(a + 8, self.right - wide) if not low else b - wide - 2
            if text and x > spots.get(low, 0):
                self.text(x, Y(0) - 13 if low else top + 26, text, small, HOLD_TEXT if low else SUB)
                spots[low] = x + wide + 10
        keep = _thin(equity, 450 if self.narrow else 1000)
        points, name = " ".join(f"{X(days[i]):.1f},{Y(equity[i]):.1f}" for i in keep), "rise-narrow" if self.narrow else "rise"
        far = max(Y(lo) - Y(0), Y(0) - Y(hi), 1.0)            # the fill fades towards the zero line, above and below it
        stops = "".join(f'<stop offset="{at}" stop-color="{LINE}" stop-opacity="{o}"/>' for at, o in ((0, 0.3), (0.5, 0.02), (1, 0.3)))
        self.parts.append(f'<defs><linearGradient id="{name}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="{Y(0) - far:.1f}" y2="{Y(0) + far:.1f}">{stops}</linearGradient></defs>')
        self.parts.append(f'<polygon points="{X(days[0]):.1f},{Y(0):.1f} {points} {X(days[-1]):.1f},{Y(0):.1f}" fill="url(#{name})"/>')
        self.parts.append(f'<polyline points="{points}" fill="none" stroke="{LINE}" stroke-width="{2.4 if self.narrow else 3}" stroke-linejoin="round" stroke-linecap="round"/>')
        self._date_marks(days, X, top + height + self.size * 1.25)
        plot_top, self.y = top, top + height + self.size * 1.25 + 40
        # drawdown
        self.heading("Drawdown ($)")
        self.y += 8
        height, top = (130 if self.narrow else 160), self.y
        lo = min(float(drawdown.min()), 0.0) or -1.0
        Y = self._axis(top, height, lo * 1.05, 0.0, _nice_ticks(lo * 1.05, 0.0, 3))
        keep = _thin(drawdown, 450 if self.narrow else 1000)
        points = " ".join(f"{X(days[i]):.1f},{Y(drawdown[i]):.1f}" for i in keep)
        self.parts.append(f'<polygon points="{X(days[0]):.1f},{Y(0):.1f} {points} {X(days[-1]):.1f},{Y(0):.1f}" fill="{FALL}" fill-opacity="0.32"/>')
        self.parts.append(f'<polyline points="{points}" fill="none" stroke="{FALL}" stroke-width="{1.5 if self.narrow else 1.9}" stroke-linejoin="round"/>')
        self.rule(self.left, Y(0), self.right, Y(0), ZERO, 1.4)
        self._date_marks(days, X, top + height + self.size * 1.25)
        self.parts.append(f'<line class="hair" x1="0" x2="0" y1="{plot_top:.1f}" y2="{top + height:.1f}" stroke="{TEXT}" stroke-width="1.2" visibility="hidden"/>')
        self.rect(self.left, plot_top, self.right - self.left, top + height - plot_top, "transparent", f' class="plot" data-x0="{inner0}" data-x1="{inner1}"')
        self.y = top + height + self.size * 1.25 + 48

    def table(self, header, rows, marked=(), first=1.13):
        """Rows without boxes. marked: columns with a blue ground (the holdout)."""
        x0, x1 = (8, self.w - 8) if self.narrow else (42, 1158)
        rows, n = [[str(c) for c in r] for r in rows], len(header)
        size, pad = self.size, 10 if self.narrow else 14
        head = [_wrap(h, size, 130 if self.narrow else 210) or [""] for h in map(str, header)]
        need = [max([_width(t, size) for t in head[c]] + [_width(r[c], size) for r in rows]) + 2 * pad for c in range(n)]
        cap = (x1 - x0) * 0.42
        need[0] = min(need[0], cap)
        if sum(need) > x1 - x0:                               # too wide for the page: smaller text
            shrink = max(0.62, (x1 - x0 - 2 * pad * n) / (sum(need) - 2 * pad * n))
            size, need = size * shrink, [(v - 2 * pad) * shrink + 2 * pad for v in need]
            if sum(need) > x1 - x0:
                pad, need = pad * 0.6, [v - 0.8 * pad for v in need]
        spare = x1 - x0 - sum(need)
        even = (x1 - x0) / (n - 1 + first)
        cols = [even * first] + [even] * (n - 1) if all(v <= e for v, e in zip(need, [even * first] + [even] * (n - 1))) else [v + spare / n for v in need]
        edges, line = np.concatenate([[x0], x0 + np.cumsum(cols)]), 40 * (0.86 if self.narrow else 1)
        deep = max(len(h) for h in head)
        y = self.y
        heights = [line + (deep - 1) * size * 1.15] + [line] * len(rows)
        for c in marked:
            self.rect(edges[c] + 4, y, cols[c] - 4, sum(heights), HOLD, ' rx="8"')
        for r, h in enumerate(heights):
            if r:
                self.rule(x0 + pad, y, x1 - pad, y, GRID, 1.2)
            for c in range(n):
                right = c > 0
                for k, text in enumerate(head[c] if r == 0 else [rows[r - 1][c]]):
                    self.text(edges[c + 1] - pad if right else edges[c] + pad, y + line / 2 + size * 0.36 + k * size * 1.15, _fit(text, size, cols[c] - pad), round(size, 1), SUB if r == 0 or c == 0 else TEXT, "end" if right else "start")
            y += h
        self.y = y + 8

    def bars(self, labels, values, ylabel, show=True, height=None, colours=None):
        """Bars from zero: blue above, orange below, with the value on each."""
        values, height = [float(v) for v in values], height or (190 if self.narrow else 215)
        if ylabel:
            self.heading(ylabel)
        top = self.y
        span = max(max(values), -min(values), 1e-9)
        lo, hi = min(0.0, min(values)) - (span * 0.18 if min(values) < 0 or show else 0), max(0.0, max(values)) + span * (0.2 if show else 0.05)
        if min(values) >= 0:
            lo = 0.0
        Y = self._axis(top, height, lo, hi, _nice_ticks(lo, hi, 4))
        slot, small = (self.right - self.left) / len(values), self.size * 0.87
        if show:
            small = min(small, max(10.0, small * (slot - 4) / max(_width(_short(v), small) for v in values)))
        every = max(1, int(np.ceil((max(_width(str(t), self.size) for t in labels) + 10) / slot)))
        for i, (text, v) in enumerate(zip(labels, values)):
            x, tone = self.left + slot * (i + 0.5), (colours[i] if colours is not None else v)
            wide = slot * 0.62 if show else max(1.0, slot - 2)
            self.rect(x - wide / 2, min(Y(v), Y(0)), wide, abs(Y(v) - Y(0)), LINE if tone >= 0 else LOSS, ' rx="4"' if wide > 14 else "", inside=f"<title>{html.escape(str(text))}: {v:,.0f}</title>")
            if show:
                self.text(x, Y(v) + (small * 1.15 if v < 0 else -8), _short(v), round(small, 1), TEXT, "middle")
            if i % every == 0:
                self.text(x, top + height + self.size * 1.5, text, self.size, SUB, "middle")
        self.rule(self.left, Y(0), self.right, Y(0), ZERO, 1.4)
        self.y = top + height + self.size * 1.5 + 28

    def line(self, days, values, ylabel, digits=1):
        height, top = (170 if self.narrow else 200), self.y
        lo, hi = min(0.0, float(values.min())), max(0.0, float(values.max()))
        room = (hi - lo) or 1.0
        Y = self._axis(top, height, lo - room * 0.05, hi + room * 0.05, _nice_ticks(lo, hi, 4), lambda v: f"{v:.{digits}f}")

        def X(d):
            return self.left + (d - days[0]) / max(1, days[-1] - days[0]) * (self.right - self.left)
        self.rule(self.left, Y(0), self.right, Y(0), ZERO, 1.4)
        self.parts.append(f'<polyline points="{" ".join(f"{X(days[i]):.1f},{Y(values[i]):.1f}" for i in _thin(values, 400))}" fill="none" stroke="{LINE}" stroke-width="2.4" stroke-linejoin="round"/>')
        self._date_marks(days, X, top + height + self.size * 1.25)
        self.y = top + height + self.size * 1.25 + 34

    def tiles(self, items):
        """Headline figures in rounded boxes: (label, value, small print, tone)."""
        across, x0, x1 = (2, 18, self.w - 18) if self.narrow else (5, 56, 1144)
        gap, high = 14, 104 if self.narrow else 122
        wide = (x1 - x0 - gap * (across - 1)) / across
        for i, (label, value, under, tone) in enumerate(items):
            x, y = x0 + (i % across) * (wide + gap), self.y + (i // across) * (high + gap)
            self.rect(x, y, wide, high, PANEL, ' rx="8"')
            big = min(28.0, 28.0 * (wide - 28) / max(1, _width(value, 28, True)))
            self.text(x + 15, y + high * 0.27, label, 15, SUB)
            self.text(x + 15, y + high * 0.62, value, round(big, 1), {"good": GOOD, "bad": BAD}.get(tone, TEXT), bold=True)
            self.text(x + 15, y + high * 0.86, _fit(under, 12.5, wide - 24), 12.5, SUB)
        self.y += int(np.ceil(len(items) / across)) * (high + gap) + 26

    def months(self, nets: dict, stars=()):
        """Years by months, shaded by size: blue for a gain, orange for a loss, with the total of each year."""
        years = sorted({int(k[:4]) for k in nets})
        x0, x1 = (12, self.w - 12) if self.narrow else (52, 1146)
        first, big = (46, 11.5) if self.narrow else (66, 14.5)
        cell, high, top = (x1 - x0 - first) / 13, 30 if self.narrow else 36, max([abs(v) for v in nets.values()] + [1e-9])
        thousands = top >= 1000
        for c, label in enumerate(MONTHS + ["Year"]):
            self.text(x0 + first + (c + 0.5) * cell, self.y + 12, label, big, SUB, "middle")
        self.y += 24

        def cash(v):
            return f"{v / 1000 + 0.0:.1f}".replace("-0.0", "0.0") if thousands else f"{v:,.0f}"
        for year in years:
            self.text(x0 + 4, self.y + high * 0.64, f"{year}{'*' if year in stars else ''}", big + 1, TEXT)
            total = 0.0
            for m in range(1, 13):
                v = nets.get(f"{year}-{m:02d}")
                if v is None:
                    continue
                total += v
                x = x0 + first + (m - 1) * cell
                self.rect(x + 2, self.y + 2, cell - 4, high - 4, LINE if v >= 0 else FALL, f' rx="4" fill-opacity="{0.14 + 0.5 * min(1, abs(v) / top):.2f}"', f"<title>{MONTHS[m - 1]} {year}: {money(v)}</title>")
                text = cash(v)
                self.text(x + cell / 2, self.y + high * 0.64, text, round(min(big, big * (cell - 6) / max(1, _width(text, big))), 1), TEXT, "middle")
            text = cash(total)
            self.text(x0 + first + 12.5 * cell, self.y + high * 0.64, text, round(min(big + 0.5, big * (cell - 2) / max(1, _width(text, big, True))), 1), GOOD if total >= 0 else BAD, "middle", bold=True)
            self.y += high
        self.y += 26
        return thousands

    def done(self, label, kind=""):
        height = round(self.y)
        return (f'<svg class="{"narrow" if self.narrow else "wide"}{kind}" viewBox="0 0 {self.w} {height}" role="img" aria-label="{html.escape(label, quote=True)}">'
                f'<rect width="{self.w}" height="{height}" fill="{BG}"/>{"".join(self.parts)}</svg>')


PERIOD_ROWS = [("trades", "Trades", lambda v: f"{v:,.0f}"), ("days_traded", "Days traded", lambda v: f"{v:,.0f}"), ("net", "Net", money), ("net_per_year", "Net per year", money), ("sharpe", "Sharpe ratio", lambda v: f"{v:.2f}"),
               ("profit_factor", "Profit factor", lambda v: f"{v:.2f}"), ("win_rate", "Win rate", lambda v: f"{v:.0%}"), ("avg_trade", "Average trade", lambda v: money(v, True)),
               ("max_drawdown", "Max drawdown", lambda v: money(-abs(v))), ("worst_day", "Worst day", money)]


def _heading(p: _Sheet, s: dict) -> None:
    title = 30 if p.narrow else 42
    for line in _wrap(s["title"], title, p.w - p.margin - (24 if p.narrow else 48), True):
        p.text(p.margin, p.y + title * 0.78, line, title, TEXT, bold=True)
        p.y += title * 1.22
    p.y += 2
    if s.get("subtitle"):
        p.paragraph(s["subtitle"], 16 if p.narrow else 20, spacing=1.62)
    p.y += 24


def _draw_empty(s: dict, narrow: bool) -> str:
    p = _Sheet(narrow)
    _heading(p, s)
    p.heading("No trades")
    p.y += 40
    return p.done(f"Tear sheet of {s['title']}")


def _draw(s: dict, narrow: bool, days, equity, drawdown) -> str:
    p = _Sheet(narrow)
    _heading(p, s)
    if s.get("tiles"):
        if s.get("tiles_title"):
            p.heading(s["tiles_title"])
        p.tiles(s["tiles"])
    p.curves(days, equity, drawdown, s.get("windows") or [], s.get("ylabel", "Cumulative net ($)"))
    note = 14.5 if narrow else 17.2
    if s.get("periods"):
        cols = s["periods"]
        basis = " (days)" if s.get("basis") == "days" else ""
        rows = []
        for key, label, fmt in PERIOD_ROWS:
            values = [c.get(key) for c in cols]
            if all(v is None for v in values):
                continue
            name = (label + basis) if key in ("profit_factor", "win_rate") else "Average day traded" if key == "avg_trade" and basis else label
            rows.append([name] + ["n/a" if v is None or not np.isfinite(v) else fmt(v) for v in values])
        p.table([""] + [c["label"] for c in cols], rows, marked=[i + 1 for i, c in enumerate(cols) if c.get("holdout")])
        if s.get("cost_note"):
            p.y += 2
            p.paragraph(s["cost_note"], note)
        p.y += 44
    if s.get("members"):
        p.heading(s["members"].get("title", "Members"))
        p.table(s["members"]["columns"], s["members"]["rows"])
        p.y += 40
    if s.get("months") and s.get("show_months"):
        p.heading("Monthly net" + (" ($K)" if max(abs(v) for v in s["months"].values()) >= 1000 else " ($)"))
        p.months(s["months"], [int(y) for y in s.get("star_years", [])])
        p.y += 18
    if s.get("years"):
        stars = {str(y) for y in s.get("star_years", [])}
        p.bars([str(y["year"]) + ("*" if str(y["year"]) in stars else "") for y in s["years"]], [y["net"] for y in s["years"]], "Net by year ($)")
    if s.get("star_note"):
        p.paragraph("* " + s["star_note"], note)
    p.y += 26
    p.y -= 13 if narrow else 17
    p.paragraph(f"{s.get('source') or 'Futures Research Workbench'}, {s.get('date') or dt.date.today().isoformat()}. This is a backtest and not a forecast.", 13 if narrow else 17)
    p.y += 40
    return p.done(f"Tear sheet of {s['title']}")


def _draw_detail(s: dict, narrow: bool) -> str:
    p = _Sheet(narrow)
    p.y = 40.0
    if s.get("months") and not s.get("show_months"):
        p.heading("Monthly net" + (" ($K)" if max(abs(v) for v in s["months"].values()) >= 1000 else " ($)"))
        p.months(s["months"], [int(y) for y in s.get("star_years", [])])
    for block in s.get("details") or []:
        p.heading(block["title"])
        if "rows" in block:
            p.table(block["columns"], block["rows"])
            p.y += 34
        elif "dates" in block:
            p.line(_days(block["dates"]), np.asarray(block["values"], float), "")
        else:
            p.bars(block["labels"], block["values"], "", show=block.get("show", True), colours=block.get("tones"))
            p.y += 10
        if block.get("note"):
            p.y -= 22
            p.paragraph(block["note"], 14.5 if narrow else 16)
            p.y += 26
    return p.done(f"More detail on {s['title']}") if len(p.parts) else ""


def render_summary(summary: dict) -> str:
    """A tear sheet from figures that were already calculated, here or in another program. Sections without data are left out.

    title, subtitle    the name, and one to three lines on the rules, the market and the size
    curve              {"dates": [...], "equity": [...], "drawdown": [...]}: cumulative net after costs, at any spacing. The
                       drawdown is zero or negative, and is calculated from the equity when it is missing
    windows            [{"label", "start", "end", "holdout": bool, "shade": bool}]: parts of the curve to mark
    periods            [{"label", "holdout": bool, "trades", "net", "net_per_year", "sharpe", "profit_factor", "win_rate" (0 to 1),
                       "avg_trade", "max_drawdown", "worst_day"}]: the columns of the table
    years              [{"year", "net"}], and star_years with star_note for a year that needs an explanation
    months             {"2024-01": net, ...}; show_months puts the grid on the sheet instead of under "More detail"
    tiles              [(label, value, small print, "good" | "bad" | "")]: headline figures
    members            {"title", "columns", "rows"}: the strategies of a portfolio
    details            blocks for "More detail": {"title", "columns", "rows"} or {"title", "labels", "values", "show"} or
                       {"title", "dates", "values"}
    report             text shown as it is under "More detail"
    cost_note, ylabel, source, date
    """
    s = dict(summary)
    s["title"] = str(s.get("title") or "Result")
    dates = list((s.get("curve") or {}).get("dates") or [])
    if len(dates) < 1:
        return _page(s, "".join(_draw_empty(s, narrow) for narrow in (False, True)), None)
    days, equity = _days(dates), np.asarray(s["curve"]["equity"], float)
    given = s["curve"].get("drawdown")
    drawdown = np.asarray(given, float) if given is not None else equity - np.maximum.accumulate(np.maximum(equity, 0.0))
    if not len(days) == len(equity) == len(drawdown) or not np.isfinite(equity).all() or not np.isfinite(drawdown).all() or (np.diff(days) <= 0).any():
        raise ValueError("the curve needs one finite equity and drawdown value for each date, in order")
    keep = np.union1d(_thin(equity, 700), _thin(drawdown, 500))
    curve = {"x": [int(days[i]) for i in keep], "e": [round(float(equity[i])) for i in keep], "d": [round(float(drawdown[i])) for i in keep]}
    more = "".join(_draw_detail(s, n) for n in (False, True)) if s.get("details") or (s.get("months") and not s.get("show_months")) else ""
    if s.get("report"):
        more += f"<h2>Report card</h2><pre>{html.escape(str(s['report']))}</pre>"
    body = "".join(_draw(s, n, days, equity, drawdown) for n in (False, True)) + (f"<details><summary>More detail</summary>{more}</details>" if more else "")
    return _page(s, body, curve)


def _page(s: dict, body: str, curve: dict | None) -> str:
    tail = "" if curve is None else (f'<button type="button">Save PNG</button><div class="tip"></div></div><script type="application/json" id="curve">{json.dumps(curve, separators=(",", ":"))}</script><script>{_JS}</script>')
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(s["title"])}</title>'
            f'<style id="fonts">{_assets()[1]}</style><style>{_CSS}</style></head><body><div class="ts">{body}{tail or "</div>"}</body></html>')


# ------------------------------------------------------------------------------------- figures from daily P&L
def monthly_table(daily: pd.Series) -> pd.DataFrame:
    """Net P&L by year (rows) and month (columns), with a year total."""
    idx = pd.to_datetime(pd.Index(daily.index))
    m = daily.groupby([idx.year, idx.month]).sum().unstack(fill_value=np.nan)
    m = m.reindex(columns=range(1, 13))
    m.columns = MONTHS
    m["Year"] = m.sum(axis=1)
    m.insert(0, "", [str(y) for y in m.index])
    return m.reset_index(drop=True)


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


def period_stats(daily: pd.Series, trades: pd.Series | None = None) -> dict:
    """The rows of the period table. trades: net of each trade, for the count, profit factor and win rate; without it they are
    calculated from the days that traded."""
    daily = daily.astype(float)
    each = daily[daily != 0] if trades is None else trades.astype(float)
    won, lost = float(each[each > 0].sum()), -float(each[each < 0].sum())
    n = len(each)
    return {("days_traded" if trades is None else "trades"): n, "net": float(daily.sum()), "net_per_year": float(daily.mean() * 252) if len(daily) else 0.0, "sharpe": stats.sharpe(daily) * np.sqrt(252),
            "profit_factor": won / lost if lost > 0 else float("nan"), "win_rate": float((each > 0).mean()) if n else float("nan"), "avg_trade": float(each.mean()) if n else float("nan"),
            "max_drawdown": _portfolio.max_drawdown(daily), "worst_day": float(daily.min()) if len(daily) else 0.0}


def split_periods(first, last) -> list[dict]:
    """Columns when none are given: each year of a short history or the two halves of a long one, then the whole."""
    years, first, last = list(range(first.year, last.year + 1)), first, last

    def block(a, b):
        return {"label": str(a) if a == b else f"{a}-{b % 100:02d}", "start": max(first, dt.date(a, 1, 1)), "end": min(last, dt.date(b, 12, 31))}
    whole = {**block(years[0], years[-1]), "label": block(years[0], years[-1])["label"] if len(years) > 3 else "All"}
    if len(years) == 1:
        return [whole]
    parts = [block(y, y) for y in years] if len(years) <= 3 else [block(years[0], years[(len(years) - 1) // 2]), block(years[(len(years) - 1) // 2 + 1], years[-1])]
    return parts + [whole]


def _summary(daily: pd.Series, trades: pd.DataFrame | None, periods, shared: dict) -> dict:
    """The parts every sheet shares. periods: [{"label", "start", "end", "holdout"}]; trades needs exit_session and net."""
    daily = daily.astype(float)
    dates = [pd.Timestamp(d).date() for d in daily.index]
    at = pd.Index(dates)
    cols, windows = [], []
    for p in periods or split_periods(dates[0], dates[-1]):
        a, b = pd.Timestamp(p["start"]).date(), pd.Timestamp(p["end"]).date()
        part = daily[(at >= a) & (at <= b)]
        if not len(part):
            continue
        some = None if trades is None else trades.loc[(trades["exit_session"] >= a) & (trades["exit_session"] <= b), "net"]
        cols.append({"label": p["label"], "holdout": bool(p.get("holdout")), **period_stats(part, some)})
        if periods and (a > dates[0] or b < dates[-1]):
            windows.append({"label": p["label"], "start": str(a), "end": str(b), "holdout": bool(p.get("holdout")), "shade": a > dates[0]})
    equity = daily.cumsum().to_numpy(float)
    month = daily.groupby([f"{d:%Y-%m}" for d in dates]).sum()
    year = daily.groupby([d.year for d in dates]).sum()
    details = []
    worst = drawdown_table(daily)
    if len(worst):
        details.append({"title": "Largest drawdowns", "columns": ["Began", "Low", "Recovered", "Depth", "Sessions"], "rows": [[r.start, r.low, r.recovered, money(-r.depth), f"{r.sessions:,}"] for r in worst.itertuples()]})
    window = 126
    if len(daily) >= 2 * window:
        roll = daily.rolling(window)
        ratio = (roll.mean() / roll.std().where(lambda v: v > 1e-9) * np.sqrt(252)).iloc[window - 1:].fillna(0.0)
        details.append({"title": "Rolling Sharpe, 126 sessions", "dates": [str(d) for d in dates[window - 1:]], "values": ratio.to_numpy(float)})
    traded = daily[daily != 0].to_numpy(float)
    if len(traded):
        details.append({"title": "Number of days by net ($)", **_histogram(traded)})
    day = np.array([d.weekday() for d in dates])
    used = [k for k in range(7) if (day == k).any()]
    details.append({"title": "Net by weekday ($)", "labels": [["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][k] for k in used], "values": [float(daily.to_numpy()[day == k].sum()) for k in used]})
    return {"curve": {"dates": dates, "equity": equity}, "windows": windows, "periods": cols, "years": [{"year": int(y), "net": float(v)} for y, v in year.items()],
            "months": {k: float(v) for k, v in month.items()}, "details": details, **shared}


def _histogram(values: np.ndarray) -> dict:
    """About 25 equal bins with an edge at zero. The outer bins hold everything beyond the 1st and 99th percentile."""
    lo, hi = (float(x) for x in np.percentile(values, [1, 99]))
    lo, hi = min(lo, 0.0), max(hi, 0.0)
    step = _nice_ticks(lo, hi, 25)
    width = step[1] - step[0] if len(step) > 1 else 1.0
    edges = np.arange(np.floor(lo / width), np.ceil(hi / width) + 1) * width
    if len(edges) < 2:
        edges = np.array([0.0, width])
    counts = np.histogram(np.clip(values, edges[0], edges[-1]), edges)[0]
    return {"labels": [_short(a) if width >= 1 else f"{a:.2g}" for a in edges[:-1]], "values": [int(c) for c in counts], "tones": [float(a) for a in edges[:-1]], "show": False}


# --------------------------------------------------------------------------------------------- the three sheets
def render(result: engine.Result, title: str | None = None, card_text: str | None = None, periods: list[dict] | None = None, subtitle: str | None = None) -> str:
    """Tear sheet of one backtest. periods: [{"label", "start", "end", "holdout"}] for the table and the marked parts of the
    curve. card_text: the report card from research.card_text, shown as it is under "More detail"."""
    m, daily, t, c, symbol = result.metrics(), result.daily, result.trades, result.costs, result.instrument.symbol
    market = {"SYNES": "S&P 500 sample", "SYNNQ": "Nasdaq-100 sample"}.get(symbol, symbol)
    title = title or f"{result.meta.get('title') or _pretty(result.meta.get('strategy', 'Backtest'))}, {market}"
    if subtitle is None:
        params = {k: v for k, v in (result.meta.get("params") or {}).items() if v is not None}
        about, name = result.meta.get("about") or "", f"{result.meta.get('title')}: "
        if about.lower().startswith(name.lower()):             # the title above already says it
            about = about[len(name):][:1].upper() + about[len(name):][1:]
        subtitle = " ".join(x for x in (about, "Settings: " + ", ".join(f"{str(k).replace('_', ' ')} {v}" for k, v in params.items()) + "." if params else "") if x)
    if symbol in ("SYNES", "SYNNQ"):
        subtitle = "These prices were randomly generated to demonstrate the software. They are not market data, and this is not a result of the strategy in a real market. " + subtitle
    if not m["trades"]:
        return render_summary({"title": title, "subtitle": subtitle.strip()})
    s = _summary(daily, t, periods, {
        "title": title, "subtitle": subtitle.strip(), "ylabel": f"Cumulative net, {market} ($)",
        "cost_note": f"${c.commission_per_side:,.2f} per side, slippage in ticks: market fills {c.market_slip_ticks:g}, stop fills {c.stop_slip_ticks:g}, target fills none. Sharpe: daily x sqrt(252)."})
    n = m["trades"]
    s["details"].append({"title": "Costs", "columns": ["", "Total", "Per trade"], "rows": [[k, money(v), money(v / n, True)] for k, v in (("Gross", m["gross"]), ("Slippage", -m["slippage"]), ("Commission", -m["commission"]), ("Net", m["net"]))]})

    def split(key, first):
        rows = [[str(k), f"{len(g):,}", money(g.sum()), money(g.mean(), True), f"{(g > 0).mean():.0%}"] for k, g in t.groupby(key)["net"]]
        return {"title": first, "columns": ["", "Trades", "Net", "Average", "Win rate"], "rows": rows}
    s["details"] += [split(t["reason"].rename("k"), "Exits"), split(t["side"].map({1: "Long", -1: "Short"}).rename("k"), "Long and short")]
    hour = pd.to_datetime(t["entry_ts"], utc=True).dt.tz_convert("America/New_York").dt.hour
    by = t.groupby(hour)["net"].sum()
    s["details"].append({"title": "Net by entry hour, ET ($)", "labels": [f"{h:02d}" for h in by.index], "values": [float(v) for v in by], "show": len(by) <= 12})
    if result.open_at_end:
        s["details"][-1]["note"] = f"{result.open_at_end} trade(s) still open at the end of the data were dropped."
    if card_text:
        s["report"] = card_text
    return render_summary(s)


def render_daily(daily: pd.Series, title: str = "Result", sub: str = "", trades: int | None = None, periods: list[dict] | None = None) -> str:
    """Tear sheet from the net P&L per session alone, for a trade list made in another program (see portfolio.load_trades)."""
    if not len(daily) or not (daily != 0).any():
        return render_summary({"title": title})
    count = f" {trades:,} trades." if trades else ""
    return render_summary(_summary(daily, None, periods, {"title": title, "subtitle": f"{daily.index[0]} to {daily.index[-1]}.{count} {sub}".strip(), "basis": "days",
                                                          "cost_note": "Calculated from the net of each day. Sharpe: daily x sqrt(252)."}))


def render_portfolio(book: _portfolio.Portfolio, title: str = "Portfolio", periods: list[dict] | None = None, note: str = "") -> str:
    """Tear sheet of a portfolio: headline figures, the portfolio's curve and periods, its strategies, and the monthly grid."""
    s, total, names = book.summary(), book.total.astype(float), list(book.daily.columns)
    if not (total != 0).any():
        return render_summary({"title": title})
    traded, year = total[total != 0], total.mean() * 252
    month = total.groupby([f"{pd.Timestamp(d):%Y-%m}" for d in total.index]).sum()
    worst = drawdown_table(total, 1)
    dd = s["max_drawdown"]
    good = lambda v: "good" if v > 0 else "bad"
    tiles = [("Net", money(s["net"]), f"{len(total):,} sessions", good(s["net"])), ("Net per year", money(year), f"mean {money(total.mean(), True)}/day", good(year)),
             ("Daily Sharpe", f"{s['sharpe']:.2f}", f"s.d. {money(total.std(ddof=1), True)}/day", good(s["sharpe"])),
             ("Max drawdown", money(-dd), f"{worst.start[0]} to {worst.low[0]}" if len(worst) else "", "bad"),
             ("Return / max DD", f"{year / dd:.1f}x" if dd > 0 else "n/a", "net per year / max DD", ""),
             ("Worst day", money(s["worst_day"]), str(total.idxmin()), "bad"), ("Best day", money(s["best_day"]), str(total.idxmax()), ""),
             ("Positive days", f"{(traded > 0).mean():.0%}", f"of {len(traded):,} days with trades", ""), ("Positive months", f"{(month > 0).mean():.0%}", f"of {len(month)} months", ""),
             ("Mean correlation", f"{s['mean_pairwise_correlation']:.2f}" if len(names) > 1 else "n/a", "between pairs, daily", "")]
    comp = book.components()
    members = {"title": "Strategies", "columns": ["Strategy", "Size", "Net", "Share", "Sharpe alone", "Max drawdown", "Corr to rest"],
               "rows": [[r.component, f"{r.size:g}", money(r.net), "n/a" if np.isnan(r.share_of_net) else f"{r.share_of_net:.0%}", f"{r.sharpe:.2f}", money(-r.max_drawdown), f"{r.corr_to_rest:.2f}"] for r in
                        comp.rename(columns={"size": "size_"}).assign(size=comp["size"]).itertuples()]}
    out = _summary(total, None, periods, {"title": title, "subtitle": f"{note} {', '.join(f'{n} x{book.sizes[n]:g}' for n in names)}.".strip(), "tiles": tiles, "tiles_title": f"{total.index[0]} to {total.index[-1]}", "basis": "days",
                                          "members": members, "show_months": True, "ylabel": "Cumulative net, portfolio ($)", "cost_note": "Sum of the daily nets of the strategies at their sizes. Sharpe: daily x sqrt(252)."})
    if len(names) > 1:
        corr = book.correlation()
        short = [n if len(n) <= 18 else n[:17] + "\u2026" for n in names]
        if len(names) <= 10:
            out["details"].insert(0, {"title": "Correlation of daily net", "columns": [""] + short, "rows": [[short[i]] + [f"{v:.2f}" for v in corr.iloc[i]] for i in range(len(names))]})
        out["details"].insert(0, {"title": "Effect of each strategy", "columns": ["Strategy", "Net on the portfolio's worst 5% of days", "Portfolio Sharpe without it"],
                                  "rows": [[r.component, money(r.net_on_worst_days), f"{r.book_sharpe_without:.2f}"] for r in comp.itertuples()]})
    return render_summary(out)
