"""Local offline checks. Input and output are separate, no remote requests."""
import csv
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote

ROOT = Path(__file__).resolve().parents[1]
with (ROOT/'references/rules.csv').open(encoding='utf8') as stream:
    registry = list(csv.DictReader(stream))
    RULES = {r['id']: r for r in registry}
    if len(registry) != len(RULES) or any(None in r or not r['limit'] or r['review'] not in {'Б','В','П','Н','К'} for r in registry):
        raise ValueError('Invalid rule matrix')
OK, FAIL, GAP, WAIT, NA = 'пройдено', 'отклонение', 'нужны данные', 'отложено', 'неприменимо'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text('utf-8-sig'))


def write(path, data):
    with path.open('x', encoding='utf8') as out:
        json.dump(data, out, ensure_ascii=False, indent=2, allow_nan=False)


def local(base, name):
    require(isinstance(name, str) and name and ':' not in name and not name.startswith(('/', '\\')), 'local path')
    target = (base / name).resolve()
    require(target.is_relative_to(base.resolve()), 'outside input')
    return target


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(rows):
    return sorted((r['id'], r['route'], r['version'], r['purpose']) for r in rows)


def text(value):
    return isinstance(value,str) and bool(value.strip())


def known(value):
    if isinstance(value,dict):
        return all(known(v) for v in value.values())
    if isinstance(value,list):
        return all(known(v) for v in value)
    return value is not None and (not isinstance(value,str) or text(value))


def flag(obj,key):
    require(type(obj.get(key)) is bool, 'ожидается логический признак '+key)
    return obj[key]


def validate_pages(pages, observed):
    for p in pages:
        for key in ('route','id','version','purpose'):
            require(text(p.get(key)),key)
        for key in ('blocks','links','header','footer','emails'):
            require(isinstance(p.get(key),list) and known(p[key]),key)
        require(known(p.get('content')) and isinstance(p['content'],(str,list,dict)),'content')
        flag(p,'indexable')
        if observed:
            for key in ('links_complete','forms_complete'):
                flag(p,key)
            for key in ('title','description','text'):
                require(isinstance(p.get(key),str),key)
            require(isinstance(p.get('fallback'),dict) and all(isinstance(a,str) for a in p['fallback'].values()),'fallback')
            require(isinstance(p.get('rendered_h1'),list),'headings')
            for h in p['rendered_h1']:
                flag(h,'visible')
                require(isinstance(h.get('text'),str),'heading text')
            require(isinstance(p.get('screens'),dict),'screens')
            for m in p['screens'].values():
                flag(m,'loading')
                flag(m,'complete')
                for key in ('width','scroll'):
                    require(type(m.get(key)) in (int,float) and m[key]>0,key)
                for key in ('samples','boxes'):
                    require(isinstance(m.get(key),list) and known(m[key]),key)
                for b in m['boxes']:
                    require(text(b.get('id')) and all(type(b.get(k)) in (int,float) for k in ('left','right')) and b['left']<=b['right'],'geometry')
        else:
            for key in ('menu','listed'):
                flag(p,key)
            require(isinstance(p.get('depends'),list) and known(p['depends']),'depends')
            require(type(p.get('h1_count')) is int and p['h1_count']>=0,'h1_count')
            require(isinstance(p.get('screens'),list) and known(p['screens']),'expected screens')
        require(isinstance(p.get('forms'),list),'forms')
        for link in p['links']:
            require(text(link) or isinstance(link,dict),'link type')
        for address in p['emails']:
            if observed:
                require(isinstance(address,dict) and text(address.get('visible')) and text(address.get('href')),'email')
            else:
                require(text(address),'expected email')
        for part in ('header','footer'):
            for pair in p[part]:
                require(isinstance(pair,list) and len(pair)==2 and all(text(v) for v in pair),'navigation pair')
        for form in p['forms']:
            flag(form,'working')
            if 'recipient' in form and form['recipient'] is not None:
                require(text(form['recipient']),'recipient')
            for key in ('id','location','source','consent','button'):
                require(text(form.get(key)),key)
            require(isinstance(form.get('fields'),list),'fields')
            for field in form['fields']:
                flag(field,'required')
                require(text(field.get('label')) and text(field.get('type')),'field text')


def check(x, base):
    results = []

    def emit(code, obj, expected, actual, complete=True, state='snapshot'):
        valid = complete and actual is not None and expected is not None and x.get('version')
        status = (OK if expected == actual else FAIL) if valid else GAP
        results.append(dict(version=x.get('version'), object=obj, criterion='П'+code,
                            condition=state, rule_version='0.2.0', expected=expected, actual=actual, status=status))

    pages = x.get('pages') or []
    ref = x.get('reference') or []
    ready = bool(pages and ref and x.get('complete') is True)
    valid = ready and all(all(p.get(k) for k in ('id','route','purpose','version')) for p in pages+ref)
    if valid:
        validate_pages(pages,True)
        validate_pages(ref,False)
        require(text(x.get('version')) and isinstance(x.get('map'),list) and known(x['map']),'version/map')
        flag(x,'phone')
        for group in [ref, pages]:
            require(len({p['id'] for p in group}) == len(group), 'duplicate id')
    emit('04.1','site', inventory(ref) if valid else None, inventory(pages) if valid else None)
    if not valid:
        objects={p.get('id') or 'unknown' for p in pages+ref} or {'scope'}
        for item in pages+ref:
            if item.get('id') and isinstance(item.get('forms'),list):
                for index,form in enumerate(item['forms']):
                    if isinstance(form,dict) and text(form.get('id')):
                        objects.add(item['id']+'/'+form['id']+'/'+str(index))
        for obj in sorted(objects):
            for k,rule in RULES.items():
                if rule['automation']=='check':
                    emit(k[1:],obj,None,None,False,'partial')
        return results
    by = {p['id']:p for p in pages}
    master = {p['id']:p for p in ref}
    changed = {k for k in by.keys() | master.keys()
               if by.get(k,{}).get('version') != master.get(k,{}).get('version')}
    while True:
        old = changed.copy()
        changed.update(k for k,p in master.items() if changed.intersection(p.get('depends',[])))
        if old == changed:
            break
    emit('04.2','site',[],sorted(changed),all('depends' in p and set(p['depends']) <= master.keys() for p in ref))
    files = x.get('files',[])
    for f in files:
        require(text(f.get('version')) and text(f.get('sha256')),'asset metadata')
        path = local(base, f['path'])
        emit('04.3', f['path'], [x['version'],f.get('sha256')],
             [f.get('version'),digest(path)] if path.is_file() else None, bool(f.get('sha256')))
    if not files:
        emit('04.3','files',None,None)
    for field,code in [('packages','06.1'),('supplements','06.3')]:
        groups=x.get(field,{})
        peers=x.get('participants',[])
        def signature(rows):
            return sorted([r.get('path'),r.get('version'),r.get('sha256')] for r in rows)
        require(isinstance(groups,dict) and all(isinstance(rows,list) for rows in groups.values()),'groups')
        require(isinstance(peers,list) and all(text(peer) for peer in peers),'participants')
        good = len(set(peers))>=2 and set(groups)==set(peers) and all(
            (rows or field=='supplements') and all(text(r.get('path')) and text(r.get('version')) and text(r.get('sha256')) and
            re.fullmatch('[0-9a-f]{64}',r.get('sha256','')) for r in rows) for rows in groups.values())
        for peer in peers or ['unknown']:
            emit(code,peer,signature(groups[peers[0]]) if good else None,
                 signature(groups[peer]) if good else None)
    routes = {p['route'] for p in pages}
    require(len(routes)==len(pages),'duplicate route')
    emit('09.1','site', sorted(p['route'] for p in ref if p.get('listed')),
         sorted(x['map']) if 'map' in x else None,all('listed' in p for p in ref))
    for missing in sorted(master.keys()-by.keys()):
        for k,rule in RULES.items():
            if rule['automation']=='check' and k[1:3] in ('05','09','10','19','20','21','23','27'):
                emit(k[1:],missing,None,None,False,'missing page')
    graph = {}
    metas = defaultdict(list)
    for p in pages:
        key, route = p['id'], p['route']
        r = master.get(key,{})
        def compare(code,fields):
            emit(code,key,[r.get(i) for i in fields],[p.get(i) for i in fields],
                 all(i in r and i in p and p[i] is not None and r[i] is not None for i in fields))
        compare('05.1',['blocks','links','content'])
        if not p['links_complete']:
            results[-1]['status']=GAP
        compare('10.1',['header','footer'])
        links = []
        for item in p.get('links',[]):
            raw = item if isinstance(item,str) else item.get('href') if isinstance(item,dict) else None
            if not text(raw):
                links.append(None)
                continue
            url = urlsplit(urljoin(x['origin']+route,raw))
            if url.netloc != urlsplit(x['origin']).netloc or url.scheme not in ['http','https']:
                continue
            target=unquote(url.path)
            seen=set()
            while target in x.get('redirects',{}) and target not in seen:
                seen.add(target)
                target=x['redirects'][target]
            links.append(None if target in seen else target)
        graph[route]=links
        emit('09.2',key,[],sorted(set(links)-routes-{None}), 'links' in p and None not in links and p.get('links_complete') is True)
        body=' '.join(str(p.get(i,'')) for i in ['text','links','title','description','fallback'])
        matches=re.findall(r'(?i)tel:[^\s]+|(?:\+?\d[\s()-]*){10,15}|[а-я]*звон[а-я]*',body)
        phone_links=[v for v in matches if v.lower().startswith('tel:')]
        emit('19.1',key,[],matches,all(k in p for k in ('text','links','title','description')) and x.get('phone') is False and (not matches or bool(phone_links)))
        if results[-1]['status']==GAP:
            results[-1]['note']='Сопоставить найденное с разрешёнными каналами вручную'
        emails=p.get('emails')
        emit('19.2',key,[[a,a] for a in r.get('emails',[])],
             [[e.get('visible'),unquote(e.get('href','').removeprefix('mailto:').split('?')[0])] for e in emails] if emails is not None else None,
             'emails' in r and all(e.get('href','').startswith('mailto:') for e in emails or []))
        if r.get('indexable') is True or p.get('indexable') is True:
            for field in ['title','description']:
                value=(p.get(field) or '').strip() or p.get('fallback',{}).get(field,'').strip()
                metas[field,value.casefold()].append((key,'primary' if (p.get(field) or '').strip() else 'fallback',value,field in p and 'fallback' in p))
        elif 'indexable' not in r:
            emit('20.1',key,None,None)
        h=p.get('rendered_h1')
        emit('21.1',key,r.get('h1_count'),len([a for a in h if a.get('visible') and a.get('text','').strip()]) if h is not None else None,
             all('visible' in a and 'text' in a for a in h or []))
        for size in sorted(set(r.get('screens',[])) | set(p.get('screens',{}))) or ['unknown']:
            a=p.get('screens',{}).get(size,{})
            samples=a.get('samples',[])
            stable=len(samples)>=2 and samples[-1]==samples[-2] and bool(samples[-1]) and a.get('loading') is False and str(a.get('width'))==size
            emit('23.1',key,True,stable if samples else None, len(samples)>=2 and 'loading' in a and 'width' in a,size)
            boxes=a.get('boxes',[])
            valid_boxes=stable and bool(boxes) and 'scroll' in a and a.get('complete') is True
            out=[b['id'] for b in boxes if b['left']<0 or b['right']>a['width']] if valid_boxes else []
            emit('23.2',key,[],out+(['scroll'] if valid_boxes and a['scroll']>a['width'] else []),valid_boxes,size)
        def form_list(obj):
            return sorted((f['id'],f['location']) for f in obj['forms']) if 'forms' in obj else None
        emit('27.1',key,form_list(r),form_list(p),p.get('forms_complete') is True)
        for absent in sorted({f['id'] for f in r.get('forms',[])}-{f['id'] for f in p['forms']}):
            for code in ('27.2','27.3','27.4'):
                emit(code,key+'/'+absent,None,None,False,'missing form')
        for i,f in enumerate(p.get('forms',[])):
            rule=next((v for v in r.get('forms',[]) if v['id']==f['id']),{})
            obj=key+'/'+f['id']+'/'+str(i)
            for code,fields in [('27.2',['fields','button']),('27.3',['recipient']),('27.4',['source','consent'])]:
                if code=='27.3':
                    if rule.get('working') is False and f['working'] is False:
                        continue
                    if rule.get('working') is not f['working']:
                        emit(code,obj,rule.get('working'),f['working'])
                        results[-1]['note']='Изменился режим формы. Проверить П30.2 и фактическую привязку получателя.'
                        continue
                emit(code,obj,[rule.get(a) for a in fields],[f.get(a) for a in fields],
                     all(rule.get(a) and f.get(a) for a in fields)
                     and (code!='27.2' or all({'type','label','required'} <= field.keys() for field in f['fields']+rule['fields'])) and
                     (code!='27.3' or type(f.get('recipient')) is str))
    reached={x.get('home','/')}
    for _ in pages:
        reached.update(v for u in list(reached) for v in graph.get(u,[]) if v)
    emit('09.3','site',[],sorted(p['route'] for p in ref if p.get('menu') and p['route'] not in reached),
         all(p.get('links_complete') and 'links' in p for p in pages) and all('menu' in p for p in ref) and all(None not in v for v in graph.values()))
    for (field,value), group in metas.items():
        for key,source,raw,complete in group:
            emit('20.1',key,True,bool(value and len(group)==1),complete and not (value and len(group)>1 and key in x.get('duplicate_exceptions',[])),field)
            results[-1].update(source=source,value=raw)
    for row in results:
        if row['criterion'] in ('П23.1','П23.2') and row['status']==FAIL:
            row['note']='Сигнал замера. Проверить на стабильной новой загрузке до регистрации дефекта.'
    return results


def plan(x):
    mode=x['mode']
    if mode=='design':
        return {'stop':'website-design'}
    if x.get('read') is not True or not text(x.get('version')):
        return {'stop':'нужны доступ и версия'}
    require(mode in ('full','quick','topic','repeat','live','blind'),'mode')
    if mode in ('live','blind') and x.get('authorized') is not True:
        return {'stop':'нет отдельного разрешения'}
    if mode=='repeat' and not x.get('ids'):
        return {'stop':'нужны исходные ID и зависимости для П45'}
    if mode in ('live','blind') and x.get('unknown_dependencies'):
        return {'stop':'уточнить зависимости без изменения разрешённого режима'}
    if (mode=='repeat' and not text(x.get('baseline'))) or x.get('unknown_dependencies'):
        if x.get('allow_full') is not True:
            return {'stop':'согласовать полный охват'}
        mode='full'
    if mode=='quick' and x.get('meaning'):
        mode='topic'
    ids=set(x.get('ids',[]))
    require(ids<=RULES.keys(),'unknown criteria')
    groups={'live':[38,39],'blind':[6,7,40,41,42,43,44,46],'repeat':[45]}.get(mode,[])
    if x.get('topic')=='price':
        groups+=list(range(13,18))
    ids.update(k for k in RULES if int(k[1:3]) in groups)
    if mode=='full':
        ids=set(RULES)
    excluded=[]
    if mode=='quick':
        excluded=[dict(id=k,reason='требуется '+RULES[k]['method'],mode='topic') for k in sorted(ids) if RULES[k]['method']!='А']
        ids={k for k in ids if RULES[k]['method']=='А'}
    common=[k for k in RULES if int(k[1:3]) in (1,2,3,4,5,43,44)]
    pending=[r['id'] for r in excluded]
    decisions=x.get('dependencies',{})
    if x.get('topic')=='price' and mode!='full':
        for proc in ('П10','П11','П18','П27'):
            decision=decisions.get(proc,{})
            if not text(decision.get('reason')) or type(decision.get('applies')) is not bool:
                pending.append(proc)
            elif decision['applies']:
                extra={k for k in RULES if k.startswith(proc+'.')}
                if mode=='quick':
                    pending.extend(sorted(k for k in extra if RULES[k]['method']!='А'))
                    extra={k for k in extra if RULES[k]['method']=='А'}
                ids.update(extra)
    if not ids:
        return dict(stop='уточнить объём',excluded=excluded,pending=pending,common=common)
    require(x.get('objects'),'objects required')
    work=defaultdict(list)
    budgets=x.get('budgets',{})
    models=x.get('models',{})
    require(set(models)<={'Luna','Astra'} and all(text(m) and m!='—' for m in models.values()),'model names')
    actual={k:models.get(RULES[k]['model'],RULES[k]['model']) for k in ids}
    require(set(budgets)<=set(actual.values())-{'—'} and all(type(n) is int and n>0 for n in budgets.values()),'budget by actual model')
    for obj in x['objects']:
        if ('instances' in obj or obj.get('shared')) and not obj.get('instances'):
            return {'stop':'нет списка экземпляров'}
        for key in sorted(ids):
            r=RULES[key]
            model=actual[key]
            if model!=r['model']:
                require(text(x.get('reason')),'record substitution')
            for instance in obj.get('instances') or [obj['id']]:
                work[instance,obj['access'],r['role'],model,r['effort']].append(key)
    return dict(mode=mode,version=x['version'],reason=x.get('reason'),original_counts=Counter(RULES[k]['model'] for k in ids),
                counts=Counter(actual.values()),excluded=excluded,common=common,pending=pending,dependencies=decisions,
                batches=[dict(object=i,access=a,role=r,model=m,effort=e,ids=keys,budget=0 if m=='—' else budgets.get(m,'см. input в rules.csv'))
                         for (i,a,r,m,e),keys in work.items()])


def review(x):
    rng=random.Random(x['seed'])
    pool=defaultdict(list)
    chosen=set()
    for r in x['coverage']:
        code=RULES[r['criterion']]['review']
        key=r['key']
        if r.get('disputed') or r.get('legal') or code in 'ВПК':
            chosen.add(key)
        if code=='Н' and not r.get('disputed'):
            continue
        if r['status']==FAIL:
            if x.get('pilot') or r['priority'] in ('P0','P1'):
                chosen.add(key)
            else:
                pool[r['type'],r['priority']].append(key)
        elif r['status']==OK and r.get('evidence') and r.get('fragment'):
            pool[r['type'],OK].append(key)
    for candidates in pool.values():
        fresh=sorted(set(candidates)-set(x.get('previous',[])))
        chosen.add(rng.choice(fresh or sorted(candidates)))
    affected={r['type'] for r in x['coverage'] if r['key'] in x.get('misses',[])}
    expanded={r['key'] for r in x['coverage'] if r['type'] in affected}
    reverse=defaultdict(set)
    for r in x['coverage']:
        deps=r.get('depends')
        if deps is None:
            deps=[]
        require(isinstance(deps,list) and all(text(dep) for dep in deps),'depends: list of keys')
        for dep in deps:
            reverse[dep].add(r['key'])
    stack=list(expanded)+list(x.get('faults',[]))
    visited=set()
    while stack:
        dep=stack.pop()
        if dep in visited:
            continue
        visited.add(dep)
        expanded.update(reverse[dep])
        stack.extend(reverse[dep])
    rows=[r for r in x['coverage'] if r['key'] in chosen|expanded]
    rng.shuffle(rows)
    return dict(no_candidates=sorted({r['type'] for r in x['coverage']} - {k[0] for k in pool if k[1]==OK}),candidates=[dict(type=k[0],group=k[1],keys=v) for k,v in sorted(pool.items())],
                selected=sorted(chosen),expanded=sorted(expanded),
                neutral=[{k:r[k] for k in ('version','object','criterion','condition')} for r in rows])


def close(x,base):
    rows=x['coverage']
    def indexed(items):
        data={i['key']:i for i in items}
        require(len(data)==len(items),'duplicate key')
        return data
    def identity(r):
        return tuple(r[k] for k in ('version','object','criterion','condition'))
    expected=indexed(x['scope'])
    require(expected and len(set(map(identity,expected.values())))==len(expected),'invalid scope')
    require(indexed(rows).keys()==expected.keys(),'missing or extra row')
    files=indexed(x['manifest'])
    require(text(x.get('conclusion')) and isinstance(x.get('task'),dict),'missing conclusion or task')
    for f in files.values():
        path=local(base,f['path'])
        require(path.is_file() and digest(path)==f['sha256'],'broken evidence')
    task=x['task']
    require(all(text(task.get(k)) for k in ('goal','access','model','effort','output','stop','escalate','package','version')), 'empty task')
    require(isinstance(task['ids'],list) and set(task['ids'])=={r['criterion'] for r in rows}<=RULES.keys(),'task criteria')
    require(isinstance(task['sources'],list) and task['sources'] and set(task['sources'])<=files.keys(),'task sources')
    require(all(r['version']==task['version'] and all(text(k) for k in identity(r)) for r in rows),'task version')
    manual=set()
    def proof(row):
        ev=row.get('evidence')
        loc=row.get('fragment')
        if ev not in files or files[ev]['version']!=row['version'] or not text(loc):
            return False
        path=local(base,files[ev]['path'])
        if loc.startswith('line '):
            require(re.fullmatch(r'line [1-9]\d*',loc) and path.suffix.lower() in ('.txt','.md','.csv'),'line syntax')
            lines=path.read_text('utf-8-sig').splitlines()
            require(int(loc[5:])<=len(lines) and text(lines[int(loc[5:])-1]),'invalid line')
        elif loc.startswith('row '):
            require(re.fullmatch(r'row [0-9]+',loc) and path.suffix=='.json','row syntax')
            data=read(path)
            require(isinstance(data,list) and int(loc[4:])<len(data),'invalid row')
            record=data[int(loc[4:])]
            require('criterion' in row and record['rule_version']=='0.2.0' and
                    all(type(record[k])==type(row[k]) and record[k]==row[k] for k in
                    ('criterion','version','object','condition','status','actual','expected')),'evidence mismatch')
        else:
            manual.add(row['key'])
        return True
    issues=indexed(x['issues'])
    faults=set(x.get('misses',[]))
    for v in x['reviews']:
        if v['verdict']=='опровергнуто':
            faults.add(v['key'])
    required=review(dict(x,misses=sorted(faults)))
    pending=set(required['selected']+required['expanded'])
    reviews=indexed(x['reviews'])
    limitations=[]
    for r in rows:
        key=r['key']
        require(identity(r)==identity(expected[key]),'scope changed')
        rule=RULES[r['criterion']]
        status=r['status']
        require(status in (OK,FAIL,GAP,WAIT,NA) and r['author'],'status/author')
        if status in (OK,FAIL):
            require(r.get('evidence') in task['sources'] and proof(r) and known(r.get('expected')) and known(r.get('actual')),'unproven')
            if rule['method']=='А':
                equal=type(r['expected'])==type(r['actual']) and r['expected']==r['actual']
                require(equal==(status==OK),'status contradicts formal values')
            elif not text(r.get('basis')):
                manual.add(key)
            if rule['method']=='К':
                require(known(r.get('measurement')) and text(r.get('interpretation')),'partial combined check')
        else:
            require(r.get('reason'),'missing reason')
            if status!=NA:
                limitations.append(key)
        if status==FAIL:
            i=issues[r['issue']]
            require(key in i['rows'] and r['priority']==i['priority'],'issue mismatch')
        if key in reviews:
            v=reviews[key]
            require(v['reviewer']!=r['author'] and v['reviewer'] and v.get('independent') is True and
                    v['date'] and v['basis'] and v['version']==r['version'] and proof(v),'review')
            require(v['verdict'] in ['подтверждено','опровергнуто',GAP],'verdict')
            if rule['review']=='П' or r.get('legal'):
                require(text(v.get('primary')) and v.get('qualified') is True,'legal')
            if v['verdict']=='подтверждено':
                if key not in required['expanded'] or v.get('expanded') is True:
                    pending.discard(key)
            else:
                limitations.append(key)
    require(reviews.keys()<=expected.keys(),'orphan review')
    for i in issues.values():
        require(i['rows'] and all(indexed(rows)[k]['status']==FAIL and indexed(rows)[k].get('issue')==i['key'] for k in i['rows']),'orphan issue')
        require(all(i.get(k) for k in ('observation','impact','proposal','feasibility','owner','estimate','acceptance','steps','priority','state')) and i['priority'] in ('P0','P1','P2','P3'),'incomplete issue')
    fixes=indexed(x['fixes'])
    require(fixes.keys()<=issues.keys(),'orphan fix')
    for key,f in fixes.items():
        require(f['editor'] and f['checker'] and f['editor']!=f['checker'],'self acceptance')
        require(f['decision'] in ['принято','возвращено на доработку','приёмка отложена'],'decision')
        if f['decision']=='принято':
            require(all(f['checker']!=indexed(rows)[j]['author'] for j in issues[key]['rows']), 'original author cannot accept')
            require(proof(f) and f.get('dependencies') is True and f.get('replayed') is True and
                    all(f['version']!=expected[j]['version'] and j not in pending and j not in limitations and j in reviews and reviews[j]['verdict']=='подтверждено' for j in issues[key]['rows']),'unverified fix')
    for i in issues.values():
        if i['state']=='закрыто':
            require(fixes.get(i['key'],{}).get('decision')=='принято','not accepted')
    totals=Counter(r['status'] for r in rows)
    denom=len(rows)-totals[NA]
    costs={}
    for r in x['usage']:
        require(all(text(r.get(field)) for field in ('version','agent','model','effort','response','phase','start','end')), 'usage fields')
        require(r.get('package')==task['package'] and r['version']==task['version'],'usage package or version')
        require(isinstance(r.get('ids'),list) and set(r['ids'])<=set(task['ids']),'usage ids')
        require(r.get('kind') in ('shared','direct') and (r['kind']=='shared')==(not r['ids']),'usage kind')
        for field in ('uncached','cached','output','total','work_s','wait_s'):
            r.setdefault(field,None)
            require(r[field] is None or type(r[field]) in (float,int),'usage type')
        require(all(r.get(field) is None or r[field]>=0 for field in ('uncached','cached','output','total','work_s','wait_s')), 'negative usage')
        k=r['response']
        require(k and r['phase'] and r['start'] and r['end'] and costs.get(k,r)==r,'conflicting response')
        if all(r[v]!=None for v in ['uncached','cached','output','total']):
            require(r['uncached']+r['cached']+r['output']==r['total'],'token reconciliation')
        costs[k]=r
    phases={}
    shared={}
    for phase,kind in sorted(set((r['phase'],r['kind']) for r in costs.values())):
        batch=[r for r in costs.values() if r['phase']==phase and r['kind']==kind]
        bucket=shared if kind=='shared' else phases
        bucket[phase]={'responses':len(batch)}
        for metric in ['uncached','cached','output','work_s','wait_s']:
            values=[r[metric] for r in batch]
            bucket[phase][metric]=None if None in values else sum(values)
    summary=dict(statuses=totals,priorities=Counter(i['priority'] for i in issues.values()),
                 done=totals[OK]+totals[FAIL],applicable=denom)
    stats={}
    for kind in sorted({r['type'] for r in rows}):
        keys={r['key'] for r in rows if r['type']==kind}
        stats[kind]=dict(available=len(keys),selected=len(keys.intersection(required['selected'])),
                         expanded=len(keys.intersection(required['expanded'])),
                         reviewed=Counter(v['verdict'] for k,v in reviews.items() if k in keys),
                         misses=len(keys.intersection(x.get('misses',[]))))
    return dict(**summary,shared_usage=shared,manual=sorted(manual),
                data_usable=not manual and not pending and summary==x.get('declared'),
                by_type=stats,expanded=required['expanded'],agrees=summary==x.get('declared'),usage=phases,
                pending=sorted(pending),limitations=limitations,
                barriers=[i['key'] for i in issues.values() if i['priority'] in ('P0','P1') and i['state']!='закрыто'])


def neutral_json(raw):
    # Only plain layout observations. Never accept arbitrary dictionaries.
    def unique(pairs):
        require(len(dict(pairs))==len(pairs),'duplicate json key')
        return dict(pairs)
    data=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique)
    require(isinstance(data,dict) and set(data)=={'screens'} and isinstance(data['screens'],list) and data['screens'],'screens only')
    for screen in data['screens']:
        require(isinstance(screen,dict) and set(screen)=={'width','scroll','boxes'},'screen schema')
        require(all(type(screen[k]) is int and screen[k]>0 for k in ['width','scroll']),'dimensions')
        require(isinstance(screen['boxes'],list),'boxes')
        for box in screen['boxes']:
            require(isinstance(box,dict) and set(box)=={'left','right'},'box schema')
            require(all(type(n) in (int,float) and abs(n)<float('inf') for n in box.values()),'box geometry')


def pack(x,base,out):
    require(x['allow'] and x.get('approved') is True,'approval required')
    data=[]
    for item in x['allow']:
        path=local(base,item['path'])
        require(path.is_file() and item.get('cleared') is True and path.suffix.lower() in
                ('.txt','.md','.jpg','.png','.json') and path.stem.lower() not in
                ('plan','issues','coverage','readiness','manifest','key','answers') and
                not set(path.parts).intersection(['reports','pilot','.git']) and digest(path)==item['sha256'],'invalid allowlist')
        raw=path.read_bytes()
        if path.suffix.lower()=='.json':
            neutral_json(raw)
        if path.suffix.lower() in ('.txt','.md','.json'):
            require(not re.search(r'\bR\d{2}\b|контрольн.{0,12}ответ|ожидаемый дефект|вердикт|\b(verdict|expected|status|priority|answer|pass|fail)\b|bearer |api[_-]?key|password|private key|приоритет|П[0-9]{2}\.',raw.decode('utf-8-sig'),re.I),'review redaction')
        data.append((path,raw,item))
    random.Random(x['seed']).shuffle(data)
    out.mkdir()
    key=[]
    for j,(path,raw,item) in enumerate(data):
        name=f'object-{j+1:04}'+path.suffix.lower()
        (out/name).write_bytes(raw)
        require(digest(out/name)==item['sha256'],'copy error')
        key.append(dict(name=name,**item))
    return key


def transfer(rows,source,target):
    require(source.resolve().parent==target.resolve().parent and isinstance(rows,list) and rows,'same directory required')
    case=read(ROOT/'assets/template.json')
    version=rows[0]['version']
    case['manifest']=[dict(key='raw',version=version,path=source.name,sha256=digest(source))]
    case['scope']=[]
    case['coverage']=[]
    case['task'].update(ids=sorted({r['criterion'] for r in rows}),version=version,sources=['raw'])
    for name in ['issues','reviews','usage','fixes']:
        case[name]=[]
    for index,r in enumerate(rows):
        require(r['version']==version and RULES[r['criterion']]['automation']=='check','mixed version or criterion')
        key=str(index+1)
        case['scope'].append(dict(key=key,**{a:r[a] for a in ('version','object','criterion','condition')}))
        case['coverage'].append(dict(r,key=key,fragment='row '+str(index),evidence='raw',
                                     author='check',depends=['raw'],type=r['criterion']))
    return case


def run(cmd,source,target):
    data=read(source)
    require(not target.exists(),'new output required')
    if cmd=='transfer':
        result=transfer(data,source,target)
    elif cmd=='pack':
        require(not target.with_suffix('.bundle').exists(),'new bundle required')
        result=pack(data,source.parent,target.with_suffix('.bundle'))
    elif cmd in ('check','close'):
        result={'check':check,'close':close}[cmd](data,source.parent)
    else:
        result={'plan':plan,'review':review}[cmd](data)
    write(target,result)
    require(read(target)==json.loads(json.dumps(result)),'output mismatch')
    if cmd=='check':
        return dict(counts=Counter(r['status'] for r in result),
                    exceptions=[j for j,r in enumerate(result) if r['status']!=OK],file=str(target))
    return {'file':str(target)}


if __name__=='__main__':
    try:
        print(json.dumps(run(sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3])),ensure_ascii=False))
    except (ValueError,TypeError,KeyError,OSError,IndexError,AttributeError) as e:
        sys.exit('Ошибка инструмента или формата входа: '+str(e))
