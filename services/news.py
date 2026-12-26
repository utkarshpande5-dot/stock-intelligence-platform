import feedparser
from urllib.parse import quote

def get_news(symbol):
    url=f"https://news.google.com/rss/search?q={quote(symbol+' India stock')}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        feed=feedparser.parse(url)
        return [{"title":e.get("title",""),"link":e.get("link","#"),"source":e.get("source",{}).get("title","News feed")} for e in feed.entries[:10]]
    except Exception:
        return []
