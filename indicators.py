"""Load reviewed survey percentages and counts from one spreadsheet-friendly file."""
import csv
from pathlib import Path
from urllib.parse import urlsplit

FIELDS = ['Region','Indicator','Population','Value','Unit','Collection','Publication','Source','URL']
DATA = Path(__file__).with_name('indicators.csv')

def load_indicators(path=DATA):
    result = []
    seen = set()
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) not in (FIELDS,FIELDS+['Origin']):
            raise ValueError(f'{path}: expected columns {FIELDS}')
        for row in reader:
            if not row:
                continue
            try:
                region, metric, group, raw, unit, period, published, source, url = map(str.strip, row[:9])
                if len(row) not in (9,10) or not all(x.strip() for x in row):
                    raise ValueError('Empty field')
                target = urlsplit(url)
                if target.scheme != 'https' or target.netloc not in ('www.icmr.gov.in','icmr.gov.in','pubmed.ncbi.nlm.nih.gov'):
                    raise ValueError('Expected an ICMR or PubMed source URL')
                if unit == 'percent':
                    value = float(raw)/100
                    if not 0 <= value <= 1:
                        raise ValueError('Percentage must be between 0 and 100')
                elif unit == 'count' and raw.isdecimal():
                    value = int(raw)
                else:
                    raise ValueError('Use percent or a nonnegative integer count')
                key = region, metric, group, period, source, url
                if key in seen:
                    raise ValueError('Duplicate observation')
                seen.add(key)
                result.append([region,metric,group,value,period,published,source,url])
            except ValueError as exc:
                raise ValueError(f'{path} row {reader.line_num}: {exc}') from exc
    if not result:
        raise ValueError('No observations in CSV')
    return result
