import csv,io,json,os,shutil,tempfile,threading
from urllib.request import urlopen,Request
from pathlib import Path
from openpyxl import load_workbook,Workbook
from app import Handler,ThreadingHTTPServer
from updates import refresh_numbers,records
from imports import structured
from sync import RobotFileParser,snapshot

def test_live():
    base=Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        for name in ['latest.csv','history.csv','catalogue.json','dashboard.html','index.html']:
            shutil.copy(base/name,tmp)
        db=os.environ.pop('DATABASE_URL',None)
        os.chdir(tmp)
        try: exercise()
        finally:
            os.chdir(base)
            if db: os.environ['DATABASE_URL']=db

def exercise():
    robot=RobotFileParser()
    robot.parse(['User-agent: *','Allow: /'])
    url='https://www.icmr.gov.in/dummy.csv'
    doc=['Test','Test observations',url]
    header='Region,Indicator,Population,Value,Unit,Year'
    def ingest(line):
        return refresh_numbers([doc],robot,lambda u,n:(header+'\n'+line).encode(),False)
    initial=len(records('history'))
    ingest('Testregion,Example,Adults,12.3,percent,2024')
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as srv:
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{srv.server_port}/'
        def read(path):return urlopen(base+path).read()
        def check(value):
            assert read('latest.csv')==Path('latest.csv').read_bytes()
            row=next(r for r in json.loads(read('data'))['stats'] if r[0]=='Testregion')
            assert abs(row[3]*100-value)<1e-8
            result=json.load(urlopen(Request(base+'ask',b'{"q":"Testregion Example"}',{'Content-Type':'application/json'})))
            assert str(value)+'%' in result['text']
            book=load_workbook(io.BytesIO(read('excel?view=ask&q=Testregion')))
            assert abs(book.active['D4'].value*100-value)<1e-8
        check(12.3)
        ingest('Testregion,Example,Adults,23.5,percent,2025')
        check(23.5)
        assert len(records('history'))==initial+2
        assert len([r for r in records() if r[0]=='Testregion'])==1
        before=Path('latest.csv').read_bytes()
        for bad in ['Testregion,Example,Adults,75,percent,2025','broken','Testregion,Example,Adults,120,percent,2026']:
            assert ingest(bad)['issues']
            assert Path('latest.csv').read_bytes()==before
        snapshot('published',{})
        Path('latest.csv').write_bytes(before.replace(b',23.5,percent,2025,',b',29.5,percent,2025,'))
        check(29.5)
        book=load_workbook(io.BytesIO(read('workbook')))
        assert any(r[0]=='Testregion' and r[3]==29.5 for r in book['Latest'].values)
        srv.shutdown()
    wb=Workbook()
    wb.active.append(header.split(','))
    wb.active.append(['Example','Test','Group',5,'count',2025])
    out=io.BytesIO()
    wb.save(out)
    assert structured(out.getvalue(),url+'.xlsx','Test')[0][3]==5

if __name__=='__main__':test_live()
