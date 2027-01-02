# Stock Intelligence Terminal 4.5

A private Streamlit dashboard for three independent NSE cash-equity paper portfolios and separate stock option paper tests. The encrypted After close report works without a broker. The [FYERS setup guide](OPTIONS.md) explains how to enable private stock option quotes from your phone. All live feeds are off until configured. The app cannot place orders.

## Six screens

| Screen | What to check |
|---|---|
| Portfolios | Cash available, invested amount, daily P&L, holdings, next review and any pending simulated trades |
| Performance | Daily valuations, return, maximum drawdown, dividends, model tax, gross Nifty 500 TRI and CSV export |
| Trade history | Opening fills, quantities, fees, skipped orders, share changes, dividends, realised profits and CSV export |
| AI strategy lab | A separate regression tree, chronological test and the last 60 research snapshots |
| F&O scanner | Five-minute Smart Money reversals, original calls and puts, entry levels, stops, targets, observed FYERS paper trades and separate daily intraday versus swing results. See the [options guide](OPTIONS.md). |
| Swing research | Daily Smart Money, a same-start cash comparison, historical consistency checks and three exits on matched stock options. See the [swing study](SWING.md). |

The previous scanner pages, study menus, sample lists, screeners, provider-specific prototypes and their daily jobs are retired. Earlier versions remain in Git. The first successful 4.0 run retains prior forward records, the ranking journal, regime log and AI rule history inside the encrypted file. It creates three new ₹5,00,000 accounts. Earlier backtests and paper balances have no effect on the starting values.

## Smart Money paper studies

- **Swing research → Forward comparison** compares the three ten-session cash rules over shared dates after costs. It shows missed reviews and skipped entries, and withholds returns if a closing value is missing.
- **Swing research → Smart Money** shows the daily cash test and replay beside the earlier rules. Its account starts with the first new successful 4.5 close.
- **F&O scanner → Smart Money · 5-minute F&O** runs while the signed-in FYERS tab is active. The scanner checks the stock first. Only a confirmed Strong Low reversal can open a simulated call. Only a confirmed Strong High reversal can open a simulated put. Open the report again after close on the same device to settle timed exits.
- The Python adaptation of [Smart Money Concepts © LuxAlgo](https://www.luxalgo.com/library/indicator/smart-money-concepts-smc/) in [services/smc.py](services/smc.py) is distributed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). It implements internal breaks and strong swing levels for noncommercial research. The paper entry, sizing and exit rules are specific to this project.

## Daily operation

After saving a new encrypted report, the workflow checks the dates and status of the cash portfolios, stock options, swing studies, Smart Money cash test and AI research. Look for **Screener components incomplete** in the run warnings even when the workflow succeeds. It lists the affected studies without printing their results. A current report with no signals is healthy. This check cannot see the live FYERS journal on your device.

Open the app with the existing report password. Keep the repository secret SCAN_PASSWORD unchanged. Never use a broker password. The weekday workflow is scheduled for 17:37 India time. If triggering manually, use the default settings on main after market close. A repeat of a saved session does nothing. There is no small-list mode.

GitHub updates only data/latest.scan. The app checks for a new encrypted file when it reruns and prompts for the report password again. A failed update leaves the prior file intact. Check the saved session before reviewing results. Review decisions can only be created on the day they are observed. At the next run the engine applies the opening print to the previously saved decision. It can catch up valuations and settle existing plans after a missed session. It records missed normal reviews and does not recreate them with hindsight. During an outage there is no new drawdown order. The next available live close checks the brake.

If there is no prior report, accounts begin at the first accepted close. A full-price-history refresh does not backdate the account opening. The app reports annualised figures only after a year. Research targets are annualised net growth over 20%, maximum drawdown below 20%, and an annualised lead over the gross Nifty 500 TRI of more than five percentage points. These are evaluation criteria. Future results are unknown.

## Fixed rules

- Rank ordinary NSE cash equities by 126-session median traded value, using close times volume and at least 100 observations. Consider the top 500. Require EQ, close of ₹80 or higher, 20-session mean traded value of ₹15 crore or more, close above the 200-session average, and 14-session exponentially smoothed true range no higher than 5.5% of close. Block flagged events and unusual unexplained opening gaps for 252 sessions. Require 253 consecutive closes.
- For split- and bonus-adjusted simple returns r126 and r252, rank by (r126 / √126 + r252 / √252) / (2 × sample standard deviation of 252 daily returns). Break ties in identity order. Retain eligible holdings through rank 60 and fill vacancies in rank order, allowing five backups. The first nine ISIN characters identify a security across many face value changes. This may not resolve every restructuring.
- Monthly momentum and weekly momentum review at the last session of their period. Target cash if the Nifty 50 closes at or below its 200-session average. Otherwise allow 20 names with initial allocations of 5%. Retained positions are not rebalanced to equal weights.
- Monthly with risk controls uses the same cash rule. Allow 20 names if the index is above the 50-session average and that average is above the 200-session average, otherwise 10. New weight equals 5% × 3% / ATR fraction, bounded at 2.5% and 6.25%. At a 12% decline from the control high, plan exits and pause buys for 20 sessions. Restart the control high after the pause. The reported all-time drawdown never resets.
- Set whole-share quantities at the review close, adjust for recorded share changes, sell before buying, and limit purchases to available cash. Slippage is 0.10% per side. Buy fees are 0.001 + 0.00015 + (0.0000307 + 0.000001) × 1.18 of traded value. Sales exclude 0.00015 and add ₹15.93 per disposal. The assumed tax reserve is 20% of positive realised gains after model loss carry and transaction-levy addbacks. It stays in equity until the March fiscal debit and is unavailable for purchases. The assumptions support comparison only.
- Model cash dividends on the ex-date for shares already held. This assumes immediate availability. Dividends remain in cash until invested by the portfolio rules. The gross benchmark reinvests dividends. Fills assume opening liquidity and immediate cash reuse. Trading limits, settlement delays, impact, fractional entitlements and actual tax can cause material differences.
- A missing opening print can skip a purchase. Missing held prices, ambiguous entitlements or extreme unexplained gaps on held securities stop publication for review. No automatic merger, delisting or extraordinary distribution settlement. Inspect the exchange records and repair the input before resuming. Delayed and revised data can change future ranks. Past saved decisions remain frozen.

## Inputs and model

The warm-up manifest verifies 2025 and 2026 [TejHQ equity and action files](https://huggingface.co/datasets/tejhq/indian-markets/tree/48bd739ac22fc2f22381652dc7e913d3e5f257df), [Nifty 50 history](https://github.com/kaushikghoshindia/NSE500Tracker/tree/12c39e801040e41e0ef2001f8027f4468e7fa697/data/indices) and [NSE cash bhavcopies](https://www.nseindia.com/all-reports) through 29 December 2026. Later inputs use daily exchange files, [NSE corporate actions](https://www.nseindia.com/companies-listing/corporate-filings-actions) and [NSE Indices historical data](https://www.niftyindices.com/reports/historical-data). The Nifty 50 is a market condition only. The benchmark uses exactly dated gross Nifty 500 TRI levels. Missing levels are retried on later sessions. Prices never stand in for TRI.

Review the [2027 NSE trading calendar](https://nsearchives.nseindia.com/content/circulars/CMTR78111.pdf) for later changes, including special hours on 29 October. Update the calendar before 2028. Public data sources can change or be inaccessible from some runners. The system needs the public history, verified exchange quotes and a valid password to advance.

The lab independently fits a depth-three decision tree on historical ten-session price returns from the next opening price, with fees and slippage on an assumed ₹25,000 position. The highest training-mean leaf is compared with the eligible sample over the last 120 sessions. Signals are spaced ten sessions apart, and training outcomes end before test signals. Test samples across days overlap. Cash dividends and tax are excluded from this diagnostic. The AI has no connection to the account rules.

## Local checks

Use Python 3.12. The tests run offline with temporary encrypted fixtures.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m streamlit run app.py
```
