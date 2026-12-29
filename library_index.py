"""Local, page-cited text index. No patient uploads or arbitrary URLs."""
import re, json, os, time, logging, hashlib
from pathlib import Path
import pymupdf
from sync import snapshot, allowed, get
from sklearn.feature_extraction.text import TfidfVectorizer

def chunks(pdf):
    if b'%%EOF' not in pdf[-2048:] or not pdf.startswith(b'%PDF'): raise ValueError('Expected PDF')
    result=[]
    with pymupdf.open(stream=pdf,filetype='pdf') as book:
        for page in book:
            if page.number>=120: break
            raw=page.get_text().replace('\u200c','').replace('\x00','')
            lines=' '.join(raw.split())
            if len(lines)<65: continue
            for sentence in re.split(r'(?<=[.!?])\s+',lines):
                if 65<=len(sentence)<=550 and sum(c.isalpha() for c in sentence)>len(sentence)*.55:
                    result.append([page.number+1,sentence])
            if len(result)>=1500: break
    return result[:1500]

def update_index(docs,robot):
    current=snapshot('pdf_index') or {}
    # Rotate through older reports after new URLs. Keep a bounded workload.
    ordered=sorted(docs,key=lambda d:current.get(d[2],{}).get('attempt',0))
    for category,title,url in ordered[:int(os.getenv('PDF_BATCH','3'))]:
        if not allowed(url) or not robot.can_fetch('StudyExplorer/2.0',url): continue
        entry=current.setdefault(url,{})
        entry['attempt']=time.time()
        try:
            time.sleep(max(3,robot.crawl_delay('StudyExplorer/2.0') or 0))
            pdf=get(url,15_000_000)
            digest=hashlib.sha256(pdf).hexdigest()
            if digest!=entry.get('digest') or not entry.get('text'):
                entry.update(text=chunks(pdf),digest=digest)
            entry['ok']=True
        except Exception:
            logging.exception('Could not index %s',url)
            entry['ok']=False
    snapshot('pdf_index',current)

def evidence(query,docs):
    index=snapshot('pdf_index') or {}
    corpus=[]
    for _,title,url in docs:
        item=index.get(url,{})
        if not item.get('ok'): continue
        corpus.extend((title,url,page,text) for page,text in item['text'])
    if not corpus: return []
    vector=TfidfVectorizer(stop_words='english')
    matrix=vector.fit_transform([row[-1] for row in corpus])
    tokens=set(vector.build_analyzer()(query))-{'icmr','report','survey','study','tell','explain'}
    if not tokens or tokens-set(vector.vocabulary_): return []
    scores=(matrix@vector.transform([' '.join(tokens)]).T).toarray().ravel()
    return [corpus[i] for i in (-scores).argsort()[:25] if scores[i]>.06 and tokens<=set(vector.build_analyzer()(corpus[i][-1]))][:5]
