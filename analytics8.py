"""Compute from the requested CSV snapshot. Keep survey strata separate."""
import re
from collections import defaultdict
from statistics import mean,median
from decimal import Decimal

def clean(s):
    return ' '.join(re.findall(r'\w+',s.lower().replace('&',' and ').replace('anemia','anaemia').replace('pre-diabetes','prediabetes').replace('high blood pressure','hypertension')))

def analyse(question,rows):
    q=clean(question)
    q=re.sub(r'^(?:please )?(?:tell me|show me|give me)\s+', 'show ', q)
    q=re.sub(r'\b(?:can|could) (?:i|you) (?:get|see|know|have)\b','show',q)
    q=re.sub(r'\b(?:boys and girls|girls and boys)\b','girls boys',q)
    q=re.sub(r'\b(national|nationwide|indian)\b','india',q)
    def has(expr):return re.search(r'\b(?:'+expr+r')\b',q)
    if has(r'my|i|symptoms?|case|pain|diagnos\w*|emergency|patient|medication|treatment|prescri\w*|dose|causes?|why|prevent\w*|diet|lifestyle|nutrition|exercise|food|eat\w*|guidelines?|manage\w*|risk factors?|explain|define|cure|what should|how to|type ?1|type ?2'):return
    def matches(i):
        found=[]
        for name in dict.fromkeys(r[i] for r in rows):
            m=has(re.escape(clean(name)))
            if m:found.append((m.start(),name))
        return [v for _,v in sorted(found)]
    regions=matches(0)
    metrics=matches(1)
    if not metrics and has('obesity'):metrics=[x for x in dict.fromkeys(r[1] for r in rows) if 'obesity' in x.lower()]
    if not metrics and has('isolates?'):metrics=[x for x in dict.fromkeys(r[1] for r in rows) if 'isolate' in x.lower()]
    if not metrics and has('hospitals?'):metrics=[x for x in dict.fromkeys(r[1] for r in rows) if 'hospital' in x.lower()]
    if not metrics and has('anaemic|anemic'):metrics=['Anaemia']
    if not metrics and not regions:
        if has(r'overview|summary|what data|available (?:data|indicators|metrics|regions|states)'):
            all_metrics=list(dict.fromkeys(r[1] for r in rows))
            all_regions=list(dict.fromkeys(r[0] for r in rows))
            periods=sorted(set(r[4] for r in rows))
            return dict(
                rows=[],
                calculations=[],
                text=(
                    f'Loaded dataset contains {len(rows)} records across {len(all_regions)} regions '
                    f'(India plus {len(all_regions)-1} states/UTs) covering periods {", ".join(periods)}.\n'
                    f'Available indicators: {", ".join(all_metrics)}.'
                ),
            )
        return
    if not has(r'compar\w*|calculate|difference|gap|versus|vs|higher|lower|more|less|highest|lowest|top|bottom|rank\w*|average|mean|median|minimum|maximum|range|prevalence|rates?|percentage\w*|show|list|export|excel|how many|how common|above|below|greater|which state\w*|statistics|figures|ratio|trend\w*|change|total|data|summary|overview'):
        if not (regions or metrics):
            return
        if has(r'what is|what are|tell me about') and not metrics:
            return
        if has(r'what is|what are') and len(metrics)==1 and not regions and not has(r'prevalence|rate|percentage|india'):
            return
    if not metrics and regions:
        # Region-only query (e.g. "Gujarat" or "Summary of Kerala"): summarize all records for that region.
        region_rows=[r for r in rows if r[0] in regions]
        if not region_rows:
            return
        grouped=defaultdict(list)
        for r in region_rows:
            val=f'{Decimal(str(r[3]))*100:.1f}%' if isinstance(r[3],float) else f'{r[3]:,}'
            grouped[(r[0],r[1],r[4])].append(f'{r[2]}: {val}')
        lines=[f'{m} in {reg} ({p}) — '+'; '.join(vs[:9]) for (reg,m,p),vs in list(grouped.items())[:8]]
        return dict(rows=region_rows,text='\n'.join(lines),calculations=[])
    if not metrics:return
    if has('malaria|cancer|tuberculosis|dengue|covid|asthma|hiv') and not any(clean(x) in ('malaria','cancer','tuberculosis','dengue','covid','asthma','hiv') for x in metrics):return
    if has('difference|versus|vs') and len(regions)==1 and len(metrics)==1 and not has('girls|boys|men|women|urban|rural|tertiary|secondary|change|historical|periods|years|months'):
        return dict(rows=[],text='I found only one matching region. Name both regions or two groups for the comparison.',calculations=[])
    groups=[]
    for pattern,label in [('children|child|kids|toddlers','children'),('women|females?|ladies','women'),('men|males?','men'),('girls?','girls'),('boys?','boys'),('adolescents?|teens?','10 19'),('urban','urban'),('rural','rural'),('tertiary','tertiary'),('secondary','secondary')]:
        if has(pattern):groups.append(label)
    ages=re.findall(r'\b(\d{1,2}) (?:to )?(\d{1,2}) (?:months?|years?|yrs?)\b',q)
    ages+=re.findall(r'\b(\d{1,2})\s*[-–—]\s*(\d{1,2})\b',question)
    if has('under 5|under five|toddlers'):ages.append(('12','59'))
    if has('elderly|seniors?|60 plus') or '60+' in question: ages.append(('60','years'))
    years=re.findall(r'\b(?:19|20)\d\d\b',q)
    compare=has(r'compar\w*|difference|gap|versus|vs|higher|lower|more|less|ratio|trend\w*|change')
    rank=has(r'highest|lowest|top|bottom|rank\w*|minimum|maximum|most|least')
    avg=has('average|mean|median|range')
    by_state=not regions and (rank or avg or has('states?|regions?|above|below'))
    territories={'Andaman & Nicobar Islands','Chandigarh','Dadra Nagar Haveli & Daman & Diu','Delhi','Jammu & Kashmir','Ladakh','Lakshadweep','Puducherry'}
    selected=[]
    for r in rows:
        region,metric,pop,val,period,pub,source,url=r
        if metric not in metrics or (regions and region not in regions) or (by_state and region=='India'):continue
        if not regions and has('states?') and not has('territories|uts?') and region in territories:continue
        group=clean(pop)
        if groups and not any(re.search(r'\b'+x+r'\b',group) for x in groups):continue
        if ages and not any(a+' '+b in group for a,b in ages):continue
        if years and not any(y in period or y in pub for y in years):continue
        selected.append(r)
    def fail(msg):return dict(text=msg,rows=[],calculations=[])
    if has('total|sum') and selected and all(isinstance(r[3],int) for r in selected):
        return dict(rows=selected,text='Counts are shown separately because populations may overlap.',calculations=[])
    if not selected or any(not any(r[0]==x for r in selected) for x in regions) or any(not any(r[1]==x for r in selected) for x in metrics):
        return fail('No matching observations for every requested region, indicator and group. Check the available collection periods and populations.')
    if has('total|sum') and any(isinstance(r[3],float) for r in selected):
        return fail('A pooled percentage needs the underlying populations or survey weights. The CSV contains percentages only.')
    threshold=re.search(r'\b(above|below|greater than|less than|more than)\s*(\d+(?:\.\d+)?)',question.lower())
    if threshold:
        up=threshold[1] in ['above','greater than','more than']
        selected=[r for r in selected if (1 if up else -1)*((100 if isinstance(r[3],float) else 1)*r[3]-float(threshold[2]))>1e-9]
        if not selected:return fail('No observations meet that threshold.')
    if not selected:return fail('No matching observations.')
    if has('trend|change|over time') and len({r[4] for r in selected})<2:
        return dict(rows=selected,text='Only one matching period is available. A change over time cannot be calculated.',calculations=[])
    dim=0
    if not by_state and (len(regions)==1 or len(set(r[0] for r in selected))==1):
        if len(metrics)==2:dim=1
        elif has('trend|change|history|historical') or len(years)>1:dim=4
        elif len(groups)>=2 or len(ages)>=2 or not compare:dim=2
        elif compare and len(selected)>1 and len({r[2] for r in selected})>1:
            return dict(rows=selected,text='Please name both populations or two regions to compare. Here are the matching observations.',calculations=[])
    buckets=defaultdict(list)
    for r in selected:
        key=tuple(r[i] for i in [0,1,2,4] if i!=dim)+(type(r[3]),r[7] if dim!=4 else '')
        buckets[key].append(r)
    lines=[];output=[];calc=[]
    def number(r):return Decimal(str(r[3]))*(100 if isinstance(r[3],float) else 1)
    for key,items in buckets.items():
        label=' · '.join(key[:3])
        pct=isinstance(items[0][3],float)
        suffix='%' if pct else ''
        unit='percentage points' if pct else 'count'
        def fmt(x):return (f'{x:.1f}' if pct else f'{x:,.2f}'.rstrip('0').rstrip('.'))+suffix
        if rank:
            low=bool(has('lowest|minimum|bottom|least'))
            n=has(r'(?:top|bottom) (\d+)')
            k=int(n[1]) if n else len(items) if has('rank|ranking|ranked') else 1
            items=sorted(items,key=number,reverse=not low)
            if k and k<len(items):items=[x for x in items if (number(x)<=number(items[k-1]) if low else number(x)>=number(items[k-1]))]
            lines.append(label+' — '+', '.join(str(r[dim])+' '+fmt(number(r)) for r in items[:10]))
        elif avg:
            if dim!=0:return fail('Choose multiple regions for a like-for-like summary. Different populations may overlap.')
            values=list(map(number,items))
            if has('range'):lines.append(label+' — '+fmt(min(values))+' to '+fmt(max(values)))
            else:
                v=median(values) if has('median') else mean(values)
                name='Median' if has('median') else 'Unweighted mean'
                lines.append(f'{label} — {name} {fmt(v)} across {len(items)} regions.')
                calc.append([label,name,float(v),'%' if pct else 'count'])
        elif compare and not threshold and len(items)==2:
            order={0:regions,1:metrics}.get(dim,[])
            a,b=sorted(items,key=lambda r:order.index(r[dim]) if order else r[dim])
            if dim==4:a,b=b,a
            av,bv=number(a),number(b)
            diff=av-bv
            if has('ratio|relative|percent change|percentage change|percent higher|percent lower'):
                if not bv:return fail('The reference value is zero. A relative comparison is undefined.')
                ratio=bool(has('ratio'))
                diff=av/bv if ratio else diff/bv*100
                unit='ratio' if ratio else '% relative to '+b[dim]
            lines.append(f'{label} — {a[dim]} {fmt(av)} vs {b[dim]} {fmt(bv)}. '+(f'Ratio {diff:.2f}' if unit=='ratio' else f'{a[dim]} is {abs(diff):.1f} {unit} '+('higher' if diff>0 else 'lower') if diff else 'Equal values.'))
            calc.append([label,a[dim]+' vs '+b[dim],float(diff),unit])
        output.extend(items)
    def fmt_val(r):
        is_pct=isinstance(r[3],float)
        v=Decimal(str(r[3]))*(100 if is_pct else 1)
        return (f'{v:.1f}' if is_pct else f'{v:,.2f}'.rstrip('0').rstrip('.'))+('%' if is_pct else '')
    if not lines:
        if compare and not threshold:
            lines=['No unique matched pair. Choose two comparable regions, indicators or groups. Available rows are shown below.']
        elif len(output)==1:
            r=output[0]
            lines=[f'{r[0]} · {r[1]} · {r[2]} · {r[4]} — {fmt_val(r)}']
        else:
            grouped=defaultdict(list)
            for r in output:
                grouped[(r[0],r[1],r[4])].append(f'{r[2]}: {fmt_val(r)}')
            for (reg,met,per),vs in list(grouped.items())[:6]:
                body='; '.join(vs[:9])
                if len(vs)>9:body+=f' (+{len(vs)-9} more)'
                lines.append(f'{met} in {reg} ({per}) — {body}')
            if len(grouped)>6:
                lines.append(f'({len(output)} matching observations across {len(set(r[0] for r in output))} regions.)')
    return dict(rows=output,text='\n'.join(lines),calculations=calc)
