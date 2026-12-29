import json, threading, time
from unittest.mock import patch
from urllib.request import Request,urlopen
import clinical as c
from app import Handler,ThreadingHTTPServer

def test_cases():
    s=json.loads((c.HERE/'clinical_seed.json').read_text())
    for entry in s['index'].values():entry['attempt']=time.time()
    with patch.object(c,'load',return_value=s),ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def ask(q):
            req=Request(f'http://127.0.0.1:{server.server_port}/ask',json.dumps({'q':q}).encode(),{'Content-Type':'application/json'})
            return json.load(urlopen(req))
        q='10. A 45-year-old patient has BP 160/100. What treatment should be given according to ICMR?'
        result=ask(q)
        title,url,page=result['sources'][0]
        assert 'Grade 2' in result['text'] and 'May 2026' in title and page==1
        for query in ['Asthma management','Type 1 diabetes treatment','Type 2 diabetes management']:
            assert 'educational summary' in ask(query)['mode']
        for query in ['my BP 160/100','ICMR case adult BP 160/100 which medicine?','ICMR case BP 160/100 dose?']:
            assert ask(query)['mode']=='Personal care'
        assert '112' in ask('case BP 160/100 with chest pain')['text']
        for query in [q.replace('45-year','12-year'),q.replace('160/100','180/120'),q.replace('patient','pregnant patient'),'unknownXYZ management']:
            assert 'educational summary' not in ask(query)['mode']
        s['index'][url]['hash']='changed'
        assert ask(q)['mode']=='Reference only'
        server.shutdown()
    new=c.BASE+'/example.pdf'
    with c.pymupdf.open() as doc:
        doc.new_page().insert_textbox((20,20,500,500),'Sample educational workflow for testing only. '*10)
        pdf=doc.tobytes()
    s['checked']=0
    with patch.object(c.g,'directory',return_value={new:'Example workflow'}),patch.object(c.g,'state',return_value={'docs':{}}):
        c.update(s,lambda u:pdf)
        assert c.search(s,'example','example workflow')[0][2]==1
        assert url not in s['index']
if __name__=='__main__':test_cases()
