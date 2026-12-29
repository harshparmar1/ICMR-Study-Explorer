"""Reproduce the SAMPADA point estimates with Poppler. Reject changed editions."""
from pathlib import Path
import subprocess, re, hashlib, csv, sys

regions = 'India|Andaman & Nicobar Islands|Andhra Pradesh|Arunachal Pradesh|Assam|Bihar|Chandigarh|Chhattisgarh|Dadra Nagar Haveli & Daman & Diu|Delhi|Goa|Gujarat|Haryana|Himachal Pradesh|Jammu & Kashmir|Jharkhand|Karnataka|Kerala|Ladakh|Lakshadweep|Madhya Pradesh|Maharashtra|Meghalaya|Mizoram|Nagaland|Odisha|Puducherry|Punjab|Rajasthan|Sikkim|Tamil Nadu|Telangana|Tripura|Uttar Pradesh|Uttarakhand|West Bengal'.split('|')
groups = ['Children 12–59 months','Children 5–9 years','Girls 10–19 years','Boys 10–19 years','Women 20–59 years NPNL','Women 15–49 years NPNL','Men 20–59 years','Women 60+ years','Men 60+ years']

def extract(path):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest()!='3e77a8c164a2399dfb8fd3aea962014b2e8345f966b3f18f5a68240b6736a696':
        raise ValueError('New edition requires review')
    pages=subprocess.check_output(['pdftotext','-layout',str(Path(path).resolve()),'-']).decode().split('\f')
    data=[]
    for number in range(15,19):
        for line in pages[number-1].splitlines():
            line=re.sub(r'\(\d+\.\d+-\s+(?=\d+\.\d+\s*$)', '', line)
            values=re.findall(r'\d+\.\d+',line)
            if len(values)==9 and '(' not in line and ')' not in line:
                data.append([regions[len(data)],number,list(map(float,values))])
    if len(data)!=36:
        raise ValueError('Unexpected table layout')
    return data

if __name__=='__main__':
    from indicators import FIELDS
    from json import loads
    url=loads(Path('catalogue.json').read_text(encoding='utf8'))[0][2]
    data=extract(sys.argv[1])
    with Path('sampada_review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(FIELDS)
        for region,page,values in data:
            for label,value in zip(groups,values,strict=True):
                writer.writerow([region,'Anaemia',label,value,'percent','2023–2025','2026',f'SAMPADA p. {page}',url])
