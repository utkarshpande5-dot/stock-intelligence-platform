# Stock Intelligence Terminal 1.9

## Install over 1.8

1. Keep the update zipped. If your device added a number, rename the file to `stock_intelligence_terminal_mvp.zip`.
2. [Upload it to the top level of main](https://github.com/utkarshpande5-dot/stock-intelligence-platform/upload/main) and commit. The [existing extractor](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions/workflows/extract.yml) should run. Check for a green tick.
3. Refresh the app, open **Data mode**, search for **regime**, choose **Data & market regime** and unlock your existing report. The independent replays work immediately with a saved 1.8 report. The 1.8 historical replay stays under Multi-factor test.
4. Leave SCAN_SCOPE at `directory`. The next successful [After close](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions/workflows/after-close.yml) scan adds **Saved scan** and **Forward test**. A manual directory scan can refresh the saved results. New forward entries require a scheduled scan with a current session. Existing report passwords and workflow files stay in place.

This update is for read-only paper research. It makes no broker calls, changes no order settings, and requires no extra subscription. It adds no automatic market veto to the watchlists. The ZIP contains the changes only. Keep the existing app files.

## Read the results

The same three-filter EMA 8/32 trend exit was replayed on each venue. Each number is the average paper result after assumed costs in units of initial planned risk (R). Positive averages do not establish a reliable trading rule.

| Signal sample | All known conditions | Skip bearish | All without best 1% |
|---|---:|---:|---:|
| NSE, Jul 2015 to Aug 2020 | +0.09176R (1,317) | +0.11830R (1,142) | −0.07583R |
| NSE, Sep 2021 to Sep 2026 | +0.08585R (2,974) | +0.08185R (2,711) | −0.09432R |
| NSE, one-year replay | −0.24937R (283) | −0.31023R (186) | −0.34087R |
| BSE, Jul 2025 to Sep 2026 | −0.20441R (144) | −0.26587R (112) | −0.35275R |
| BSE, one-year replay | −0.54730R (102) | −0.71266R (65) | −0.67098R |

The one-year replay uses data through 28 Dec 2026 and a signal window beginning 28 Dec 2025. The last eligible signal had to allow 63 more sessions, so the last scored date is 24 Sep 2026. Starting dates reset the reservation schedule. The two recent samples overlap. Avoid combining them or adding the exchanges, as they can include the same companies. The earlier NSE check used unchanged rules on a separate, older period. Only the forward log starts collecting genuinely new observations after installation.

### Why two sessions matter

For a controlled test we removed 1 Feb and 8 Nov 2026 price rows while retaining both dates in the trading calendar. The diagnostic allows an older missing price in the long lookback as in 1.8. Missing sessions during the 20-bar signal or outcome windows still invalidate the affected entries. With the two days omitted the NSE filtered set averaged +0.4005R on 131 trades. With the days in place the average fell to −0.24937R on 283. Which trades qualify can change as well as the count. The diagnostic runs use the same archive and the same event exclusions. Neither number substitutes for your own saved scan.

The workflow checks the public [NSE](https://www.nseindia.com/all-reports) and [BSE](https://www.bseindia.com/markets/MarketInfo/BhavCopy.aspx) cash bhavcopies on those two dates, plus weekend sessions seen in the available trading calendar. The lookup covers up to 815 calendar days before the cutoff and only interior gaps. For each session it requires a unique verified ISIN, corresponding NSE symbol or BSE security code, date, venue, valid candle, positive volume and matching prior close on the expected date. Existing quotes stay intact. Failed checks leave a gap. Counts appear on the Saved scan. Alerts identify unavailable files and calendar limits. The rest of the app can still open when a file is unavailable. This does not reconstruct missing weekday histories or guarantee complete data.

### The −10.5349R case

An independent NSE reconstruction matched the displayed number. VEDL signalled 7 Apr 2026, opened at ₹734 on 8 Apr with ATR ₹26.80, and opened on 30 Apr at ₹289.50 after a ₹773.60 prior close. With ₹40.20 stop distance and ₹2.202 assumed costs, the parent share alone gives (289.50 − 734 − 2.202) / 42.402 = −10.5349R. The [NSE special session](https://nsearchives.nseindia.com/content/circulars/CMTR73856.pdf) and [company filing](https://www.vedantalimited.com/public/uploads/19057/VEDLSEIntimationRecordDate20April2026signed.pdf) document the demerger. The parent price omits the resulting shares due to eligible holders. We flag the window, omit it from ordinary crossover scoring and restart the indicators on the new basis. This does not estimate the holder's total return or directly verify the original private row. Unexplained gaps remain in the test.

## Rules fixed for testing

- Compute each exchange separately. Each ISIN contributes once to breadth per session if it has 200 usable closes, a close of at least ₹20 and 20-session mean volume of at least 50,000. The fraction above the 200-session simple moving average at the signal close defines bullish (at least 60%), bearish (at most 40%), or sideways. Fewer than 50 observations means unknown. Unknown is outside both comparisons.
- Require an EMA 8 cross above EMA 32 on the completed daily bar, with the previous EMA 8 at or below EMA 32. Use 253 observed closes for comparable features. The filtered version also requires close above SMA 200, volume at least the previous 20-session average, and the average of 126- and 252-session simple returns divided by annualised log-return volatility of at least 0.5. The skip rule only removes bearish entries. Each underlying crossover reserves 63 sessions on the stock even if filtered away.
- Use the next open, simple 14-day ATR and 1.5 ATR stop. One R includes 0.30% round-trip costs on entry. A gap can exceed the stop. Trend exit is the next open after EMA 8 falls to or below EMA 32 or the 63rd close. The matched short exit has a net 2R target and a ten-session limit. Both must have complete outcome windows. Stress doubles cost at original fills and original risk. Top 1% removal rounds up and requires at least 100 trades.
- The forward test locks filtered entries, their signal-day factors and market labels in the existing encrypted report. It only records new signals on usable scheduled directory scans. It rechecks pending signals on later usable directory scans independently of the moving start date. A later revision or missing match can prevent scoring. It keeps the last 410 calendar days. A new signal on an already reserved ISIN must wait 63 sessions. Incomplete coverage, a calendar missing the current date or an unavailable repair file can pause collection. The panel shows counts by status. The first results need 63 subsequent trading sessions.
- No dividend cash, allocation limits, portfolio sizing, price impact or tax model. Same-day trades can be correlated. Historical constituents, revised prices, suspensions and action coverage can differ from the saved scan. Non-dividend corporate event coverage is limited after 30 Oct 2026. Dividend warnings on the largest archived losses use ex-date matches only. Normal weekday gaps outside the checked signal and outcome windows may lengthen lookbacks. Replays are price-only and hypothetical.

## Optional offline reproduction

The app already includes the small aggregate replay. Reproducing it separately requires Python, the normal project requirements and pyarrow. Use a separate scratch directory `inputs` for the following data.

1. From the [TejHQ archive](https://huggingface.co/datasets/tejhq/indian-markets), use `{venue}/year={YYYY}/{venue}_{YYYY}.parquet` and `actions/{venue}_{YYYY}.parquet`. Use lower-case venue codes. Save as `inputs/{venue}_{YYYY}.parquet` and `inputs/events_{venue}_{YYYY}.parquet`. NSE needs 2020–2026 and BSE needs 2024–2026. Use the same naming under `inputs/early` for NSE 2014–2020. The historical periods use earlier prices to warm up indicators. Exchange files are raw price series. Event dates other than dividends, buybacks and AGMs break the lookback. Updated source files may change the output.
2. In `inputs/extra`, save uncompressed daily official UDiFF cash CSVs as `NSEYYYYMMDD.txt` and `BSEYYYYMMDD.txt` for 2 Nov through 28 Dec 2026. Include trading weekdays except 10 Nov, 24 Nov, and 25 Dec. Include Sunday 8 Nov. The link templates are in `services/session_repair.py`. The selected series are NSE EQ, BE and BZ and BSE A, B and T. Duplicate security dates drop out. Each venue's observed calendar is separate.
3. In the installed project run the following commands. Compare the output with `services/regime_archive.json`. The retroactive removal of two sessions is an offline sensitivity check only.

```sh
python replay19.py inputs
python replay19.py inputs --gaps
python replay19.py inputs/early --early
python replay19.py inputs --assemble > reproduced.json
python -m unittest discover -s tests
```
