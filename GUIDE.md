# The easy-words guide to honest-alpha

This guide explains the whole project in simple language: what it does, every idea it
uses, what each file does, how to run it, and how to talk about it in an interview.
Read it top to bottom once. After that, use it as a reference.

---

## 1. The project in one paragraph

People test trading ideas on old market data. That test is called a **backtest**. Backtests
almost always look better than real trading, because of four common mistakes: secretly
using future data, forgetting fees, trying many ideas and keeping the luckiest one, and
tuning the idea to the past too closely. This project is a **detective**. You give it price
data and a set of strategies, and it checks each mistake separately. Its final report
says: "Your backtest promised X. The honest number is Y. Here is where the difference went."

On top of that, the project contains one piece of original research: a **survivorship
study** of the Nifty 50 (section 4c). It measures a fifth mistake, testing on today's
winners, which needs many stocks and a record of which stocks were in the index on
every day.

---

## 2. The ideas you need, in plain words

### Basic words

| Word | Simple meaning |
|---|---|
| **Return** | How much the price changed. ₹100 → ₹102 is a +2% return. |
| **Signal** | The strategy's decision for a day: 1 = "be invested", 0 = "stay in cash". |
| **Position** | What you actually hold that day. It is the signal, but one day *later* (see "lag"). |
| **Backtest** | Pretending to follow the strategy on old data and adding up the returns. |
| **CAGR** | Average yearly growth. "10% CAGR" means the money grew about 10% per year. |
| **Volatility** | How much the returns jump around. High volatility = a bumpy ride. |
| **Max drawdown** | The worst fall from a peak. −38% means at some point you were down 38% from your best. |
| **Buy-and-hold** | Buy the index once and never sell. The "do nothing" benchmark every strategy must beat. |

### The Sharpe ratio

**Sharpe = average return ÷ how bumpy the returns are**, scaled to a year.

It measures *return per unit of risk*. Two strategies can both make 10% a year, but the one
with the smoother ride has a higher Sharpe.

- Sharpe 0 = no better than cash
- Sharpe 0.5 = okay
- Sharpe 1 = very good
- Sharpe above 3 on daily data = almost certainly a bug or a cheat

In code: `mean(daily returns) / std(daily returns) × √252`. √252 converts a daily Sharpe
into a yearly one; 252 is the usual convention for trading days in a year.

Yearly return (CAGR) is different: it is measured over real calendar time. NSE actually
trades about 247 days a year, so assuming 252 would make every yearly return look a little
too high (by about 0.2 to 0.4 points a year in this project).

### The lag rule (the most important rule in the project)

The strategy decides using today's closing price, **after** the market has closed. So the
earliest you can act is the next day.

```
Day 1 close: signal says "buy"
Day 2:       you are invested, and you earn Day 2's return  ✓
Day 1:       you CANNOT earn Day 1's return, you decided too late  ✗
```

The engine always shifts the signal by one day. It refuses `lag = 0`, because that would
let you earn a move you only knew about after it happened.

---

## 3. The four mistakes and how each one is caught

### Mistake 1: Lookahead bias, "seeing the answer key"

**What it is:** the strategy accidentally uses information from the future.

**Two examples in the project (deliberately broken on purpose):**

1. `LEAKY_PEEK`: buys today if *tomorrow's* return is positive. Obviously impossible. Its
   backtest shows a Sharpe of 8.84 and 201% a year. That's how dramatic a leak can look.
2. `LEAKY_ZSCORE`: compares the price to the *average of the whole dataset*. That average
   includes future prices, so it is a sneaky leak. It is hard to spot by reading the code.

**How we catch it: the truncation test.**
Think of it as an exam rule: *"Your answer to question 5 must not change after you see
questions 6 to 10."*

1. Run the strategy on all the data and record its signals.
2. Cut the data off at some date (say 2015), so the strategy can't see anything after.
3. Run it again on the cut data.
4. Compare every signal up to 2015. If any of them changed, the strategy was using data
   from after 2015. **Caught.**
5. Repeat for 15 different cut dates.

An honest strategy gives exactly the same answers every time. This is not a guess or a
statistic, it's a proof.

**A lesson from building it:** the first version only compared the *last* signal at each
cut. `LEAKY_ZSCORE` slipped through, because the whole-data average only flips a few
signals and the last one usually isn't one of them. The fix was to compare the *whole*
history. After the fix it was caught with 440 changed signals. This is a good story to tell
in an interview: "My first test had a blind spot, I found it with a deliberately subtle
bug, and I fixed it."

**Quarantine:** a strategy that fails is removed from every other check, and its fake
numbers are shown separately. Without this, `LEAKY_PEEK` would "win" everything.

### Mistake 2: Ignoring costs

**What it is:** every trade in India costs money, and most backtests pretend it's free.

| Charge | What it is | Buy | Sell |
|---|---|---|---|
| STT | Securities Transaction Tax, a government tax | 0.1% | 0.1% |
| Stamp duty | State tax on buying | 0.015% | — |
| Exchange charge | NSE's fee (₹307 per crore) | 0.00307% | 0.00307% |
| SEBI fee | The regulator's fee | tiny | tiny |
| GST | 18% tax on the exchange + SEBI fees | tiny | tiny |
| Slippage | You don't get the exact price you wanted (an estimate) | 0.05% | 0.05% |
| DP charge | Fixed ₹15.34 each time you sell from your demat account (Zerodha; other brokers differ) | — | ₹15.34 |

A full buy-and-sell costs about **0.32%**. That sounds tiny, but the best strategy made 130
round trips over 17 years and paid **42% of its starting capital** in charges. Its Sharpe
fell from 0.88 to 0.69.

The DP charge is fixed in rupees, so it hurts small accounts more. You can change the
account size with `--capital`.

### Mistake 3: Selection luck, "the best of many coin-flippers"

**What it is:** imagine 1,000 people flipping coins 10 times each. A few will get 9 or 10
heads by pure luck. If you only report the best flipper, they look like a genius.

Testing 69 strategies and reporting the best one is the same trap.

**How we catch it: the Deflated Sharpe Ratio (DSR).**

1. A formula (from Bailey and López de Prado) works out: *"If all 69 strategies had zero
   skill, how high would the luckiest one's Sharpe be?"* That's the **luck threshold**.
   For our 69 strategies it is about 0.23.
2. It then asks: *"How likely is it that our best strategy's true Sharpe is above that
   luck threshold?"* It also accounts for how many years of data we have (more years =
   more confidence) and for markets having occasional extreme days ("fat tails").

Result: 98% probability of real skill, which passes the 95% bar. So the trend-following
edge on the Nifty is probably *real*. It's just small, as the next checks show.

**An important catch (found while double-checking the project):** the luck threshold
depends on how you count the "tries". Our 69 strategies are near-copies of each other
(average correlation 0.82), so really they are only about 2–4 different ideas.

- Count them as 69 *completely independent* tries → threshold 0.58 → only **68%** (fail)
- Use the spread of their 69 Sharpe ratios (the standard method, used in the report) → **98%**
- Count them as 2–4 genuinely different ideas → **97–99%**

Since the strategies really are near-copies, the realistic answers are the last two. But
be ready to say in an interview that the result depends on this choice. Knowing this is a
sign you understand DSR, not just the formula.

**PSR (Probabilistic Sharpe Ratio)** is the same calculation measured against 0 instead of
the luck threshold. DSR is "PSR, made stricter because we tried many things".

**Proof that it works:** one test creates 200 random strategies with zero skill. The best
one *looks* significant on its own (PSR above 95%), but DSR correctly says "no".

### Mistake 4: Overfitting, "memorising last year's paper"

**What it is:** you tune your strategy until it fits the past perfectly, but you have
really memorised the past's random noise. It's like memorising last year's question paper:
you score 100 on that paper and fail the real exam.

**How we catch it, way 1: Probability of Backtest Overfitting (PBO).**

1. Cut 17 years of history into 10 equal blocks.
2. Pick 5 blocks as "practice" and the other 5 as "exam".
3. Find the strategy with the best practice score.
4. Check where it ranks in the exam. Top half or bottom half?
5. Repeat for **all 252 ways** of choosing 5 blocks out of 10.
6. **PBO = how often the practice champion landed in the bottom half of the exam.**

- PBO near 0% = the winner keeps winning (good)
- PBO near 50% = picking the past winner is no better than picking randomly
- Our result: **43%**, which is close to random. That's a warning.

The report also shows a slope of **−0.76**: strategies that looked *better* in practice did
*worse* in the exam. That's the fingerprint of overfitting.

**How we catch it, way 2: walk-forward testing.**

This is the most honest number in the whole report. It copies exactly what a real trader
could have done:

```
2008–2011: look at all 69 strategies, pick the best one  →  trade it in 2011–2012
2009–2012: pick again                                      →  trade it in 2012–2013
2010–2013: pick again                                      →  trade it in 2013–2014
... and so on, every year until 2026
```

Each decision only uses the past. The traded years are then glued together into one track
record, with all costs charged, including the cost of switching strategies between years.

Result: Sharpe **0.62** and **6.1% a year**. Simply holding the Nifty made **11.3% a year**
over the same years. In 7 of the 14 years, last period's best strategy lost money.

**The confidence interval (bootstrap):** a Sharpe of 0.62 is an *estimate*. We reshuffle the
history 2,000 times in chunks of about one month and recompute the Sharpe each time. 95% of
the results fall between **0.09 and 1.15**. That interval stays above 0, so the result is
probably not pure noise, but the range is wide. We shuffle in month-long chunks, not single
days, because markets have calm months and crazy months, and single-day shuffling would
destroy that pattern.

---

## 4. What the final result means

| Question | Answer |
|---|---|
| Did any strategy cheat? | The 2 planted cheats were caught; the 69 real ones are clean |
| Do costs matter? | Yes, they remove about a fifth of the Sharpe |
| Is the trend-following edge real? | Probably yes (98% DSR; 68–99% depending on how tries are counted), but small |
| Can you find the best strategy in advance? | Not reliably (PBO 43%, slope −0.76) |
| Should you trade it instead of buying the index? | **No.** 6.1%/yr vs 11.3%/yr out of sample |
| Is there anything good about it? | Smaller crashes: worst fall −21% vs −38% for the index |

**The honest conclusion:** simple moving-average and momentum timing on the Nifty would
not have beaten simply holding the index after costs. The tool proves this with numbers,
instead of just showing a nice-looking backtest. That honesty is what makes the project
impressive.

---

## 4b. The 3D strategy landscape

**What it is:** a 3D map where every point is one strategy, SMA(fast, slow).

- **One floor axis** is the fast average length (5 to 100 days).
- **The other floor axis** is the slow average length (20 to 260 days).
- **The height** is the result: Sharpe ratio, yearly return, worst fall, or trades per year.
- **The grey sheet** is simply holding the Nifty. Points above it beat doing nothing.

That's 419 strategies in one picture. Think of it like a mountain range made of results.

**The variables you can change:**

| Control | What changes | What to look for |
|---|---|---|
| Height shows | Which result is the height | Trades per year shows which settings trade most |
| Fees slider | From no fees up to taxes + 30 bps slippage | The whole map sinks; fast-trading settings sink most |
| Years measured | All years, first half (2008–2017) or second half (2017–2026) | Whether the peak stays in the same place |
| Click a point | Selects those settings | Its results in all three periods |

**The key experiment: switch between the two halves.**

- In 2008–2017 the highest point is **SMA(100, 210)**, with a Sharpe of **0.91**.
- Switch to 2017–2026. The same settings drop to **0.22**, rank **359 of 419**, deep in a
  valley. The new peak, SMA(20, 50), is in a completely different part of the map.

That's overfitting you can *see*. If the best settings were real skill, the peak would stay
roughly in the same place. Instead the mountain range rearranged itself.

**Mountains vs spikes:** a single sharp spike surrounded by low ground is usually luck: tiny
changes to the settings destroy the result. A wide, high plateau is more trustworthy,
because many similar settings agree.

**How it's built:** `landscape.py` runs all 419 strategies under 6 fee levels and 3 time
periods (419 × 6 × 3, about 7,500 results, in a few seconds), stores the results as a grid, and writes
one HTML page. The page draws the 3D surface with Plotly, a free charting library, and
recomputes the findings in your browser whenever you move a control.

```bash
honest-alpha landscape --csv data/nifty50.csv --name "NIFTY 50" --out landscape.html
open landscape.html
```

**Interview line:** *"I mapped 419 settings in 3D and split history in half. The first
half's best setting ranked 359th in the second half, and the correlation between the two
halves was negative. That's overfitting made visible."*

---

## 4c. The survivorship study (the flagship result)

### The mistake, in one picture

Imagine judging a school's teaching by looking only at the students who are in the final
year today. The ones who failed and left are invisible, and so are the bright students who
joined from other schools in the last year and brought their good marks with them. The
school looks better than it was.

Backtests make the same mistake. Most people test "Nifty 50 stocks" by downloading
**today's** 50 stocks and running their strategy on 10 years of their prices. But in 2016
nobody knew which stocks would be in the Nifty in 2026. That shortcut:

- **adds future winners early.** BSE, Trent and Bharat Electronics joined the index only
  after their prices had risen 2.5 to 5 times in two years. A test on today's list holds them during
  that rise, which no one could have done.
- **drops past losers.** Yes Bank (removed March 2020 after its collapse), Vedanta, Zee
  and IndusInd Bank were in the index and then left, usually after falling. A test on
  today's list never sees those falls.

This is called **survivorship bias**: you only test the survivors.

### What we built

1. **The real index for every day since April 2016.** Start from today's 50 members and
   undo the 19 index changes one by one, newest first. Each change has two independent
   sources. The code checks every step: you can only "un-add" a stock that is a member and
   only "un-remove" one that is not. The result has 50 members every day, except 51 in
   2016–17 (Tata Motors and its DVR shares were both in the index then, which is what NSE
   announced). One small thing is not copied: when a member demerges a business, NSE puts
   the new company in the index for a few weeks until it starts trading (Jio Financial
   Services in July–September 2023). Here that value simply stays in the parent stock.
2. **Prices for all 78 stocks**, including ones that no longer exist. The free data source
   deletes a stock when it is merged or renamed (HDFC Ltd, Zomato), which is the same bias
   again. So the build script digs the deleted files out of the source's git history.
3. **Demerger fixes.** When Tata Motors split off its truck business in October 2025, the
   price went from ₹660 to ₹400 overnight. Nobody lost money (they got shares of the new
   company), but a backtest would see a 39% crash. Seven such events are fixed using the
   exchange's own adjustment price.
4. **A many-stock portfolio engine.** Money is split into 50 equal "slots", one per stock
   in the index that day. A slot holds its stock when the strategy says "buy" and sits in
   cash otherwise. Cash earns the RBI repo rate, because in real life it would sit in a
   liquid fund. Every buy, sell and index change pays the Indian charges.
5. **28 retail strategy settings** across 8 families people actually use: Supertrend, EMA
   crossovers, golden cross, RSI, MACD, Bollinger bands, breakouts, and "price above its
   moving average". Every one passes the lookahead test.

### What we found

| | Yearly return |
|---|---:|
| Buy all 50 equally, **today's** stocks (the shortcut) | 19.1% |
| Buy all 50 equally, stocks **really** in the index | 11.9% |
| Cash at the repo rate | 5.6% |

- **The shortcut alone adds 7.2 points a year.** ₹1 becomes ₹6.34 in the shortcut test and
  ₹3.28 in reality. The shortcut was ahead in every single calendar year.
- **Where the extra comes from:** today's members earned 45% a year in the years *before*
  they joined the index. Stocks that later left earned −0.7% a year while they were in it.
  In the year before each change, added stocks had risen a median of 49% (27 of 28 rose)
  and removed stocks had fallen a median of 16%.
- **The strategies:** in the usual test (today's stocks, no fees), 24 of the 28 settings
  look better than buy-and-hold on Sharpe ratio. In the honest test, after fees, only 1
  does (just barely), and none earns more money than buy-and-hold.
- **The best-looking setting**, "price above its 50-day average", drops from 16.5% a year
  to 7.5%. It trades so often that fees eat about 3.7 points a year.
- **Picking the best of the last 3 years**, every year, earned 4.6% a year. That is less
  than cash.

### How we know the numbers are right

- An equal-weight portfolio of our rebuilt members moves almost exactly with the real
  Nifty 50 index (daily correlation 0.955).
- A completely separate script, written without using any of the project's code, worked
  out the main numbers again from the raw files, including one strategy (RSI) coded from
  scratch. Every number matched to within 0.01 percentage points.
- 57 automatic tests check the engine, the membership dates, the data and every strategy.

```bash
honest-alpha survivorship --out survivorship.html --json survivorship.json
open survivorship.html
```

**Interview line:** *"Testing on today's Nifty 50 stocks adds about 7.2 percentage points a
year to buy-and-hold. I rebuilt the index for every day since 2016, recovered the deleted
stocks from git history, and re-tested 28 popular retail settings. Under the usual
shortcut 24 of 28 look better than buy-and-hold; honestly, after Indian fees, none of
them earns more."*

---

## 5. Every file, explained

Read the files in this order. Each one is short.

| File | What it does | The key idea to understand |
|---|---|---|
| `data.py` | Loads the CSV and checks it | It refuses missing prices instead of guessing them, because a guess can leak information |
| `strategies.py` | Defines the strategies | `sma_crossover(fast, slow)`: invested when the short average is above the long average. Also contains the two deliberate cheats |
| `engine.py` | Runs a backtest | `positions = signal.shift(lag)`: the one-day delay. `net = gross − costs` |
| `costs.py` | The Indian fee calculator | Buy and sell rates are different (stamp duty is buy-only); the DP charge is fixed in rupees |
| `lookahead.py` | The cheating detector | `truncation_test`: cut the data, re-run, compare the whole history |
| `metrics.py` | Sharpe, CAGR, drawdown, PSR, DSR | `expected_max_sharpe`: the luck threshold for N tries |
| `overfitting.py` | PBO | Splits history into 10 blocks and tries all 252 practice/exam splits |
| `walkforward.py` | Year-by-year honest testing | Glues together *positions*, then recomputes costs |
| `bootstrap.py` | Confidence interval | Reshuffles month-long chunks 2,000 times |
| `audit.py` | Runs everything in order | Quarantine first, then naive → costs → luck → overfit → walk-forward → verdict |
| `report.py` | Builds the HTML report | Every chart has a table of numbers. No timestamps, so re-running on the same computer gives the identical file; on another computer the numbers are identical, though chart layout can shift slightly with the fonts installed |
| `landscape.py` | The 3D map | Runs every SMA(fast, slow) pair under every fee level and period, then writes an interactive page |
| `universe.py` | The real index on each day, and the many-stock engine | `point_in_time_members` walks back from today and checks every step; `slot_weights` splits money into equal slots |
| `retail.py` | The 28 retail strategies | Each takes a table of prices for all stocks and returns 1 (hold) or 0 (cash) per stock per day; `panel_truncation_test` checks them for lookahead |
| `survivorship.py` | The survivorship study | Runs everything on both universes, with and without fees, plus DSR, PBO and walk-forward |
| `survivorship_report.py` | The study's HTML report | Charts and tables, all recomputed from the data every run |
| `scripts/build_nifty50_panel.py` | Rebuilds the stock price file | Recovers deleted stocks from git history, pins every file to an exact version |
| `cli.py` | The terminal command | `audit`, `landscape`, `survivorship` and `leak-demo` |
| `tests/` | 119 automatic checks | Each statistic is tested on a case where we already know the right answer |

### The "known-answer" testing idea

You can't test a statistics tool on real data, because you don't know the right answer.
So the tests build fake situations where the answer is known in advance:

- **Pure random prices:** nothing can be predicted, so no strategy should be called skilful.
- **One planted "real edge" among 30 random strategies:** PBO must be near 0%.
- **50 pure-noise strategies:** PBO must be near 50%.
- **Flat prices, buy once and sell once:** the loss must equal exactly the buy fee + sell fee.
- **Change prices after a training window:** that year's choice must not change.

---

## 6. Running it on your laptop

**Mac:** open Terminal and run these one by one (put a space after `cd`, then drag the
`honest-alpha` folder into the window):

```bash
cd /Users/YOUR-NAME/Downloads/honest-alpha
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
honest-alpha audit --csv data/nifty50.csv --name "NIFTY 50" --with-leaks --out report.html
open report.html
honest-alpha landscape --csv data/nifty50.csv --name "NIFTY 50" --out landscape.html
open landscape.html
honest-alpha survivorship --out survivorship.html --json survivorship.json
open survivorship.html
```

`pytest` should say `119 passed`. The survivorship command takes a few seconds.

In every new Terminal window, `cd` into the folder and run `source .venv/bin/activate` again.

**Windows:** install Python 3.12 from python.org and tick **"Add Python to PATH"**. Open
**Command Prompt** in the project folder, then run:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
honest-alpha audit --csv data/nifty50.csv --name "NIFTY 50" --with-leaks --out report.html
start report.html
pytest
```

The commands below are the same on both, except Mac uses `open` where Windows uses `start`.

4. Experiment. Change one thing at a time and see how the verdict changes:

```bat
honest-alpha audit --csv data/nifty50.csv --slippage-bps 20 --out report_highslip.html
honest-alpha audit --csv data/nifty50.csv --capital 50000 --out report_small_account.html
honest-alpha audit --csv data/nifty50.csv --train-days 504 --test-days 126 --out report_fast.html
honest-alpha leak-demo
```

5. Your own data (for example a CSV downloaded from NSE or MCX). Indian sites write dates
   day-first, like `13-04-2026`, so add `--dayfirst`:

```bat
honest-alpha audit --csv copper.csv --price-col Close --name "MCX Copper" --dayfirst --out copper.html
```

If you forget, the tool usually works it out. When the dates could genuinely be read
either way (like `01-02-2026`), it stops with a clear message instead of guessing wrong.
You need at least about 1,070 trading days (a little over 4 years) for the default
settings.

---

## 7. Putting it on GitHub

1. Create a new **empty** repository on github.com named `honest-alpha` (no README, no
   license, no .gitignore: the project already has them).
2. In Terminal, inside the project folder:

```bash
cd /Users/Agastya/Downloads/honest-alpha
git init
git add .
git status            # check: no .venv, no __pycache__, no .DS_Store in the list
git commit -m "Backtest auditor for Indian markets, with a NIFTY 50 survivorship study"
git branch -M main
git remote add origin https://github.com/ACftw123765/honest-alpha.git
git push -u origin main
```

   When Git asks for a password, GitHub needs a **personal access token**, not your
   account password (GitHub → Settings → Developer settings → Personal access tokens).
   If `git commit` complains that it doesn't know who you are, run
   `git config --global user.name "Agastya Chavan"` and
   `git config --global user.email "<the email on your GitHub account>"` first.

3. Open the **Actions** tab on GitHub. The test workflow runs automatically and the CI badge
   at the top of the README turns green.
4. Pin the repository on your GitHub profile.
5. Add the description: *"Audits trading backtests for lookahead bias, Indian costs, luck
   and overfitting. Includes a point-in-time survivorship study of the Nifty 50."* Add
   topics such as `quant`, `backtesting`, `nifty50`, `survivorship-bias` and `python`.

---

## 8. Interview questions you should be ready for

Practise answering these out loud, in your own words.

**Q: What does your project do?**
It audits trading backtests. It measures separately how much of a backtest's performance
comes from lookahead bias, missing costs, selection luck and overfitting, and gives an
honest out-of-sample number.

**Q: What did you find?**
On 17 years of Nifty data, the best of 69 trend strategies showed a Sharpe of 0.88. After
Indian costs and honest walk-forward selection it was 0.62. Out of sample it made 6.1% a
year, while simply holding the index made 11.3%. So simple timing didn't beat buy-and-hold,
although it did reduce the worst crash from −38% to −21%.

**Q: How do you detect lookahead bias?**
The truncation test. I run the strategy on data cut off at a date and check that no
earlier signal changes compared with the full-data run. My first version only checked the
last signal and missed a full-sample normalisation leak, so I changed it to compare the
whole history.

**Q: What is the Deflated Sharpe Ratio, and why not just use the Sharpe ratio?**
If you test many strategies, the best one looks good by luck. DSR works out the Sharpe the
luckiest of N skill-free strategies would reach, then asks how likely it is that our
strategy beats that, adjusting for sample length, skew and fat tails.

**Q: What does a PBO of 43% mean?**
In 43% of the 252 ways of splitting history into practice and exam halves, the practice
winner finished in the bottom half of the exam. Close to 50% means picking the past winner
is about as good as picking at random.

**Q: Why a block bootstrap and not a normal bootstrap?**
Market volatility clusters: calm periods and crazy periods. Shuffling single days destroys
that clustering and makes the confidence interval look narrower than it really is.
Month-long blocks keep it.

**Q: What is survivorship bias, and how big was it here?**
Testing only on stocks that survived to today. Today's Nifty 50 stocks, bought equally
since April 2016, earned 19.1% a year; the stocks that were actually in the index earned
11.9%. So the shortcut adds 7.2 points a year, and the gap was positive in every year.

**Q: How did you get historical index membership? NSE doesn't publish it as a dataset.**
I started from today's 50 members and walked back through the 19 changes since 2017, each
with two independent sources. The code refuses an inconsistent step, the result has
50 members every day (51 in 2016–17, which matches NSE's announcements), and an
equal-weight portfolio of those members has a 0.955 daily correlation with the real index.

**Q: Where does the bias come from?**
Two groups. Today's members held in the years before they joined earned 45% a year: a
stock usually joins after a big rise (a median of 49% in the year before joining). Stocks
that later left earned −0.7% a year while in the index: they usually leave after a fall
(a median of −16% in the year before leaving). The shortcut includes the first group and
drops the second.

**Q: The data source deleted HDFC Ltd and Zomato. How did you handle that?**
Deleting delisted or renamed stocks is survivorship bias inside the data itself. I
recovered those files from the repository's git history with a partial clone and pinned
every file to an exact commit, so the price file always rebuilds the same way.

**Q: Why does a demerger matter?**
On the Tata Motors demerger the price fell from ₹660 to ₹400 overnight, but holders got
shares in the new company, so nobody lost 39%. Unadjusted, a strategy that happened to be
out of the stock that day would look smart. I adjusted seven events using the exchange's
price-discovery price and a test checks that none still looks like a crash.

**Q: Why let cash earn interest?**
A strategy that is out of the market half the time would keep that money in a liquid
fund. Giving cash 0% unfairly punishes strategies. I used the RBI repo rate on each day
and measured Sharpe on the return above it. Even so, none of the 28 settings beat
buy-and-hold on return.

**Q: Which kind of strategy was hurt most by the survivor shortcut?**
Trend-following ones (moving-average filters, EMA crossovers, Supertrend) lost about 4.3 to
5.1 points a year; mean-reversion ones like RSI and Bollinger lost about 1. A likely
reason: trend rules hold stocks while they are rising, and the survivor list is made of
stocks that rose.

**Q: What are the limitations?**
The index itself isn't tradable, so I used stock delivery costs as an approximation. In
the survivorship study, prices exclude dividends (which would widen the gap against the
strategies), daily rebalancing back to equal slots is not charged, membership comes
from news sources rather than NSE's own files (checked as described above), and the
few-week index stays of newly demerged companies are not modelled separately. The 69
strategies are highly correlated, so the DSR result depends on how you count the tries: 98% with
the standard method, but only 68% if you wrongly treat them as 69 independent tries. Execution is at the
next day's close, with no market-impact model.

**Q: What would you build next?**
Extend the survivorship study to the Nifty 500, where far more stocks enter and leave, so
the bias is probably larger. Add dividends. And a cost model for MCX metal futures, so I can
audit copper and aluminium strategies, which connects to my metallurgy background.

**Q: Did you use AI tools?**
Answer honestly. A good answer: *"Yes, I used an AI assistant to help write and debug the
code. I chose the design, I understand and tested every part, and here's a decision I'd
make differently now..."* Interviewers respect honesty. What they don't respect is a
project the candidate can't explain.

---

## 9. Make it more yours (strongly recommended)

The best way to truly own this project is to extend it yourself:

1. **MCX copper.** Download daily copper futures prices to a CSV and run the audit. Write
   up what you find. *(Easy, about 1 hour.)*
2. **A futures cost class.** Copy `IndianEquityDeliveryCosts` into a new
   `McxFuturesCosts` with commodity-futures charges. *(Medium.)*
3. **A new retail strategy.** Add one more family to `retail.py` (for example Parabolic
   SAR or a Stochastic oscillator), add it to `retail_grid()`, and check that it passes
   the panel truncation test and how it does in the survivorship study. *(Medium.)*
4. **Effective number of trials.** Cluster the strategies by return correlation and use the
   number of clusters as N in DSR. *(Harder, and very impressive in quant interviews.)*

Each one gives you a commit you wrote yourself and a story to tell.
