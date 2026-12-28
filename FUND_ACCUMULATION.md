# Fund accumulation · Version 1.6

A monthly holdings filter and daily swing study for Indian cash shares. This page has no broker connection. It runs separately from the seven screeners and the AI strategy lab. The entry method stays fixed while the observations refresh.

## Install over Version 1.5

1. Keep a copy of the current code or note the current Git commit. Use the existing repository and its two workflows.
2. Rename the downloaded update to exactly `stock_intelligence_terminal_mvp.zip` if the download added a suffix. Upload the unopened ZIP to the repository root on `main` and commit.
3. Wait for **Extract project ZIP** to turn green. Confirm that `app.py` says Version 1.6. The update contains only changed files. It needs the existing project and leaves the saved scan, workflows and secrets in place.
4. Under **Actions → After close**, run once on main with **configured** if SCAN_SCOPE is already directory. Otherwise select **directory** for this run. The existing weekday schedule also works. Avoid duplicate full scans. No new credentials, paid API or extra scheduled job are needed.
5. Refresh Streamlit. Select **Data mode → Fund accumulation** and open your encrypted report. Use the existing scan password only inside your own app. An old report will ask for a new scan. This is expected.
6. Review the report date, monthly match counts, reasons, reference chart, historical sensitivity and the separate forward record. CSV downloads contain unencrypted research. Keep them private.

## One fixed hypothesis

- Use the [MFPRO public holdings panel](https://blog.tigzig.com/mfpro/composition-methodology). Portfolio quantities and weights are observed at month-end. Raw trade timestamps, purchases due to subscriptions and manager intent are unknown. Only the tracked schemes count. The panel can change or be revised.
- Require complete adjacent months. Wait 20 calendar days after month-end for the base case and 30 for the sensitivity check. Exact historical publication times are unavailable. A missing required month suspends signals. An unavailable feed leaves the original scan available.
- Each fund house casts one vote. Sum shares across its selected schemes, average weights across those schemes including zeros. Existing holdings must increase at least 5% in shares and 0.05 percentage points in average weight. Reverse both thresholds for a trim. Require at least two additions and more additions than trims. Do not treat a new position at a house as an addition. Reject ambiguous mappings and duplicates. Flag known splits in the comparison interval.
- For each matching ISIN, take the NSE history when available, otherwise BSE. Require 253 usable bars, a close of at least ₹20, 20-bar average volume of 50,000 or more and median estimated turnover of at least ₹5 crore over 20 sessions. Require a positive 14-session average true range and a close above twice that range.
- Require the close above EMA 50, EMA 50 above EMA 200 and a positive momentum score. Average two returns from 126 and 252 sessions ago to 21 sessions ago and divide by annualised volatility of the older 231 daily log returns. This is an original variation on [risk-adjusted momentum](https://www.niftyindices.com/indices/equity/strategy-indices/nifty200-momentum-30).
- Trigger only after the close exceeds both EMA 20 and the previous session high with at least the preceding 20-session average volume. Sort by additions, then fewer trims, then higher momentum.
- Use the next available open within half an ATR of the signal close, skipping intervals over seven calendar days. Stop distance is 1.5 ATR. Base cost is 0.30% of entry for the round trip. Risk R per share equals stop distance plus that cost. Target equals entry plus twice R plus the cost. Close after ten bars at most. Reserve that full window per filled ISIN. Use the lower opening price for a gap below stop. Cap favourable gaps at target. If both levels are touched intraday with no opening decision, stop takes priority. Completed trials require a full window.
- The 0.60% stress result uses the same fills and deducts another 0.30% of entry measured in the original R. Assumptions exclude portfolio limits and do not replicate an exact broker tariff. Multiple shares can be held simultaneously. Adding R across trades does not measure a portfolio return.

## How to read the evidence

Compare against two controls under identical gap and exit rules. The fund-only control tries the first free liquid opportunity for each matching stock in each qualifying month, without a trend or trigger requirement. The price control keeps stocks eligible in subsequent comparable months after their first match and still requires the daily setup. Both have their own ten-bar clocks. Entry dates and counts can differ. A higher mean does not prove that the filter caused the improvement.

The forward log captures the first successful same-session observation per scan scope. It keeps at most 365 session/scope entries together. It cannot recover missed observations. It rechecks pending outcomes as prices arrive. Review missing histories, provider revisions and corporate action flags. Switching watchlists under the same scope changes the sample. Export records before changing scopes or strategy settings. Historical replays may change with the current directory, source revisions and data coverage. They may omit delisted securities.

Forward review checks are minimum research standards, not proof or permission to trade. Require 40 completed trades across 20 dates, 10 ISINs and six disclosure months, a positive mean with at least five outcomes per chronological half, a positive total excluding the best disclosure month and a positive mean under doubled costs. No setting enables live execution.

## Verification and limits

The swing, AI and fund simulators separate registered demergers. The initial register covers only the [Bhagyanagar India / Tieramet 1-for-1 separation](https://nsearchives.nseindia.com/corporate/BHAGYANGR_18112026162542_Tieramet_PPT_Q2FY27.pdf). Windows straddling 8 October 2026 are set aside and indicators restart. We do not assign a hypothetical value to unlisted shares. Other genuine gaps stay in the simulation. Prior saved summaries are unchanged. The seven basic screeners remain independent.

Run `python -m unittest discover -s tests` from the installed repository. Update known events only with verified evidence in `screeners/events.py`. Monthly panel definitions live in `services/fund_data.py`. Research and UI reside in `screeners/fund_swing.py` and `services/fund_panel.py`. Daily prices come from the existing Yahoo Finance adapter. Intended for personal research only.
