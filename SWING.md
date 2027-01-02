# Swing research

This is an isolated paper study. It cannot change the three portfolio rules, submit orders or change the automatic FYERS monitor. Historical replays and forward records are separate. All amounts are in rupees and exclude personal tax. The two markets use different capital and risk. Compare rules only within their own group.

## Cash stocks

Use the existing daily NSE liquid momentum ranks and require Nifty 50 above its 200-session simple average. In two independent ₹5 lakh simulations, take at most two new stocks a day from the top 60. Allow ten holdings. Exclude names already held. The control follows rank alone. The pullback version additionally needs two consecutive lower closes, then a green candle closing above both its open and the previous close. This tests a price reversal among leaders. It uses no bulk or block deal inference.

Record selections after the close. Fill only at the next opening print within half of the signal day's 14-session ATR of the signal close. Allow ₹25,000 including fees and ₹1,250 planned risk per stock, whole shares only. Use the market open plus 0.10% for purchases. The stop sits 1.5 ATR below the model entry. Set the target for two times the planned loss after estimated friction. Use the original cash portfolios' charges including ₹15.93 per sale. Model 0.10% slippage on sells. Take the opening price for gaps through the stop, cap favourable gaps at the target, and assume the stop first if both levels are touched inside one bar. Time out at the tenth session close, counting the entry session. Gaps can exceed planned loss. No dividends, financing or personal taxes. A daily bar cannot verify actual fill liquidity.

## Stock options

Keep the original one-lot entries, exits and ongoing swing positions. Add one comparison on the same fills. If the three-session swing is still open and the first close is below the simulated entry, exit at the next session's open less the original option slippage and charges. Keep the original exits in every other case. This comparison cannot free a slot for a new trade. Only compare fully resolved sets. The first close alone never permits retroactive execution at that close.

## Evidence

Compare the two cash simulations on the same calendar, including daily marked equity, fees, maximum drawdown and higher slippage. Use 2013–2023 for context and restart 2024–2026 separately. Both periods were available to previous research. Compare NSE option exits by entry year in 2025 and 2026 including uncertain daily bar paths. Keep the original rules even if a new rule leads one sample. These are retrospective simulations. Future reports collect separate evidence.

## Reading the screen

Open **Swing research** with the usual report password. Choose **Cash stocks**, **Stock options**, **Smart Money** or **Forward comparison**. **Paper tracking** starts with the first successful update that supports this study. **Historical replay** contains fixed research results and is available with older unlocked reports. The option arm joins only new fills. If a cash update is missed, the next update settles previously recorded decisions without reconstructing missed signals. A missing holding price or an unresolved change in share units pauses the cash comparison and preserves the saved accounts.

### Forward comparison

Compare Rank only, Pullback and SMC reversal on the same NSE dates using their original ten-session cash accounts. Shared history starts at the latest of the three first closes. The 21- and 63-session views need 22 and 64 consecutive closing values respectively. All periods end at the saved report date. A paused account, stale update or missing valuation in the period blocks the comparison. A single shared close cannot establish a return.

Return uses each account’s own starting value. Drawdown measures its worst decline from a closing peak within that period. Both include positions carried in, open holdings at the last close and trading costs already charged. Exits and skipped entries count after the starting close through the final close. Missed reviews count from the starting close through the preceding session because decisions take effect at the next open. Missing opening prints are part of the skipped total. Gaps in decisions remain visible even if every position has a closing value.

These figures describe forward paper decisions. The accounts can hold different stocks and have different starting balances. The view never resets them, reconstructs signals or uses historical replays and browser quotes.

### Cash evidence

| Period | Entry rule | Closed | Still held | Total return | Max drawdown | Return with 0.30% slippage each way |
|---|---|---:|---:|---:|---:|---:|
| 2013–2023 | Rank only | 2,827 | 10 | −43.21% | −60.67% | −85.40% |
| 2013–2023 | Pullback | 2,650 | 7 | −11.14% | −35.33% | −62.56% |
| 2024–2026 | Rank only | 633 | 9 | −4.11% | −12.47% | −13.54% |
| 2024–2026 | Pullback | 603 | 6 | +7.14% | −8.95% | −8.10% |

Cash ends on 29 Dec 2023 and 29 Dec 2026 respectively. Returns include open positions at closing prices without a final liquidation charge. Trade averages, win rates and profit factors cover only realised outcomes. The recent pullback gain comprises ₹32,392.54 realised and ₹3,303.06 in open positions. The higher slippage run sizes and settles positions again. Its trades can differ.

The cash archive uses the [project sources](README.md#inputs-and-model), including TejHQ annual cash and corporate action tables from 2011, followed by daily exchange files from November 2026. The Nifty 50 history also uses 12 older dates from the project's index gap table. No later index observations fill earlier dates. The first two years warm up the rank and risk inputs. Split and bonus factors change share quantities and price levels. The archive has a longer warm-up than the after-close feed. Prices, eligibility and corporate event coverage can change across providers.

The price-only replay uses observed prices through flagged rights events, recognises severe distribution gaps at the opening quote and values the unquoted ING Vysya holding at zero. A separate sensitivity adds selected proceeds to final cash without reinvesting them. For ING Vysya it uses the modelled Kotak conversion on the twentieth missing session. For Majesco it adds the extraordinary cash distribution after 20 sessions. For Strides it sells the modelled OneSource distribution after at least 45 sessions and five prior closes. The sensitivity changes the earlier pullback return to −1.76% and the later rank-only return to −2.57%. Neither flips sign. This is an incomplete treatment of entitlements. The paper tracker pauses for review on unexplained gaps or missing held prices.

### Option evidence

| Mean per one-lot entry after costs | Intraday | Swing | Early rule |
|---|---:|---:|---:|
| 2025, 519 entries | −₹1,149.21 | −₹703.36 | −₹697.81 |
| 2026, 483 entries | −₹1,323.00 | −₹1,353.06 | −₹1,203.12 |
| Both years, 1,002 entries | −₹1,232.98 | −₹1,016.54 | −₹941.39 |

The replay uses 495 [NSE derivatives daily reports](https://www.nseindia.com/all-reports-derivatives) from 1 Jan 2025 to 30 Dec 2026 and corresponding cash sessions. It follows the [stock option rules](OPTIONS.md#how-the-comparison-works) with a seven-calendar-day expiry buffer beyond session three. Only setups allowing three complete sessions enter the replay. The last matched entry was on 24 Dec 2026. It applies the same assumed fee schedule to both years. Means are per trade with one lot and no account-level limit. Do not sum the three alternative exits.

No historical ban list was verified. Archived corporate event dates may be incomplete or revised. All rows with ambiguous contract keys were discarded in 19 historical reports. Two filled entries with an unresolved subsequent quote were excluded from all three outcomes. The affected stock stayed reserved until its original three-session window ended. The active scanner keeps its stricter requirement for unambiguous files and contracts.

Daily data cannot establish an intraday fill sequence. The main model counts ambiguous stops first. A separate favourable ordering test prioritises targets and permits lows before a trigger if subsequent prices allow it. It leaves the list of entries unchanged even if the alternative would need overlapping positions. One extra swing path could not be reconstructed. Both overnight rules still lose money on this sensitivity. This is a diagnostic of price uncertainty, with no claim of execution quality or guaranteed profits.


## Same-start consistency study in version 4.4

The first successful **new** closing report starts four additional cash simulations from ₹5 lakh each. These never reset or change the existing accounts. Each entry rule uses both the original 1.5 ATR stop for up to ten sessions and a wider 3 ATR stop for up to 30 sessions. The target remains twice planned risk after costs. The rupee risk, entry and capital limits are unchanged. Fewer slots may be free on later dates. The controls start alongside the new variants so the dates match. A validation failure pauses all four together.

Each overlapping 63-session window compares marked account values at its endpoints. A positive window means a gain after model costs. Flat periods count in the denominator. Shared dates make these observations dependent. Review returns, drawdowns and the worst window alongside the frequency of gains. The original accounts and the option tracker continue independently.

| Period | Wider stop | Total return | Max drawdown | Higher slippage | Positive windows | Worst window |
|---|---|---:|---:|---:|---:|---:|
| 2013–23 | Rank only | +23.79% | −10.79% | +15.89% | 53.3% | −5.20% |
| 2013–23 | Pullback | +26.21% | −11.08% | +19.69% | 55.2% | −4.47% |
| 2024–26 | Rank only | −0.05% | −4.78% | −1.57% | 46.8% | −3.63% |
| 2024–26 | Pullback | −2.71% | −7.51% | −6.45% | 33.8% | −4.01% |

The same price archive and calendar were reused. Wider-stop replays charged the missing Satyam holding at zero and retained quoted prices across distribution gaps. Crediting selected entitlements can change totals. Both recent wider-stop results are negative on a price-only basis. The study is exploratory and promotion is manual. Daily option-candle comparisons stay separate from the browser's FYERS journal.

## Smart Money cash reversal in version 4.5

Choose **Swing research → Smart Money**. The new ₹5 lakh account adds a bullish internal change of character to the top-60 cash screen. After an internal bearish break, a subsequent close must cross above a confirmed internal high different from the current swing high. A bullish continuation by itself cannot qualify. Record the pivot date, confirmation date, broken level and prior break. Use the same next-open entry, limits, fees and ten-session exit as the original cash tests. Results start at the first new successful close, so dates can differ from the original accounts.

[services/smc.py](services/smc.py) adapts [Smart Money Concepts © LuxAlgo](https://www.luxalgo.com/library/indicator/smart-money-concepts-smc/) for Python under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The implementation uses 252 completed candles, internal length 5, swing length 50 and no confluence filter. Pivots enter the calculation only on confirmation and each level can break once. Daily prices are normalised for recorded splits and bonuses. Data, history length and rounding can differ from a chart. The [five-minute study](OPTIONS.md) additionally requires a reversal from a prior strong level.

| Period | Closed | Held | Return | Maximum drawdown | Higher slippage | Positive 63-session windows |
|---|---:|---:|---:|---:|---:|---:|
| 2013–2023 | 880 | 2 | −8.76% | −19.24% | −21.71% | 38.6% |
| 2024–2026 | 200 | 1 | −7.12% | −9.15% | −10.35% | 19.2% |

Each replay ends on 29 December of the final year. With estimated ING Vysya merger proceeds added without reinvestment, the earlier result changes to −3.98%. Both samples lost money after estimated costs. Overlapping 63-session results share observations. The data were used for previous research, so these are exploratory results. Five-minute option results are collected separately.
