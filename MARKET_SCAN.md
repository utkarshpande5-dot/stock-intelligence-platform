# Stock Intelligence Terminal 1.2

This update adds a third mode to the original Streamlit app. It needs the rest of version 1.1. No new packages, broker credentials, paid APIs, order endpoints or scheduled tasks are added. The original demo and Yahoo prototype remain available separately.

## Start on Android

1. Choose **Market scanner · 7 rules** under Data mode. Keep both exchanges and **Starter check**.
2. Tap **Run stock scan** in the main panel. Compare the session dates and the number of screened listings. Tap any rule name in **Your seven screening rules** for its original link.
3. Choose **Select listings** to search for your own stocks, or **Cash equity directory** to browse a larger list. When using the directory, leave the preference for NSE unchecked to inspect both venues.
4. Tap **Scan next batch** for another group. Save the CSV before changing filters, resetting the session or closing the browser. The ranking covers only the current session. It does not run unattended.
5. Keep this app private for personal use. In Streamlit, review the Sharing settings. Never upload personal documents, broker credentials or API keys to GitHub.

## How to read the results

- The directory count measures symbols available to request. The screened count requires usable price history, eligible session dates and both user filters. Dhan's [instrument file](https://images.dhan.co/api-data/api-scrip-master-detailed.csv) supplies identifiers and groups. It can include illiquid or suspended shares. Exchange eligibility and provider coverage can change.
- This version keeps NSE and BSE equity shares marked ES with an ordinary Indian equity ISIN. It omits non-equity instruments, test symbols and BSE NS/NT entries. It uses a Yahoo ticker candidate derived from the trading symbol. Verify company, price, corporate actions and session against the exchange before relying on any result.
- The scanner requests five years of daily bars from [Yahoo via yfinance](https://ranaroussi.github.io/yfinance/) and retains a small temporary cache. Provider limits, IPOs, holidays and missing symbols can reduce coverage. A four-calendar-day age limit and a latest-session check help exclude stale data. This is not an exchange calendar.
- A positive listing needs at least one confirmed match. A failed condition can eliminate a rule before later inputs are needed. Missing inputs are flagged if they could change the outcome. Resolved counts both matches and definite failures.
- The ranking keeps one listing per ISIN, favouring more matches, then more resolved checks, then NSE. It never adds scores across venues. The full table and CSV still show each listing.
- The rules are Python interpretations of your seven saved Chartink links. They have not been reconciled with Chartink output. The BSE results extend the cash rules beyond Chartink's NSE universe. The narrow-range rule uses the NSE stock futures group only as a membership filter on ordinary shares. No futures price enters the scan.
- Indicator choices include end-of-day snapshots of the current week and month, population deviation for bands, Wilder smoothing for RSI and ATR, and relative band width (upper − lower) / lower. Periods still in progress can change. The 5-day filter checks the 15:15 IST bar for that session. Its daily close alone cannot confirm a match.
- Market cap is a current Yahoo estimate in ₹ crore unless you supply a dated value. Historical fundamental comparisons require dated inputs. In **Optional data and settings** download the template. Use one row per ticker and session. Enter FII ownership percentages for three consecutive reported quarters and diluted EPS after extraordinary items for four consecutive years, newest first. Keep missing fields blank. Never substitute present-day facts for historical backtests.
- Example plan levels are mechanical calculations. An entry in the shortlist is not a buy instruction.

## Maintenance

Change conditions in `screeners/personal.py`, data adapters and ranking in `services/market_scan.py`, or the controls in `services/market_panel.py`. Run `python -m unittest discover -s tests` from the project root. The eight included tests use constructed prices and make no network requests.
