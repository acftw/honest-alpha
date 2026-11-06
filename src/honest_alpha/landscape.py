"""The strategy landscape: a 3D map of how results change with a strategy's settings.

Every point on the map is one moving-average crossover strategy, SMA(fast, slow):
    x = fast average length (days)
    y = slow average length (days)
    z = the result (Sharpe ratio, yearly return, worst fall, or trades per year)

The variables you can change are the fee level and the years being measured.
Comparing the two halves of history shows overfitting directly: if the peak
moves when the years change, the "best settings" were fitted to noise.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from . import metrics
from .costs import IndianEquityDeliveryCosts, ZeroCosts
from .engine import run_backtest
from .strategies import sma_crossover

DEFAULT_FAST = tuple(range(5, 105, 5))  # 20 values
DEFAULT_SLOW = tuple(range(20, 270, 10))  # 25 values
# None = no fees at all; a number = Indian delivery charges + that much slippage (bps/side)
DEFAULT_FEES = (None, 0, 5, 10, 20, 30)
METRIC_KEYS = ("sharpe", "cagr", "maxdd")
PLOTLY_URL = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"


def _fee_label(bps) -> str:
    if bps is None:
        return "No fees"
    if bps == 0:
        return "Taxes and charges only"
    return f"Taxes and charges + {bps} bps slippage"


def _clean(v: float, digits: int = 5):
    return round(float(v), digits) if v is not None and math.isfinite(v) else None


def compute_landscape(
    prices: pd.Series,
    fast=DEFAULT_FAST,
    slow=DEFAULT_SLOW,
    slippage_bps=DEFAULT_FEES,
    capital_inr: float = 1_000_000,
    dataset: str | None = None,
) -> dict:
    """Backtest every SMA(fast, slow) pair under every fee level and period.

    Periods: the full evaluation window, its first half and its second half.
    Evaluation starts after the longest slow average has warmed up, so every
    point on the map is measured over exactly the same days.

    Returns a JSON-ready dict. Grids are lists of rows: row i = slow[i],
    column j = fast[j]; cells where fast >= slow are None.
    """
    fast, slow = list(fast), list(slow)
    if not fast or not slow or min(fast) < 1:
        raise ValueError("fast and slow must be non-empty lists of positive lengths")
    warm = max(slow)
    if len(prices) < warm + 2 * 252:
        raise ValueError(
            f"Need at least {warm + 2 * 252} days for this landscape "
            f"({warm} warm-up + 2 years); got {len(prices)}."
        )
    n = len(prices)
    mid = warm + (n - warm) // 2
    spans = [(warm, n), (warm, mid), (mid, n)]
    idx = prices.index
    periods = [
        {
            "label": f"{idx[a].year}–{idx[b - 1].year}",
            "start": str(idx[a].date()),
            "end": str(idx[b - 1].date()),
            "days": b - a,
        }
        for a, b in spans
    ]
    years = [metrics.years_spanned(idx[a:b]) for a, b in spans]
    models = [
        ZeroCosts() if b is None
        else IndianEquityDeliveryCosts(slippage=b / 10_000, capital_inr=capital_inr)
        for b in slippage_bps
    ]

    def empty():
        return [[None] * len(fast) for _ in slow]

    grid = {m: [[empty() for _ in spans] for _ in models] for m in METRIC_KEYS}
    trades = [empty() for _ in spans]
    n_valid = 0
    for i, s in enumerate(slow):
        for j, f in enumerate(fast):
            if f >= s:
                continue
            n_valid += 1
            bt = run_backtest(prices, sma_crossover(f, s)(prices), ZeroCosts())
            change = bt.positions.diff().fillna(bt.positions.iloc[0])
            for p, (a, b) in enumerate(spans):
                trades[p][i][j] = _clean(float((change.iloc[a:b] != 0).sum()) / years[p], 2)
            for k, model in enumerate(models):
                net = (bt.gross_returns - model.cost_fraction(change)).to_numpy()
                for p, (a, b) in enumerate(spans):
                    r = net[a:b]
                    grid["sharpe"][k][p][i][j] = _clean(metrics.sharpe_annual(r))
                    grid["cagr"][k][p][i][j] = _clean(metrics.cagr(r, years=years[p]))
                    grid["maxdd"][k][p][i][j] = _clean(metrics.max_drawdown(r))

    # Buy-and-hold: in cash on the first evaluation day, invested from the next.
    bh = {m: [] for m in METRIC_KEYS}
    for model in models:
        hold = pd.Series(1.0, index=idx[warm:])
        r = run_backtest(prices.iloc[warm:], hold, model).net_returns.to_numpy()
        rows = {m: [] for m in METRIC_KEYS}
        for p, (a, b) in enumerate(spans):
            seg = r[a - warm:b - warm]
            rows["sharpe"].append(_clean(metrics.sharpe_annual(seg)))
            rows["cagr"].append(_clean(metrics.cagr(seg, years=years[p])))
            rows["maxdd"].append(_clean(metrics.max_drawdown(seg)))
        for m in METRIC_KEYS:
            bh[m].append(rows[m])

    return {
        "dataset": dataset or str(prices.name),
        "fast": fast,
        "slow": slow,
        "n_strategies": n_valid,
        "periods": periods,
        "fees": [{"bps": b, "label": _fee_label(b)} for b in slippage_bps],
        "default_fee": list(slippage_bps).index(5) if 5 in slippage_bps else 0,
        "grid": {**grid, "trades": trades},
        "buy_hold": bh,
        "capital_inr": capital_inr,
    }


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #
_HEAD = r"""<title>__DATASET__ Strategy Landscape</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wght@600;700&family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap">
<style>
/* Layout: a survey sheet. Controls beside a terrain map, readings below, plain-words key last. */
:root {
  --bg: #f4f6f9;
  --panel: #ffffff;
  --fg: #0f1a2a;
  --fg-2: #4a5568;
  --line: #dde3eb;
  --accent: #2a78d6;
  --peak: #eb6834;
  --sel: #1baf7a;
  --plane: #8a8f99;
  --ramp-1: #cde2fb; --ramp-2: #86b6ef; --ramp-3: #3987e5; --ramp-4: #1c5cab; --ramp-5: #0d366b;
  --font-display: "Archivo", "Helvetica Neue", Arial, sans-serif;
  --font-body: "IBM Plex Sans", -apple-system, "Segoe UI", Roboto, sans-serif;
  --font-mono: "IBM Plex Mono", ui-monospace, "SF Mono", Menlo, monospace;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #10151d; --panel: #171e29; --fg: #e8edf4; --fg-2: #a7b2c2; --line: #29323f;
    --accent: #3987e5; --peak: #d95926; --sel: #199e70; --plane: #8a94a3;
    --ramp-1: #104281; --ramp-2: #1c5cab; --ramp-3: #3987e5; --ramp-4: #86b6ef; --ramp-5: #cde2fb;
    color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #10151d; --panel: #171e29; --fg: #e8edf4; --fg-2: #a7b2c2; --line: #29323f;
  --accent: #3987e5; --peak: #d95926; --sel: #199e70; --plane: #8a94a3;
  --ramp-1: #104281; --ramp-2: #1c5cab; --ramp-3: #3987e5; --ramp-4: #86b6ef; --ramp-5: #cde2fb;
  color-scheme: dark;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.55 var(--font-body); }
.wrap { max-width: 1180px; margin: 0 auto; padding-block: 28px 56px;
  padding-left: max(16px, env(safe-area-inset-left, 0px));
  padding-right: max(16px, env(safe-area-inset-right, 0px)); }
.eyebrow { font: 500 12px/1 var(--font-mono); letter-spacing: .08em; text-transform: uppercase; color: var(--fg-2); }
h1 { font: 700 clamp(28px, 4vw, 40px)/1.1 var(--font-display); letter-spacing: -.01em; margin: 8px 0 10px; text-wrap: balance; }
h2 { font: 600 19px/1.25 var(--font-display); margin: 0 0 10px; text-wrap: balance; }
.lede { max-width: 68ch; color: var(--fg-2); margin: 0; }
.main { display: grid; grid-template-columns: 290px minmax(0, 1fr); gap: 20px; margin-top: 24px; }
.controls { display: flex; flex-direction: column; gap: 20px; padding: 18px; background: var(--panel);
  border: 1px solid var(--line); border-radius: 10px; align-self: start; }
.ctl { display: flex; flex-direction: column; gap: 8px; }
.ctl-label { font: 600 13px/1.2 var(--font-body); }
.ctl-note { font-size: 12.5px; color: var(--fg-2); margin: 0; }
.seg { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.seg.three { grid-template-columns: 1fr; }
.seg button { font: 500 13px/1.2 var(--font-body); color: var(--fg); background: transparent;
  border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; cursor: pointer; text-align: left; }
.seg button:hover { border-color: var(--accent); }
.seg button[aria-pressed="true"] { background: var(--accent); border-color: var(--accent); color: #fff; }
button:focus-visible, input:focus-visible, summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
input[type="range"] { width: 100%; accent-color: var(--accent); }
.fee-now { font: 500 13px/1.3 var(--font-mono); color: var(--fg); }
.ticks { display: flex; justify-content: space-between; font: 11px/1 var(--font-mono); color: var(--fg-2); }
.check { display: flex; gap: 8px; align-items: center; font-size: 13.5px; cursor: pointer; }
.check input { accent-color: var(--accent); width: 16px; height: 16px; }
.textbtn { font: 500 13px/1.2 var(--font-body); color: var(--accent); background: none; border: 0; padding: 0;
  cursor: pointer; text-align: left; text-decoration: underline; text-underline-offset: 3px; }
.plotbox { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; min-width: 0;
  display: flex; flex-direction: column; }
.plot-head { display: flex; flex-wrap: wrap; gap: 6px 16px; align-items: baseline; justify-content: space-between;
  padding: 14px 16px 0; }
.plot-title { font: 600 15px/1.3 var(--font-body); margin: 0; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12.5px; color: var(--fg-2); }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.sw { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
.sw.plane { border-radius: 2px; width: 14px; height: 8px; opacity: .55; }
#plot { width: 100%; height: 540px; }
.plot-msg { padding: 40px 20px; color: var(--fg-2); text-align: center; }
.hint { font-size: 12.5px; color: var(--fg-2); padding: 0 16px 12px; margin: 0; }
.cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin-top: 20px; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 16px; min-width: 0; }
.card .k { display: flex; align-items: center; gap: 8px; font: 500 12px/1 var(--font-mono);
  letter-spacing: .06em; text-transform: uppercase; color: var(--fg-2); }
.card .v { font: 600 28px/1.15 var(--font-mono); margin: 10px 0 4px; font-variant-numeric: tabular-nums; }
.card .d { font-size: 13.5px; color: var(--fg-2); margin: 0; }
.mini { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; font-variant-numeric: tabular-nums; }
.mini th, .mini td { text-align: left; padding: 4px 0; border-bottom: 1px solid var(--line); }
.mini td:last-child, .mini th:last-child { text-align: right; font-family: var(--font-mono); }
.mini th { color: var(--fg-2); font-weight: 500; }
.findings { margin-top: 28px; display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 20px; }
.findings ol, .key ul { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 10px; max-width: 68ch; }
.findings li::marker { font-family: var(--font-mono); color: var(--fg-2); }
.num { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.key { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 18px; }
details { margin-top: 24px; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
summary { cursor: pointer; font-weight: 600; }
.tablewrap { overflow-x: auto; margin-top: 12px; }
table.top { border-collapse: collapse; width: 100%; font-size: 13.5px; font-variant-numeric: tabular-nums; }
table.top th, table.top td { padding: 6px 10px; border-bottom: 1px solid var(--line); text-align: right; white-space: nowrap; }
table.top th:first-child, table.top td:first-child { text-align: left; }
table.top th { color: var(--fg-2); font-weight: 500; }
.foot { margin-top: 28px; font-size: 12.5px; color: var(--fg-2); max-width: 90ch; }
@media (max-width: 900px) {
  .main { grid-template-columns: minmax(0, 1fr); }
  .controls { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); }
  .cards, .findings { grid-template-columns: minmax(0, 1fr); }
  #plot { height: 440px; }
}
@media (max-width: 480px) { #plot { height: 380px; } .card .v { font-size: 24px; } }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
</style>"""

_BODY = r"""<div class="wrap">
  <div class="eyebrow">honest-alpha · __DATASET__ · __N__ moving-average strategies</div>
  <h1>__DATASET__ Strategy Landscape</h1>
  <p class="lede">Each point on this map is one trading rule: be invested when the fast moving
  average is above the slow one. The two flat directions are the rule's settings; the height is
  how well it did. Change the fees and the years, and watch the peak move.</p>

  <div class="main">
    <aside class="controls" aria-label="Variables">
      <div class="ctl">
        <span class="ctl-label" id="lbl-metric">Height shows</span>
        <div class="seg" role="group" aria-labelledby="lbl-metric" id="metric">
          <button type="button" id="m-sharpe" data-v="sharpe">Sharpe ratio</button>
          <button type="button" id="m-cagr" data-v="cagr">Yearly return</button>
          <button type="button" id="m-maxdd" data-v="maxdd">Worst fall</button>
          <button type="button" id="m-trades" data-v="trades">Trades per year</button>
        </div>
        <p class="ctl-note" id="metric-note"></p>
      </div>
      <div class="ctl">
        <label class="ctl-label" for="fee">Fees</label>
        <input type="range" id="fee" min="0" step="1">
        <div class="ticks" aria-hidden="true" id="fee-ticks"></div>
        <span class="fee-now" id="fee-now"></span>
      </div>
      <div class="ctl">
        <span class="ctl-label" id="lbl-period">Years measured</span>
        <div class="seg three" role="group" aria-labelledby="lbl-period" id="period"></div>
      </div>
      <div class="ctl">
        <label class="check"><input type="checkbox" id="plane" checked> Show buy-and-hold level</label>
        <button type="button" class="textbtn" id="reset-sel">Select the first-half winner</button>
        <button type="button" class="textbtn" id="reset-cam">Reset the 3D view</button>
      </div>
    </aside>

    <section class="plotbox" aria-label="3D landscape">
      <div class="plot-head">
        <p class="plot-title" id="plot-title"></p>
        <div class="legend">
          <span><i class="sw" style="background:var(--peak)"></i>Highest point</span>
          <span><i class="sw" style="background:var(--sel)"></i>Selected settings</span>
          <span id="legend-plane"><i class="sw plane" style="background:var(--plane)"></i>Buy-and-hold</span>
        </div>
      </div>
      <div id="plot" role="img" aria-label="3D surface of strategy results by fast and slow moving-average length"></div>
      <p class="hint">Drag to rotate, scroll or pinch to zoom. Click or tap any point to select those settings.</p>
    </section>
  </div>

  <div class="cards">
    <div class="card">
      <div class="k"><i class="sw" style="background:var(--peak)"></i>Highest point</div>
      <div class="v" id="peak-v"></div>
      <p class="d" id="peak-d"></p>
    </div>
    <div class="card">
      <div class="k"><i class="sw" style="background:var(--sel)"></i>Selected settings</div>
      <div class="v" id="sel-v"></div>
      <p class="d" id="sel-d"></p>
      <table class="mini" id="sel-table"></table>
    </div>
    <div class="card">
      <div class="k"><i class="sw plane" style="background:var(--plane)"></i>Buy-and-hold</div>
      <div class="v" id="bh-v"></div>
      <p class="d" id="bh-d"></p>
    </div>
  </div>

  <div class="findings">
    <section>
      <h2>What the map shows</h2>
      <ol id="findings"></ol>
    </section>
    <section class="key">
      <h2>How to read it</h2>
      <ul>
        <li><b>Fast average axis:</b> the short moving average, from <span id="fast-range"></span> trading days.</li>
        <li><b>Slow average axis:</b> the long moving average, from <span id="slow-range"></span> trading days.
        The empty corner is where the "fast" average would be slower than the slow one.</li>
        <li><b>Height and colour:</b> the result you picked. Higher is better for every measure except
        trades per year.</li>
        <li><b>Grey sheet:</b> simply buying the index and holding it. Anything above the sheet beat
        doing nothing.</li>
        <li><b>A lone sharp peak</b> is usually luck. <b>A wide, high plateau</b> is more trustworthy,
        because nearby settings agree.</li>
      </ul>
    </section>
  </div>

  <details>
    <summary>Show the numbers: top 10 settings for this view</summary>
    <div class="tablewrap"><table class="top" id="top-table"></table></div>
  </details>

  <p class="foot" id="foot"></p>
</div>
<script id="landscape-data" type="application/json">__DATA__</script>
<script src="__PLOTLY__"></script>
<script>
(function () {
  "use strict";
  const D = JSON.parse(document.getElementById("landscape-data").textContent);
  const M = {
    sharpe: { label: "Sharpe ratio", fmt: v => v.toFixed(2), tick: ".1f", hover: "%{z:.2f}",
      note: "Return per unit of risk. Higher is better." },
    cagr: { label: "Yearly return", fmt: v => (v * 100).toFixed(1) + "%", tick: ".0%", hover: "%{z:.1%}",
      note: "Average growth per year, after the selected fees." },
    maxdd: { label: "Worst fall", fmt: v => (v * 100).toFixed(0) + "%", tick: ".0%", hover: "%{z:.0%}",
      note: "Biggest drop from a peak. Closer to 0% (higher) is better." },
    trades: { label: "Trades per year", fmt: v => v.toFixed(1), tick: ".0f", hover: "%{z:.1f}",
      note: "Each buy or sell counts as one. More trades means more fees." }
  };
  const state = { metric: "sharpe", fee: D.default_fee, period: 0, plane: true, sel: null };
  const CAMERA = { eye: { x: 1.55, y: -1.55, z: 0.85 }, center: { x: 0, y: 0, z: -0.1 } };
  const el = id => document.getElementById(id);
  const plotEl = el("plot");
  const hasPlotly = typeof window.Plotly !== "undefined";

  const grid = (m, fee, p) => m === "trades" ? D.grid.trades[p] : D.grid[m][fee][p];
  function cells(z) {
    const out = [];
    D.slow.forEach((s, i) => D.fast.forEach((f, j) => {
      const v = z[i][j]; if (v !== null) out.push({ f, s, i, j, v });
    }));
    return out;
  }
  const best = z => cells(z).reduce((a, b) => (b.v > a.v ? b : a));
  const rankOf = (z, i, j) => 1 + cells(z).filter(c => c.v > z[i][j]).length;
  const name = (f, s) => `SMA(${f}, ${s})`;
  function corr(a, b) {
    const n = a.length, ma = a.reduce((x, y) => x + y) / n, mb = b.reduce((x, y) => x + y) / n;
    let sab = 0, saa = 0, sbb = 0;
    for (let k = 0; k < n; k++) { const da = a[k] - ma, db = b[k] - mb; sab += da * db; saa += da * da; sbb += db * db; }
    return sab / Math.sqrt(saa * sbb);
  }
  function firstHalfWinner(fee) { return best(grid("sharpe", fee, 1)); }
  function selected() { return state.sel || firstHalfWinner(state.fee); }
  function tok(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

  // ---------- controls ----------
  D.periods.forEach((p, k) => {
    const b = document.createElement("button");
    b.type = "button"; b.id = "p-" + k; b.dataset.v = String(k);
    b.textContent = k === 0 ? `All years (${p.label})` : (k === 1 ? `First half (${p.label})` : `Second half (${p.label})`);
    el("period").appendChild(b);
  });
  el("metric").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { state.metric = b.dataset.v; render(); } });
  el("period").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { state.period = +b.dataset.v; render(); } });
  const fee = el("fee"); fee.max = String(D.fees.length - 1); fee.value = String(state.fee);
  el("fee-ticks").innerHTML = D.fees.map((f, k) => `<span>${f.bps === null ? "none" : f.bps === 0 ? "taxes" : "+" + f.bps + (k === D.fees.length - 1 ? " bps" : "")}</span>`).join("");
  el("fast-range").textContent = `${D.fast[0]} to ${D.fast[D.fast.length - 1]}`;
  el("slow-range").textContent = `${D.slow[0]} to ${D.slow[D.slow.length - 1]}`;
  fee.addEventListener("input", () => { state.fee = +fee.value; render(); });
  el("plane").addEventListener("change", e => { state.plane = e.target.checked; render(); });
  el("reset-sel").addEventListener("click", () => { state.sel = null; render(); });
  el("reset-cam").addEventListener("click", () => { if (hasPlotly) Plotly.relayout(plotEl, { "scene.camera": CAMERA }); });

  // ---------- plot ----------
  function drawPlot(z, pk, sel, bhv) {
    if (!hasPlotly) {
      plotEl.innerHTML = '<p class="plot-msg">The 3D view needs an internet connection to load its chart library. The readings and table below still work.</p>';
      return;
    }
    const m = M[state.metric];
    const ramp = [1, 2, 3, 4, 5].map((k, idx) => [idx / 4, tok("--ramp-" + k)]);
    const fg = tok("--fg"), fg2 = tok("--fg-2"), line = tok("--line"), panel = tok("--panel");
    const axis = (title, fmt) => ({
      title: { text: title, font: { size: 12, color: fg2 } }, color: fg2, gridcolor: line,
      zerolinecolor: line, showbackground: true, backgroundcolor: panel, tickfont: { size: 11, color: fg2 },
      tickformat: fmt || ""
    });
    const zs = cells(z).map(c => c.v);
    const zmin = Math.min(...zs, bhv ?? Infinity), zmax = Math.max(...zs, bhv ?? -Infinity);
    const lift = (zmax - zmin) * 0.03;
    const traces = [{
      type: "surface", x: D.fast, y: D.slow, z, colorscale: ramp, showscale: false,
      connectgaps: false, opacity: 0.97,
      contours: { z: { show: true, usecolormap: true, width: 1 } },
      lighting: { ambient: 0.75, diffuse: 0.6, specular: 0.08, roughness: 0.9 },
      hovertemplate: `Fast %{x} days<br>Slow %{y} days<br>${m.label}: ${m.hover}<extra></extra>`
    }];
    if (bhv !== null && state.plane) {
      const f0 = D.fast[0], f1 = D.fast[D.fast.length - 1], s0 = D.slow[0], s1 = D.slow[D.slow.length - 1];
      traces.push({
        type: "surface", x: [f0, f1], y: [s0, s1], z: [[bhv, bhv], [bhv, bhv]],
        colorscale: [[0, tok("--plane")], [1, tok("--plane")]], showscale: false, opacity: 0.35,
        hovertemplate: `Buy-and-hold: ${m.fmt(bhv)}<extra></extra>`
      });
    }
    const same = pk.i === sel.i && pk.j === sel.j;
    const pts = (same ? [[pk, "Highest · selected", tok("--sel")]]
      : [[pk, "Highest", tok("--peak")], [sel, "Selected", tok("--sel")]]).filter(p => z[p[0].i][p[0].j] !== null);
    pts.forEach(([c, label, color]) => traces.push({
      type: "scatter3d", mode: "markers+text", x: [c.f], y: [c.s], z: [z[c.i][c.j] + lift],
      text: [label], textposition: "top center", textfont: { color: fg, size: 12, family: "IBM Plex Sans, sans-serif" },
      marker: { size: 7, color, line: { color: panel, width: 2 } },
      hovertemplate: `${label}: ${name(c.f, c.s)}<br>${m.label}: ${m.fmt(z[c.i][c.j])}<extra></extra>`
    }));
    const layout = {
      margin: { l: 0, r: 0, t: 6, b: 0 }, paper_bgcolor: panel, uirevision: "keep", showlegend: false,
      font: { family: "IBM Plex Sans, -apple-system, sans-serif", color: fg },
      hoverlabel: { bgcolor: panel, bordercolor: line, font: { color: fg, family: "IBM Plex Mono, monospace", size: 12 } },
      scene: {
        xaxis: axis("Fast average (days)"), yaxis: axis("Slow average (days)"),
        zaxis: axis(m.label, m.tick), bgcolor: panel, camera: CAMERA,
        aspectratio: { x: 1.1, y: 1.1, z: 0.72 }
      }
    };
    Plotly.react(plotEl, traces, layout, { displayModeBar: false, responsive: true });
  }

  // ---------- readings ----------
  function render() {
    const m = M[state.metric], P = D.periods[state.period];
    document.querySelectorAll("#metric button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === state.metric)));
    document.querySelectorAll("#period button").forEach(b => b.setAttribute("aria-pressed", String(+b.dataset.v === state.period)));
    el("metric-note").textContent = m.note;
    const feeObj = D.fees[state.fee];
    el("fee-now").textContent = feeObj.label;
    fee.setAttribute("aria-valuetext", feeObj.label);

    const z = grid(state.metric, state.fee, state.period);
    const pk = best(z), sel = selected();
    const bhv = state.metric === "trades" ? null : D.buy_hold[state.metric][state.fee][state.period];
    el("legend-plane").hidden = bhv === null || !state.plane;
    el("plane").disabled = bhv === null;
    el("plot-title").textContent = `${m.label} · ${P.label}${state.metric === "trades" ? "" : " · " + feeObj.label.toLowerCase()}`;
    drawPlot(z, pk, sel, bhv);

    const N = cells(z).length;
    el("peak-v").textContent = m.fmt(pk.v);
    el("peak-d").textContent = `${name(pk.f, pk.s)}, rank 1 of ${N} for ${P.label}.`;

    const sv = z[sel.i][sel.j];
    el("sel-v").textContent = sv === null ? "n/a" : m.fmt(sv);
    el("sel-d").textContent = `${name(sel.f, sel.s)}, rank ${rankOf(z, sel.i, sel.j)} of ${N} for ${P.label}` +
      (state.sel ? "." : ". This is the best Sharpe ratio of the first half.");
    el("sel-table").innerHTML = "<tr><th>Years</th><th>" + m.label + "</th></tr>" + D.periods.map((p, k) => {
      const v = grid(state.metric, state.fee, k)[sel.i][sel.j];
      return `<tr><td>${p.label}</td><td>${v === null ? "n/a" : m.fmt(v)}</td></tr>`;
    }).join("");

    if (bhv === null) {
      el("bh-v").textContent = "≈ 0";
      el("bh-d").textContent = "Buying once and holding needs no trades after the first purchase.";
    } else {
      const beat = cells(z).filter(c => c.v > bhv).length;
      el("bh-v").textContent = m.fmt(bhv);
      el("bh-d").textContent = `${beat} of ${N} settings (${Math.round(100 * beat / N)}%) beat simply holding the index for ${P.label}.`;
    }

    // Findings, always on the Sharpe ratio, at the current fee level
    const A = grid("sharpe", state.fee, 1), B = grid("sharpe", state.fee, 2), F = grid("sharpe", state.fee, 0);
    const wA = best(A), vB = B[wA.i][wA.j] ?? NaN, rB = rankOf(B, wA.i, wA.j), wB = best(B);
    const pairs = cells(A).map(c => [c.v, B[c.i][c.j]]).filter(p => p[1] !== null);
    const r = corr(pairs.map(p => p[0]), pairs.map(p => p[1]));
    const beatShare = k => {
      const g = grid("sharpe", k, 0), h = D.buy_hold.sharpe[k][0], c = cells(g);
      return Math.round(100 * c.filter(x => x.v > h).length / c.length);
    };
    const noFee = D.fees.findIndex(f => f.bps === null);
    const other = state.fee === noFee ? D.default_fee : noFee;
    const share = beatShare(state.fee), shareOther = beatShare(other);
    const [p1, p2] = [D.periods[1].label, D.periods[2].label];
    const fees = feeObj.label.toLowerCase();
    el("findings").innerHTML = [
      `<b>The peak moves.</b> The best settings for ${p1} were <span class="num">${name(wA.f, wA.s)}</span> with a Sharpe of <span class="num">${wA.v.toFixed(2)}</span>. In ${p2} the same settings scored <span class="num">${vB.toFixed(2)}</span> and ranked <span class="num">${rB}</span> of <span class="num">${pairs.length}</span>. The new peak, <span class="num">${name(wB.f, wB.s)}</span>, is in a different part of the map.`,
      `<b>Past results pointed the wrong way.</b> The correlation between first-half and second-half Sharpe ratios across all ${pairs.length} settings is <span class="num">${r.toFixed(2)}</span>. ${r < 0 ? "Settings that did well in the first half tended to do worse in the second." : r < 0.3 ? "Doing well in the first half said little about the second." : "Good settings mostly stayed good."}`,
      `<b>Fees shrink the map.</b> Over all years, <span class="num">${share}%</span> of settings beat buy-and-hold with ${fees}, compared with <span class="num">${shareOther}%</span> with ${D.fees[other].label.toLowerCase()}.`,
      `<b>Fast rules pay the most fees.</b> Switch the height to trades per year: settings with short averages (small numbers on both axes) trade most often, so they lose the most when you move the fee slider.`
    ].map(t => `<li>${t}</li>`).join("");

    // Table
    const top = cells(z).sort((a, b) => b.v - a.v).slice(0, 10);
    el("top-table").innerHTML = `<tr><th>Rank</th><th>Fast</th><th>Slow</th><th>${m.label}</th>` +
      D.periods.map(p => `<th>Sharpe ${p.label}</th>`).join("") + "</tr>" +
      top.map((c, k) => `<tr><td>${k + 1}</td><td>${c.f}</td><td>${c.s}</td><td>${m.fmt(c.v)}</td>` +
        D.periods.map((p, q) => { const v = grid("sharpe", state.fee, q)[c.i][c.j]; return `<td>${v === null ? "n/a" : v.toFixed(2)}</td>`; }).join("") +
        "</tr>").join("");
  }

  if (hasPlotly) {
    render();
    plotEl.on("plotly_click", ev => {
      const pt = ev && ev.points && ev.points[0];
      if (!pt || pt.data.type !== "surface" || pt.data.x.length !== D.fast.length) return;
      const j = D.fast.indexOf(pt.x), i = D.slow.indexOf(pt.y);
      if (i < 0 || j < 0 || grid("sharpe", state.fee, 0)[i][j] === null) return;
      state.sel = { f: D.fast[j], s: D.slow[i], i, j };
      render();
    });
  } else {
    render();
  }
  const mq = window.matchMedia("(prefers-color-scheme: dark)");
  if (mq.addEventListener) mq.addEventListener("change", render);
  new MutationObserver(render).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

  el("foot").textContent = `Data: ${D.dataset}, daily closes, ${D.periods[0].start} to ${D.periods[0].end}. ` +
    `Every rule is long-only, trades at the next day's close, and is measured over the same days. ` +
    `Fees are NSE equity delivery charges (STT, stamp duty, exchange and SEBI fees, GST, DP charge on a ₹${(D.capital_inr / 1e5).toFixed(0)} lakh account) plus the chosen slippage. ` +
    `Built with honest-alpha.`;
})();
</script>"""


def render_landscape_html(data: dict, standalone: bool = True) -> str:
    """Render the landscape as an interactive page.

    ``standalone=True`` returns a complete HTML document to open from disk.
    ``standalone=False`` returns the page body only (for hosts that add their
    own document wrapper).
    """
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    body = (
        _BODY.replace("__DATA__", payload)
        .replace("__PLOTLY__", PLOTLY_URL)
        .replace("__DATASET__", _html_escape(data["dataset"]))
        .replace("__N__", str(data["n_strategies"]))
    )
    head = _HEAD.replace("__DATASET__", _html_escape(data["dataset"]))
    if not standalone:
        return head + "\n" + body
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        + head + "\n</head>\n<body>\n" + body + "\n</body>\n</html>\n"
    )


def _html_escape(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def write_landscape(data: dict, path: str | Path, standalone: bool = True) -> None:
    Path(path).write_text(render_landscape_html(data, standalone), encoding="utf-8")
