"""Only import whole, unambiguous observation tables from linked public reports."""
import csv,io,re,zipfile
from urllib.parse import urlsplit
from openpyxl import load_workbook
from indicators import FIELDS
from sync import allowed

def tables(data,url):
    ext=urlsplit(url).path.lower()
    if ext.endswith('.csv'):
        yield 'CSV',csv.reader(io.StringIO(data.decode('utf-8-sig')),strict=True)
    elif ext.endswith('.xlsx'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>50_000_000:
                raise ValueError('Large workbook')
        wb=load_workbook(io.BytesIO(data),read_only=True,data_only=False,keep_links=False)
        try:
            for sheet in wb:
                if sheet.sheet_state=='visible':
                    yield sheet.title,sheet.values
        finally:
            wb.close()
    elif ext.endswith('.pdf'):
        import pdfplumber
        if b'%%EOF' not in data[-2048:]: raise ValueError('Partial PDF')
        with pdfplumber.open(io.BytesIO(data)) as doc:
            for page in doc.pages[:20]:
                for table in page.extract_tables():
                    yield 'PDF p. '+str(page.page_number),iter(table)

aliases={'state':'region','state/ut':'region','metric':'indicator','population or setting':'population',
         'group':'population','collection period':'collection','year':'collection','period':'collection',
         'publication date':'publication','publication year':'publication'}

def structured(data,url,title):
    if not allowed(url): raise ValueError('Invalid host')
    out=[]
    for location,rows in tables(data,url):
        headers=[' '.join(str(x).lower().split()) for x in next(rows,[])]
        headers=[aliases.get(x,x) for x in headers]
        if not set(i.lower() for i in FIELDS[:6])<=set(headers): continue
        if len(headers)!=len(set(headers)): raise ValueError('Ambiguous headers')
        if set(headers)-set(k.lower() for k in FIELDS+['Origin']): raise ValueError('Extra dimensions')
        for cells in rows:
            if all(x is None or x=='' for x in cells): continue
            r=dict(zip(headers,[' '.join(str(x).split()) if x is not None else '' for x in cells],strict=True))
            if any(v.startswith(('=', '+','-','@')) for v in r.values()): raise ValueError('Unsafe cell')
            if any(not r[k] for k in ['region','indicator','population']): raise ValueError('Missing label')
            unit=r['unit'].lower()
            if unit in ('percent','%','percentage'):
                value=float(r['value'].removesuffix('%'))/100
                if not 0<=value<=1: raise ValueError('Outside percentage range')
            elif unit=='count' and r['value'].isdecimal(): value=int(r['value'])
            else: raise ValueError('Unsupported unit')
            period=r['collection'].replace('-','–')
            if not re.fullmatch(r'(?:19|20)\d\d(?:–(?:19|20)\d\d)?',period) or period[:4]>period[-4:]:
                raise ValueError('Unknown period')
            source=title+' / '+location
            if source.lstrip().startswith(('=','+','-','@')): raise ValueError('Unsafe title')
            out.append([r['region'],r['indicator'],r['population'],value,period,r.get('publication') or 'Unverified',source,url])
            if len(out)>30000: raise ValueError('Size limit')
    if not out: raise ValueError('No supported table')
    if len({(*r[:3],r[4]) for r in out})!=len(out): raise ValueError('Duplicate keys')
    return out
