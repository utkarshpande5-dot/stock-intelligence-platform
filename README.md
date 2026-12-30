# Stock Intelligence Terminal 2.0

End-of-day paper research for Indian cash equities. No order route is enabled.

| Workspace | Purpose |
|---|---|
| Portfolio tests | Compare simulated portfolios, benchmarks, costs and every trade. Opens without a password. |
| Quant rankings | Review momentum and adaptive scores from the latest encrypted directory scan. |
| Forward results | Track separate paper accounts from scheduled scans, with frozen Friday plans. |
| Market & sectors | Inspect current market and industry context. |
| AI strategy lab | Review the earlier decision-tree competition, including withheld models. |

**Show previous studies** opens the EMA, first green, fund, swing, history and data review pages. The old seven-rule scanner, demo and Yahoo prototype screens have been retired. Historical studies use their original assumptions.

[Installation and daily scans](DAILY_SCAN.md) · [Method, results and reproduction](RESEARCH20.md) · [Earlier data checks](RESEARCH19.md)

For a local checkout of the complete repository, use Python 3.12.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m streamlit run app.py
```

The update ZIP contains changes for the existing version 1.9 repository. Keep the original project and both workflows in place. Portfolio simulations include losing periods and cannot establish future profitability.
