# Version 1.3 • After-close reports

The app update and the GitHub workflow are separate files. This is a patch for the existing 1.2 repository. Keep the other files in place.

## Install on the Android tablet

1. Download the new app ZIP. In Files, rename it to `stock_intelligence_terminal_mvp.zip`. If that name is taken, rename the older download first. Leave the ZIP intact.
2. Upload the ZIP at the top level of the existing GitHub repository on main. Check that **Extract project ZIP** succeeds under **Actions**. Confirm that the root now contains `after_close.py`. The Streamlit app should show Version 1.3 and a **Daily report** mode. That mode will be empty at first.
3. In the GitHub repository, open **Settings → Secrets and variables → Actions → New repository secret**. Name it `SCAN_PASSWORD`. Use a unique, randomly generated password of 20 to 256 characters. Save it in your password manager. This password unlocks the report. Never reuse a GitHub, bank or broker password.
4. Upload the separate `after-close.yml` file inside the existing `.github/workflows` folder on main, next to `extract.yml`. Keep the existing workflow. Select **Actions → After close → Run workflow**, leave **configured** selected and start the job. This first run can use a recent completed session on weekends.
5. Wait for the job to finish. Open your own Streamlit site and choose **Data mode → Daily report**. Enter the report password and tap **Open report**. Check the session and coverage before reading the results. Tap **Lock report** before handing your device to anyone.

## How the schedule works

GitHub schedules the workflow on weekdays at 12:07 UTC (5:37 pm IST). The tablet may be off. The start time can be delayed. Special weekend sessions need a manual run. The scheduled job requires same-day prices. If it cannot confirm a new session, it does not replace the previous report. A manual run can use the latest eligible close within the app's four-day age limit. This check cannot distinguish all provider outages from holidays.

Only **Daily report** shows scheduled results. Manual browser controls apply to interactive scans. The scheduled defaults are both cash exchanges, ₹20 minimum close, 50,000 minimum 20-day average volume, 200 usable sessions, and all seven local rules. The current Yahoo market-cap estimate may differ from the session value. Missing data can leave a rule unresolved. Weekly and monthly bars can change until those periods end. Local interpretations may differ from Chartink.

## Expand the list

The default is the same ten starter listings used to test Version 1.2. A manual scope selection affects that run only. To change future runs, go to **Settings → Secrets and variables → Actions → Variables → New repository variable** and set `SCAN_SCOPE`.

| Value | Effect |
| --- | --- |
| starter | Runs the ten-listing test. This is the default. |
| watchlist | Uses the separate Actions secret SCAN_TICKERS. Enter comma-separated directory tickers such as TCS.NS,ICICIBANK.NS,TCS.BO. |
| directory | Attempts both cash-equity directories, including dual listings, then ranks by ISIN. Test it manually before scheduling. |

The directory can contain thousands of entries. The job stops after about 285 minutes of processing, a detected data-provider limit or eight consecutive missing sessions. A partial run shows how many listings were attempted. An interrupted run can leave the last saved report in place. Full daily coverage is not guaranteed. The small test and watchlist are more reliable on the free data source.

Optional dated FII, EPS, cap and final 15-minute data can be provided as a separate Actions secret named `SCAN_FACTS`. Use the CSV text from the input template in Market scanner, with one row per ticker and session. Browser uploads are not sent to the scheduled runner.

## Privacy, maintenance and costs

- The repository is public. The workflow adds only the encrypted `data/latest.scan` report to the existing branch. The report comes from the scanner, with no account positions or broker credentials. Public Git history can retain prior encrypted reports, file sizes and timestamps. Never commit secrets, raw private files or a plaintext list.
- The report password is used on the GitHub runner and is entered on your own Streamlit server to open the report. It is not a login for the entire app. Use the app's sharing settings to restrict access where available. Only trust reviewed code and repository collaborators. Do not send your password in chat.
- Leave the password unchanged during normal use. If it is lost, previous reports cannot be recovered without the original password. To start fresh, remove only the encrypted latest.scan file from the current branch, set a new secret and run the job again. This does not erase earlier Git history.
- The workflow uses a standard Linux runner. GitHub's public repository policy and free account quotas can change. Check your billing controls before moving to a private repository. To pause all schedules, open **Actions → After close → … → Disable workflow**.
- A push failure after another commit is safe. Rerun the job on main. The workflow does not force-push. If the schedule does not run, verify the workflow is enabled on the default branch and that writes are permitted.
- The daily job cannot place orders. It does not call AI or news services. Those optional services are separate interactive features.
- References include [GitHub schedules](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule), [Actions secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets), [billing](https://docs.github.com/en/actions/concepts/billing-and-usage) and [Streamlit sharing](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app).
