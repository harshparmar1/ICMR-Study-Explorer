from app import *
from urllib.request import urlopen
from openpyxl import load_workbook
from tempfile import TemporaryDirectory
import os
def test_app():
    assert len(stats)==349 and len(seed)==466
    assert len(select(stats,'export anaemia in Karnataka to Excel'))==9
    assert len(select(stats,'India diabetes'))==1
    assert not select(stats,'diabetes in Karnataka')
    assert select(seed,'cancer',True) and select(seed,'nutrition',True)
    assert not select(stats,'treatment')
    snapshot('indicators',stats)
    assert snapshot('indicators')==stats
    snapshot('catalogue',seed)
    assert snapshot('catalogue')==seed
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{server.server_port}/'
        assert b'35.6%' in urlopen(url+'?q=Karnataka').read()
        assert b'Cancer' in urlopen(url+'?view=reports&q=cancer').read()
        s=load_workbook(BytesIO(urlopen(url+'excel?q=Karnataka').read())).active
        assert s.max_row==12 and any(abs(c.value-.356)<1e-8 for c in s['D'][3:])
        server.shutdown()
    x=excel(stats,seed)
    b=load_workbook(BytesIO(x))
    assert b['Reports'].max_row==469
    for i,r in enumerate(stats,4):
        s=b['Indicators']
        assert abs(s[f'D{i}'].value-r[3])<1e-9 and s[f'H{i}'].hyperlink.target==r[-1]
    Path('ICMR_Explorer.xlsx').write_bytes(x)
if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        if '--tcp' not in sys.argv: os.environ.pop('DATABASE_URL',None)
        if '--tcp' not in sys.argv:
            import sync,sqlite3
            original=sqlite3.connect
            sync.sqlite3.connect=lambda _:original(Path(tmp)/'test.db')
        test_app()
