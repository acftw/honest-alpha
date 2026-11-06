"""Render an AuditReport as a single self-contained HTML file.

Charts are drawn with matplotlib as inline SVG, so the report is one file with
no external dependencies. Every chart has a matching table of numbers.
"""

from __future__ import annotations

import html
import io
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "honest-alpha"  # stable element ids
matplotlib.rcParams["svg.fonttype"] = "none"  # keep text as text (smaller, selectable)
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .audit import FAIL, PASS, WARN, AuditReport

# Validated categorical palette (light surface #fcfcfb), see README.
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
INK_3 = "#8a8984"
GRID = "#e6e5e0"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
# One fixed colour per thing being shown, the same in every chart.
COLOR = {
    "naive": "#2a78d6",  # best backtest, no costs
    "after_costs": "#1baf7a",  # same strategy, after costs
    "walk_forward": "#6250d6",  # honest out-of-sample
    "buy_hold": "#eb6834",  # benchmark
}
NICE_TICKS = [0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 50, 100]
STATUS = {PASS: ("#0ca30c", "✓"), WARN: ("#b97f00", "!"), FAIL: ("#d03b3b", "✕")}


def _style(ax):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _svg(fig) -> str:
    buf = io.StringIO()
    # No timestamp in the file: re-running in the same environment gives a byte-identical
    # report. (Chart layout can still shift slightly between machines with different fonts.)
    fig.savefig(buf, format="svg", bbox_inches="tight", facecolor=SURFACE,
                metadata={"Date": None})
    plt.close(fig)
    s = buf.getvalue()
    return s[s.find("<svg"):]


def _growth(r: pd.Series) -> pd.Series:
    return (1 + r).cumprod()


def _line_chart(series: dict[str, tuple[pd.Series, str]], title: str) -> str:
    """series: label -> (returns, colour)."""
    fig, ax = plt.subplots(figsize=(9, 4.2))
    _style(ax)
    ends, lo, hi = [], math.inf, 0.0
    for label, (r, color) in series.items():
        g = _growth(r)
        ax.plot(g.index, g.values, color=color, linewidth=2, label=label)
        ends.append((g.values[-1], label, g.index[-1]))
        lo, hi = min(lo, g.min()), max(hi, g.max())
    ax.set_yscale("log")
    ticks = [t for t in NICE_TICKS if lo * 0.9 <= t <= hi * 1.1]
    ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator(ticks))
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"₹{v:g}"))
    ax.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    # Direct labels at the right end, nudged apart so they never overlap.
    ends.sort()
    placed = []
    gap = 0.07 * max(math.log(hi / lo), 1.0)
    for v, label, x in ends:
        y = v
        for p in placed:
            if abs(math.log(y) - math.log(p)) < gap:
                y = p * math.exp(gap)
        placed.append(y)
        ax.annotate(f"{label}  ₹{v:.2f}", (x, y), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=9, color=INK)
    ax.set_title(title, loc="left", fontsize=11, color=INK, pad=10)
    ax.legend(loc="upper left", frameon=False, fontsize=9, labelcolor=INK_2)
    return _svg(fig)


def _sharpe_bars(rep: AuditReport) -> str:
    w = rep.walk_forward_stats
    rows = [
        ("Best backtest, no costs", rep.naive["sharpe"], COLOR["naive"]),
        ("Same strategy, after Indian costs", rep.after_costs["sharpe"], COLOR["after_costs"]),
        ("Walk-forward (honest)", w["sharpe"], COLOR["walk_forward"]),
        ("Buy-and-hold, same years", w["buy_hold_sharpe_same_period"], COLOR["buy_hold"]),
    ]
    fig, ax = plt.subplots(figsize=(9, 2.8))
    _style(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    y = np.arange(len(rows))[::-1]
    for yi, (label, v, c) in zip(y, rows):
        ax.barh(yi, v, height=0.55, color=c)
        ax.annotate(f"{v:.2f}", (v, yi), xytext=(5, 0), textcoords="offset points",
                    va="center", fontsize=9, color=INK)
    ax.axvline(rep.dsr["sr_star_annual"], color=INK_3, linewidth=1, linestyle=(0, (4, 3)))
    ax.annotate(f"luck threshold for {rep.dsr['n_trials']} tries: "
                f"{rep.dsr['sr_star_annual']:.2f}",
                (rep.dsr["sr_star_annual"], y[0] + 0.45), xytext=(4, 0),
                textcoords="offset points", fontsize=8, color=INK_2)
    ax.set_yticks(y, [r[0] for r in rows], color=INK)
    ax.set_xlim(min(0, min(r[1] for r in rows)) * 1.1, max(r[1] for r in rows) * 1.25)
    ax.set_title("Annualised Sharpe ratio at each step of the audit", loc="left",
                 fontsize=11, color=INK, pad=10)
    return _svg(fig)


def _fold_chart(rep: AuditReport) -> str:
    folds = rep.walk_forward.folds
    fig, ax = plt.subplots(figsize=(9, 3.6))
    _style(ax)
    x = np.arange(len(folds))
    tr = [f.train_sharpe for f in folds]
    te = [f.test_sharpe for f in folds]
    for xi, a, b in zip(x, tr, te):
        ax.plot([xi, xi], [a, b], color=GRID, linewidth=2, zorder=1)
    ax.scatter(x, tr, s=48, color=SERIES[0], label="Sharpe in training years (looked good)",
               zorder=2, edgecolors=SURFACE, linewidths=2)
    ax.scatter(x, te, s=48, color=SERIES[1], label="Sharpe in the next year (what you got)",
               zorder=3, edgecolors=SURFACE, linewidths=2)
    ax.axhline(0, color=INK_3, linewidth=1)
    ax.set_xticks(x, [f.test_start[:4] for f in folds])
    ax.set_title("Each year: the strategy picked from the past 3 years, then tested on the next",
                 loc="left", fontsize=11, color=INK, pad=10)
    ax.legend(loc="lower left", frameon=False, fontsize=9, labelcolor=INK_2, ncol=2,
              bbox_to_anchor=(0, -0.3))
    return _svg(fig)


def _pbo_chart(rep: AuditReport) -> str:
    lg = rep.pbo.logits
    fig, ax = plt.subplots(figsize=(9, 3))
    _style(ax)
    bins = np.linspace(min(lg.min(), -4), max(lg.max(), 4), 30)
    ax.hist(lg, bins=bins, color=SERIES[0], edgecolor=SURFACE, linewidth=2)
    ax.axvline(0, color=INK, linewidth=1)
    top = ax.get_ylim()[1]
    ax.annotate("← in-sample winner did WORSE\n    than the median out-of-sample",
                (bins[0], top * 0.92), fontsize=8, color=INK_2, va="top")
    ax.annotate("in-sample winner stayed\nabove the median →",
                (bins[-1], top * 0.92), fontsize=8, color=INK_2, va="top", ha="right")
    ax.set_title(f"Probability of Backtest Overfitting = {rep.pbo.pbo:.0%} "
                 f"(share of the {rep.pbo.n_combinations} splits left of the line)",
                 loc="left", fontsize=11, color=INK, pad=10)
    ax.set_xlabel("logit of the winner's out-of-sample rank", color=INK_2, fontsize=9)
    return _svg(fig)


def _pct(v, digits=1):
    return "—" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{digits}%}"


def _num(v, digits=2):
    return "—" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{digits}f}"


def render_html(rep: AuditReport) -> str:
    e = html.escape
    w, ci = rep.walk_forward_stats, rep.walk_forward_ci
    checks_html = "".join(
        f'<div class="check"><span class="chip" style="--c:{STATUS[c.status][0]}">'
        f"{STATUS[c.status][1]} {c.status}</span><div><b>{e(c.name)}</b>"
        f"<p>{e(c.detail)}</p></div></div>"
        for c in rep.checks
    )
    stat_rows = [
        ("Best backtest, no costs", rep.naive),
        ("Same strategy, after costs", rep.after_costs),
        ("Buy-and-hold (full period)", rep.benchmark),
        ("Walk-forward, after costs", w),
    ]
    table = "".join(
        f"<tr><td>{e(n)}</td><td>{_num(s['sharpe'])}</td><td>{_pct(s['cagr'])}</td>"
        f"<td>{_pct(s['vol'])}</td><td>{_pct(s['max_drawdown'], 0)}</td><td>{s['days']:,}</td></tr>"
        for n, s in stat_rows
    )
    folds = "".join(
        f"<tr><td>{f.train_start} → {f.train_end}</td><td>{f.test_start} → {f.test_end}</td>"
        f"<td>{e(f.chosen)}</td><td>{_num(f.train_sharpe)}</td><td>{_num(f.test_sharpe)}</td></tr>"
        for f in rep.walk_forward.folds
    )
    quarantine = ""
    if rep.quarantined:
        rows = "".join(
            f"<tr><td>{e(n)}</td><td>{_num(q['fake_sharpe'])}</td><td>{_pct(q['fake_cagr'])}</td></tr>"
            for n, q in rep.quarantined.items()
        )
        quarantine = (
            "<h2>Quarantined: strategies that saw the future</h2>"
            "<p>These looked like this before being caught. None of their numbers are used "
            "anywhere else in the report.</p>"
            f"<table><tr><th>Strategy</th><th>Fake Sharpe</th><th>Fake CAGR</th></tr>{rows}</table>"
        )
    cm = rep.cost_model
    cost_line = (
        f"Buy {cm.get('buy_rate_pct', 0):.3f}% · Sell {cm.get('sell_rate_pct', 0):.3f}% · "
        f"Round trip {cm.get('round_trip_pct', 0):.3f}% (includes {cm.get('slippage_assumption_pct', 0):.2f}% "
        "slippage per side) plus the fixed DP charge per sell."
        if "buy_rate_pct" in cm else "No costs."
    )

    oos = rep.curves["walk_forward"].index
    full_chart = _line_chart(
        {
            "Best backtest, no costs": (rep.curves["naive"], COLOR["naive"]),
            "Same, after costs": (rep.curves["after_costs"], COLOR["after_costs"]),
            "Buy-and-hold": (rep.curves["buy_hold"], COLOR["buy_hold"]),
        },
        f"Growth of ₹1 over the full period (in-sample, {rep.naive_choice} chosen with hindsight)",
    )
    oos_chart = _line_chart(
        {
            "Walk-forward (honest)": (rep.curves["walk_forward"], COLOR["walk_forward"]),
            "Buy-and-hold": (rep.curves["buy_hold"].loc[oos[0]:oos[-1]], COLOR["buy_hold"]),
        },
        "Growth of ₹1 out-of-sample: only decisions that could have been made at the time",
    )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Backtest Integrity Report</title>
<style>
:root {{ --surface:{SURFACE}; --ink:{INK}; --ink2:{INK_2}; --line:{GRID}; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--surface); color:var(--ink);
  font:15px/1.55 -apple-system, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width:960px; margin:0 auto; padding:32px 16px 64px; }}
h1 {{ font-size:26px; margin:0 0 4px; letter-spacing:-.01em; }}
h2 {{ font-size:18px; margin:40px 0 8px; }}
.sub {{ color:var(--ink2); margin:0 0 24px; }}
.headline {{ font-size:20px; padding:16px 20px; border:1px solid var(--line);
  border-radius:10px; background:#fff; margin-bottom:24px; }}
.check {{ display:flex; gap:14px; padding:12px 0; border-bottom:1px solid var(--line); }}
.check p {{ margin:2px 0 0; color:var(--ink2); }}
.chip {{ flex:0 0 74px; height:26px; border-radius:13px; font-size:12px; font-weight:600;
  display:flex; align-items:center; justify-content:center; color:#fff; background:var(--c); }}
figure {{ margin:16px 0; overflow-x:auto; }}
figure svg {{ max-width:100%; height:auto; }}
table {{ border-collapse:collapse; width:100%; font-size:13px; margin:8px 0; }}
th, td {{ text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); }}
th {{ color:var(--ink2); font-weight:600; }}
.wrap {{ overflow-x:auto; }}
.note {{ color:var(--ink2); font-size:13px; }}
</style></head><body><main>
<h1>Backtest Integrity Report</h1>
<p class="sub">{e(rep.dataset)} · {rep.period[0]} to {rep.period[1]} ·
{rep.n_strategies} strategies tested · generated by honest-alpha</p>

<div class="headline">{e(rep.headline)}</div>

<h2>Verdict</h2>
{checks_html}

<h2>Where the Sharpe ratio went</h2>
<figure>{_sharpe_bars(rep)}</figure>

<h2>In-sample: what the best backtest promised</h2>
<figure>{full_chart}</figure>

<h2>Out-of-sample: what you would actually have got</h2>
<figure>{oos_chart}</figure>
<p class="note">95% bootstrap interval for the walk-forward Sharpe: {_num(ci.low)} to
{_num(ci.high)} ({ci.n_boot:,} resamples, {ci.block}-day blocks).</p>

<h2>Picking the past winner, year by year</h2>
<figure>{_fold_chart(rep)}</figure>
<div class="wrap"><table><tr><th>Trained on</th><th>Tested on</th><th>Chosen</th>
<th>Train Sharpe</th><th>Test Sharpe</th></tr>{folds}</table></div>

<h2>Overfitting across {rep.pbo.n_combinations} train/test splits</h2>
<figure>{_pbo_chart(rep)}</figure>

<h2>All numbers</h2>
<div class="wrap"><table><tr><th></th><th>Sharpe</th><th>CAGR</th><th>Volatility</th>
<th>Max drawdown</th><th>Days</th></tr>{table}</table></div>
<p class="note">Costs: {e(cost_line)} Deflated Sharpe: {_pct(rep.dsr['dsr'], 0)} probability
of real skill after {rep.dsr['n_trials']} tries.</p>
{quarantine}
</main></body></html>"""


def _clean(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, (np.floating,)):
        return _clean(float(o))
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def write_report(rep: AuditReport, html_path: str | Path | None, json_path: str | Path | None):
    if html_path:
        Path(html_path).write_text(render_html(rep), encoding="utf-8")
    if json_path:
        Path(json_path).write_text(json.dumps(_clean(rep.to_dict()), indent=2), encoding="utf-8")
