import json,threading
from unittest.mock import patch
from urllib.request import urlopen,Request
import guidance as g
from app import Handler, ThreadingHTTPServer

def test_health():
    data=json.loads(g.Path(g.__file__).with_name('guides.json').read_text())
    with patch.object(g,'state',return_value=data),ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{server.server_port}/'
        def ask(q):
            return json.load(urlopen(Request(url+'ask',json.dumps({'q':q}).encode(),{'Content-Type':'application/json'})))
        assert len(json.load(urlopen(url+'guidelines'))['docs'])>=30
        for q,page in [('Type 2 diabetes diet',26),('Type 1 diabetes lifestyle',19),('How can I prevent type 2 diabetes?',79)]:
            result=ask(q)
            assert result['sources'][0][2]==page and not result['rows']
        assert len(ask('Diabetes guidelines')['sources'])>=2
        for q in ['India diabetes insulin dose','Should I stop medication?','Do I have diabetes?']:
            assert ask(q)['mode']=='Personal care'
        with patch('app.records',side_effect=ValueError):
            assert '112' in ask("I can't breathe")['text']
        data['blocked']=[g.TWO]
        assert 'paused' in ask('Type 2 diabetes diet')['text']
        assert '11.4%' in ask('India diabetes')['text']
        server.shutdown()

if __name__=='__main__': test_health()
