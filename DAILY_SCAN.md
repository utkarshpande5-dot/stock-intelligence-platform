# Version 2.0 installation and daily scans

1. Keep the update ZIP intact. On Android, remove any duplicate-download suffix so the name is exactly `stock_intelligence_terminal_mvp.zip`.
2. [Upload it to the top of main](https://github.com/utkarshpande5-dot/stock-intelligence-platform/upload/main) and commit. The [existing extractor](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions/workflows/extract.yml) copies over the changed files and removes the ZIP. Wait for a green tick.
3. Reload Streamlit. Look for **Version 2.0** in the sidebar. **Portfolio tests** opens with the bundled archive. These research results are public and contain no private scan.
4. Keep the existing password and `SCAN_SCOPE=directory`. A successful [After close](https://github.com/utkarshpande5-dot/stock-intelligence-platform/actions/workflows/after-close.yml) directory run adds **Quant rankings**. A manual run with **configured** can refresh the preview. Scheduled scans alone advance **Forward results**.

## Daily operation

The existing weekday workflow requests a start at 5:37 pm IST. Starts may be delayed. A scheduled run first checks for a current session. Missing sessions or failed jobs can leave the last encrypted report in place. Check its date and coverage. Some weekend data may only be available after the next scheduled run.

Use the original separate report password in the app. The existing GitHub Actions secret is named `SCAN_PASSWORD`. Keep it out of source code and chat. Select **Lock report** before sharing a device. Opening Portfolio tests also clears the unlocked report in the current session. The public repository can retain previous encrypted report files.

The optional `starter` and `watchlist` scopes still support price checks on smaller sets. Personal tickers use the `SCAN_TICKERS` secret. Only the full directory supports cross-sectional rankings. The seven-rule scanner and its supplementary quotes have been removed. The legacy `SCAN_FACTS` setting is ignored.

## Missing results

- If a version 1.9 scan is open, the older studies remain readable. Wait for the first successful version 2.0 directory scan to see current ranks.
- No ranks appear when there are too few complete histories or market breadth is 40% or less. A partial scan can show research previews with a warning.
- Forward results start with fresh hypothetical cash. A blocked venue retains the previous state. A later successful report can catch up existing positions and planned entries when reliable prices return. Missed weekly decisions stay absent.
- When an open position has changed identity or price basis, audit the underlying corporate event before continuing the affected book. The software does not fabricate replacement shares. A persistent unresolved event can require an explicit data correction.

The app reuses the current directory, price provider, scan and storage. No additional API subscriptions or broker connections are needed. Provider availability and any hosting quotas still apply.
