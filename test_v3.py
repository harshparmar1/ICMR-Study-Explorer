from app import *
from urllib.request import urlopen,Request
from openpyxl import load_workbook
from unittest.mock import patch
from assistant import retrieve
from library_index import chunks

def check():
    assert len(retrieve('Export Karnataka anaemia to Excel',stats,select))==9
    assert len(retrieve('What was diabetes prevalence in India?',stats,select))==1
    assert not retrieve('diabetes in Karnataka',stats,select)
    try: chunks(b'%PDF incomplete')
    except ValueError: pass
    else: raise AssertionError
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{server.server_port}/'
        def ask(q):
            return json.load(urlopen(Request(url+'ask',json.dumps({'q':q}).encode(),{'Content-Type':'application/json'})))
        assert b'Explore ICMR research' in urlopen(url).read()
        q='Export Karnataka anaemia to Excel'
        a=ask(q)
        sheet=load_workbook(BytesIO(urlopen(url+'excel?'+urlencode(dict(q=q,view='ask'))).read())).active
        assert sheet.max_row==12
        for i,r in enumerate(a['rows'],4): assert r[3]==f"{sheet[f'D{i}'].value:.1%}"
        assert '11.4%' in ask('What was diabetes prevalence in India?')['text']
        assert not ask('cricket scores')['rows']
        if '--model' in sys.argv:
            res=ask('What is SAMPADA?')
            print(res["mode"],res["text"][:180])
            assert 'Qwen3' in res['mode'] and res['sources']
        server.shutdown()
if __name__=='__main__': check()
