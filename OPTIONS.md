# NSE stock options on your phone

Open the sidebar, choose **F&O scanner** and unlock the report. No broker is required for the watchlist or paper results. The scanner covers long stock calls and puts only. It cannot place orders.

## Start with free phone alerts

1. Find the next session's watchlist. Match the stock, expiry, strike and CE or PE exactly in your broker app. All displayed levels are option premiums in rupees per share.
2. In Kite, tap the contract and choose **Set alert**. Use a **simple alert** with last traded price greater than or equal to the trigger. Leave order triggers off. Dhan also provides price alerts. Check that your specific contract supports them.
3. Check the date and maximum opening price separately. The model skips an excessive opening gap even if an alert fires. Disable old alerts when the session ends. The broker sends these alerts. The dashboard cannot create them or monitor the phone in the background.

See [Kite alerts](https://support.zerodha.com/category/trading-and-markets/alerts-and-nudges/kite-alerts/articles/what-are-kite-alerts-and-how-do-i-use-them) and [Dhan alert limits](https://dhan.co/support/platforms/market-alerts/how-many-alerts-can-i-set-for-free/).

## Optional live premium panel

Use this only for a private app and your own authorised data. Keep quotes, tokens and the report password private. Anyone with the report password could see live prices. A broker token can have wider permissions than this app uses. Only enable this if you trust the hosting environment and everyone who can change the deployed code. Never enter credentials in chat, GitHub, the report unlock field or screenshots.

Check the data entitlement and network requirements with your broker before spending money. Free trading APIs alone do not provide this panel's live data. **Leave these settings absent** to keep the panel off. If you already have access, open **Manage app → Settings → Secrets** in [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings). Preserve existing settings. Add just one of the following blocks at the top, before any TOML section headers. Replace placeholders privately. Keep the GitHub Actions secret SCAN_PASSWORD unchanged.

### Zerodha

[Kite Connect](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/what-are-the-charges-for-kite-apis) lists live data at ₹500 per month. Zerodha allows [market data from a dynamic IP](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/static-ip). Use an existing authorised Kite developer session. The [Kite login flow](https://kite.trade/docs/connect/v3/user/) requires a server-side token exchange. The panel expects the resulting daily access token. It does not perform that exchange or accept a request token or API secret.

```toml
OPTION_PROVIDER = "Zerodha"
KITE_API_KEY = "your-app-key"
KITE_ACCESS_TOKEN = "your-current-access-token"
```

### Dhan

[Dhan Data API](https://dhan.co/support/platforms/dhanhq-api/how-does-the-dhanhq-data-api-subscription-work/) lists ₹499 plus taxes per 30 days. Confirm whether [IP whitelisting](https://dhan.co/support/platforms/dhanhq-api/could-you-please-disable-ip-whitelisting-for-my-account-or-provide-an-alternative-solution-that-would-allow-api-access-from-a-dynamic-ip/) affects your quote requests from a shared host. If a fixed IP is required, leave the connection off. In [Dhan Web](https://web.dhan.co), use **My Profile → Get Trading & Data APIs → Generate Access Token**. See [Dhan's instructions](https://dhan.co/support/platforms/dhanhq-api/how-do-i-generate-an-access-token-for-using-api/).

```toml
OPTION_PROVIDER = "Dhan"
DHAN_CLIENT_ID = "your-client-id"
DHAN_ACCESS_TOKEN = "your-current-access-token"
```

Save and reopen the scanner. Refresh expired sessions through your broker and replace the token in Secrets. Remove all three entries to disconnect and revoke the session with the broker. The app sends credentials only to the selected broker's quote endpoint. It uses a public instrument list to check symbol, expiry, strike, side, exchange ID and lot size. The scheduled workflow runs without broker keys.

The panel checks the saved shortlist and open swings every ten seconds while the unlocked page is active during the regular session. Look for a recent trade time in IST. A trade more than 30 seconds old, a missing quote, a contract mismatch or an expired session suppresses the live signal. A price touch may have happened earlier. Leaving the page or putting a phone to sleep may stop updates. The panel does not discover additional contracts during the session or change paper fills.

## How the comparison works

- **Watchlist.** The first successful After close run with [NSE closing files](https://www.nseindia.com/all-reports) prepares the next session. It selects up to two bullish calls and two bearish puts. The stock must move 0.5–5% from open to close and finish in the top quarter for calls or bottom quarter for puts. Require at least ₹15 crore in approximate stock turnover. Prefer the closest qualifying expiry at least seven calendar days beyond the planned swing exit and the nearest eligible strike within 3% of the stock price.
- **Liquidity.** Require an option close of at least ₹2, at least 100 contracts traded, 50 transactions and open interest of at least 100 lots. Rank by prior volume. Exclude open swing names and known trading bans. An unavailable or wrongly dated ban list flags the simulation as unverified. Those entries remain in the comparison.
- **One shared entry.** Trigger one lot ₹0.05 above the prior option high, for the next session only. Skip opens more than 3% above the trigger. Use the higher of the trigger and eligible open, plus slippage. Limit the estimated premium and buy charges at the maximum open to ₹40,000 per setup. These are individual paper tests with no shared capital limit.
- **Two exits.** Intraday uses a 20% premium stop and the official closing price if still open. Swing uses a 30% stop and the third session's official close, including entry day in the count. Both model a target of twice the planned loss after costs. A gap below a stop can lose more. Daily bars cannot establish fill order. Count an ambiguous stop first and flag it, even when the low could have come before entry.
- **Cost assumptions.** Use ₹20 brokerage on each side, 0.5% slippage per side, 0.03553% exchange fees, 0.0001% regulatory charges, 18% GST on applicable fees and brokerage, 0.003% buy stamp duty and 0.15% sell STT. Round simulated levels conservatively to ₹0.05. Keep the official close exact and deduct exit slippage separately for timed exits. Charges are estimates. Subscription fees and personal income tax are excluded.
- **Results.** Daily realised P&L is recorded by exit date. The comparison includes only pairs with both exits complete. Each row represents an alternative use of the same entry. Never add the two P&Ls together. Download the fills to audit charges and uncertain outcomes. Results are hypothetical and give no assurance of profitability.
- **Gaps.** Missing or changed contracts pause option accounting until the report can be reconciled. Cash portfolios run independently. Catch-up runs settle previously saved plans in order and never invent entries for missed scans. Check report dates and warnings before interpreting results.
