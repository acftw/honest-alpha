# ADR 003: Walk-forward stitching and overfitting statistics

**Status:** Accepted

## Walk-forward

**Decision:** rolling 3-year train and 1-year test windows, starting after the longest
strategy warm-up (250 days). In each fold the strategy with the best after-cost Sharpe on
the train window is held during the test window. A final test window shorter than 3
months is dropped.

**Stitching:** the walk-forward track record is *not* built by gluing per-strategy returns
together. Gluing would skip the cost of switching from one strategy's position to
another's at each fold boundary. Instead the chosen **positions** are stitched into one
series, and returns and costs are recomputed from that series. The account starts in cash,
so the first test day pays the entry cost.

**Precomputed signals:** signals are computed once on the full history and then sliced per
fold. This is only valid because every strategy that reaches this step has passed the
truncation test (ADR 001), which proves `signal[t]` does not depend on data after *t*. A
test changes prices after a training window and checks that the fold's choice does not
change.

## Probability of Backtest Overfitting (PBO)

**Decision:** CSCV with S = 10 blocks, giving C(10,5) = 252 train/test splits.

**Implementation:** for each block, store per-strategy count, sum and sum of squares. The
Sharpe ratio of any combination of blocks then needs only additions, with no re-scanning of
the return matrix. All 252 splits for 69 strategies run in about 25 ms. A brute-force
version that rescans the data for every split gives identical results; it is used to
verify the shortcut.

**Rank convention:** relative rank = rank / (N + 1), as in the original paper, so it always
lies strictly between 0 and 1. The R `pbo` package divides by N instead. On the NIFTY data
both give the same PBO (43%), because no split lands exactly on the median.

**Reported alongside PBO:** the regression slope of out-of-sample Sharpe against in-sample
Sharpe for the selected strategies. On NIFTY 50 it is −0.76: strategies that looked better
in-sample tended to do *worse* out-of-sample, which is the signature of fitting noise.

## Deflated Sharpe Ratio

**Decision:** DSR is computed for the naively chosen strategy's after-cost returns, with the
luck threshold derived from the variance of all honest trials' Sharpe ratios.

**Known weakness, measured:** the 69 trials are highly correlated (neighbouring
moving-average lengths; average pairwise correlation 0.82, about 2–4 clusters). The two
inputs to the luck threshold, the number of trials N and the variance of their Sharpe
ratios, can be estimated in different ways, and the verdict depends on the choice:

| Method | Threshold (annual) | DSR |
|---|---:|---:|
| N = 69, variance of an independent null Sharpe (1/T) | 0.58 | 68% |
| N = 69, cross-sectional variance of the 69 Sharpe ratios (**used**) | 0.23 | 98% |
| N = 2–4 clusters, null variance | 0.13–0.25 | 97–99% |

The first row treats 69 near-duplicates as 69 independent tries, which overstates the
search. The report uses the standard cross-sectional estimate, which sits between the
extremes. A future version should cluster the trials first (López de Prado 2020,
*Machine Learning for Asset Managers*, ch. 8) and report the clustered DSR.

## Bootstrap

**Decision:** circular block bootstrap, 21-day blocks (about one trading month),
2,000 resamples, fixed seed. Blocks keep volatility clustering, which an i.i.d.
bootstrap would destroy, making the interval too narrow.
