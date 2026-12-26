"""每次运行：抓取 RSS -> 去重 -> 每类最多新增 20 条 -> 生成 docs/index.html"""
import html, json, os, re, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

PER_RUN = 20
FEEDS = {
    "政治": [
        ("NYT", "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml"),
        ("NPR", "https://feeds.npr.org/1014/rss.xml"),
        ("Politico", "https://rss.politico.com/politics-news.xml"),
        ("BBC", "https://feeds.bbci.co.uk/news/politics/rss.xml"),
        ("Guardian", "https://www.theguardian.com/politics/rss"),
        ("Guardian US", "https://www.theguardian.com/us-news/us-politics/rss"),
        ("DW", "https://rss.dw.com/rdf/rss-en-eu"),
        ("France 24", "https://www.france24.com/en/europe/rss"),
    ],
    "科技": [
        ("NYT", "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml"),
        ("NPR", "https://feeds.npr.org/1019/rss.xml"),
        ("BBC", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ("Guardian", "https://www.theguardian.com/technology/rss"),
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
        ("TechCrunch", "https://techcrunch.com/feed/"),
    ],
    "财经": [
        ("NYT", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
        ("NPR", "https://feeds.npr.org/1006/rss.xml"),
        ("BBC", "https://feeds.bbci.co.uk/news/business/rss.xml"),
        ("Guardian", "https://www.theguardian.com/business/rss"),
        ("CNBC", "https://www.cnbc.com/id/10001147/device/rss/rss.html"),
        ("DW", "https://rss.dw.com/rdf/rss-en-bus"),
    ],
}
STOP = set("the a an to of in on for and or as at is are be with by from after over says new how why what".split())

def words(title):
    return set(re.findall(r"[a-z0-9]+", title.lower())) - STOP

def similar(a, b):
    """标题用词高度重合，视为同一件事"""
    return bool(a and b) and len(a & b) / len(a | b) >= 0.5

def parse_date(s):
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

def parse_feed(data, source):
    out = []
    for node in ET.fromstring(data).iter():
        if node.tag.split("}")[-1] not in ("item", "entry"):
            continue
        f = {}
        for c in node:
            name = c.tag.split("}")[-1]
            if name == "link" and c.get("href"):
                if c.get("rel", "alternate") == "alternate":
                    f["link"] = c.get("href")
            elif c.text:
                f.setdefault(name, c.text.strip())
        date = parse_date(f.get("pubDate") or f.get("published") or f.get("date") or f.get("updated") or "")
        title, link = html.unescape(f.get("title", "")), f.get("link", "")
        if title and date and link.startswith(("https://", "http://")):
            out.append({"title": title, "link": link.split("?")[0].split("#")[0],
                        "source": source, "time": date.astimezone(timezone.utc).isoformat()})
    return out

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal news reader)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def update(state, fetcher=fetch, now=None):
    now = now or datetime.now(timezone.utc)
    seen = [s for s in state.get("seen", []) if s["at"] > (now - timedelta(days=7)).isoformat()]
    links = {s["link"] for s in seen}
    titles = [words(s["title"]) for s in seen]
    shown = state.get("shown", {})
    for cat, feeds in FEEDS.items():
        pool = []
        for source, url in feeds:
            try:
                pool += parse_feed(fetcher(url), source)[:40]
            except Exception as e:
                print(f"抓取失败 {source} {url}: {e}")
        fresh = []
        oldest = (now - timedelta(hours=48)).isoformat()
        for it in sorted(pool, key=lambda x: x["time"], reverse=True):
            w = words(it["title"])
            if len(fresh) == PER_RUN:
                break
            if it["time"] < oldest or it["link"] in links or any(similar(w, t) for t in titles):
                continue
            fresh.append(it)
            links.add(it["link"])
            titles.append(w)
            seen.append({"link": it["link"], "title": it["title"], "at": now.isoformat()})
        old = [dict(i, new=False) for i in shown.get(cat, [])]
        shown[cat] = ([dict(i, new=True) for i in fresh] + old)[:PER_RUN]
        print(f"{cat}: 本次新增 {len(fresh)} 条")
    return {"seen": seen, "shown": shown, "updated": now.isoformat()}

def render(state):
    bj = timezone(timedelta(hours=8))
    t = lambda s: datetime.fromisoformat(s).astimezone(bj).strftime("%m-%d %H:%M")
    cols = ""
    for cat, items in state["shown"].items():
        lis = "".join(
            f'<li><a href="{html.escape(i["link"])}" target="_blank" rel="noopener">{html.escape(i["title"])}</a>'
            f'<small>{html.escape(i["source"])} · {t(i["time"])}{" · <b>新</b>" if i["new"] else ""}</small></li>'
            for i in items)
        cols += f"<section><h2>{cat}</h2><ol>{lis}</ol></section>"
    return f"""<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="600">
<title>欧美新闻速览</title><style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:1200px;margin:auto;padding:16px}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px}}
li{{margin-bottom:12px}}a{{color:inherit;text-decoration:none}}a:hover{{text-decoration:underline}}
small{{display:block;color:#777}}b{{color:#c00}}</style>
<h1>欧美新闻速览</h1><p>更新于北京时间 {t(state["updated"])}</p><main>{cols}</main></html>"""

if __name__ == "__main__":
    state = {}
    if os.path.exists("state.json"):
        with open("state.json", encoding="utf-8") as f:
            state = json.load(f)
    state = update(state)
    if not any(state["shown"].values()):
        raise SystemExit("没有抓到任何新闻，请检查上面的错误")
    with open("state.json", "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)
    os.makedirs("docs", exist_ok=True)
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(render(state))
