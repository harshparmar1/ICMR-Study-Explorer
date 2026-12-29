from app import Handler, ThreadingHTTPServer,threading
from playwright.sync_api import sync_playwright
from openpyxl import load_workbook
with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server,sync_playwright() as pw:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(args=['--no-sandbox'])
    p=browser.new_page()
    p.set_default_timeout(12000)
    p.goto('http://127.0.0.1:%s'%server.server_port)
    p.select_option('select','Karnataka')
    assert '35.6%' in p.inner_text('#bars')
    p.click('.examples button:first-child')
    p.wait_for_selector('.reply a.action')
    with p.expect_download() as d:
        p.click('.reply a.action')
    from io import BytesIO
    assert load_workbook(BytesIO(d.value.path().read_bytes())).active.max_row==12
    p.get_by_text('What is SAMPADA?',exact=True).first.click()
    p.wait_for_function("!document.querySelector('#conversation').innerText.includes('Searching')")
    print(p.inner_text('.reply:last-child')[:320])
    p.set_viewport_size(dict(width=375,height=800))
    assert p.evaluate('document.body.scrollWidth<=innerWidth')
    browser.close()
    server.shutdown()
