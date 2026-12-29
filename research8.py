"""Ground answers in local ICMR evidence. Never send the question to an external service."""
import json,re,unicodedata
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer, ENGLISH_STOP_WORDS
from sync import snapshot,allowed
from guidance import emergency,route,reply
from analytics8 import analyse

UNSAFE=re.compile(r'\b(?:dose\w*|dosage|recommend\w*|advis\w*|administer\w*|start|avoid|must|should|give|stop|drug\w*|prescri\w*|inject\w*|medication\w*|tablet\w*|take|treat\w*|therapy|antibiotic\w*|metformin|insulin therapy|units?|infusion|refer|daily|monitor|discontinue|consider|initiat\w*|resuscitation|intravenous|bolus|transfusion|management|contraindicat\w*|drip|increase dose|references)\b|\d*\s*(?:mg|mcg|ml|mmol)\b|/kg|https?://',re.I)
def safe(s):
    return 35<=len(s)<=450 and not UNSAFE.search(s) and sum(x.isalpha() for x in s)>len(s)*.61

def snippets(raw):
    raw=unicodedata.normalize('NFKC',raw.replace('\u200c','')).replace('–','-')
    parts=[]
    # Numbered lists under descriptive headings. Keep the lead-in with the list.
    for m in re.finditer(r'(?m)^(SYMPTOMS|RISK FACTORS|SIGNS AND SYMPTOMS|CLINICAL FEATURES)\s*\n((?:[^\n]{1,70}\n){0,2}?)(\s*1\. [^\n]+(?:\n\d+\. [^\n]+){2,12})',raw):
        lead=' '.join(m[2].split())
        items=re.split(r'\s*\d+\.\s+',m[3])[1:]
        s=m[1].capitalize()+': '+lead+' '+', '.join(items)+'.'
        if safe(s):parts.append(s)
    for block in re.split(r'\n\s*\n|[•●∙]|\n(?=[A-Z][A-Z &()/-]{5,}\s*\n)',raw):
        text=' '.join(block.split())
        for s in re.split(r'(?<=[.?!])\s+(?=[A-Z])',text):
            s=re.sub(r'^(?:[A-Z /-]{4,} |(?:\d+\.)*\d+\s+|Definition\s+)+(?=[A-Z])','',s)
            if safe(s) and s.endswith(('.','!','?')) and re.search(r'\b(is|are|includes?|associated|refers?|defined|means?|occurs?|causes?|common|conducted|characteri[sz]ed|risk factors?|symptoms?|signs?|can|may|have|has|was|were)\b',s,re.I):
                parts.append(s)
    return list(dict.fromkeys(parts))[:15]

STOP=set(ENGLISH_STOP_WORDS)|set('please simple explain tell define describe icmr study report guidelines latest india indian medical according information question meaning common main details signs symptoms cause causes risk factors factor complications definition known does difference understand related happen happens health general research disease diseases'.split())
def terms(s):
    s=s.lower().replace('anemia','anaemia').replace('high blood pressure','hypertension').replace('t2dm','type 2 diabetes').replace('t1dm','type 1 diabetes').replace('diabetic','diabetes')
    return set(re.findall(r'[a-z0-9]+',s))-STOP

def find_evidence(q,docs):
    import clinical as c
    state=c.load()
    topic=terms(q)
    if not topic:return
    focus=''
    for pattern,word in [(r'symptoms?|signs?','symptom|sign|present|manifestation'),(r'risk factors?|causes?|why','risk|caus|associat|due to|etiolog'),(r'complication','complication|damage|consequence'),(r'what is|define|definition|meaning|what are',' is | are |defined|refers|means|conducted')]:
        if re.search(pattern,q,re.I):focus=word;break
    corpus=[];links=[]
    def add(title,url,page,text,edition=''):
        if not allowed(url):return
        ref=(title+(' · '+edition if edition else ''),url,page)
        title_hits=terms(title)
        if topic<=title_hits and not page:links.append(ref)
        if not safe(text):return
        words=terms(text)
        if not topic<=words|title_hits or not topic&words and not focus:return
        if focus and not re.search(focus,text,re.I):return
        if not text.endswith(('.','!','?')):return
        if focus.startswith(' is '):
            prefix=re.split(r'\b(?:is|are|means|refers|was|conducted|defined)\b',text,1,flags=re.I)[0]
            if 'conducted' in text and topic<=words:
                prefix=text
            elif not topic<=terms(prefix) or len(prefix.split())>len(topic)+2:return
            if not re.search(r'\b(is a|is an|is defined|refers to|is characteri[sz]ed|are defined|means|conducted|stands for)\b',text,re.I):return
        if focus.startswith('risk') and re.match(r'No |There is no ',text,re.I):return
        if 'risk factor' in q.lower() and 'risk factor' not in text.lower():return
        if len(topic&words)==0 and not re.search('symptom|sign|risk factor|complication',text,re.I):return
        corpus.append((text,ref))
    for u,title in state['docs'].items():
        add(title,u,None,'')
        entry=state['index'].get(u,{})
        digest=entry.get('hash')
        edition=c.DATES.get(digest) or c.CARDS.get(digest,['edition unverified'])[0]
        for page,items in entry.get('passages',{}).items():
            for passage in items:add(title,u,int(page),passage,edition)
    reports=snapshot('pdf_index') or {}
    baseline=json.loads(Path(__file__).with_name('report_seed8.json').read_text('utf8'))
    for _,title,u in docs:
        add(title,u,None,'')
        entry=reports.get(u,baseline.get(u,{}))
        if u in baseline and entry.get('digest')==baseline[u].get('digest') and entry.get('ok'):
            for page,s in baseline[u]['text']:add(title,u,page,s)
        if entry.get('ok'):
            for page,s in entry['text']:add(title,u,page,s)
    if not corpus:
        if links:return reply('Directory only','I found related documents but no passage that answers this question. Open the sources to check their scope.',links[:4])
        return
    vec=TfidfVectorizer(stop_words='english',ngram_range=(1,2),token_pattern=r'(?u)\b\w+\b')
    m=vec.fit_transform([q]+[s for s,_ in corpus])
    score=(m[1:]@m[0].T).toarray().ravel()
    if focus.startswith(' is '):
        for i,(sentence,ref) in enumerate(corpus):
            prefix=re.split(r'\b(?:is|are|refers|means)\b',sentence,1,flags=re.I)[0]
            if terms(prefix)-{'mellitus'}==topic:score[i]+=1
    best=max(range(len(corpus)),key=lambda i:score[i]+.35*(topic<=terms(corpus[i][0]))+.25*bool(re.search(r'\b(?:is a|refers to|defined as|is an)\b',corpus[i][0],re.I) and focus.startswith(' is ')))
    text,ref=corpus[best]
    return reply('ICMR document excerpt · verify context','“'+text+'”',[ref])

def respond(q,scope,records,select,display,seed,status):
    alert=emergency(q)
    if alert:return alert
    personal=re.search(r'\b(my|i|mine|father|mother|patient|should|dosage|dose\w*|prescri\w*|medication\w*|take|drug\w*|treatment|therap\w*|insulin dose|mg|tablet\w*|medicine\w*|management|how to treat|diagnos\w*)\b|\d+\s*/\s*\d+',q,re.I)
    if personal:
        result=route(q)
        if result:return result
    data=records(scope)
    result=analyse(q,data)
    if result is not None:
        return dict(mode='CSV analysis · '+scope+' · '+status(),text=result['text'],rows=[list(map(display,r[:-1]))+[r[-1]] for r in result['rows']],sources=[])
    docs=snapshot('catalogue') or seed
    descriptive=re.search(r'\b(what is|what are|explain|define|meaning|causes?|signs?|symptoms?|complications?|risk factors?|describe|why|how does|how do)\b',q,re.I)
    if descriptive and not personal and not re.search(r'\b(prevent\w*|diet|lifestyle|treat\w*|guidelines?|should|medicine\w*|exercise|cure|protocol|manage\w*|case|advice|help me|pain now)\b',q,re.I):
        evidence=find_evidence(q,docs)
        if evidence:return evidence
        return reply('Evidence unavailable','No verified passage matched this question. Search by topic in the clinical directory, or ask for a statistic by indicator and region.')
    result=route(q)
    if result:return result
    from assistant import answer,retrieve
    if retrieve(q,data,select):return answer(q,data,docs,select,display)
    return find_evidence(q,docs) or reply('Evidence unavailable','I could not verify an answer from the indexed ICMR documents or CSV. Try a disease name, a survey indicator or a region.')
