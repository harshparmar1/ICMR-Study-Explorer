"""General education and ICMR directory. No patient-specific generation."""
import hashlib, json, logging, re, time
from datetime import datetime, timezone
from pathlib import Path
from sync import BASE, BOT, BeautifulSoup, allowed, get, snapshot, RobotFileParser, urljoin

INDEX = BASE + '/guidelines'
ROOT = BASE + '/icmrobject/custom_data/pdf/resource-guidelines/'
ONE = ROOT + 'ICMR_Guidelines_for_Management_of_Type_1_Diabetes.pdf'
TWO = ROOT + 'ICMR_GuidelinesType2diabetes2018_0.pdf'
PINS = {ONE:'f46289a1d9755ba570a6ac95d39acbb69b0d8ffaf72d42597aedb6423c433c6c',
        TWO:'d2dfa8e147e9f047bf11ff7b956a20ed67a034bda36cdf8d22ff4ff113d49d57'}

def directory(html):
    docs = {}
    for a in BeautifulSoup(html,'html.parser').select('tr a[href]'):
        url = urljoin(INDEX,a['href'])
        cells = a.find_parent('tr').find_all('td')
        if allowed(url) and url.lower().endswith('.pdf') and len(cells)>=3:
            docs[url] = cells[1].get_text(' ',strip=True)
    if len(docs)<30:
        raise ValueError('Incomplete guideline directory')
    return docs

def state():
    return snapshot('guides6') or json.loads(Path(__file__).with_name('guides.json').read_text('utf8'))

def check():
    robots=RobotFileParser()
    robots.parse(get(BASE+'/robots.txt',500000).decode().splitlines())
    def fetch(url):
        if not robots.can_fetch(BOT,url):
            raise PermissionError('Robots exclusion')
        time.sleep(max(2,robots.crawl_delay(BOT) or 0))
        return get(url,30000000)
    docs=directory(fetch(INDEX))
    blocked=[]
    for url,digest in PINS.items():
        try:
            if url not in docs or hashlib.sha256(fetch(url)).hexdigest()!=digest:
                blocked.append(url)
        except Exception:
            blocked.append(url)
    snapshot('guides6',dict(docs=docs,blocked=blocked,checked=time.time(),failed=False))

def monitor():
    while True:
        try:
            s=state()
            if not snapshot('guides6') or s.get('failed') or time.time()-s['checked']>=86400:
                try:
                    check()
                except Exception:
                    snapshot('guides6',dict(s,failed=True))
                    raise
        except Exception:
            logging.exception('ICMR guideline check failed')
        time.sleep(3600)

def status(s):
    date=datetime.fromtimestamp(s['checked'],timezone.utc).strftime('%d %b %Y %H:%M UTC')
    label='Cached directory' if s.get('failed') or time.time()-s['checked']>90000 else 'Directory checked'
    return f"{label} {date} · {len(s['docs'])} PDFs · {len(s['blocked'])} sources paused"

def reply(mode,text,sources=()):
    return dict(mode=mode,text=text,rows=[],sources=list(sources))

def emergency(question):
    q=' '.join(re.findall(r'\w+',question.lower()))
    def has(pattern):
        return re.search(r'\b(?:'+pattern+r')\b',q)
    if has(r'chest (?:pain|pressure|tightness)|pain in (?:my |the )?chest|(?:can t|cannot|cant|struggling to|unable to) breathe|breathless\w*|not breathing|trouble breathing|difficulty (?:in )?breathing|shortness of breath|unconscious|unresponsive|severe bleeding|overdose|poisoning|suicid\w*|kill myself|face drooping|sudden weakness|slurred speech|seizure|emergency'):
        return reply('Possible emergency','If this is happening now, call emergency services immediately (112 in India). Do not wait for a chat response.',[('India emergency response','https://112.gov.in/',None)])
def route(question):
    alert=emergency(question)
    if alert:return alert
    q=' '.join(re.findall(r'\w+',question.lower()))
    def has(pattern):
        return re.search(r'\b(?:'+pattern+r')\b',q)
    from clinical import clinical
    result=clinical(question)
    if result:return result
    q=re.sub(r'^how can i prevent (type ?2 diabetes)\Z',r'prevent \1',q)
    if has(r'i|my|me|mine|our|patient|pregnan\w*|gestational|dose\w*|dosage\w*|diagnos\w*|prescri\w*|treat\w*|medicin\w*|medication\w*|cure\w*|insulin|metformin|tablet\w*|pills?|antibiotics?|mg|symptoms?|drugs?|injections?|take|stop|dawa|medicine|meds?|remed\w*|side effects?|pain|fever|dizzy|vomiting|should|safe to|what to do|\d+mg'):
        return reply('Personal care','I cannot assess symptoms, diagnose a condition or recommend medicines. Ask a qualified clinician about individual care. For general information, try “Type 2 diabetes diet”.')
    if not has(r'guidelines?|guidance|advi[cs]e|diet\w*|food\w*|nutrition|lifestyle|exercise|physical activity|prevent\w*|reduce risk|eat\w*|manage\w*|control|health tips|recommendations?|risk reduction'):
        return None
    s=state()
    mode='ICMR education · '+status(s)
    first=has(r'type ?1|t1d\w*')
    second=has(r'type ?2|t2d\w*|prediabetes')
    if has(r'diabetes|diabetic|prediabetes|t[12]d\w*') and not has('guidelines?') and not (first and second):
        if not first and not second:
            return reply(mode,'Please specify type 1 or type 2 diabetes and the topic, such as “Type 2 diabetes diet”.')
        url=ONE if first else TWO
        if url in s['blocked'] or url not in s['docs']:
            return reply(mode,'Source changed or could not be verified. Summary paused pending verification.',[('ICMR guidelines',INDEX,None)])
        if first and has(r'prevent\w*|reduce risk'):
            return reply(mode,'No verified type 1 prevention summary is available.')
        if first:
            page=19
            text='For type 1 diabetes, ICMR describes planning meals around individual nutrition needs, food preferences, family routines and physical activity with the care team.'
        elif has(r'prevent\w*|prediabetes|reduce risk'):
            page=79
            text='For people with prediabetes, ICMR describes structured support for lifestyle changes to help delay or prevent type 2 diabetes.'
        elif has(r'diet\w*|food\w*|eat\w*|nutrition'):
            page=26
            text='For type 2 diabetes, ICMR highlights fibre-rich foods such as whole grains, millets, beans and peas. Meal plans depend on activity, food habits and other health conditions.'
        else:
            page=25
            text='ICMR describes nutrition planning, physical activity, avoiding tobacco and managing stress as parts of type 2 diabetes care. Individual goals depend on health needs.'
        return reply(mode,text+' This is general education. Check the cited edition with a clinician.',[(s['docs'][url]+(' (2018)' if not first else ' (2022)'),url,page)])
    terms=set(q.split())-set('icmr the a for on show find latest what are is guidelines guideline guidance of and please'.split())
    hits=[(title,url,None) for url,title in s['docs'].items() if all(w in title.lower() for w in terms)]
    return reply(mode,'Matching directory entries only. Check the edition and intended audience.' if hits else 'No verified summary for this question. Browse the ICMR directory.',hits[:6] or [('ICMR guidelines',INDEX,None)])
