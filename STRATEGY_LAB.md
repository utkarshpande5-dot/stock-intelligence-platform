# Stock Intelligence Terminal 1.4

This update adds **Swing strategy** and **AI strategy lab** to Data mode. Your seven existing rules still run independently. The Daily report also has **Scan coverage**, a count-only CSV export and shortlist filters. No paid model, API key, broker login or new workflow is required. Research only. There is no order placement.

## Install from Android

1. Save the ZIP as `stock_intelligence_terminal_mvp.zip`. If Chrome appends a number, rename the download in Files. Keep the ZIP intact.
2. Use [Upload files on main](https://github.com/utkarshpande5-dot/stock-intelligence-platform/upload/main). Upload the ZIP at the repository root and commit. Leave the password secret and your directory setting unchanged.
3. Check [Actions](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions) for a successful **Extract project ZIP** run. It unpacks the update and removes the ZIP. Verify the website shows Version 1.4 after the deployment finishes.
4. For immediate results, open [After close](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions/workflows/after-close.yml), select **Run workflow**, leave the branch on **main** and listings scope on **configured**, then launch once. Alternatively wait for the next scheduled run. Avoid overlapping a manual request with a scheduled scan. GitHub may start a job later than scheduled.
5. Open the [terminal](https://stock-intelligence-platform-fvcw7c2exycbpuec9bsphk.streamlit.app/). Select **Daily report** and unlock it with the existing report password. Never share the password. The three private views share the same lock in a browser session. Select **Lock report** when finished.
6. Use **Swing strategy** to see the fixed rule and **AI strategy lab** for the learned conditions, historical comparison and version history. The two new views need a report generated after this upgrade. They use the latest saved scan and show its date and coverage.

A missing session can be a data issue. A listing below a price or volume filter is a deliberate exclusion. The **Scan coverage** panel separates those reasons. Some unresolved inputs apply to more than one rule. Download the count-only summary to discuss coverage without sending the underlying listings.

## How the two strategies work

Both screens use NSE and BSE cash equities only, with at least 200 usable daily bars, the scan's minimum close and 20-bar average volume, a close above EMA 200, a positive 14-bar simple average true range and enough price distance for a positive stop. All of the required price and volume features must be available. The fixed strategy and the AI can select different shares. They can also find no setups.

**Fixed breakout.** Today's completed close must exceed the highest high of the prior 20 sessions. EMA 50 must exceed EMA 200 and its own value 20 sessions ago. Close must be above EMA 50. Volume must be at least 1.5 times the previous 20 sessions' mean. The close must be in the top quarter of the day's range.

**AI rule.** A local regression tree learns thresholds on up to ten quantities derived from price and volume. These include momentum, the distance from the previous high, relative volume, close location, range contraction, ATR and EMA relationships. A path can contain at most three conditions. The branch with the highest mean net result in training becomes the candidate. The model never writes or executes generated Python. It cannot change the risk controls or send orders.

**Paper execution.** Both use the same test. The next available open must be within half an ATR of the signal close. Otherwise the setup is skipped. A stop is 1.5 ATR below entry. The assumed round-trip cost is 0.30% of the entry value per share, configurable and illustrative. One planned unit of risk (R) equals the stop distance plus that cost. The target equals the fill plus twice R plus that cost. With exact fills this models 2 R net at the target and −1 R at the stop. A stop gap can lose more than planned. Exit on the tenth usable bar's close if neither level is hit. On an ambiguous bar assume the stop first, except when the open already cleared the target. No stop or target is guaranteed.

## How automatic updates work

The existing after-close workflow collects the same historical bars already fetched for screening. There is no second round of requests for training. Each successful eligible run refits on a rolling 720-calendar-day window and tests the chosen rule on the following 180 calendar days through the report date. As time advances, the windows move. Recent trades stay outside training until they move out of the test window. The full 10-bar outcome window must fit within its period, even if a trade exited early. The same security is sampled at most once in 10 bars per method. For historical examples NSE takes precedence when both venues provide usable cases. Current signals are tested separately and then deduplicated by ISIN, preferring NSE if both passed.

The tree needs 300 filled training examples across at least 60 dates and five securities. Each leaf needs at least 60 training samples or 5% of the training set, whichever is greater. To release a paper watchlist, the candidate needs:

- A positive training mean and at least 40 later trades across 20 dates and 10 securities.
- Five or more trades and a positive after-cost mean in each half of the later period.
- A higher mean R in the later test than the common eligibility filter without a strategy rule.
- A complete attempt of the requested universe, at most 10% without a session, no recorded strategy calculation errors and current eligible listings.

These are conservative design choices for experimentation. A withheld watchlist can be a normal outcome. No previously selected rule is silently substituted. The latest encrypted report stores up to 20 session and scope summaries, with rule conditions and a version identifier. Repeated runs of a given scope and session replace that summary. The existing report protection can retain an older file on a failed run, missing same-day prices, or fewer screened listings for the same scope and session. Check the displayed session date.

## Limitations and maintenance

Historical simulations cannot establish profitability. The test period is reused across runs. There is no independent live trading record. Today's directory, missing shares, stale price histories, unadjusted OHLC, corporate actions, unavailable opening prices, skipped sessions, fill assumptions and low liquidity can bias results. The statistics measure individual simulated trades and do not model portfolio capital, overlapping exposure across securities, taxes or actual broker charges. Win rate is a historical fraction, never a forecast. Confirm prices and dates independently. Angel One is disabled.

The editable defaults live at the top of `screeners/swing.py`. Change one setting at a time, run the offline checks with `python -m unittest discover -s tests` and generate a fresh report. Existing reports keep their own configuration. Do not upload raw reports, private client information or passwords to the repository. This patch overlays the user's installed 1.3 project and retains its other modules, encrypted file and workflows.

- [Decision trees for regression](https://scikit-learn.org/stable/modules/tree.html#regression)
- [Time-ordered testing and data gaps](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)
- [Investor.gov on performance claims and backtests](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins-47)
