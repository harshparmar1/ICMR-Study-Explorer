import json,threading,io
from urllib.request import Request,urlopen
from urllib.parse import urlencode
from openpyxl import load_workbook
from app import Handler,ThreadingHTTPServer,records
from analytics8 import analyse
from unittest.mock import patch
import clinical

def test_v8():
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}/'
        def ask(q):
            return json.load(urlopen(Request(base+'ask',json.dumps(dict(q=q)).encode(),{'Content-Type':'application/json'})))
        q="Calculate the difference between Gujarat and Karnataka children's anaemia prevalence."
        a=ask(q)
        assert '20.9 percentage points' in a['text'] and '31.4 percentage points' in a['text'] and len(a['rows'])==4,a
        b=load_workbook(io.BytesIO(urlopen(base+'excel?'+urlencode(dict(q=q,view='ask'))).read()))
        assert b['Calculations']['C2'].value==20.9 and b['Calculations']['C3'].value==31.4
        assert b['Indicators'].max_row==7
        assert len(ask('Top 3 states for child anemia aged 5-9 years')['rows'])==3
        assert 'median' in ask('Median anaemia for girls across regions')['text'].lower()
        assert '11.4%' in ask('What is the prevalence of diabetes in India?')['text']
        assert 'Personal care'==ask('My BP is 160/100')['mode']
        assert '112' in ask('I have chest pain')['text']
        for question,keyword in [('What is type 2 diabetes?','insulin resistance'),('What is SAMPADA?','Nutrition'),('What are symptoms of dengue?','Fever')]:
            r=ask(question)
            assert keyword in r['text'] and r['sources'][0][2],r
        assert ask('What is qzxxyz syndrome?')['mode']=='Evidence unavailable'
        data=[['Northville','New metric','Adults',.37,'2026','2026','Study','https://www.icmr.gov.in/test.pdf'],['Southville','New metric','Adults',.23,'2026','2026','Study','https://www.icmr.gov.in/test.pdf']]
        with patch('app.records',return_value=data):
            query='Compare New metric in Northville vs Southville'
            assert '14.0 percentage points' in ask(query)['text']
            data[0][3]=.38
            assert '15.0 percentage points' in ask(query)['text']
        with clinical.pymupdf.open() as doc:
            doc.new_page().insert_textbox((20,20,500,500),'Zephyr study is a fictional survey used for automated testing of document indexing and search in the application.')
            result=clinical.index_pdf(doc.tobytes())
        url='https://www.icmr.gov.in/test.pdf'
        with patch('clinical.load',return_value={'docs':{url:'Research'},'index':{url:result}}):
            answer=ask('What is the Zephyr study?')
            assert 'fictional survey' in answer['text'] and answer['sources'][0][2]==1,answer
        server.shutdown()
if __name__=='__main__':test_v8()
