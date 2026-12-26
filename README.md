# Stock Intelligence Terminal — MVP

A modular personal research dashboard for NSE/BSE equities. Runs locally in demo mode immediately.

## Included
- Streamlit dashboard, mobile-responsive layout
- Demo market dataset (no API key required)
- Optional Yahoo Finance price-data prototype (unofficial; not an exchange-authorised feed)
- Multiple editable Python screeners and combined score
- Technical trade-plan calculator (illustrative only)
- RSS news search
- TradingView embedded chart
- SQLite scan history
- Disabled-by-default Angel One execution boundary

## 1. Install
Python 3.10+ recommended.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Open the local URL printed by Streamlit, usually http://localhost:8501.

## 2. First run
Choose **Demo data** and click **Run stock scan**. Demo mode is synthetic and clearly for testing the software, not market research.

## 3. Add your own stock universe
Create `data/universe.csv` with columns:
`symbol,name,exchange`
Example:
`RELIANCE,Reliance Industries,NSE`
`TCS,Tata Consultancy Services,NSE`
`500325,RELIANCE,BSE`

For reliable all-market scanning, obtain and maintain an authorised/official NSE+BSE symbol master and instrument mapping. Do not assume the sample list is complete.

## 4. Modify screeners
Edit files in `screeners/`. Each screener function receives a pandas DataFrame and returns a boolean Series. `services/scanner.py` combines them.

## 5. Optional price data
Yahoo Finance mode is a convenience prototype using yfinance. It can be delayed, incomplete, rate-limited, or unavailable and is not a guaranteed real-time data source. For production, connect a licensed data provider or broker feed (subject to terms).

## 6. AI configuration
The MVP has an optional OpenAI-compatible chat completion integration. Add secrets in `.streamlit/secrets.toml` (never commit this file):

```toml
[ai]
base_url = "https://YOUR_PROVIDER/v1"
api_key = "YOUR_KEY"
model = "YOUR_MODEL"
```

Use a provider whose free tier and data-use terms you have checked. If no credentials are set, AI commentary is disabled. Never put API keys in frontend code or GitHub.

## 7. News and deals
News is sourced from public RSS search results where available. This is not a comprehensive news terminal.
Bulk/block deal module is a planned next step: import exchange-published CSVs and preserve source/date. NSE's public report page: https://www.nseindia.com/report-detail/display-bulk-and-block-deals
Do not infer buyer intent from a deal alone.

## 8. Angel One
No live order API is enabled in this starter. Before adding it:
- Confirm the current SmartAPI onboarding/authentication and order API documentation.
- Register the required static IP and comply with broker/exchange retail-algo requirements.
- Keep credentials server-side.
- Add explicit order preview, user confirmation, position/holdings reconciliation, idempotency, quantity/price validation, kill switch and audit log.
- Test with paper/simulated orders first.
- Never let an LLM call the broker directly.

Angel One SmartAPI regulatory updates: https://smartapi.angelbroking.com/exchange-regulations

## 9. Deployment
For a private personal app, first run locally. Streamlit Community Cloud can host apps for free, but public cloud availability, resource limits, secrets handling and data persistence must be reviewed. SQLite on ephemeral hosting is not durable; use a persistent database/storage option before relying on it.

## Important
This is an educational software starter, not investment advice or a production trading system. No signal guarantees profit. Verify prices, filings and corporate actions from primary sources before acting.
