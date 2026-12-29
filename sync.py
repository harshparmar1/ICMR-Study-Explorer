import json, os, sqlite3, time, hashlib, logging
from datetime import datetime, timezone
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.parse import urljoin, urlsplit, quote
from urllib.robotparser import RobotFileParser
from pathlib import Path
from contextlib import closing
from bs4 import BeautifulSoup

BASE='https://www.icmr.gov.in'
BOT='StudyExplorer/2.0'
class Direct(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def allowed(url):
    return urlsplit(url).netloc=='www.icmr.gov.in' and url.startswith(BASE+'/')

def get(url,limit):
    if not allowed(url):
        raise ValueError('ICMR host required')
    with build_opener(Direct()).open(Request(url,headers={'User-Agent':BOT}),timeout=60) as resp:
        data=resp.read(limit+1)
    if len(data)>limit:
        raise ValueError('Too large')
    return data

def parse(html):
    docs={}
    for section in BeautifulSoup(html,'html.parser').select('#accordion li.card'):
        category=section.select_one('button').get_text(' ',strip=True)
        for tr in section.select('tr'):
            cells=tr.select('td')
            if len(cells)<2: continue
            title=cells[1].get_text(' ',strip=True)
            for a in tr.select('a[href]'):
                u=urljoin(BASE,quote(a['href'].strip(),safe=':/%?=&'))
                if allowed(u) and urlsplit(u).path.lower().endswith(('.pdf','.csv','.xlsx')) and title:
                    docs[u]=[category,title,u]
    if not docs: raise ValueError('No reports found')
    return list(docs.values())

def connect():
    if os.getenv('DATABASE_URL'):
        import psycopg
        return psycopg.connect(os.environ['DATABASE_URL'])
    return sqlite3.connect('research.db')

def snapshot(kind,items=None):
    with closing(connect()) as db:
        db.execute('CREATE TABLE IF NOT EXISTS study_snapshots (kind TEXT, stamp TEXT, body TEXT, PRIMARY KEY(kind,stamp))')
        mark='%s' if os.getenv('DATABASE_URL') else '?'
        previous=db.execute(f'SELECT stamp,body FROM study_snapshots WHERE kind={mark} ORDER BY stamp DESC LIMIT 1',(kind,)).fetchone()
        if items is not None:
            body=json.dumps(items,ensure_ascii=False)
            if not previous or previous[1]!=body:
                if kind in ('pdf_index','clinical7','clinical8'): db.execute(f'DELETE FROM study_snapshots WHERE kind={mark}',(kind,))
                db.execute('INSERT INTO study_snapshots VALUES ('+','.join([mark]*3)+')',(kind,datetime.now(timezone.utc).isoformat(),body))
        db.commit()
        return json.loads(previous[1]) if previous else None

def _refresh():
    robot=RobotFileParser()
    robot.parse(get(BASE+'/robots.txt',500000).decode().splitlines())
    if not robot.can_fetch(BOT,BASE+'/reports'): raise PermissionError('Robots exclusion')
    time.sleep(max(2,robot.crawl_delay(BOT) or 0))
    docs=parse(get(BASE+'/reports',5000000))
    old=snapshot('catalogue') or json.loads(Path('catalogue.json').read_text(encoding='utf8'))
    if len(docs)<0.85*len(old): raise ValueError('Unexpected catalogue shrinkage')
    from updates import refresh_numbers
    refresh_numbers(docs,robot,previous=old)
    snapshot('catalogue',docs)
    snapshot('checked',datetime.now(timezone.utc).isoformat(timespec='minutes'))

    snapshot('sync_error','')
    from library_index import update_index
    update_index([d for d in docs if urlsplit(d[2]).path.lower().endswith('.pdf')],robot)

def refresh():
    try:
        _refresh()
    except Exception as error:
        snapshot('sync_error',type(error).__name__)
        raise

def daily():
    while True:
        try:
            checked=snapshot('checked')
            if snapshot('sync_error') or not snapshot('published') or not checked or time.time()-datetime.fromisoformat(checked).timestamp()>=86400:
                refresh()
        except Exception:
            logging.exception('Refresh failed. Last catalogue retained.')
        time.sleep(3600)

if __name__=='__main__': refresh()
