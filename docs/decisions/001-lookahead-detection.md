# ADR 001: Detecting lookahead with full-history truncation

**Status:** Accepted

## Context

Lookahead bias, where a signal uses information from after the date it is used for, is the
most damaging backtest error. It turns a useless strategy into a spectacular one. The
deliberately broken `LEAKY_PEEK` shows a Sharpe ratio of 8.8 on NIFTY 50 and 10.7 on a
pure random walk.

Leaks come in two shapes:

1. **Obvious:** `shift(-1)`, or using today's close to trade at today's close.
2. **Subtle:** statistics computed over the whole dataset (mean, standard deviation,
   min/max scaling, a model fitted on all the data) and then used at every date.

## Options considered

| Option | Catches obvious | Catches subtle | False positives |
|---|---|---|---|
| Code review / grep for `shift(-` | Sometimes | No | None |
| Delay test (trade one day later, see if Sharpe collapses) | Yes | Rarely | Possible for fast strategies |
| Truncation test, compare the last value only | Yes | **Rarely** | None |
| **Truncation test, compare the full history** | Yes | Yes | None |

## Decision

1. The engine refuses `lag < 1`. Same-bar trading cannot be requested by accident.
2. **Primary check:** for each of N cut dates *t*, run the strategy on `prices[:t+1]` and
   compare **every** signal value up to *t* with the full-data run. Any difference is a
   leak. This is a property of the code, not a statistical estimate, so it needs no
   threshold.
3. **Secondary check:** delay sensitivity, reported as a warning only.
4. Strategies that fail are **quarantined**. Their fake numbers appear in the report so you
   can see the size of the illusion, but they are excluded from selection, Deflated Sharpe,
   PBO and walk-forward.

## Why compare the full history

The first implementation compared only `signal[t]` at each cut. The full-sample z-score
leak (`signal = z < 0`, with `z` normalised by the whole series mean) passed it. The
threshold moves only slightly as data is added, so the *last* signal rarely flips. But
dozens of *earlier* signals near the threshold do flip. Comparing the whole prefix catches
the leak every time in testing (440 changed signals across 15 cuts on NIFTY 50).

## Consequences

- Cost is O(N_cuts × strategy runtime): about 15 extra runs per strategy, under 2 seconds
  for 71 strategies on 4,500 days.
- Strategies must be deterministic given their input. Random strategies must draw by bar
  number, not by wall-clock time or a global random state.
- The test cannot detect leaks *in the data itself* (for example, a CSV whose prices were
  later revised). That is out of scope.
