"""Browser UI: one page in front of the same engine, statistics and account simulator the command line uses.

`fwb ui` starts a small server on this machine only (127.0.0.1) and opens the page. Every backtest run from the page is
recorded in the trial ledger, exactly as `fwb sweep` records its variants, so clicking through parameters in a browser
cannot hide trials from the overfitting statistics.

`fwb demo` writes the same page as static files with a few precomputed runs on synthetic data, for hosting read-only.

The server uses only the standard library. It answers local requests, serves no files from disk except bar tables in
the data folder you name, and accepts JSON only.
"""
from __future__ import annotations

import dataclasses
import json
import math
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, account, data, engine, research, synth, tearsheet
from .strategies import examples

_SUFFIXES = (".csv", ".csv.gz", ".parquet")


def strategy_info() -> dict:
    """The example strategies and their parameters, for building the form."""
    out = {}
    for name, cls in examples.REGISTRY.items():
        params = [{"name": f.name, "default": f.default} for f in dataclasses.fields(cls) if f.name not in ("name", "tick")]
        out[name] = {"doc": (cls.__doc__ or "").strip().split("\n")[0], "params": params}
    return out


def _coerce(cls, raw: dict) -> dict:
    """Form values to the types of the strategy's own defaults. Unknown names are an error, not ignored."""
    defaults = {f.name: f.default for f in dataclasses.fields(cls) if f.name != "name"}
    out = {}
    for key, value in raw.items():
        if key not in defaults:
            raise ValueError(f"unknown parameter {key!r}")
        d = defaults[key]
        if value is None or value == "":
            continue
        out[key] = int(float(value)) if isinstance(d, int) and not isinstance(d, bool) else float(value) if isinstance(d, float) else str(value)
        if isinstance(d, int) and float(value) != out[key]:
            raise ValueError(f"{key} must be a whole number")
    return out


def _finite(d: dict) -> dict:
    """JSON has no NaN or infinity (a profit factor with no losing trade is infinite)."""
    return {k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in d.items()}


class Workbench:
    """What the page can ask for. One instance per server; runs are serialised because they share a ledger."""

    def __init__(self, data_dir: str, ledger_path: str, holdout_start: str | None = None, paths: int = 1000):
        self.data_dir, self.ledger_path, self.holdout_start, self.paths = data_dir, ledger_path, holdout_start, paths
        self._lock, self._bars = threading.Lock(), {}

    def datasets(self) -> list[str]:
        if not os.path.isdir(self.data_dir):
            return []
        return sorted(f for f in os.listdir(self.data_dir) if f.endswith(_SUFFIXES))

    def info(self) -> dict:
        return {"version": __version__, "mode": "local", "datasets": self.datasets(), "strategies": strategy_info(),
                "rules": {k: dataclasses.asdict(r) for k, r in account.EXAMPLES.items()},
                "defaults": {"commission": 2.0, "slip": 1.0, "sizes": "1,2,3,5", "months": 12},
                "holdout_start": self.holdout_start, "ledger": os.path.basename(self.ledger_path)}

    def _load(self, name: str):
        if name not in self.datasets():                      # a listed file name only: no paths from the page
            raise ValueError(f"no bar table named {name!r} in the data folder")
        path = os.path.join(self.data_dir, name)
        key = (name, os.path.getmtime(path))
        if key not in self._bars:
            self._bars = {key: data.load(path)}              # keep one table in memory
        return self._bars[key]

    def run(self, req: dict) -> dict:
        """One backtest, recorded as a trial, with its report card, tear sheet and (optionally) the account simulation."""
        return self._run(req)[0]

    def _run(self, req: dict):
        name = str(req.get("strategy", ""))
        if name not in examples.REGISTRY:
            raise ValueError(f"unknown strategy {name!r}")
        cls = examples.REGISTRY[name]
        strat = cls(**_coerce(cls, req.get("params") or {}))
        slip = float(req.get("slip", 1.0))
        costs = engine.CostModel(float(req.get("commission", 2.0)), slip, slip)
        with self._lock:
            bars = self._load(str(req.get("data", "")))
            study = research.Study(self.ledger_path, self.holdout_start, costs)
            result = study.run(strat, bars)
            card = research.card_text(study.report(result))
            out = {"strategy": name, "params": strat.params, "metrics": _finite(result.metrics()), "trial": int(result.meta["ledger_seq"]),
                   "tearsheet": tearsheet.render(result, card_text=card), "account": None}
            rules_name = req.get("rules")
            if rules_name and result.metrics()["trades"]:
                out["account"] = self.account(result, str(rules_name), req.get("rules_json"), str(req.get("sizes", "1,2,3,5")), int(req.get("months", 12)))
        return out, result

    def account(self, result, rules_name: str, rules_json, sizes: str, months: int) -> dict:
        rules = account.RuleSet.from_dict(rules_json) if rules_json else account.EXAMPLES.get(rules_name)
        if rules is None:
            raise ValueError(f"unknown rule set {rules_name!r}")
        size_list = [float(x) for x in sizes.split(",") if x.strip()][:12]
        if not size_list or not 1 <= months <= 60:
            raise ValueError("give at least one size, and 1 to 60 months")
        table = account.size_sweep(account.daily_extremes(result), rules, size_list, months=months, paths=self.paths)
        rows = json.loads(table.to_json(orient="records"))
        return {"rules": rules.name, "as_of": rules.as_of, "source": rules.source, "months": months, "paths": self.paths, "rows": rows}

    def ledger(self) -> dict:
        led = research.Ledger(self.ledger_path)
        entries = led.entries()
        counts = {}
        for e in entries:
            counts[e.get("family", "")] = counts.get(e.get("family", ""), 0) + (e["kind"] == "trial")
        recent = [{"seq": e["seq"], "kind": e["kind"], "family": e.get("family", ""), "params": e.get("params", {}), "net": e.get("net"),
                   "sharpe": e.get("sharpe_daily"), "trades": e.get("trades")} for e in entries[-50:]][::-1]
        return {"entries": len(entries), "intact": not led.verify(), "trials_by_family": counts, "recent": recent}


# ------------------------------------------------------------------------------------------------------- server
def _handler(bench: Workbench):
    class Handler(BaseHTTPRequestHandler):
        server_version = "futures-workbench"

        def _send(self, code: int, body: bytes, kind: str):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj):
            self._send(code, json.dumps(obj, default=str).encode(), "application/json")

        def _local(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")       # a page on another site cannot reach the server by a made-up name

        def do_GET(self):
            if not self._local():
                return self._json(403, {"error": "local requests only"})
            if self.path in ("/", "/index.html"):
                return self._send(200, page().encode(), "text/html; charset=utf-8")
            if self.path == "/api/info":
                return self._json(200, bench.info())
            if self.path == "/api/ledger":
                return self._json(200, bench.ledger())
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if not self._local() or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._json(403, {"error": "local JSON requests only"})
            if self.path != "/api/run":
                return self._json(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > 1_000_000:
                    raise ValueError("request too large")
                self._json(200, bench.run(json.loads(self.rfile.read(length) or b"{}")))
            except (ValueError, TypeError, KeyError) as e:
                self._json(400, {"error": str(e)})

        def log_message(self, *args):
            pass

    return Handler


def make_server(bench: Workbench, port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), _handler(bench))


def serve(data_dir: str, ledger_path: str, port: int = 8765, holdout_start: str | None = None, open_browser: bool = True) -> None:
    bench = Workbench(data_dir, ledger_path, holdout_start)
    server = make_server(bench, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"futures-workbench UI at {url}  (this machine only; Ctrl+C to stop)")
    print(f"data folder: {os.path.abspath(data_dir)} ({len(bench.datasets())} bar table(s)); ledger: {os.path.abspath(ledger_path)}")
    if open_browser:
        import webbrowser
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


# --------------------------------------------------------------------------------------------------------- demo
def build_demo(out_dir: str, start: str = "2022-01-03", end: str = "2023-12-29", seed: int = 7, paths: int = 500) -> list[str]:
    """Writes a read-only copy of the page with precomputed runs on SYNTHETIC data: each example strategy at its default
    parameters on SYNES and SYNNQ, with every built-in illustrative rule set. Returns the files written."""
    import tempfile
    os.makedirs(out_dir, exist_ok=True)
    written, runs = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for symbol in sorted(synth.SPECS):
            synth.write(synth.generate(symbol, start, end, seed), os.path.join(tmp, f"{symbol}_1m.csv.gz"))
        bench = Workbench(tmp, os.path.join(tmp, "ledger.jsonl"), paths=paths)
        info = bench.info()
        for dataset in info["datasets"]:
            for name in examples.REGISTRY:
                out, result = bench._run({"data": dataset, "strategy": name})
                sheet = f"{name}_{dataset.split('_')[0]}.html"
                with open(os.path.join(out_dir, sheet), "w", encoding="utf-8") as f:
                    f.write(out["tearsheet"])
                written.append(sheet)
                acct = {r: bench.account(result, r, None, "1,2,3,5", 12) for r in account.EXAMPLES} if out["metrics"]["trades"] else {}
                runs[f"{dataset}|{name}"] = {"strategy": name, "params": out["params"], "metrics": out["metrics"], "trial": out["trial"],
                                             "tearsheet_file": sheet, "accounts": acct}
        demo = {"info": {**info, "mode": "demo", "ledger": "demo"}, "runs": runs, "ledger": bench.ledger(),
                "note": f"SYNTHETIC data ({start} to {end}, seed {seed}) made by futures-workbench. Not market data. The data has no edge by construction."}
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page(demo))
    return ["index.html"] + written


# --------------------------------------------------------------------------------------------------------- page
def page(demo: dict | None = None) -> str:
    boot = "null" if demo is None else json.dumps(demo, default=str).replace("</", "<\\/")
    return _PAGE.replace("/*DEMO*/null", boot).replace("{{VERSION}}", __version__)


_PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>futures-workbench</title>
<style>
:root{color-scheme:light dark;--page:#f6f6f4;--surface:#fff;--text:#191919;--muted:#666;--grid:#e4e4e0;--accent:#257de0;--warn:#8a5a00;--warnbg:#fff4d6}
@media (prefers-color-scheme:dark){:root{--page:#101010;--surface:#191919;--text:#efefef;--muted:#9c9c9c;--grid:#303030;--accent:#338ced;--warn:#f2c14e;--warnbg:#2b2410}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px;padding:14px 18px;border-bottom:1px solid var(--grid)}
header h1{font-size:1.1rem;margin:0}header span{color:var(--muted);font-size:.85rem}
.banner{background:var(--warnbg);color:var(--warn);padding:8px 18px;font-size:.88rem}
main{display:grid;grid-template-columns:300px 1fr;gap:16px;padding:16px 18px;align-items:start}
@media (max-width:820px){main{grid-template-columns:1fr}}
form,.panel{background:var(--surface);border-radius:8px;padding:14px}
fieldset{border:0;padding:0;margin:0 0 14px}legend{font-size:.76rem;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);font-weight:600;padding:0;margin-bottom:6px}
label{display:grid;grid-template-columns:1fr 110px;align-items:center;gap:8px;font-size:.88rem;margin:5px 0}
label.wide{grid-template-columns:1fr}
input,select,button{font:inherit;color:inherit;background:var(--page);border:1px solid var(--grid);border-radius:6px;padding:5px 8px;width:100%;min-width:0}
input:disabled,select:disabled{opacity:.6}
button{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600;padding:8px;cursor:pointer}button:disabled{opacity:.6;cursor:default}
.hint{color:var(--muted);font-size:.8rem;margin:4px 0 0}
.tabs{display:flex;gap:4px;margin-bottom:10px}.tabs button{width:auto;background:transparent;color:var(--muted);border-color:transparent;font-weight:500;padding:6px 12px}
.tabs button[aria-selected=true]{background:var(--surface);color:var(--text);border-color:var(--grid)}
iframe{width:100%;height:78vh;border:0;border-radius:8px;background:var(--surface)}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:.86rem}th,td{text-align:right;padding:5px 8px;border-bottom:1px solid var(--grid)}
th:first-child,td:first-child{text-align:left}th{color:var(--muted);font-weight:500}.scroll{overflow-x:auto}
.status{color:var(--muted);font-size:.88rem;margin:0 0 10px;min-height:1.3em}.error{color:#c0392b}
.empty{color:var(--muted);padding:40px 10px;text-align:center}
section{min-width:0}.demo .fixed{display:none}
</style></head><body>
<header><h1>futures-workbench</h1><span id="mode"></span><span>v{{VERSION}}</span></header>
<div class="banner" id="banner" hidden></div>
<main>
<form id="form">
  <fieldset><legend>Data</legend>
    <label class="wide"><select id="data" aria-label="Bar table"></select></label>
    <p class="hint" id="datahint"></p></fieldset>
  <fieldset><legend>Strategy</legend>
    <label class="wide"><select id="strategy" aria-label="Strategy"></select></label>
    <p class="hint" id="stratdoc"></p><div id="params"></div></fieldset>
  <fieldset class="fixed"><legend>Costs</legend>
    <label>Commission per side<input id="commission" type="number" step="0.01" min="0"></label>
    <label>Slippage, ticks<input id="slip" type="number" step="0.25" min="0"></label></fieldset>
  <fieldset><legend>Prop account</legend>
    <label class="wide"><select id="rules" aria-label="Rule set"></select></label>
    <label class="fixed">Sizes<input id="sizes"></label>
    <label class="fixed">Months<input id="months" type="number" min="1" max="60"></label>
    <p class="hint">The built-in rule sets are illustrative examples, not the rules of any firm.</p></fieldset>
  <button id="go" type="submit">Run backtest</button>
  <p class="hint" id="ledgerhint"></p>
</form>
<section>
  <p class="status" id="status"></p>
  <div class="tabs" role="tablist">
    <button type="button" role="tab" data-tab="sheet" aria-selected="true">Tear sheet</button>
    <button type="button" role="tab" data-tab="acct" aria-selected="false">Prop account</button>
    <button type="button" role="tab" data-tab="ledger" aria-selected="false">Trial ledger</button>
  </div>
  <div id="sheet"><div class="panel empty" id="sheetempty">Choose a strategy and run a backtest.</div><iframe id="frame" title="Tear sheet" hidden></iframe></div>
  <div id="acct" class="panel" hidden><div class="empty">Run a backtest to see how it fares under the chosen rule set.</div></div>
  <div id="ledger" class="panel" hidden><div class="empty">No trials yet.</div></div>
</section>
</main>
<script>
(function(){
var DEMO=/*DEMO*/null, info=null, last=null, $=function(id){return document.getElementById(id)};
function el(tag,text,attrs){var e=document.createElement(tag);if(text!=null)e.textContent=text;for(var k in attrs||{})e.setAttribute(k,attrs[k]);return e}
function api(path,body){
  if(DEMO){
    if(path==='/api/info')return Promise.resolve(DEMO.info);
    if(path==='/api/ledger')return Promise.resolve(DEMO.ledger);
    var r=DEMO.runs[body.data+'|'+body.strategy];
    return r?Promise.resolve(Object.assign({},r,{account:r.accounts[body.rules]||null})):Promise.reject(new Error('not in the demo'));
  }
  return fetch(path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:undefined)
    .then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||r.statusText);return j})});
}
function fill(select,names){select.textContent='';names.forEach(function(n){select.appendChild(el('option',n,{value:n}))})}
function showParams(){
  var s=info.strategies[$('strategy').value],box=$('params');box.textContent='';$('stratdoc').textContent=s.doc;
  s.params.forEach(function(p){
    var lab=el('label',p.name.replace(/_/g,' ')),inp=el('input',null,{name:p.name,value:p.default==null?'':p.default});
    if(typeof p.default==='number'){inp.type='number';inp.step='any'}
    if(DEMO)inp.disabled=true;lab.appendChild(inp);box.appendChild(lab)});
}
function fmt(v,kind){if(v==null)return '-';if(kind==='pct')return Math.round(v*100)+'%';if(kind==='size')return String(v);return Math.round(v).toLocaleString()}
function showAccount(a){
  var box=$('acct');box.textContent='';
  if(!a){box.appendChild(el('div','No account simulation for this run.',{class:'empty'}));return}
  box.appendChild(el('p',a.rules+' (as of '+a.as_of+'; '+a.source+'). '+a.paths.toLocaleString()+' resampled paths of '+a.months+' months.',{class:'hint'}));
  var cols=[['size','Size','size'],['pass_rate','Pass rate','pct'],['median_days_to_pass','Days to pass'],['funded_loss_rate','Funded lost','pct'],['p_payout','P(payout)','pct'],
    ['median_days_to_first_payout','Days to 1st payout'],['cash_mean','Mean cash'],['cash_median','Median cash'],['cash_p10','10th pct cash'],['p_net_loss','P(net loss)','pct'],['mean_fees','Mean fees']];
  var wrap=el('div',null,{class:'scroll'}),t=el('table'),hr=el('tr');cols.forEach(function(c){hr.appendChild(el('th',c[1]))});t.appendChild(hr);
  a.rows.forEach(function(r){var tr=el('tr');cols.forEach(function(c){tr.appendChild(el('td',fmt(r[c[0]],c[2])))});t.appendChild(tr)});
  wrap.appendChild(t);box.appendChild(wrap);
  box.appendChild(el('p','Cash is payouts after the profit split, less every fee, over the horizon. Look for sizes where cash stays near its best while the chance of a net loss stays low. Mean cash can be positive for a strategy with no edge, because a cheap evaluation is a lottery ticket: a few lucky paths pay for the average. Read the median and the chance of a net loss.',{class:'hint'}));
}
function showLedger(){
  api('/api/ledger').then(function(l){
    var box=$('ledger');box.textContent='';
    if(!l.entries){box.appendChild(el('div','No trials yet.',{class:'empty'}));return}
    var fam=Object.keys(l.trials_by_family).map(function(k){return k+': '+l.trials_by_family[k]}).join(', ');
    box.appendChild(el('p',l.entries+' entries; hash chain '+(l.intact?'intact':'BROKEN')+'. Trials by family: '+fam+'.',{class:'hint'}));
    var wrap=el('div',null,{class:'scroll'}),t=el('table'),hr=el('tr');['Family','#','Kind','Trades','Net','Sharpe','Parameters'].forEach(function(h){hr.appendChild(el('th',h))});t.appendChild(hr);
    l.recent.forEach(function(e){var tr=el('tr');[e.family,e.seq,e.kind,e.trades==null?'-':e.trades.toLocaleString(),e.net==null?'-':Math.round(e.net).toLocaleString(),
      e.sharpe==null?'-':(e.sharpe*Math.sqrt(252)).toFixed(2),JSON.stringify(e.params)].forEach(function(v){tr.appendChild(el('td',String(v)))});t.appendChild(tr)});
    wrap.appendChild(t);box.appendChild(wrap);
  }).catch(function(){});
}
function tab(name){['sheet','acct','ledger'].forEach(function(n){$(n).hidden=n!==name});
  document.querySelectorAll('.tabs button').forEach(function(b){b.setAttribute('aria-selected',b.dataset.tab===name)});if(name==='ledger')showLedger()}
document.querySelectorAll('.tabs button').forEach(function(b){b.addEventListener('click',function(){tab(b.dataset.tab)})});
function run(ev){
  if(ev)ev.preventDefault();
  var params={};$('params').querySelectorAll('input').forEach(function(i){params[i.name]=i.value});
  var body={data:$('data').value,strategy:$('strategy').value,params:params,commission:$('commission').value,slip:$('slip').value,rules:$('rules').value,sizes:$('sizes').value,months:$('months').value};
  $('go').disabled=true;$('status').className='status';$('status').textContent='Running...';
  api('/api/run',body).then(function(r){
    last=r;var m=r.metrics;
    $('status').textContent=m.trades?('Trial '+r.trial+': '+m.trades.toLocaleString()+' trades, net '+Math.round(m.net).toLocaleString()+', Sharpe '+m.sharpe.toFixed(2)+'.'+(DEMO?'':' Recorded in the ledger.')):'Trial '+r.trial+': no trades.';
    var f=$('frame');if(r.tearsheet_file)f.src=r.tearsheet_file;else f.srcdoc=r.tearsheet;f.hidden=false;$('sheetempty').hidden=true;showAccount(r.account);
    if(!$('ledger').hidden)showLedger();
  }).catch(function(e){$('status').className='status error';$('status').textContent=e.message}).then(function(){$('go').disabled=false});
}
api('/api/info').then(function(i){
  info=i;$('mode').textContent=i.mode==='demo'?'read-only demo':'local';
  if(DEMO){document.body.className='demo';$('banner').hidden=false;$('banner').textContent='Demo. '+DEMO.note+' Parameters and costs are fixed here; install the package to change them and to use your own data.';
    ['commission','slip','sizes','months'].forEach(function(k){$(k).disabled=true});$('go').textContent='Show result'}
  fill($('data'),i.datasets);fill($('strategy'),Object.keys(i.strategies));fill($('rules'),Object.keys(i.rules));
  $('commission').value=i.defaults.commission;$('slip').value=i.defaults.slip;$('sizes').value=i.defaults.sizes;$('months').value=i.defaults.months;
  $('datahint').textContent=i.datasets.length?(i.holdout_start?'Sessions from '+i.holdout_start+' are sealed as a holdout and are not used here.':''):'No bar tables found. Make some with "fwb synth" or "fwb import", then reload.';
  $('ledgerhint').textContent=DEMO?'':'Every run is recorded in '+i.ledger+'. The report card judges each result against all trials of its strategy.';
  $('go').disabled=!i.datasets.length;showParams();
  $('strategy').addEventListener('change',showParams);$('form').addEventListener('submit',run);
  if(DEMO){['data','strategy','rules'].forEach(function(k){$(k).addEventListener('change',function(){run()})});run()}
}).catch(function(e){$('status').className='status error';$('status').textContent=e.message});
})();
</script></body></html>
"""
