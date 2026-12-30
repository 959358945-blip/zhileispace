#!/usr/bin/env python3
"""Fetch public RSS/Atom items for AI Navigator. Keeps source links and dates; no generated claims."""
import json, re, time, urllib.request, urllib.error
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'ai-news.json'
SOURCES = [
    {'id':'openai','name':'OpenAI News','category':'官方动态','url':'https://openai.com/news/rss.xml'},
    {'id':'deepmind','name':'Google DeepMind','category':'官方动态','url':'https://deepmind.google/blog/rss.xml'},
    {'id':'google-ai','name':'Google AI','category':'官方动态','url':'https://blog.google/innovation-and-ai/technology/ai/rss/'},
    {'id':'huggingface','name':'Hugging Face','category':'开源生态','url':'https://huggingface.co/blog/feed.xml'},
    {'id':'techcrunch','name':'TechCrunch AI','category':'行业报道','url':'https://techcrunch.com/category/artificial-intelligence/feed/'},
    {'id':'the-verge','name':'The Verge AI','category':'行业报道','url':'https://www.theverge.com/rss/ai-artificial-intelligence/index.xml'},
    {'id':'arxiv','name':'arXiv cs.AI','category':'研究论文','url':'https://rss.arxiv.org/rss/cs.AI'},
]

def clean(s):
    s = re.sub(r'<[^>]+>', ' ', s or '')
    return re.sub(r'\s+', ' ', s).strip()

def child_text(el, names):
    for child in list(el):
        tag = child.tag.split('}')[-1].lower()
        if tag in names:
            if tag == 'encoded':
                return ''.join(child.itertext())
            return ''.join(child.itertext())
    return ''

def parse_date(raw):
    if not raw: return None
    raw = raw.strip()
    try:
        d = parsedate_to_datetime(raw)
        if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).isoformat(timespec='seconds')
    except Exception: pass
    try:
        d = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).isoformat(timespec='seconds')
    except Exception: return None

def parse_feed(source, xml):
    root = ET.fromstring(xml)
    items = []
    # RSS items or Atom entries
    nodes = [n for n in root.iter() if n.tag.split('}')[-1].lower() in ('item','entry')]
    for node in nodes[:40]:
        title = clean(child_text(node, {'title'}))
        link = ''
        for c in list(node):
            if c.tag.split('}')[-1].lower() == 'link':
                link = c.attrib.get('href') or (c.text or '').strip()
                if link: break
        if not link:
            link = child_text(node, {'guid','id'})
        summary = clean(child_text(node, {'description','summary','content','encoded'}))
        date_raw = child_text(node, {'pubdate','published','updated','date','created'})
        if title and link.startswith(('http://','https://')):
            items.append({'title':title[:300], 'summary':summary[:500], 'url':link,
                          'published_at':parse_date(date_raw), 'source_id':source['id'],
                          'source_name':source['name'], 'category':source['category']})
    return items

def main():
    all_items, source_status = [], []
    for src in SOURCES:
        req = urllib.request.Request(src['url'], headers={'User-Agent':'AI-Navigator-NewsBot/1.0 (+https://zhilei.is-a.dev/)', 'Accept':'application/rss+xml, application/atom+xml, application/xml, text/xml, */*'})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp: raw = resp.read(5_000_000)
            found = parse_feed(src, raw)
            source_status.append({'id':src['id'],'name':src['name'],'url':src['url'],'status':'ok','items':len(found)})
            all_items.extend(found)
            print(f"{src['name']}: {len(found)} items")
        except Exception as exc:
            source_status.append({'id':src['id'],'name':src['name'],'url':src['url'],'status':'error','error':str(exc)[:240]})
            print(f"WARN {src['name']}: {exc}")
    # Do not replace an existing healthy feed if every upstream is unavailable.
    if not all_items:
        raise SystemExit('All AI news feeds failed or returned no usable entries; existing data was preserved.')
    unique = {}
    for item in all_items:
        unique[item['url']] = item
    items = sorted(unique.values(), key=lambda x: x.get('published_at') or '', reverse=True)[:250]
    payload = {'schema_version':1,'status':'ok','provider':'Public RSS/Atom feeds',
      'updated_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),
      'item_count':len(items),'source_count':len(SOURCES),'successful_source_count':sum(x['status']=='ok' for x in source_status),
      'sources':source_status,'items':items,
      'notes':['Items are displayed from their publishers; titles, summaries, publication dates and links are not independently rewritten.','Publication dates are shown only when supplied by the source.','RSS availability and update timing depend on each publisher.']}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"Wrote {len(items)} unique news items from {payload['successful_source_count']}/{len(SOURCES)} feeds.")
if __name__ == '__main__': main()
