"""Extract aggregate data only from recognised ICMR report layouts."""
import re, hashlib, time, logging, csv, io
from datetime import datetime,timezone
from pathlib import Path
import pymupdf
from extract import groups,regions
from indicators import load_indicators,FIELDS
from sync import snapshot,get,BOT,allowed

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def end(row):
    return int(re.findall(r'\d{4}',row[4])[-1])

def summarise(pdf,kind,url):
    if not pdf.startswith(b'%PDF') or b'%%EOF' not in pdf[-2048:]:
        raise ValueError('Incomplete PDF')
    with pymupdf.open(stream=pdf,filetype='pdf') as doc:
        pages=[' '.join(doc[i].get_text().split()) for i in range(min(30,len(doc)))]
    if kind=='survey':
        start=next(i for i,s in enumerate(pages) if 'Annexure: Anaemia Prevalence across Age Groups' in s)
        match=re.search(r'SAMPADA (20\d\d)\s*[-–]\s*(?:20)?(\d\d)',pages[start])
        period=f'{match[1]}–20{match[2]}'
        publication='2026' if hashlib.sha256(pdf).hexdigest()=='3e77a8c164a2399dfb8fd3aea962014b2e8345f966b3f18f5a68240b6736a696' else 'Unverified'
        for header in pages[start:start+4]:
            if not re.search(r'12.*59.*5.*9.*Girls.*Boys.*Women.*WRA.*Men.*Women.*Men',header):
                raise ValueError('Survey columns changed')
        result=[]
        for i,s in enumerate(pages[start:start+4],start+1):
            for region in regions:
                if region not in s: continue
                chunk=s.split(region,1)[1]
                values=re.findall(r'(\d+\.\d+)\s*\(\s*(\d+\.\d+)\s*[-–]\s*(\d+\.\d+)\)',chunk)
                if len(values)<9: raise ValueError('Incomplete region')
                for group,interval in zip(groups,values[:9]):
                    v,lo,hi=map(float,interval)
                    if not 0<=lo<=v<=hi<=100: raise ValueError('Unexpected interval')
                    result.append([region,'Anaemia',group,v/100,period,publication,f'SAMPADA p. {i}',url])
            if len(re.findall(r'\d+\.\d+\s*\(\s*\d+\.\d+\s*[-–]\s*\d+\.\d+\)',s))!=sum(r[6]==f'SAMPADA p. {i}' for r in result):
                raise ValueError('Column count changed')
        if len(result)!=324 or len(set(r[0] for r in result))!=36: raise ValueError('Region layout changed')
        return result
    for i,s in enumerate(pages,1):
        m=re.search(r'Highlights of surveillance data (20\d\d):',s)
        if not m: continue
        year=m[1]
        src=f'AMR surveillance p. {i}'
        counts=re.search(r'from (\d+) tertiary-care hospitals and from (\d+) secondary- ?care hospitals.*?([\d,]+) culture-positive isolates were reported by tertiary-care hospitals and ([\d,]+) by secondary-care hospitals',s)
        if counts and f'31 December {year}' in s:
            vals=[int(n.replace(',','')) for n in counts.groups()]
            if min(vals)<1: raise ValueError('Unexpected zero')
            return [['India',label,care+' care network',vals[k+2*j],year,'Unverified',src,url]
                    for k,care in enumerate(['Tertiary','Secondary'])
                    for j,label in enumerate(['Reporting hospitals','Culture-positive isolates'])]
        single=re.search('total number of culture-positive isolates studied during the year '+year+r' was ([\d,]+)',s)
        if single:
            return [['India','Culture-positive isolates','Annual network total',int(single[1].replace(',','')),year,'Unverified',src,url]]
    raise ValueError('Unknown annual report layout')

def merge(old,new):
    records={(*r[:3],r[4]):r for r in old}
    for r in new:
        key=(*r[:3],r[4])
        if key in records and records[key][3]!=r[3]:
            raise ValueError('Existing figure changed. Review required.')
        records[key]=r
    return sorted(records.values(),key=end,reverse=True)

def latest(rows):
    out={}
    for r in sorted(rows,key=end,reverse=True):
        out.setdefault(tuple(r[:3]),r)
    # Annual totals and care-level breakdowns are different series.
    values=list(out.values())
    last=max((end(r) for r in values if r[6].startswith('AMR surveillance')),default=0)
    return [r for r in values if not r[6].startswith('AMR surveillance') or end(r)==last]

def csvpath(scope):
    return Path(scope+'.csv')

def records(scope='latest'):
    if scope=='online':
        valid=set((snapshot('published') or {}).get('verified',[]))
        return [r for r in records() if r[7] in valid]
    if scope not in ('latest','history'): raise ValueError('Unexpected scope')
    return load_indicators(csvpath(scope))

def encoded(rows,verified):
    stream=io.StringIO()
    writer=csv.writer(stream)
    writer.writerow(FIELDS+['Origin'])
    for r in rows:
        value,unit=(format(r[3]*100,'.15g'),'percent') if isinstance(r[3],float) else (r[3],'count')
        writer.writerow(r[:3]+[value,unit]+r[4:]+['Checked report' if r[7] in verified else 'Stored'])
    return stream.getvalue().encode('utf-8-sig')

def publish(history,state):
    import tempfile,os
    verified=set(state['verified'])
    current=sorted(latest(history),key=lambda row:row[7] not in verified)
    pending={}
    try:
        for scope,rows in [('history',history),('latest',current)]:
            with tempfile.NamedTemporaryFile(dir='.',delete=False,suffix='.csv.tmp') as f:
                pending[scope]=Path(f.name)
                f.write(encoded(rows,verified))
                f.flush()
                os.fsync(f.fileno())
            if len(load_indicators(pending[scope]))!=len(rows): raise ValueError('Bad CSV write')
        for scope,path in pending.items(): path.replace(csvpath(scope))
    finally:
        for path in pending.values(): path.unlink(missing_ok=True)

def refresh_numbers(docs,robot,download=get,delay=True,previous=None):
    from imports import structured
    from urllib.parse import urlsplit
    prior=snapshot('published') or {}
    state=dict(verified=[],issues=[],attempt=now(),success=prior.get('success'),tracked={})
    baseline=previous if previous is not None else (snapshot('catalogue') or [])
    seen={row[2]:row for row in baseline}
    sources=[]
    for category,title,url in docs:
        if not allowed(url): continue
        if 'sampada' in title.lower() and 'anaemia' in title.lower(): kind='survey'
        elif 'antimicrobial resistance surveillance' in title.lower() and re.search(r'20(?:2[4-9]|[3-9]\d)',title): kind='network'
        elif (urlsplit(url).path.lower().endswith(('.csv','.xlsx')) or seen.get(url)!=[category,title,url]
              or url in prior.get('tracked',{})): kind='structured'
        else: continue
        sources.append((kind,url,title))
    # Retain prior periods. Both inputs are parsed before staging either replacement.
    initial={scope:csvpath(scope).read_bytes() for scope in ('history','latest')}
    history=merge(records('history'),records())
    for kind,url,title in sources:
        if kind=='structured': state['tracked'][url]=title
        try:
            if not robot.can_fetch(BOT,url): raise PermissionError('Robots exclusion')
            if delay: time.sleep(max(3,robot.crawl_delay(BOT) or 0))
            pdf=download(url,15000000)
            new=structured(pdf,url,title) if kind=='structured' else summarise(pdf,kind,url)
            if kind=='network' and end(new[0])<2024: raise ValueError('Unexpected report year')
            if kind=='survey' and int(new[0][4][:4])>end(new[0]): raise ValueError('Reversed period')
            if max(map(end,new))>datetime.now().year: raise ValueError('Future period')
            units={tuple(r[:3]):type(r[3]) for r in history}
            for r in new:
                if units.setdefault(tuple(r[:3]),type(r[3]))!=type(r[3]): raise ValueError('Unit changed')
            history=merge(history,new)
            state['verified'].append(url)
        except Exception as exc:
            state['issues'].append([url,str(exc)[:120] if isinstance(exc,ValueError) else type(exc).__name__])
            logging.warning('Review required for %s',url)
    if not sources: state['issues'].append(['Catalogue','No recognised reports'])
    if state['verified']:
        if any(csvpath(k).read_bytes()!=v for k,v in initial.items()): raise RuntimeError('CSV changed during sync')
        publish(history,state)
        state['success']=now()
    state['attempt']=now()
    snapshot('published',state)
    return state

def status():
    state=snapshot('published') or {}
    failures=len(state.get('issues',[]))
    label=f"{len(state.get('verified',[]))} reports imported · {failures} pending · Last successful data check (UTC) {state.get('success') or 'none'}"
    if not state.get('success'): label='Offline baseline · '+label
    if snapshot('sync_error'): label='Refresh failed · cached data · '+label
    return label

def table(scope):
    if scope=='reports':
        import json
        return [['Category','Report','URL']]+(snapshot('catalogue') or json.loads(Path('catalogue.json').read_text(encoding='utf8')))
    if scope=='status':
        state=snapshot('published') or {}
        return [['Item','Value'],['Data check',status()],['Catalogue UTC',snapshot('checked') or 'Not checked'],['Latest attempt UTC',state.get('attempt') or 'None']]+[['Review · '+reason,u] for u,reason in state.get('issues',[])]
    if scope in ('latest','history'):
        records(scope)
        with csvpath(scope).open(encoding='utf-8-sig',newline='') as stream:
            raw=list(csv.reader(stream))
        if raw[0]==FIELDS+['Origin']:
            for row in raw[1:]: row[3]=float(row[3]) if row[4]=='percent' else int(row[3])
            return raw
    rows=records(scope)
    verified=(snapshot('published') or {}).get('verified',[])
    return [FIELDS+['Origin']]+[r[:3]+[round(r[3]*100,4) if isinstance(r[3],float) else r[3],'percent' if isinstance(r[3],float) else 'count']+r[4:]+['Checked report' if r[7] in verified else 'Stored'] for r in rows]

def feed(scope):
    out=io.StringIO()
    writer=csv.writer(out)
    for row in table(scope):
        writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for v in row])
    return out.getvalue().encode('utf-8-sig')
