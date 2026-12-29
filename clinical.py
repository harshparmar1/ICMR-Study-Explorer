"""Page retrieval with source-bound, constrained educational synthesis."""
import json, logging, re, time, unicodedata
from hashlib import sha256
from pathlib import Path
import pymupdf
from sklearn.feature_extraction.text import TfidfVectorizer
from sync import BASE, BOT, RobotFileParser, get, snapshot, allowed
import guidance as g

STW=BASE+'/standard-treatment-workflows-stws'
HERE=Path(__file__).parent
KEY='clinical8'
def load():
    return snapshot(KEY) or json.loads((HERE/'clinical_seed.json').read_text('utf8'))

def tokens(text):
    return re.findall('[a-z0-9]+',unicodedata.normalize('NFKC',text).lower())

def index_pdf(data):
    if not data.startswith(b'%PDF') or len(data)>30000000:
        raise ValueError('Unsupported PDF')
    pages={}
    passages={}
    with pymupdf.open(stream=data,filetype='pdf') as book:
        for n in range(min(len(book),200)):
            from research8 import snippets
            text=book[n].get_text()[:40000]
            words=tokens(text)
            extracted=snippets(text)
            if extracted:passages[str(n+1)]=extracted
            if len(words)>=15:
                pages[str(n+1)]=' '.join(sorted(set(words))[:1500])
    return dict(hash=sha256(data).hexdigest(),pages=pages,passages=passages,attempt=time.time())

def update(s,fetch,limit=8):
    now=time.time()
    if not s.get('checked') or now-s['checked']>=86400:
        works=g.directory(fetch(STW))
        docs={**works,**g.state()['docs']}
        s['pending']=list(dict.fromkeys([u for u in docs if u not in s['docs']]+
                          [u for u in s['pending'] if u in docs]))
        s['docs']=docs
        s['index']={u:v for u,v in s['index'].items() if u in docs}
        s['checked']=now
    idx=s['index']
    due=sorted((u for u in s['docs'] if now-idx.get(u,{}).get('attempt',0)>=
                (86400 if not idx.get(u,{}).get('pages') or idx[u]['hash'] in CARDS else 7*86400)),
                key=lambda u:idx.get(u,{}).get('attempt',0))
    priority=[u for u in due if idx.get(u,{}).get('hash') in CARDS]
    for u in list(dict.fromkeys(s['pending']+priority+due))[:limit]:
        try:
            if not allowed(u): raise ValueError('Source host')
            idx[u]=index_pdf(fetch(u))
        except Exception as exc:
            idx[u]=dict(attempt=now,pages={},hash='',error=type(exc).__name__)
        if u in s['pending']:s['pending'].remove(u)
    s['failed']=False
    return s

def monitor():
    while True:
        try:
            s=load()
            robots=RobotFileParser()
            robots.parse(get(BASE+'/robots.txt',500000).decode().splitlines())
            def fetch(u):
                if not robots.can_fetch(BOT,u):raise PermissionError()
                time.sleep(max(3,robots.crawl_delay(BOT) or 0))
                return get(u,30000000)
            try:
                update(s,fetch)
            except Exception:
                s['failed']=True
                logging.exception('Workflow directory unavailable')
            snapshot(KEY,s)
        except Exception:
            logging.exception('Clinical index refresh failed')
        time.sleep(3600)

def overview():
    s=load()
    count=sum(bool(v['pages']) for v in s['index'].values())
    cached=' · cached workflow list' if s.get('failed') or time.time()-s.get('checked',0)>90000 else ''
    return dict(docs=s['docs'],status=f"{count} of {len(s['docs'])} PDFs searchable · {len(s['index'])-count} unavailable or unreadable{cached} · "+g.status(g.state()).replace('Directory','Guideline directory'))

# Digest, edition, concept, page anchors and general summary. Only exact source
# versions unlock explanatory text. Unseen versions are reference-only.
CARDS={
'bffc8acfa65ce92ec2d9bb914f8232b397603b8c1b0a30f1906261492a0f2ab0':
 ('May 2026','hypertension','grade pharmacological lifestyle 160 179 100 109',
  'The adult workflow combines clinician-directed medication with lifestyle changes such as reducing salt and avoiding tobacco. A clinician must assess the measurement and individual circumstances before choosing treatment.'),
'4a96115a9bbad018562082654e2d8ae90349a3a04bdfcbbebda790fc56e3fc8c':
 ('October 2019','asthma','inhaler triggers education',
  'The asthma workflow highlights checking inhaler technique, discussing triggers and warning signs, and reviewing symptom control at follow-up.'),
'bcad0bfca7c2ec3a10a9b695cec7b1f2f91881bad01d05d0ed3c94925ad820fb':
 ('July 2022','diabetes type ii','dietary activity pharmacotherapy',
  'The type 2 diabetes workflow covers diet, physical activity, avoiding tobacco, clinician-selected medication and follow-up to review progress.'),
'cc3dc5bc01a0a70ef2ae591c334aa7381858bc5350022c59be5f6dd61a3f2263':
 ('July 2022','diabetes type i','education insulin exercise',
  'The type 1 diabetes workflow includes insulin care supervised by the clinical team, glucose monitoring, exercise and education for patients and caregivers.')}
DATES={g.PINS[g.ONE]:'2022',g.PINS[g.TWO]:'2018'}

def search(s,topic,q):
    candidates=[]
    keys=set(tokens(topic))
    for url,entry in s['index'].items():
        title=s['docs'][url]
        title_words=set(tokens(title))
        for page,words in entry['pages'].items():
            if not keys or not keys.issubset(title_words|set(words.split())):continue
            candidates.append((url,title,int(page),entry['hash'],words))
    if not candidates:return []
    matrix=TfidfVectorizer(stop_words='english',token_pattern=r'(?u)\b\w+\b').fit_transform(
        [topic+' '+q]+[(title+' ')*6+words for _,title,_,_,words in candidates])
    scores=(matrix[1:]@matrix[0].T).toarray().ravel()
    return [candidates[i] for i in scores.argsort()[::-1] if scores[i]>0]

def clinical(question):
    q=' '.join(tokens(question))
    def has(p):return re.search(r'\b(?:'+p+r')\b',q)
    bp=re.search(r'\b(\d{2,3})\s*/\s*(\d{2,3})\b',question)
    if has('do i have|am i|is this dangerous|can i take|should i|my bp|my blood pressure'):
        return g.reply('Personal care','I cannot diagnose or prescribe. Seek prompt clinical assessment for an actual concern.')
    if not bp and not has(r'case|patient|treat\w*|manage\w*|therapy|clinical|workflow\w*|protocol\w*|diagnos\w*|guidelines?|high bp|high blood pressure|asthma|how to treat|clinical pathway|medical advice|what can be done|what to do|symptoms?'):
        return None
    if has(r'i|my|me|mine|our|father|mother|wife|husband|son|daughter|dad|mom|real patient|dose\w*|dosage\w*|prescri\w*|mg|\d+mg|take|stop|start|which (medicine|drug|tablet)|how much|inject\w*|medicin\w*|tablet\w*|insulin|metformin|amlodipine|pills?|drugs?|medication\w*'):
        return g.reply('Personal care','For an actual reading or medication decision, seek prompt assessment from a qualified clinician. I cannot select a medicine or dose. If this may be an emergency, call local emergency services now.')
    edu=has(r'case|exam|example|hypothetical|student|educational|workflow\w*|guidelines?|icmr|teaching|study')
    if (bp or has('patient|should|symptoms?')) and not edu:
        return g.reply('Personal care','Please seek prompt clinical assessment for a real case. For study, ask about the general ICMR workflow without personal details.')
    if has(r'pregnan\w*|gestational|child\w*|infant|newborn|pediatric|paediatric|postpartum|kidney|renal|stroke|heart failure|severe|acute|crisis|complication\w*'):
        return g.reply('Scope check','This scenario needs a more specific clinical pathway. No individual treatment can be inferred here.',[('ICMR workflows',STW,None)])
    topic=''
    if has('bp|hypertension|blood pressure|htn') or bp:topic='hypertension'
    elif has('asthma'):topic='asthma'
    elif has('diabetes|diabetic'):
        if has('type 1|type i'):topic='diabetes type i'
        elif has('type 2|type ii'):topic='diabetes type ii'
        elif has('guidelines?'):return None
        else:return g.reply('Scope check','Specify type 1 or type 2 diabetes to look up a management workflow.')
    if sum(bool(has(t)) for t in ['hypertension|blood pressure|bp|htn','diabetes|diabetic','asthma'])>1:
        return g.reply('Scope check','Several conditions are involved. No combined management pathway is verified here.')
    s=load()
    if not topic:
        ignore=set('what is the of for a an to should be given how does icmr according recommend treatment management clinical patient has case study guidelines guideline workflow protocol general explain show in diagnosis educational with and'.split())
        topic=' '.join(w for w in q.split() if w not in ignore and len(w)>2 and w.isalpha())
    hits=search(s,topic,q)
    refs=[]
    for url,title,page,digest,words in hits:
        card=CARDS.get(digest)
        edition=card[0] if card else DATES.get(digest,'publication date unverified')
        ref=(title+' · '+edition,url,page)
        if len(refs)<3:refs.append(ref)
        if s.get('failed') or time.time()-s['index'][url]['attempt']>172800:continue
        if not card or topic!=card[1] or not set(card[2].split())<=set(words.split()):continue
        if has('diagnosis|diagnose|symptoms?|side effects?|contraindications?|causes?|prevention|surgery|cure|definition|mortality|risks?|prognosis|investigations?|tests?|cancer|infection|allergy|allergic|complications?|screening|prevalence|pregnancy'):continue
        age=re.search(r'\b(\d+) (?:years? old|yo|yrs?)\b',q)
        intro=''
        if topic=='hypertension':
            if age and int(age[1])<18:continue
            if bp and not age and not has('adult|adults'):continue
            if bp:
                a,b=map(int,bp.groups())
                if not (90<=a<180 and 50<=b<110 and a>b and (a>=160 or b>=100)):continue
                intro=f'For this adult teaching case, a correctly measured clinic BP of {a}/{b} mmHg falls in the Grade 2 range. '
            elif has(r'\d{3}|grade 3'):continue
        if bp and topic!='hypertension':continue
        return g.reply('ICMR workflow · educational summary',intro+card[3],[ref])
    if refs:return g.reply('Reference only','Relevant pages found, but no verified summary covers this question. Check the edition and applicability with a clinician.',refs)
    links=[(t+' · date unverified',u,None) for u,t in s['docs'].items() if topic and set(tokens(topic))<=set(tokens(t))]
    return g.reply('No verified answer','No matching indexed evidence supports a management answer. Browse these ICMR sources.',links[:3] or [('ICMR workflows',STW,None)])
