import datetime as dt
import json
import re

import numpy as np
import pandas as pd
import pytest

from futures_workbench import portfolio, research, strategies, synth, tearsheet
from futures_workbench.strategies import examples


@pytest.fixture(scope="module")
def results():
    bars = synth.generate("SYNES", "2022-01-03", "2023-06-30")
    return {name: strategies.run(cls(), bars) for name, cls in examples.REGISTRY.items()}


def days(values, start="2024-01-01"):
    return pd.Series(values, index=[d.date() for d in pd.bdate_range(start, periods=len(values))], dtype=float)


def test_combine_and_sizes(results):
    book = portfolio.combine(results, {"orb": 2})
    assert list(book.daily.columns) == ["orb", "sma_cross", "donchian"] and book.sizes == {"orb": 2.0, "sma_cross": 1.0, "donchian": 1.0}
    assert book.daily["orb"].sum() == pytest.approx(2 * results["orb"].daily.sum())
    assert book.total.sum() == pytest.approx(2 * results["orb"].daily.sum() + results["sma_cross"].daily.sum() + results["donchian"].daily.sum())
    with pytest.raises(ValueError):
        portfolio.combine(results, {"nope": 1})
    with pytest.raises(ValueError):
        portfolio.combine({})
    mixed = portfolio.combine({"a": days([1, 2, 3]), "b": days([5, 5], start="2024-01-03")})
    assert list(mixed.total) == [1.0, 2.0, 8.0, 5.0]                      # different date ranges: missing days are zero


def test_hedging_components_are_recognised():
    rng = np.random.default_rng(0)
    a = days(rng.normal(50, 500, 500))
    twin, hedge = a * 0.9 + days(rng.normal(0, 50, 500)), -a * 0.7 + days(rng.normal(60, 100, 500))
    same = portfolio.combine({"a": a, "twin": twin})
    mixed = portfolio.combine({"a": a, "hedge": hedge})
    assert same.correlation().loc["a", "twin"] > 0.95 and mixed.correlation().loc["a", "hedge"] < -0.9
    assert same.summary()["drawdown_diversification"] == pytest.approx(1.0, abs=0.1)     # two copies: no help
    assert mixed.summary()["drawdown_diversification"] > 2.0
    assert mixed.summary()["max_drawdown"] < same.summary()["max_drawdown"]
    comp = mixed.components().set_index("component")
    assert comp.loc["hedge", "corr_to_rest"] < -0.9
    assert comp.loc["hedge", "net_on_worst_days"] > 0 > comp.loc["a", "net_on_worst_days"]   # it earns on the days the book hurts
    assert comp["share_of_net"].sum() == pytest.approx(1.0)
    assert portfolio.max_drawdown(days([100, -30, -50, 200, -10])) == 80.0
    assert np.isnan(portfolio.combine({"a": a}).summary()["mean_pairwise_correlation"])


def test_load_trades(tmp_path):
    nt = tmp_path / "nt.csv"
    nt.write_text('Trade number,Instrument,Market pos.,Entry time,Exit time,Profit\n'
                  '1,ES 03-24,Long,1/3/2024 9:35:00 AM,1/3/2024 10:10:00 AM,"$1,250.00"\n'
                  '2,ES 03-24,Short,1/3/2024 11:00:00 AM,1/3/2024 6:30:00 PM,($312.50)\n'
                  '3,ES 03-24,Long,1/4/2024 9:40:00 AM,1/4/2024 9:55:00 AM,$87.50\n')
    d = portfolio.load_trades(str(nt), tz="America/New_York")
    # the 18:30 ET exit belongs to the next day's session
    assert d.to_dict() == {dt.date(2024, 1, 3): 1250.0, dt.date(2024, 1, 4): -312.5 + 87.5}
    plain = tmp_path / "plain.csv"
    plain.write_text("exit_time,pnl\n2024-01-03T15:00:00Z,10\n2024-01-03T16:00:00Z,-4.5\n")
    assert portfolio.load_trades(str(plain)).to_dict() == {dt.date(2024, 1, 3): 5.5}
    bad = tmp_path / "bad.csv"
    bad.write_text("when,amount\n1,2\n")
    with pytest.raises(ValueError):
        portfolio.load_trades(str(bad))
    book = portfolio.combine({"mine": days([1, 2, 3], "2024-01-03"), "imported": d})
    assert book.total.loc[dt.date(2024, 1, 3)] == 1251.0


def test_monthly_table():
    d = days(np.ones(300), "2023-11-01")
    m = tearsheet.monthly_table(d)
    assert list(m.iloc[:, 0]) == ["2023", "2024"] and m["Nov"].iloc[0] == 22 and np.isnan(m["Jan"].iloc[0])
    assert m["Year"].sum() == 300


def test_yearly_and_drawdown_tables():
    d = pd.Series([5.0, -3, -4, 8, -1, 2, -6], index=pd.Index(pd.to_datetime(["2023-12-26", "2023-12-27", "2023-12-28", "2023-12-29", "2024-01-02", "2024-01-03", "2024-01-04"]).date))
    y = tearsheet.yearly_table(d)
    assert list(y["year"]) == ["2023", "2024"] and list(y["net"]) == [6, -5] and list(y["max_drawdown"]) == [7, 6] and y["winning_days"].iloc[0] == 0.5
    t = tearsheet.drawdown_table(d)
    assert t.values.tolist() == [["2023-12-27", "2023-12-28", "2023-12-29", 7, 2], ["2024-01-04", "2024-01-04", "not yet", 6, 1], ["2024-01-02", "2024-01-02", "2024-01-03", 1, 1]]
    assert t["depth"].iloc[0] == portfolio.max_drawdown(d) and tearsheet.drawdown_table(days(np.ones(5))).empty


def test_tear_sheet_from_daily_results_only():
    d = days(np.random.default_rng(1).normal(5, 100, 400))
    page = tearsheet.render_daily(d, "<b>Mine</b>", "From a trade list.", trades=321)
    assert "&lt;b&gt;Mine" in page and "<b>Mine" not in page and "321" in page and f"{d.sum():,.0f}" in page and page.count("<svg") >= 2
    assert "nan" not in re.sub(r"base64,[^)]*", "", page).lower() and "No trades" in tearsheet.render_daily(d * 0)
    for odd in (days([-5.0, -1]), days([0.0, 3]), days([1e-3, -1e-3, 0])):       # very short or one-sided histories
        assert "<svg" in tearsheet.render_daily(odd)


def test_tear_sheets_render(results, tmp_path):
    r = results["orb"]
    study = research.Study(str(tmp_path / "l.jsonl"))
    page = tearsheet.render(r, card_text=research.card_text(study.report(r, "orb")))
    assert page.startswith("<!DOCTYPE html>") and page.count("<svg") >= 4 and "Report card" in page and ">Costs<" in page and "Largest drawdowns" in page
    assert "Opening range breakout, S&amp;P 500 sample" in page and "These prices were randomly generated" in page and "Save PNG" in page
    assert "http://" not in page and "https://" not in page and "<script src" not in page       # self-contained
    assert f"{r.metrics()['net']:,.0f}" in page and "polyline" in page
    book = portfolio.combine(results, {"sma_cross": 2})
    page = tearsheet.render_portfolio(book, "Three examples")
    assert "Correlation of daily net" in page and "sma_cross x2" in page and "Positive months" in page
    empty = strategies.run(examples.OpeningRangeBreakout(min_range_ticks=10 ** 6), synth.generate("SYNES", "2023-01-02", "2023-01-06"))
    assert "No trades" in tearsheet.render(empty)
    hostile = tearsheet.render(r, title="<script>alert(1)</script>")
    assert "<script>alert(1)</script>" not in hostile


def test_tear_sheet_periods_match_the_data():
    d = days(np.random.default_rng(3).normal(20, 300, 1000), "2020-01-01")
    trades = pd.DataFrame({"exit_session": list(d.index), "net": d.to_numpy()})
    periods = [{"label": "Design", "start": "2020-01-01", "end": "2021-12-31"}, {"label": "Holdout", "start": "2022-01-01", "end": "2030-01-01", "holdout": True}]
    s = tearsheet._summary(d, trades, periods, {"title": "x"})
    late = d[[x.year >= 2022 for x in d.index]]
    hold = s["periods"][1]
    assert hold["net"] == pytest.approx(late.sum()) and hold["trades"] == len(late) and hold["max_drawdown"] == pytest.approx(portfolio.max_drawdown(late))
    assert hold["sharpe"] == pytest.approx(late.mean() / late.std(ddof=1) * 252 ** 0.5) and hold["net_per_year"] == pytest.approx(late.mean() * 252)
    assert [w["holdout"] for w in s["windows"]] == [False, True]
    assert sum(y["net"] for y in s["years"]) == pytest.approx(d.sum()) and sum(s["months"].values()) == pytest.approx(d.sum())
    assert [p["label"] for p in tearsheet.split_periods(dt.date(2023, 3, 1), dt.date(2024, 5, 1))] == ["2023", "2024", "All"]
    assert [p["label"] for p in tearsheet.split_periods(dt.date(2010, 1, 1), dt.date(2026, 5, 1))] == ["2010-18", "2019-26", "2010-26"]


def test_tear_sheet_from_a_summary():
    """Figures from another program, with only some of the sections."""
    s = json.loads(json.dumps({"title": "Weekly", "curve": {"dates": ["2024-01-05", "2024-01-12", "2024-01-19"], "equity": [100, -50, 220]}, "years": [{"year": 2024, "net": 220}],
                               "periods": [{"label": "All", "holdout": True, "trades": 3, "net": 220, "win_rate": None}]}))
    page = tearsheet.render_summary(s)
    assert ">$220<" in page and "Win rate" not in page and "More detail" not in page and '"d":[0,-150,0]' in page
    with pytest.raises(ValueError):
        tearsheet.render_summary({"title": "x", "curve": {"dates": ["2024-01-12", "2024-01-05"], "equity": [1, 2]}})


def test_cli_tearsheet_and_portfolio(tmp_path, capsys):
    from futures_workbench import cli, data
    path = str(tmp_path / "bars.csv.gz")
    data.save(synth.generate("SYNES", "2023-01-02", "2023-04-28"), path)
    for name in ("orb", "sma_cross"):
        assert cli.main(["backtest", "--data", path, "--strategy", name, "--trades", str(tmp_path / f"{name}.csv"), "--tearsheet", str(tmp_path / f"{name}.html")]) == 0
    assert (tmp_path / "orb.html").read_text().startswith("<!DOCTYPE html>")
    capsys.readouterr()
    assert cli.main(["portfolio", f"orb={tmp_path / 'orb.csv'}@2", f"sma={tmp_path / 'sma_cross.csv'}", "--out", str(tmp_path / "book.html"), "--title", "Two"]) == 0
    text = capsys.readouterr().out
    assert "2 components" in text and "mean pairwise correlation" in text
    net = 2 * pd.read_csv(tmp_path / "orb.csv")["net"].sum() + pd.read_csv(tmp_path / "sma_cross.csv")["net"].sum()
    assert f"{net:,.2f}" in text and "orb x2" in (tmp_path / "book.html").read_text()
    assert cli.main(["account", "--trades", str(tmp_path / "orb.csv"), "--rules", "LucidFlex 50K", "--sizes", "1,2", "--paths", "20", "--months", "3"]) == 0
    assert "mean fees" in capsys.readouterr().out
