from updates import records,feed,status,table
from assistant import answer,retrieve
from analytics8 import analyse
import json,re,threading,sys
from html import escape
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urlencode
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from io import BytesIO
from sklearn.feature_extraction.text import TfidfVectorizer
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from sync import snapshot,daily

def load(name):
    return json.loads(Path(name+'.json').read_text(encoding='utf8'))

seed=load('catalogue')
stats=records()
head=['Region','Indicator','Population or setting','Value','Collection','Publication','Source','Link']
reporthead=['ICMR category','Document title','Link']
note='NPNL means non-pregnant and non-lactating. Survey groups overlap. Do not add percentages.'
def select(data,q,docs=False):
    q=q.lower().replace('anemia','anaemia').replace('pre-diabetes','prediabetes').replace('high blood pressure','hypertension')
    terms=set(re.findall(r'\w+',q))-set('please give show what was is the export to excel me data records for of in by across rate prevalence statistics estimates reports'.split())
    if not terms or terms=={'all'}: return data if 'all' in q.split() or not q.strip() else []
    terms.discard('all')
    corpus=[' '.join(row[:-1] if docs else row[:3]+row[4:7]) for row in data]
    model=TfidfVectorizer(token_pattern=r'(?u)\b\w+\b')
    vectors=model.fit_transform(corpus)
    if docs and terms=={'nutrition'}: return [r for r in data if r[0] in ('Anaemia','ICDS Food Fortification')]
    if terms-set(model.vocabulary_): return []
    scores=(vectors@model.transform([' '.join(terms)]).T).toarray().ravel()
    return [data[i] for i in (-scores).argsort(kind='stable') if terms<=set(re.findall(r'\w+',corpus[i].lower()))]

def excel(results,docs,calculations=None):
    b=Workbook()
    b.remove(b.active)
    for name,headers,items,widths in [('Indicators',head,results,[34,29,32,16,18,18,26,17]),('Reports',reporthead,docs,[52,94,18])]:
        if not items: continue
        s=b.create_sheet(name)
        s.sheet_view.showGridLines=False
        s.freeze_panes='A4'
        for title in ['ICMR  /  '+name, note if name=='Indicators' else 'Public report index   •   Titles link to ICMR documents. Dates in titles may describe data collection.']:
            s.append([title])
            s.merge_cells(start_row=s.max_row,end_row=s.max_row,start_column=1,end_column=len(headers))
        s.append(headers)
        for i,width in enumerate(widths,1): s.column_dimensions[get_column_letter(i)].width=width
        for row in items:
            s.append(row[:-1]+['Open source'])
            s.cell(s.max_row,len(headers)).hyperlink=row[-1]
            if name=='Indicators':
                s.cell(s.max_row,4).number_format='0.0%' if isinstance(row[3],float) else '#,##0'
        for i,line in enumerate(s.rows,1):
            s.row_dimensions[i].height=30 if i<4 else (66 if name=='Reports' else 29)
            for c in line:
                if c.data_type=='f': c.data_type='s'
                c.fill=PatternFill('solid',fgColor='18364D' if i==1 else '116C69' if i==3 else 'EDF5F8' if i%2==0 else 'FFFFFF')
                c.font=Font(name='Calibri',size=15 if i==1 else 11,bold=i in (1,3),color='FFFFFF' if i in (1,3) else '006D77' if c.hyperlink else '18364D',underline='single' if c.hyperlink else None)
                from openpyxl.styles import Alignment
                c.alignment=Alignment(vertical='center',wrap_text=True)
        s.auto_filter.ref=f'A3:{get_column_letter(len(headers))}{s.max_row}'
    if calculations:
        sheet=b.create_sheet('Calculations')
        sheet.append(['Matched group','Comparison or statistic','Result','Unit'])
        for row in calculations:sheet.append(row)
        sheet.freeze_panes='A2'
        for i,width in enumerate([62,48,18,35],1):sheet.column_dimensions[get_column_letter(i)].width=width
        for row in sheet:
            for c in row:
                if c.data_type=='f':c.data_type='s'
                if c.row==1:
                    c.font=Font(bold=True,color='FFFFFF')
                    c.fill=PatternFill('solid',fgColor='116C69')
                if c.column==3 and c.row>1:c.number_format='0.00'
    out=BytesIO()
    b.save(out)
    return out.getvalue()

def display(v):
    if isinstance(v,float): return f'{v:.1%}'
    if isinstance(v,int): return f'{v:,}'
    return escape(v)

def workbook():
    from openpyxl.styles import Alignment
    book=Workbook()
    book.remove(book.active)
    for scope,widths in [('latest',[34,30,31,13,13,17,19,26,23,20]),('history',[34,30,31,13,13,17,19,26,23,20]),('reports',[42,95,22]),('status',[28,115])]:
        sheet=book.create_sheet(scope.title())
        sheet.sheet_view.showGridLines=False
        sheet.freeze_panes='B3'
        sheet.append([status() if scope!='reports' else 'ICMR reports · Catalogue checked '+str(snapshot('checked') or 'offline')])
        sheet.merge_cells(start_row=1,end_row=1,start_column=1,end_column=len(widths))
        for j,width in enumerate(widths,1): sheet.column_dimensions[get_column_letter(j)].width=width
        for row in table(scope): sheet.append(row)
        for i,line in enumerate(sheet.rows,1):
            sheet.row_dimensions[i].height=42 if i==1 or scope=='status' else 64 if scope=='reports' and i>2 else 30
            for c in line:
                if c.data_type=='f': c.data_type='s'
                if isinstance(c.value,str) and c.value.startswith('https://'):
                    c.hyperlink=c.value
                    c.value='Open report'
                c.font=Font(name='Calibri',size=11,bold=i<=2,color='FFFFFF' if i<=2 else '00706A' if c.hyperlink else '173848',underline='single' if c.hyperlink else None)
                c.fill=PatternFill('solid',fgColor='173848' if i==1 else '086965' if i==2 else 'E9F4F3' if i%2 else 'FFFFFF')
                c.alignment=Alignment(vertical='center',wrap_text=True)
        sheet.auto_filter.ref=f'A2:{get_column_letter(len(widths))}{sheet.max_row}'
    out=BytesIO()
    book.save(out)
    return out.getvalue()

class Handler(BaseHTTPRequestHandler):
    def log_request(self,code='-',size='-'):
        self.log_message('%s %s %s',self.command,urlsplit(self.path).path,code)

    def ask(self):
        if self.path!='/ask' or self.headers.get_content_type()!='application/json':
            return self.send_error(400)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=16384: raise ValueError
            body=json.loads(self.rfile.read(length))
            q=body['q']
            if not isinstance(q,str) or not 0<len(q.strip())<=300: raise ValueError
            history=body.get('history') if isinstance(body.get('history'),list) else []
            local_only=bool(body.get('local_only',False))
            allow_external_health=bool(body.get('allow_external_health',True))
        except (KeyError,TypeError,ValueError):
            return self.send_error(400)
        scope='history' if re.search(r'(?i)historical|history|trend|over time|change|20[0-9]{2}',q) else 'latest'
        from research8 import respond
        payload=respond(
            q,scope,records,select,display,seed,status,
            history=history,
            local_only=local_only,
            allow_external_health=allow_external_health,
        )
        payload['scope']=scope
        if payload['mode'] in ('Source lookup','Text search · Qwen unavailable','Qwen3 · selected excerpt'):
            payload['mode']+=' · '+status()
        self.send_bytes(json.dumps(payload).encode(),'application/json')

    def send_bytes(self,b,mime):
        self.send_response(200)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def guarded(self,action):
        try: action()
        except (ValueError,OSError) as error:
            self.send_error(503,'Check CSV files and server logs')
            print('Data error:',error)

    def do_POST(self): self.guarded(self.ask)
    def do_GET(self): self.guarded(self.page)

    def page(self):
        url=urlsplit(self.path)
        if url.path=='/guidelines':
            import clinical
            return self.send_bytes(json.dumps(clinical.overview()).encode(),'application/json')
        if url.path=='/' and not url.query:
            return self.send_bytes(Path('dashboard.html').read_bytes(),'text/html; charset=utf-8')
        if url.path in ('/latest.csv','/history.csv'):
            return self.send_bytes(Path(url.path[1:]).read_bytes(),'text/csv; charset=utf-8')
        if url.path in ('/online.csv','/reports.csv','/status.csv'):
            return self.send_bytes(feed(url.path[1:-4]),'text/csv; charset=utf-8')
        if url.path=='/workbook':
            content=workbook()
            self.send_response(200)
            self.send_header('Content-Disposition','attachment; filename=ICMR_Refresh.xlsx')
            self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            self.send_header('Content-Length',str(len(content)))
            self.end_headers()
            return self.wfile.write(content)
        if url.path=='/ai-status':
            import openrouter_service
            return self.send_bytes(json.dumps(openrouter_service.config_status()).encode(),'application/json')
        if url.path=='/model':
            import answer_model
            return self.send_bytes(json.dumps(answer_model.metrics()).encode(),'application/json')
        if url.path=='/data':
            import answer_model
            import openrouter_service
            stats=records()

            docs=snapshot('catalogue') or seed
            idx=snapshot('pdf_index') or {}
            payload=dict(stats=stats,verified=(snapshot('published') or {}).get('verified',[]),units=['percent' if isinstance(r[3],float) else 'count' for r in stats],health=status(),docs=len(docs),indexed=sum(bool(idx.get(d[2],{}).get('text')) and idx[d[2]].get('ok',False) for d in docs),checked=snapshot('checked'),model=answer_model.metrics(),ai=openrouter_service.config_status())
            return self.send_bytes(json.dumps(payload).encode(),'application/json')
        if url.path not in ('/','/excel'): return self.send_error(404)
        args=parse_qs(url.query)
        q=args.get('q',[''])[0][:160]
        docs=args.get('view',[''])[0]=='reports'
        catalogue=snapshot('catalogue') or seed
        scope='history' if args.get('scope')==['history'] or re.search(r'(?i)historical|history|trend|over time|change|20[0-9]{2}',q) else 'latest'
        stats=records(scope)
        analysis=analyse(q,stats) if args.get('view')==['ask'] else None
        data=analysis['rows'] if analysis else retrieve(q,stats,select) if args.get('view')==['ask'] else select(catalogue if docs else stats,q,docs)
        if url.path=='/excel':
            if not data: return self.send_error(404)
            content=excel([],data) if docs else excel(data,[],analysis and analysis['calculations'])
            self.send_response(200)
            self.send_header('Content-Disposition','attachment; filename=StudyExplorer.xlsx')
            self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        else:
            view='reports' if docs else 'stats'
            page=Path('index.html').read_text(encoding='utf8').format(
                scope=scope,view=view,query=escape(q),count=len(data),total=len(catalogue),
                status=escape(status()),
                title='Report catalogue' if docs else ('All periods' if scope=='history' else 'Latest available indicators'),
                example='Try cancer, cardiovascular, malaria or nutrition' if docs else 'Try Karnataka anaemia, India diabetes or tertiary care',
                export='<a class="btn" href="/excel?'+escape(urlencode(dict(q=q,view=view,scope=scope)))+'">Download Excel ↓</a>' if data else '',
                columns=''.join('<th>'+h+'</th>' for h in (reporthead if docs else head)),
                body=''.join('<tr>'+''.join('<td>'+display(v)+'</td>' for v in row[:-1])+f'<td><a href="{escape(row[-1])}">Source ↗</a></td></tr>' for row in data) or '<tr><td colspan="8">No matching records. Try fewer keywords or switch tabs.</td></tr>',
                note='Title search only. Check the original publication for dates and findings.' if docs else note+' Hospital figures count facilities or isolates, not patients.')
            content=page.encode()
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(content)))
        self.end_headers()
        self.wfile.write(content)

if __name__=='__main__':
    snapshot('indicators',stats)
    if '--daily' in sys.argv:
        import guidance
        import clinical
        for task in (clinical.monitor,guidance.monitor,daily):
            threading.Thread(target=task,daemon=True).start()
    print('Open http://127.0.0.1:8000')
    ThreadingHTTPServer((__import__('os').getenv('BIND','127.0.0.1'),8000),Handler).serve_forever()
