import sqlite3
import pandas as pd
from pathlib import Path
DB=Path("data/stock_terminal.sqlite")

def init_db():
    DB.parent.mkdir(exist_ok=True)
    with sqlite3.connect(DB) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT, scanned_at TEXT DEFAULT CURRENT_TIMESTAMP,
            payload TEXT NOT NULL)""")

def save_scan(df):
    with sqlite3.connect(DB) as con:
        con.execute("INSERT INTO scans(payload) VALUES (?)",(df.to_json(orient="records"),))

def load_latest_scan():
    try:
        with sqlite3.connect(DB) as con:
            row=con.execute("SELECT payload FROM scans ORDER BY id DESC LIMIT 1").fetchone()
        return pd.read_json(row[0]) if row else pd.DataFrame()
    except Exception:
        return pd.DataFrame()
