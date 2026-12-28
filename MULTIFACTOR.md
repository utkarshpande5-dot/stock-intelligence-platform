# Multi-factor test · version 1.8

This optional upgrade installs over 1.7.1. It leaves reports, workflows, the seven rules, Angel One settings and the trade simulator in place. No new packages, paid service or data requests are needed.

## Android

1. Keep a copy of any custom edits to the files in this update. Keep the ZIP closed. Name it `stock_intelligence_terminal_mvp.zip` for the existing extractor.
2. Upload it at the top level of your existing repository and commit to main. Check Actions → Extract project ZIP. Refresh Streamlit when extraction completes. If the heading still shows an older version, use Manage app → ⋮ → Reboot app.
3. Choose Multi-factor test and unlock with your existing report password. With an older report, only Historical replay is available. The next successful After close scan adds Saved scan. No manual scan is needed.
4. Select NSE or BSE. In Saved scan check the number of completed pairs, session gaps and signal quarters before comparing returns. Switch to Historical replay for the earlier study. The samples overlap across exchanges.

## What changes

The original EMA 8/32 simulation still generates the entry dates. Each original trend signal reserves the next 63 bars for that listing, even if its trade ends early or the new filter rejects it. This controls entry timing across both exits. The separate 10-session simulation can re-enter earlier. Only trades with both outcomes and the same opening fill count in the paired sample.

The new test checks three conditions at the signal close.

* The average of the 126-bar and 252-bar simple returns, divided by the annualised sample standard deviation of 252 daily log returns, is at least 0.50. Use 252 sessions per year.
* Close exceeds the simple average of the most recent 200 observed closes.
* Volume reaches or exceeds the prior 20-bar mean, excluding the current bar.

The score needs 253 usable closes since a recorded share adjustment. Inputs come from observed bars. Older missing dates can lengthen lookbacks. A missing score excludes the row from both the before and after groups. The threshold and factor combination are custom research choices. Public background includes [Nifty200 Momentum 30](https://www.niftyindices.com/indices/equity/strategy-indices/nifty200-momentum-30) and [Man AHL on crossover speed](https://www.man.com/insights/need-for-speed-trend-following).

The inherited simulation enters at the next open with a stop 1.5 times the signal's 14-bar simple average true range below entry. Risk is that distance plus 0.30% of entry for costs. The short test takes 2R net or closes by bar ten. The trend exit has no profit cap and exits at the next open after EMA 8 falls to or below EMA 32, or at the close of bar 63. Both retain the stop. See FIRST_GREEN.md for assumptions. The parent simulation requires the full outcome window even for early stops. This can exclude recent trades or whole periods with missing candles.

## Archive and limits

The included aggregates are a fixed historical replay, independent of the rolling report. [TejHQ prices and events](https://huggingface.co/datasets/tejhq/indian-markets) cover NSE from 3 January 2022 and BSE from 8 July 2024 through 30 October 2026. Raw prices, positive volume, valid ranges and unique date/ISIN records were used. The exchange session check uses the available [block.deal archive](https://block.deal/coverage/). The study separates known share changes using the event files, excluding dividends, buybacks and AGMs from resets. Corporate-action coverage differs in the rolling scan. There is no institutional ownership inference.

Signal dates in the shared sample run from 11 July 2025 to 30 July 2026. The two exchanges have independent samples. The 2026 slice is a retrospective diagnostic. All periods were available during research. There is no untouched forward test. Results omit dividends, finite capital, simultaneous exposure limits, some price restrictions, and real execution costs beyond the model. Means per trade do not estimate portfolio returns. Large winners can dominate. Small samples and overlapping stock moves make independently repeated paper tests important.

## Code

* `screeners/multifactor.py` sets the filters and calculates results using existing paper fills. Edit MIN_MOMENTUM and MIN_RELATIVE_VOLUME there. Historical replay remains fixed at the original settings. New settings affect new scans.
* `after_close.py` records rolling summaries and up to 1,000 recent entries per venue, always keeping the latest session. All completed pairs feed the statistics.
* `services/factor_panel.py` displays the results. The static comparison is in `services/factor_archive.json`.
* Local verification runs with `python -m unittest discover -s tests`.
