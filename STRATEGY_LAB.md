# Stock Intelligence Terminal 1.5

This upgrade adds **Market & sectors** and **Trade history**, and expands **AI strategy lab**. The existing seven screeners, fixed **Swing strategy** and **Daily report** work independently. All results are for paper research on NSE and BSE cash equities. Angel One orders remain disabled. The strategy models run locally inside the existing after-close job without a paid AI service.

## Update from Version 1.4 on Android

1. In Files, rename the downloaded ZIP to `stock_intelligence_terminal_mvp.zip` if Chrome or Library added a number. Keep it zipped. The extraction workflow listens for this exact name.
2. [Upload the ZIP to the repository root](https://github.com/utkarshpande5-dot/stock-intelligence-platform/upload/main) and tap **Commit changes** on **main**. Only upload this ZIP. Keep the existing workflow, SCAN_PASSWORD secret and SCAN_SCOPE variable unchanged.
3. Wait for a green **Extract project ZIP** run in [Actions](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions). The extraction step removes the ZIP. Refresh the [terminal](https://stock-intelligence-platform-fvcw7c2exycbpuec9bsphk.streamlit.app/) and check for **Version 1.5**. Older reports still open, but new screens need an updated report.
4. Run [After close](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions/workflows/after-close.yml) once on **main** with **configured**, or wait for the next weekday job scheduled for 5:37 pm IST. Your configured directory scope preserves the opportunity to replay the earlier directory report. Avoid a starter scan first. Avoid overlapping manual and scheduled runs.
5. Open **Data mode → Trade history**. Unlock with your report password privately. If available, choose **Version 1.4 replay**. Look at **Lowest result** and the warning or confirmation about totals. Then open **AI strategy lab → Walk-forward tests** and **Market & sectors**. Use **Lock report** when you finish.

If the site still displays old results, compare the session and scan start time with the latest workflow log. The workflow can preserve a previous report if prices are stale, if a same-session scan covers fewer screenable listings, or if a run fails. The scheduled run checks for a new session. It can start late. There is no need to create a new repository or change the password.

## Investigate a large paper loss

The older report held an aggregate summary and a rule, with no ticker-level trade log. On the first eligible run with the same scope, the app applies the saved thresholds and dates to refreshed history. It compares the reconstructed summary against the saved figures, then retains that reconstruction across subsequent same-scope reports. If the summaries differ, the displayed trade may differ from the original. Even matching totals cannot prove each trade is identical. The replay requires a saved 1.4 AI rule, compatible settings and sufficient history.

Choose **Losses beyond 1 R** or **Opening gaps through stop**. Compare the stop with the exit-day open and previous close. Look at split, dividend, date-gap and same-bar flags. They are clues to check against the chart and corporate action records. Missing records, price adjustments and jumps in the opening price can all affect this review. Filters only change the table and CSV. The totals always describe the selected test.

Profit factor is total positive net R divided by absolute total negative net R. A dash indicates no recorded losses. Maximum drawdown measures the largest drop from a peak in cumulative closed-trade R, starting at zero and grouping trades by exit date. Positions in different shares can overlap. This calculation ignores portfolio size, open positions and capital limits. It cannot measure drawdown in your demat account.

## How the strategies compete

Each completed scan fits small regression trees using earlier observations. A tree selects up to three conditions for its highest-mean training branch. It can adjust indicators and thresholds within a family. It cannot change risk limits, generate executable code or submit orders.

| Family | Entry filter before the tree |
| --- | --- |
| Breakout | Close above the prior 20-session high and volume at least equal to the previous 20-session average |
| Pullback | Five-session return at most −2% with EMA 50 above EMA 200 |
| Momentum | Positive five-session return, at least 5% over 20 sessions and close above EMA 50 |
| Reversal | Positive session after a decline over the preceding four sessions, with a close in the top 40% of the day's range |

The common filter requires 200 usable daily bars, close of at least ₹20 and above EMA 200, 20-session average volume of at least 50,000, valid features, positive ATR and enough price distance for a positive stop. For historical observations, NSE takes precedence if both exchanges provide usable trades for an ISIN. Current listings are checked separately and deduplicated after matching. The independent fixed breakout also requires a rising EMA 50 above EMA 200, close above EMA 50 and the previous 20-session high, at least 1.5× normal volume and a close in the top quarter of the range.

1. Each family gets three consecutive 120-calendar-day tests. Each fit uses the preceding 720 calendar days. A full ten-bar outcome horizon must fit within its period, even for early exits. Each method reserves ten bars per security. Fitting requires 300 examples across at least 60 signal dates and five securities.
2. Each development test needs 20 completed trades on ten dates in five securities. A family needs all three valid periods, at least two positive periods and a positive average of the three period means after assumed costs. The highest qualifying average advances.
3. The selected family is refitted on the 720 days preceding the final 180-day test. Only this family gets that final evaluation. If none qualified, the app shows the leading candidate for diagnosis and withholds its watchlist.
4. The selected branch needs positive training results, at least 40 final trades across 20 dates and ten securities, five or more trades with a positive mean in each half, and a higher mean than the common filter. Incomplete attempts, more than 10% missing sessions, a report over four days old when built, calculation failures or no eligible listings can also block release. The system never tries a runner-up after a failed final test.

**Rule history** keeps up to 20 session and scope summaries. Repeating a session with the same scope replaces its summary. Each successful fit moves the windows forward with the session. Successive scans reuse much of the same history. A passing result is a paper experiment. Repeated tests, today's stock directory, missing and delisted shares, provider revisions and data gaps can bias the results.

## Paper fills and costs

Entry is the next available open within 0.5 ATR of the signal close. ATR is the 14-bar simple average true range. The stop sits 1.5 ATR below the fill. The example assumes round-trip costs of 0.30% of entry per share. One planned risk unit (R) equals the stop distance plus this cost. The target is the fill plus 2 R plus cost, for a modeled 2 R after costs. An opening gap below the stop uses the lower open. Target gaps receive only the target. When both levels trade within one bar, the stop counts first unless the open already cleared the target. Remaining trades exit at the tenth usable bar's close. Actual costs, liquidity and fills can differ.

## Read the market context

- Breadth uses current-session histories with at least 200 bars and complete context inputs. It includes less liquid shares. Each ISIN counts once, preferring NSE. Bullish means at least 60% above EMA 50 and at least 60% above EMA 200 with a positive median 20-session return. Bearish requires both percentages at or below 40% and a negative median. Other combinations are sideways. A small sample under 30 securities or a coverage blocker gives an unavailable regime.
- Sector strength subtracts the universe median 20-session return from the sector median in percentage points. Groups with fewer than five securities receive no score. Current [Nifty 500](https://archives.nseindia.com/content/indices/ind_nifty500list.csv) and [Nifty Microcap 250](https://archives.nseindia.com/content/indices/ind_niftymicrocap250_list.csv) industry labels cover only part of the directory. Missing classifications remain unmapped. You can add an optional `data/sector_map.csv` with columns `ISIN Code,Industry` for public classification overrides.
- Volume of at least 2× the previous 20-session average is flagged. The 20-session Chaikin money flow indicator labels values of +0.10 or more as buying pressure and −0.10 or less as selling pressure. This proxy cannot identify actual buyers or sellers.
- Weekly direction uses the latest completed Friday week against EMA 10 and its slope. Daily uses close against EMA 20 and EMA 20 against EMA 50. Hourly uses the last full hour ending at 3:15 pm IST against EMA 20 and its five-bar slope. The short final interval is excluded. All six full hourly bars plus enough recent history are required. Missing checks stay unknown.
- After attempting the whole scan, the workflow checks up to 12 distinct setups, starting with released AI candidates, then fixed breakouts. It stops starting new checks after 90 seconds or two consecutive unavailable responses. Use **Check hourly confirmation** for any other listed ticker. Market regime, current sectors and hourly checks provide context only. Daily, completed weekly and money flow features can enter training.

## Maintenance

Risk and time settings live in `screeners/swing.py`. The four filters and competition live in `screeners/competition.py`. Context calculations live in `services/context.py`. Existing dependencies and scheduled workflow are unchanged. Run `python -m unittest discover -s tests` from the project root after edits. Results depend on data availability and your existing hosting and runner allowances. No additional paid API or broker credentials are needed.

Background reading includes [time-ordered evaluation](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) and [the limits of performance claims](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins-47). The code uses custom calendar boundaries and requires complete trade horizons.
