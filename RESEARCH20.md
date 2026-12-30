# Cash-equity rankings and portfolio tests

## What the results support

Momentum 2R is the candidate for prospective paper observation. It had a positive historical result in each of three longer samples after assumed costs and at double costs. It lost money in individual years. The original primary hypothesis, Adaptive 2R, lagged it on the longer tests. Adaptive trail had the highest later NSE return, but its BSE cross-check lost money, its later NSE drawdown was deeper and it has no fixed profit target.

The choice of Momentum 2R follows comparison of seven models. The later NSE results influenced that selection. They cannot independently confirm that this model is superior. The extra November–December check was run after selecting the candidate. It is short and retrospective. No model is authorised for live trading.

| Momentum 2R sample | Trades | Annualised | Double costs | Max drawdown | Price index annualised |
|---|---:|---:|---:|---:|---:|
| NSE development, Jan 2013 – Dec 2020 | 513 | 7.57% | 4.99% | −37.35% | 11.18% |
| NSE later, Jan 2021 – 30 Oct 2026 | 422 | 10.31% | 7.52% | −31.99% | 8.91% |
| BSE cross-check, 11 Jul 2025 – 30 Oct 2026 | 94 | 4.68% | 1.72% | −13.20% | −7.57% |

On NSE in the later test, ₹10 lakh became ₹17.71 lakh after ₹2.26 lakh of modeled charges. Trades won 43.6% of the time. The average result was +0.1678R. Average exposure was 59.2%. The portfolio lost 2.17% in 2022 and 6.07% in 2025. It beat the price index in 25 of 58 overlapping 12-month windows based on month ends. These windows share observations. The full earlier sample lagged the index.

| Short replay from 30 Oct close to 29 Dec 2026 | Trades | Total return | Double costs | Price index total |
|---|---:|---:|---:|---:|
| NSE Momentum 2R | 13 | +6.45% | +5.92% | +9.64% |
| BSE Momentum 2R | 13 | +6.49% | +5.93% | +10.00% |
| NSE Adaptive 2R | 15 | +11.76% | +11.09% | +9.64% |
| BSE Adaptive 2R | 13 | +3.26% | +2.66% | +10.00% |

Orders begin on 2 November. Open positions are closed for accounting on the last day. No position reached the full 63-session time limit in this period. Each sample starts again with ₹10 lakh. Trades across exchanges can overlap. Never add the two accounts or multiply these short returns into a yearly forecast.

## Friday decision

1. Treat each exchange separately. Use ordinary NSE EQ or BSE A/B at the observation date. Keep a unique security per nine-character equity identity. Require 253 consecutive daily closes, no flagged price-basis change since the start of the window, price of at least ₹20, average 20-bar volume of at least 50,000 and median 20-bar daily close times volume of at least ₹5 crore. Take the top 500 by this value. Require at least 50.
2. Permit entries only when more than 40% of that group close above the simple 200-day average. Require a close above both simple 50- and 200-day averages, positive momentum, a 63-day return above the group median, and no zero-range bar over 20 sessions.
3. Momentum equals the average of 126- and 252-session price returns divided by the 252-session standard deviation of daily log returns times the square root of 252. Annual volatility has a 1% floor. This draws on the [Nifty200 Momentum 30 approach](https://niftyindices.com/indices/equity/strategy-indices/nifty200-momentum-30-index-static). The universe, formulas, entries and risk controls in this test are original research choices.
4. Rank after Friday closes only. If Friday is a holiday, skip the decision. Reserve available slots from the 20 highest eligible ranks, ignoring existing positions. A skipped opening does not create a replacement order. On other days, rankings are previews.

## Alternatives and learning

The fixed model combines percentile ranks for momentum (30%), 63-day excess return over the market median (20%), peer strength (15%), 20-day Chaikin money flow (10%), prior five-day range and volume contraction against 20 days (10%) and distance to the previous 20-day high with a three-point bonus for a confirmed breakout on normal or better volume (15%). Peers are the ten closest shares by 126-day correlation after removing the daily median log return. Their median excess return is the peer score. Current industry classifications appear separately in daily reviews for sectors with five or more known names.

Each Friday a ridge regression estimates cross-sectional rank from next open through the 20th close. Only matured labels are used. Training uses at most 52 previous completed Friday batches, with equal batch weights and a 0.05 penalty. The adaptive score is 75% fixed percentile and 25% model percentile, reverting to the fixed score before 20 completed batches. Model scores are relative ranks. A score of 90 does not predict a 90% win rate. The liquidity control ranks by recent traded value using the same eligibility rules. The older AI lab is independent.

## Portfolio accounting

Ten slots maximum. Each paper purchase must occur at the following open within 5% of the signal close. The integer quantity is capped by available cash, 10% of prior equity including the purchase charge, and 1% of prior equity divided by planned loss per share. Cash from exits becomes available for entries on a later session. Idle cash earns zero. No leverage, shorting or derivatives.

Use 0.25% per side as a composite cost assumption. The stress run charges 0.50% per side and holds the base stop and target formula fixed. Actual charges and slippage can differ. Personal taxes are omitted. Let E be entry, S the stop, and c = 0.0025. Stop distance is three times 14-day mean true range, limited to 6–15% of the signal close. Risk per share is E(1+c) − S(1−c). Target is [E(1+c) + 2 × risk] / (1−c). Exit on a breach or at the 63rd close, whichever comes first. Overnight stops use the opening price. Favorable gap profits are capped at the target. Assume stop first when a daily candle touches both limits without an opening decision. Time exits and gaps can produce outcomes other than −1R or +2R.

Trail comparison portfolios instead raise the initial stop to at least 85% of the highest holding-period close, effective next session, with no fixed profit cap and a 126-session limit. A zero-range bar delays exits and can create severe losses. The simulator assumes entry at a quoted eligible open and does not model queues or partial fills. For an unavailable mark it carries the last price, then writes off after twenty missing sessions or at an unpriced test end. All open trades are closed or written off on each historical sample's last date. Maximum drawdown measures daily closing equity against its running peak. It can miss larger intraday declines.

## Data controls

Historical membership is derived from the date's archive, including earlier securities. Duplicates and inconsistent prices are dropped. There can still be coverage and classification errors. The directory scan instead uses currently available Yahoo histories and current series. Its adaptive estimates can differ. Daily cards show today's sectors as supporting context only.

Where recorded, splits and bonuses adjust the quantity and stop/target basis. Ordinary dividends are excluded. Large cash distributions of at least 20% and at most 110% of prior close with an opening drop over half the payment are recorded separately as a receivable, with no reuse for purchases. The price index comparison omits dividends, trading costs and taxes. It is a broad reference, with different constituents and full exposure. Nifty 50 starts on 2 Jan 2013 for the earliest test due to a missing first quote. Missing daily index observations can reduce measured index drawdown.

The base ledger counts quoted-price losses even if a later claim is valuable. Replacement securities, delistings, demergers and other events may distort returns. A separate sensitivity exits affected positions at the last close before three previously announced events. The selection of these events followed review of the largest losses. This sensitivity is diagnostic and leaves the base results intact.

- [Jindal Stainless Hisar suspension](https://archives.nseindia.com/content/circulars/CML55885.pdf), 9 March 2023
- [Strides and OneSource](https://www.strides.com/Upload/PDF/strides-se-intimation-allotment-12dec2024.pdf), 6 December 2024
- [Vedanta arrangement](https://nsearchives.nseindia.com/content/circulars/CMTR73856.pdf), 30 April 2026

After October the short test uses daily exchange files, including 8 November. It filters for the regular cash series before checking identity uniqueness, so a block deal does not erase a regular trade. Price-basis discrepancies restart eligibility. The additional window lacks the full corporate-action archive. In the app, the saved forward books pause if a held price is missing or the basis changes. Scheduled runs never enter past signals based on later rankings. The public ZIP contains no private positions, price histories or secrets.

## Reproduction on a separate computer

This replay is optional. The app reads a precomputed archive. Use local authorised copies of the following data in a single directory. The original files can be revised.

- [TejHQ daily archive and corporate actions](https://huggingface.co/datasets/tejhq/indian-markets), NSE 2011–2026 and BSE 2024–2026. Save each yearly prices file as `nse_YYYY.parquet` or `bse_YYYY.parquet` and the matching actions file with the prefix `events_`. The common cutoff is 30 October 2026.
- Daily uncompressed [NSE](https://www.nseindia.com/all-reports) and [BSE](https://www.bseindia.com/markets/MarketInfo/BhavCopy.aspx) cash bhavcopy CSV files in `extra/NSEYYYYMMDD.txt` and `extra/BSEYYYYMMDD.txt`. Include weekdays from 2 November through 29 December 2026 except 10 November, 24 November and 25 December, plus 8 November.
- Yahoo Finance daily price-index closes for [Nifty 50](https://finance.yahoo.com/quote/%5ENSEI/history/) and [Sensex](https://finance.yahoo.com/quote/%5EBSESN/history/) as `NSEI.csv` and `BSESN.csv`. Columns are Date in YYYY-MM-DD local market time and Close.

Use Python 3.12, the project requirements and a Parquet reader such as pyarrow. The historical run used NumPy and pandas with one BLAS thread. From the complete repository use the commands below. Check the JSON against the bundled file before replacing anything.

```bash
python -m unittest discover -s tests
OPENBLAS_NUM_THREADS=1 python replay20.py /path/to/input check.json
```

The model and simulation are in `screeners/leaders.py` and `screeners/portfolio.py`. The encrypted nightly job uses `services/leader_scan.py`. Each historical ledger is downloadable from Portfolio tests. A fresh forward observation period is needed before judging whether the momentum selection generalises.
