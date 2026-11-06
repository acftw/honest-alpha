"""HTML report for the survivorship study.

A deliberately single (light) theme, like a printed research note: every
colour is set explicitly. Charts are inline SVG from matplotlib, and every
chart has a table of the same numbers.
"""

from __future__ import annotations

import html
import io
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .survivorship import StudyResult

matplotlib.rcParams["svg.hashsalt"] = "honest-alpha"
matplotlib.rcParams["svg.fonttype"] = "none"

PAPER, INK, INK2, INK3, GRID = "#fbfbfa", "#111418", "#4d535c", "#8b9099", "#e4e5e2"
SURV, PITG, PITN, CASH = "#eb6834", "#1baf7a", "#2a78d6", "#8b9099"
FONT = "IBM Plex Sans, -apple-system, Segoe UI, sans-serif"


def _ax(figsize):
    fig, ax = plt.subplots(figsize=figsize)
    ax.set_facecolor(PAPER)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    return fig, ax


def _svg(fig) -> str:
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight", facecolor=PAPER, metadata={"Date": None})
    plt.close(fig)
    s = buf.getvalue()
    return s[s.find("<svg"):]


def _pct(v, d=1):
    return "n/a" if v is None or not math.isfinite(v) else f"{v * 100:.{d}f}%"


def _num(v, d=2):
    return "n/a" if v is None or not math.isfinite(v) else f"{v:.{d}f}"


def _growth_chart(series: dict, title: str) -> str:
    fig, ax = _ax((9.2, 4.2))
    ax.grid(axis="x", visible=False)
    ends = []
    for label, (r, color, ls) in series.items():
        g = (1 + r).cumprod()
        ax.plot(g.index, g.values, color=color, linewidth=2, linestyle=ls, label=label)
        ends.append((g.iloc[-1], label, g.index[-1]))
    ax.set_yscale("log")
    ticks = [0.8, 1, 1.5, 2, 3, 4, 5, 6, 8]
    lo = min(e[0] for e in ends)
    ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([t for t in ticks if t >= min(lo, 1) * 0.8]))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"₹{v:g}"))
    ax.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    placed = []
    for v, label, x in sorted(ends):
        y = v
        for p in placed:
            if abs(math.log(y) - math.log(p)) < 0.11:
                y = p * math.exp(0.11)
        placed.append(y)
        ax.annotate(f"{label}  ₹{v:.2f}", (x, y), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=9, color=INK)
    ax.set_title(title, loc="left", fontsize=11, color=INK, pad=10)
    return _svg(fig)


def _dumbbell(t: pd.DataFrame, bh: float) -> str:
    t = t.sort_values("pit_net_cagr")
    fig, ax = _ax((9.2, 8.6))
    ax.grid(axis="y", visible=False)
    y = np.arange(len(t))
    for yi, (_, r) in zip(y, t.iterrows()):
        lo = min(r.pit_net_cagr, r.pit_gross_cagr, r.survivor_gross_cagr)
        hi = max(r.pit_net_cagr, r.pit_gross_cagr, r.survivor_gross_cagr)
        ax.plot([lo * 100, hi * 100], [yi, yi], color=GRID, linewidth=2, zorder=1)
    kw = {"s": 34, "zorder": 3, "edgecolors": PAPER, "linewidths": 1.5}
    ax.scatter(t.survivor_gross_cagr * 100, y, color=SURV, marker="o",
               label="Typical backtest: today's 50 stocks, no fees", **kw)
    ax.scatter(t.pit_gross_cagr * 100, y, color=PITG, marker="D",
               label="Stocks actually in the index, no fees", **kw)
    ax.scatter(t.pit_net_cagr * 100, y, color=PITN, marker="s",
               label="Stocks actually in the index, after fees (honest)", **kw)
    ax.axvline(bh * 100, color=INK, linewidth=1, linestyle=(0, (4, 3)))
    ax.annotate(f"Buy-and-hold, honest: {bh * 100:.1f}%", (bh * 100, len(t) - 0.4), xytext=(5, 0),
                textcoords="offset points", fontsize=8.5, color=INK, va="center")
    ax.set_yticks(y, t.index, fontsize=8.5, color=INK)
    ax.set_ylim(-0.8, len(t) + 0.2)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}%"))
    ax.set_title("Yearly return of each strategy setting, three ways", loc="left",
                 fontsize=11, color=INK, pad=10)
    ax.legend(loc="upper left", bbox_to_anchor=(-0.02, -0.05), ncol=1, frameon=False, fontsize=8.5,
              labelcolor=INK2, handletextpad=0.4, borderaxespad=0.2)
    return _svg(fig)


def _yearly_gap(yearly: pd.DataFrame) -> str:
    gap = (yearly["survivor"] - yearly["point_in_time"]) * 100
    fig, ax = _ax((9.2, 3.0))
    ax.grid(axis="x", visible=False)
    ax.bar([str(i) for i in gap.index], gap.values, color=SURV, width=0.62)
    for i, v in enumerate(gap.values):
        ax.annotate(f"{v:+.1f}", (i, v), xytext=(0, 3 if v >= 0 else -11), textcoords="offset points",
                    ha="center", fontsize=8.5, color=INK)
    ax.axhline(0, color=INK3, linewidth=1)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g} pts"))
    ax.set_title("How much the survivor shortcut overstated buy-and-hold, each calendar year",
                 loc="left", fontsize=11, color=INK, pad=10)
    return _svg(fig)


def _index_changes(ic: dict) -> str:
    ev = pd.DataFrame(ic["events"])
    fig, ax = _ax((9.2, 3.0))
    ax.grid(axis="y", visible=False)
    rng = np.random.default_rng(1)
    for k, (side, color, marker) in enumerate((("removed", SURV, "o"), ("added", PITN, "s"))):
        x = ev.loc[ev.side == side, "return_1y"].to_numpy() * 100
        ax.scatter(x, k + rng.uniform(-0.18, 0.18, len(x)), color=color, marker=marker, s=26,
                   edgecolors=PAPER, linewidths=1, zorder=3)
        med = np.median(x)
        ax.plot([med, med], [k - 0.32, k + 0.32], color=INK, linewidth=2, zorder=4)
        ax.annotate(f"median {med:+.0f}%", (med, k + 0.34), ha="center", fontsize=8.5, color=INK)
    ax.set_yticks([0, 1], ["Removed from index", "Added to index"], fontsize=9, color=INK)
    ax.set_ylim(-0.6, 1.75)
    ax.axvline(0, color=INK3, linewidth=1)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}%"))
    ax.set_title("Price return in the year after each index change (one dot per stock)",
                 loc="left", fontsize=11, color=INK, pad=10)
    return _svg(fig)


CSS = """
:root { color-scheme: light; --paper:#fbfbfa; --ink:#111418; --ink2:#4d535c; --line:#e4e5e2; --accent:#2a78d6; --warm:#eb6834;
  --display:"Archivo","Helvetica Neue",Arial,sans-serif; --body:"IBM Plex Sans",-apple-system,"Segoe UI",sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,Menlo,monospace; }
* { box-sizing:border-box; }
body { margin:0; background:var(--paper); color:var(--ink); font:15.5px/1.6 var(--body); }
.wrap { max-width:980px; margin:0 auto; padding-block:36px 72px;
  padding-left:max(16px, env(safe-area-inset-left, 0px)); padding-right:max(16px, env(safe-area-inset-right, 0px)); }
.eyebrow { font:500 12px/1.4 var(--mono); letter-spacing:.08em; text-transform:uppercase; color:var(--ink2); }
h1 { font:700 clamp(30px,4.6vw,44px)/1.08 var(--display); letter-spacing:-.015em; margin:10px 0 14px; text-wrap:balance; }
h2 { font:700 22px/1.25 var(--display); margin:48px 0 10px; text-wrap:balance; }
h3 { font:600 16px/1.3 var(--body); margin:24px 0 6px; }
p, li { max-width:70ch; }
.lede { font-size:18px; color:var(--ink2); margin:0; }
.stats { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:1px; background:var(--line);
  border:1px solid var(--line); margin:28px 0 8px; }
.stat { background:#fff; padding:16px; min-width:0; }
.stat .v { font:600 30px/1.1 var(--mono); font-variant-numeric:tabular-nums; }
.stat .v.warm { color:#b9481a; }
.stat .k { font-size:13px; color:var(--ink2); margin-top:6px; }
figure { margin:18px 0 6px; overflow-x:auto; }
figure svg { max-width:100%; height:auto; }
.note { font-size:13.5px; color:var(--ink2); }
.tablewrap { overflow-x:auto; margin:10px 0; }
table { border-collapse:collapse; width:100%; font-size:13.5px; font-variant-numeric:tabular-nums; }
th, td { padding:6px 10px; border-bottom:1px solid var(--line); text-align:right; white-space:nowrap; }
th:first-child, td:first-child { text-align:left; }
th { color:var(--ink2); font-weight:500; }
tr.bh td { font-weight:600; background:#f2f6fc; }
.verdict { border-left:3px solid var(--ink); padding:2px 0 2px 16px; margin:24px 0; }
.verdict li { margin:6px 0; }
code { font:13px var(--mono); background:#f0f1ef; padding:1px 5px; border-radius:3px; }
details { margin:12px 0; } summary { cursor:pointer; font-weight:600; }
@media (max-width:720px) { .stats { grid-template-columns:repeat(2, minmax(0,1fr)); } }
"""


def render_html(r: StudyResult, standalone: bool = True) -> str:
    e = html.escape
    b = r.benchmarks
    t = r.strategies
    bh = b["pit_buy_hold_net"]
    sv = b["survivor_buy_hold_gross"]
    pg = b["pit_buy_hold_gross"]
    w = r.walk_forward
    n = len(t)
    beat_cagr = int(t.beats_buy_hold_cagr.sum())
    beat_sharpe = int(t.beats_buy_hold_sharpe.sum())
    naive = t.loc[r.naive_choice]
    ic = r.index_changes
    g = b["groups"]
    cash = b["cash_cagr"]
    ov = b.get("nifty_index_overlap", {})
    d = r.dsr

    growth = _growth_chart({
        "Today's 50 stocks (survivor)": (r.curves["survivor_buy_hold"], SURV, "-"),
        "Stocks actually in the index": (r.curves["pit_buy_hold_gross"], PITN, "-"),
        "Cash at the RBI repo rate": (r.curves["cash"], CASH, (0, (4, 3))),
    }, "Growth of ₹1, buying every stock in equal amounts, no fees")
    wf_chart = _growth_chart({
        "Walk-forward: last 3 years' best strategy": (w_r := r.curves["walk_forward"], PITN, "-"),
        "Buy-and-hold, honest, after fees": (r.curves["pit_buy_hold_net"].loc[w_r.index], SURV, "-"),
        "Cash": (r.curves["cash"].loc[w_r.index], CASH, (0, (4, 3))),
    }, "Choosing a strategy each year using only the past, after fees")

    rows = "".join(
        f"<tr><td>{e(name)}</td><td>{e(x.family)}</td><td>{_pct(x.survivor_gross_cagr)}</td>"
        f"<td>{_pct(x.pit_gross_cagr)}</td><td>{_pct(x.pit_net_cagr)}</td>"
        f"<td>{_num(x.pit_net_sharpe)}</td><td>{_pct(x.pit_net_max_drawdown, 0)}</td>"
        f"<td>{_pct(x.exposure, 0)}</td><td>{_num(x.turnover_per_year, 1)}</td>"
        f"<td>{_pct(x.pit_net_cagr_no_cash_interest)}</td></tr>"
        for name, x in t.sort_values("pit_net_sharpe", ascending=False).iterrows()
    )
    rows += (f'<tr class="bh"><td>Buy and hold (benchmark)</td><td></td><td>{_pct(sv["cagr"])}</td>'
             f'<td>{_pct(pg["cagr"])}</td><td>{_pct(bh["cagr"])}</td><td>{_num(bh["sharpe"])}</td>'
             f'<td>{_pct(bh["max_drawdown"], 0)}</td><td>100%</td><td></td>'
             f'<td>{_pct(b["pit_buy_hold_net_no_cash_interest_cagr"])}</td></tr>')
    fam = "".join(
        f"<tr><td>{e(x.family)}</td><td>{e(name)}</td><td>{_pct(x.pit_net_cagr)}</td>"
        f"<td>{_num(x.pit_net_sharpe)}</td><td>{_pct(x.survivorship_inflation_cagr)}</td>"
        f"<td>{_pct(x.fee_drag_cagr)}</td></tr>"
        for name, x in r.families.iterrows()
    )
    folds = "".join(
        f"<tr><td>{f['test']}</td><td>{e(f['chosen'])}</td><td>{_num(f['train_sharpe'])}</td>"
        f"<td>{_num(f['test_sharpe'])}</td></tr>" for f in w["folds"]
    )
    yearly = "".join(
        f"<tr><td>{y}</td><td>{_pct(v.survivor)}</td><td>{_pct(v.point_in_time)}</td>"
        f"<td>{(v.survivor - v.point_in_time) * 100:+.1f} pts</td></tr>"
        for y, v in r.yearly.iterrows()
    )

    body = f"""<div class="wrap">
<div class="eyebrow">honest-alpha research note · NIFTY 50 · {r.period[0]} to {r.period[1]}</div>
<h1>Nifty 50 Survivorship Study</h1>
<p class="lede">Most Indian backtests test strategies on today's Nifty 50 stocks. That quietly
removes every company that fell out of the index and adds today's winners to years when nobody
knew they would win. This note rebuilds the index as it really was on every day since April 2016
and measures how much that shortcut, and fees, change the answer for {n} popular retail
strategy settings.</p>

<div class="stats">
  <div class="stat"><div class="v warm">+{b['survivorship_bias_cagr'] * 100:.1f} pts</div>
    <div class="k">a year of return that exists only because of survivorship ({_pct(sv['cagr'])} vs {_pct(pg['cagr'])})</div></div>
  <div class="stat"><div class="v">{beat_cagr} of {n}</div>
    <div class="k">strategy settings that beat simply holding the index stocks, after fees</div></div>
  <div class="stat"><div class="v">{_pct(naive.survivor_gross_cagr)} → {_pct(naive.pit_net_cagr)}</div>
    <div class="k">the best-looking setting in a typical backtest ({e(r.naive_choice)}), before and after the corrections</div></div>
  <div class="stat"><div class="v">{_pct(w['cagr'])}</div>
    <div class="k">a year from picking the best recent strategy each year, against {_pct(cash)} for cash and {_pct(w['buy_hold_same_period']['cagr'])} for buy-and-hold</div></div>
</div>
<p class="note">Price returns, excluding dividends, from {r.period[0]} to {r.period[1]}. Fees are NSE delivery
charges plus 5 bps slippage per side. Uninvested money earns the RBI repo rate; Sharpe ratios are measured on return above that rate.</p>

<div class="verdict"><ul>
<li><b>Survivorship bias is large.</b> Buying today's 50 stocks in equal amounts looks like
{_pct(sv['cagr'])} a year. The stocks that were really in the index made {_pct(pg['cagr'])}. The gap appears in
{int(((r.yearly.survivor - r.yearly.point_in_time) > 0).sum())} of {len(r.yearly)} calendar years.</li>
<li><b>It inflates trading strategies too</b>, by up to {_pct(t.survivorship_inflation_cagr.max())} a year
({e(t.survivorship_inflation_cagr.idxmax())}). Trend rules are hit hardest: they hold stocks while they rise,
and the survivor list is made of stocks that rose.</li>
<li><b>No setting beat holding the index on return.</b> After fees, the best made
{_pct(t.pit_net_cagr.max())} a year against {_pct(bh['cagr'])}. On risk-adjusted return {beat_sharpe} of {n} edged ahead,
but the best one has only a {_pct(d['dsr'], 0)} probability of real skill after {d['n_trials']} tries (95% needed).</li>
<li><b>Fees matter most for fast rules.</b> They cost up to {_pct(t.fee_drag_cagr.max())} a year
({e(t.fee_drag_cagr.idxmax())}, {t.loc[t.fee_drag_cagr.idxmax(), 'turnover_per_year']:.0f}× turnover a year).</li>
<li><b>Picking last period's winner did not help.</b> Choosing each year the setting with the best
previous 3 years made {_pct(w['cagr'])} a year from {w['period'][0][:4]} with a Sharpe ratio of {_num(w['sharpe'])}
above cash (95% interval {_num(w['sharpe_ci_95'][0])} to {_num(w['sharpe_ci_95'][1])}).</li>
</ul></div>

<h2>1. The survivor shortcut</h2>
<figure>{growth}</figure>
<p>Both lines hold every stock in equal amounts and rebalance daily; the only difference is
<i>which</i> stocks. The point-in-time line tracks the real NIFTY 50 closely (daily correlation
{_num(ov.get('pit_daily_corr', float('nan')))}, {_pct(ov.get('pit_cagr', float('nan')))} a year against the index's
{_pct(ov.get('index_cagr', float('nan')))} from {ov.get('period', ['', ''])[0]} to {ov.get('period', ['', ''])[1]};
the index weights by size, this portfolio weights equally). The survivor line is almost as correlated
({_num(ov.get('survivor_daily_corr', float('nan')))}), so the bias does not show up in correlation, only in returns.</p>
<figure>{_yearly_gap(r.yearly)}</figure>
<div class="tablewrap"><table><tr><th>Year</th><th>Survivor</th><th>Point-in-time</th><th>Overstatement</th></tr>{yearly}</table></div>

<h2>2. Every strategy, three ways</h2>
<figure>{_dumbbell(t, bh['cagr'])}</figure>
<p>Orange is what a typical backtest reports. Moving to the stocks that were actually in the index (green)
and then charging fees (blue) moves every trend-following rule to the left of simply holding the index.
Mean-reversion rules (RSI, Bollinger) are hurt less by survivorship: they are invested less of the time, and they buy
after falls rather than during rises.</p>
<div class="tablewrap"><table>
<tr><th>Strategy</th><th>Family</th><th>Typical backtest</th><th>Point-in-time</th><th>After fees</th>
<th>Sharpe</th><th>Worst fall</th><th>Invested</th><th>Turnover/yr</th><th>After fees, cash earns 0%</th></tr>
{rows}</table></div>
<p class="note">Returns are yearly (CAGR, over calendar time). "Invested" is the average share of capital in stocks; the rest earns the repo rate.
The last column shows the after-fee return if idle cash earned nothing.</p>

<h3>Best setting in each family (after fees)</h3>
<div class="tablewrap"><table><tr><th>Family</th><th>Best setting</th><th>Return</th><th>Sharpe</th>
<th>Survivorship inflation</th><th>Fee drag</th></tr>{fam}</table></div>

<h2>3. Luck, overfitting and choosing in advance</h2>
<p><b>Deflated Sharpe ratio.</b> The best after-fee setting, {e(d['selected'])}, has a Sharpe ratio of
{_num(d['selected_sharpe_annual'])} above cash. The best of {d['n_trials']} skill-free tries would reach about
{_num(d['sr_star_annual'])} by luck, so the probability of real skill is {_pct(d['dsr'], 0)}. Treating all {d['n_trials']}
settings as fully independent raises the luck bar to {_num(d['sr_star_if_independent_annual'])} and lowers the
probability to {_pct(d['dsr_if_independent'], 0)}.</p>
<p><b>Probability of backtest overfitting.</b> Across {r.pbo['n_combinations']} ways of splitting the history into
halves, the best setting in one half finished below the median in the other {_pct(r.pbo['pbo'], 0)} of the time.
The slope of second-half against first-half Sharpe was {_num(r.pbo['degradation_slope'])}: settings that
looked better earlier tended to do worse later.</p>
<figure>{wf_chart}</figure>
<div class="tablewrap"><table><tr><th>Year held</th><th>Chosen from the previous 3 years</th><th>Sharpe in those 3 years</th>
<th>Sharpe in the year held</th></tr>{folds}</table></div>

<h2>4. Where the bias comes from</h2>
<p>The survivor shortcut swaps one group of stocks for another. Measured with the same equal-weight portfolio, no fees:</p>
<div class="tablewrap"><table><tr><th>Group</th><th>Return a year</th><th>Stocks at a time (average)</th></tr>
<tr><td>Today's members, in years they were <i>not</i> in the index (only in the survivor test)</td><td>{_pct(g['future_members']['cagr'])}</td><td>{g['future_members']['avg_stocks']:.1f}</td></tr>
<tr><td>Stocks in the index at the time that have since left (only in the honest test)</td><td>{_pct(g['later_removed']['cagr'])}</td><td>{g['later_removed']['avg_stocks']:.1f}</td></tr>
<tr><td>Stocks in both</td><td>{_pct(g['both']['cagr'])}</td><td>{g['both']['avg_stocks']:.1f}</td></tr></table></div>
<p class="note">The first group is today's members before they joined, plus Grasim's ten months outside the
index in 2017–18 (the only current member that left and came back).</p>
<p>A stock usually joins the Nifty 50 because its price has already risen a lot: in the year before each change,
added stocks had risen a median of {_pct(ic['added']['prior_median'], 0)} ({_pct(ic['added']['prior_share_positive'], 0)} of them rose),
and removed stocks had fallen a median of {_pct(-ic['removed']['prior_median'], 0)} (only {_pct(ic['removed']['prior_share_positive'], 0)} rose).
A test on today's members collects the rises with hindsight and never sees the falls.</p>
<h3>After the change itself</h3>
<figure>{_index_changes(ic)}</figure>
<p>In the year after each change, removed stocks returned a median of {_pct(ic['removed']['median'])} (mean
{_pct(ic['removed']['mean'])}) and added stocks a median of {_pct(ic['added']['median'])} (mean {_pct(ic['added']['mean'])}),
across {ic['removed']['n']} removals and {ic['added']['n']} additions with a full year of data. The means are almost equal.
So most of the bias comes from what happens <i>before</i> a change, not after it.</p>

<h2>Method</h2>
<ul>
<li><b>Membership.</b> Today's 50 members, walked back through {len(pd.read_csv(Path(__file__).resolve().parents[2] / 'data' / 'nifty50_changes.csv'))} index changes since 2017, each with two independent sources
(<code>data/nifty50_changes.csv</code>). The rebuilt index has 50 stocks every day, except 51 between April 2016 and
September 2017, when Tata Motors and its DVR shares were both members, matching NSE's announcements. When a member
demerges a business, NSE briefly lists the new company in the index until it starts trading (Jio Financial Services was
in from 20 July to 6 September 2023); here that value stays in the parent stock through the demerger adjustment.</li>
<li><b>Prices.</b> NSE end-of-day data from the public eod2_data repository, adjusted for splits and bonuses. Stocks that
were later delisted or renamed (HDFC Ltd, Tata Motors, LTIMindtree and others) were recovered from that repository's
git history and pinned to exact commits (<code>scripts/build_nifty50_panel.py</code>). Seven demergers and rights issues
were adjusted from the exchange's price-discovery prices (<code>data/corporate_actions.csv</code>).</li>
<li><b>Portfolio.</b> Capital is split into one equal slot per index member. A slot holds its stock when the signal is on,
and cash otherwise. Signals use only past prices (checked with a truncation test on every setting) and are traded at the next close.</li>
<li><b>Costs.</b> STT, stamp duty, NSE and SEBI fees, GST and DP charges on a ₹10 lakh account, plus 5 bps slippage per side,
on every entry, exit and index change.</li>
</ul>

<h2>Limitations</h2>
<ul>
<li>Price returns exclude dividends. Buy-and-hold collects every dividend while the strategies hold stocks only part of the
time, so including dividends would widen the gap against the strategies.</li>
<li>Daily rebalancing back to equal slots is not charged; a real fund would trade slightly more.</li>
<li>Index changes come from Wikipedia's table and news reports, not NSE's own files, which were not reachable. Every
change has two sources and the reconstruction passes the 50-stock check on every day.</li>
<li>Small rights issues and all dividends are not adjusted. Three sessions are missing in the source (11 May 2022 and the
2019 and 2020 Diwali muhurat sessions); their price moves are counted on the next trading day for every stock.</li>
<li>One market (NIFTY 50), one decade, long-only, daily data. Intraday strategies are not covered.</li>
</ul>
<p class="note">Generated by <code>honest-alpha survivorship</code>. Every number on this page is recomputed from the data files by that command.</p>
</div>"""

    head = ('<title>Nifty 50 Survivorship Study</title>\n'
            '<meta name="claude:viewport-fit-sides" content="cover">\n'
            '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@700&family='
            'IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500;600&display=swap">\n'
            f"<style>{CSS}</style>")
    if not standalone:
        return head + "\n" + body
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            + head + "\n</head>\n<body>\n" + body + "\n</body>\n</html>\n")


def write_study(r: StudyResult, html_path=None, json_path=None) -> None:
    import json
    if html_path:
        Path(html_path).write_text(render_html(r), encoding="utf-8")
    if json_path:
        Path(json_path).write_text(json.dumps(r.to_dict(), indent=2, allow_nan=False), encoding="utf-8")
