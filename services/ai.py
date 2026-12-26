import streamlit as st
import requests

def generate_ai_commentary(stock, plan, news):
    cfg=st.secrets.get("ai", {}) if hasattr(st, "secrets") else {}
    if not cfg or not cfg.get("api_key"):
        return "AI is not configured. Add an OpenAI-compatible provider in .streamlit/secrets.toml. Do not use an LLM output as an order instruction."
    prompt=f"""You are a cautious equity research assistant. Do not fabricate facts or prices.
Stock data: {stock}
Rule-based illustrative plan: {plan}
News headlines: {[n['title'] for n in news[:8]]}
Explain technical/fundamental data limitations, identify missing information, provide bullish/bearish/neutral scenario and say NO TRADE if evidence is insufficient. Do not claim guaranteed returns. This is research, not personalised investment advice."""
    try:
        r=requests.post(cfg["base_url"].rstrip("/")+"/chat/completions",
            headers={"Authorization":f"Bearer {cfg['api_key']}","Content-Type":"application/json"},
            json={"model":cfg.get("model",""),"messages":[{"role":"user","content":prompt}],"temperature":0.2},timeout=45)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    except Exception as e:
        return f"AI request failed: {e}"
