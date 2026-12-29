"""Only generated workshop data. No access to a site or comparison key."""
import sys
import unittest
from pathlib import Path
from collections import Counter
from copy import deepcopy
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit import ROOT, RULES, OK, FAIL, GAP, check, plan, close, review, pack, read, digest
from import_saved import extract
from audit import run

A=ROOT/'assets'


class Local(unittest.TestCase):
    def test_routing(self):
        x=read(A/'request.json')
        self.assertEqual(plan(x)['counts'],{'—':61,'Luna':44,'Astra':31})
        self.assertEqual(Counter(v['method'] for v in RULES.values()),{'А':46,'И':21,'Э':29,'К':22,'Ф':18})
        self.assertEqual(len({k[:3] for k in RULES}),46)
        for kw in [dict(mode='design'),dict(read=False),dict(mode='live'),dict(mode='blind'),dict(unknown_dependencies=True)]:
            self.assertIn('stop',plan(dict(x,**kw)))
        for mode in ('quick','topic','repeat','blind','live'):
            y=plan(dict(x,mode=mode,topic='price',authorized=True,baseline='v0',ids=['П14.1'],
                        objects=[dict(id='price',access='offline',shared=True,instances=['a','b'])]))
            self.assertEqual({b['object'] for b in y['batches']},{'a','b'})
            self.assertFalse(any('П11.1' in b['ids'] for b in y['batches']))
        self.assertRaises(ValueError,plan,dict(x,models={'Luna':'substitute'}))

    def test_rules(self):
        x=read(A/'snapshot.json')
        baseline=check(x,A)
        self.assertEqual(baseline,check(x,A))
        self.assertEqual({r['status'] for r in baseline},{OK})
        def verify(data,code,status):
            found=[r for r in check(data,A) if r['criterion']=='П'+code]
            self.assertIn(status,[r['status'] for r in found],code)
        errors={
            '04.1':"p['purpose']='other'",'04.2':"p['version']='v2'",
            '04.3':"y['files'][0]['sha256']='0'*64",'05.1':"p['blocks']=[]",
            '06.1':"y['packages']['b'][0]['version']='v2'",
            '06.3':"y['supplements']['a']=y['files']",
            '09.1':"y['map']=[]",'09.2':"p['links']=['/absent']",
            '09.3':"y['pages'][0]['links']=[]",'10.1':"p['footer']=[]",
            '19.1':"p['links']=['tel:123']",'19.2':"p['emails'][0]['visible']='x'",
            '20.1':"p['title']='Workshop'",'21.1':"p['rendered_h1']=[]",
            '23.1':"m['loading']=True",'23.2':"m['scroll']=391",
            '27.1':"p['forms']=[]",'27.2':"f['fields'][0]['required']=False",
            '27.3':"f['recipient']='different'",'27.4':"f['source']='other'"}
        self.assertEqual(set(errors),{k[1:] for k,r in RULES.items() if r['automation']=='check'})
        for code,edit in errors.items():
            y=deepcopy(x)
            p=y['pages'][1]
            m=p['screens']['390']
            f=p['forms'][0]
            exec(edit,{},dict(y=y,p=p,m=m,f=f))
            verify(y,code,FAIL)
            verify(dict(x,complete=False),code,GAP)
        for n in [0,1,2]:
            y=deepcopy(x)
            y['pages'][1]['rendered_h1']*=n
            verify(y,'21.1',OK if n==1 else FAIL)
        for n in [-1,0,1]:
            y=deepcopy(x)
            y['pages'][1]['screens']['390']['boxes'][0]['left']=n
            verify(y,'23.2',FAIL if n<0 else OK)
        for n in [389,390,391]:
            y=deepcopy(x)
            y['pages'][1]['screens']['390']['boxes'][0]['right']=n
            verify(y,'23.2',FAIL if n>390 else OK)
        y=deepcopy(x)
        y['pages'][1]['screens']['390']['samples']=[[1]]
        verify(y,'23.2',GAP)
        y['pages'][0]['links']=[{'href':'/old'}]
        y['redirects']={'/old':'/repair'}
        self.assertTrue(all(r['status']==OK for r in check(y,A) if r['criterion']=='П09.2'))
        y['pages'][0]['links']=[{}]
        verify(y,'09.2',GAP)

    def test_closure(self):
        x=read(A/'case.json')
        result=close(x,A)
        self.assertEqual((result['done'],result['applicable'],result['agrees']),(2,4,True))
        self.assertEqual(len(result['limitations']),2)
        self.assertEqual(result['pending'],['3'])
        for edit in ["y['manifest'][0]['path']='absent.txt'", "y['reviews'][0]['independent']=False", "y['usage'][0]['cached']=-1", "y['fixes'][0]['checker']='A'"]:
            y=deepcopy(x)
            exec(edit,{},dict(y=y))
            self.assertRaises(ValueError,close,y,A)
        y=deepcopy(x)
        y['declared']['done']=5
        self.assertFalse(close(y,A)['agrees'])
        x['usage']*=2
        self.assertEqual(close(x,A)['usage']['analysis']['responses'],1)
        for edit in ["y['coverage'].pop()","del y['coverage'][1]['evidence']",
                     "y['fixes'][0]['checker']='C'","y['reviews'][0]['reviewer']='A'",
                     "y['usage'][0]['total']=171","y['issues'][0]['rows']=[]",
                     "y['manifest'][0]['sha256']='wrong'","y['fixes']=[]",
                     "y['coverage'][0]['criterion']=y['scope'][0]['criterion']='П05.2'"]:
            y=deepcopy(x)
            exec(edit,{},dict(y=y))
            self.assertRaises((ValueError,KeyError),close,y,A)
        x['usage'][0]['wait_s']=None
        self.assertIsNone(close(x,A)['usage']['analysis']['wait_s'])

    def test_selection(self):
        x=read(A/'case.json')
        for i in range(3):
            x['coverage'].append(dict(x['coverage'][0],key=str(i+6),object=str(i)))
        v=review(x)
        self.assertEqual(v,review(x))
        self.assertEqual(len(v['selected']),3)
        self.assertEqual(len(review(dict(x,misses=['1']))['expanded']),5)
        self.assertEqual(len(review(dict(x,faults=['extractor']))['expanded']),8)
        self.assertFalse(set(review(dict(x,previous=v['selected']))['selected']) & (set(v['selected'])-{'2','3'}))
        for priority in ['P2','P3']:
            for i in range(2):
                x['coverage'].append(dict(x['coverage'][1],key=priority+str(i),priority=priority))
        self.assertEqual(len(review(x)['selected']),5)
        self.assertEqual(len(review(dict(x,pilot=True))['selected']),7)
        self.assertTrue(all(set(r)=={'object','version','criterion','condition'} for r in v['neutral']))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            for cmd,name in [('plan','request'),('check','snapshot'),('review','case'),('close','case'),('pack','allow')]:
                target=Path(tmp)/(cmd+'.json')
                run(cmd,A/(name+'.json'),target)
                self.assertTrue(read(target))
                self.assertRaises(ValueError,run,cmd,A/(name+'.json'),target)

    def test_controls(self):
        x=read(A/'case.json')
        for criterion in ['П01.1','П31.3','П44.2']:
            row=dict(x['coverage'][0],criterion=criterion)
            self.assertEqual(review(dict(x,coverage=[row]))['selected'],['1'])
        for bad in ('manifest','usage','coverage','reviews','declared'):
            y=deepcopy(x)
            del y[bad]
            if bad=='declared':
                self.assertFalse(close(y,A)['agrees'])
            else:
                self.assertRaises((KeyError,ValueError),close,y,A)
        self.assertEqual(review(dict(x,coverage=[]))['selected'],[])
        self.assertEqual(review(dict(x,coverage=[dict(x['coverage'][0],criterion='П42.1')]))['selected'],[])
        for bad in ['R99', 'Контрольный ответ', 'bearer token']:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                path=root/'sample.txt'
                path.write_text(bad,'utf8')
                cfg=read(A/'allow.json')
                cfg['allow'][0].update(path=path.name,sha256=digest(path))
                self.assertRaises(ValueError,pack,cfg,root,root/'out')

    def test_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'input'
            x=read(A/'allow.json')
            key=pack(x,A,out)
            self.assertEqual(digest(out/key[0]['name']),key[0]['sha256'])
            for name in ['../key.txt','PLAN.md','missing.txt']:
                x['allow'][0]['path']=name
                self.assertRaises(ValueError,pack,x,A,out)
            src=Path(tmp)/'item.md'
            src.write_text('changed=v1\nrec1 [/repair]','utf8')
            manifest=Path(tmp)/'manifest.csv'
            manifest.write_text('ID;Версия Tilda;Страница;Блоки страницы;Файл;SHA256\n1;v1;/;1;item.md;'+digest(src),'utf8')
            self.assertEqual(extract(Path(tmp))['objects'][0]['links'],['/repair'])
            src.write_text('other','utf8')
            self.assertFalse(extract(Path(tmp))['objects'])


    def test_d1(self):
        for value in (None,False,0,1,'false','true',[],'missing'):
            def setflag(row,key):
                if value=='missing':
                    row.pop(key,None)
                else:
                    row[key]=value
            for name,extra in [('read',{}),('authorized',{'mode':'live'}),('allow_full',{'unknown_dependencies':True})]:
                x=dict(read(A/'request.json'),**extra)
                setflag(x,name)
                self.assertIn('stop',plan(x))
            for name in ('independent','replayed','dependencies','expanded','qualified'):
                x=read(A/'case.json')
                r=x['reviews'][1]
                if name=='expanded':
                    x['misses']=['2']
                if name=='qualified':
                    x['coverage'][1]['legal']=True
                    r['primary']='source'
                setflag(x['fixes'][0] if name in ('replayed','dependencies') else r,name)
                self.assertRaises((ValueError,KeyError),close,x,A)

    def test_d2(self):
        x=read(A/'snapshot.json')
        holes={
            '04.1':"p['purpose']=None",'04.2':"r['depends']=None",
            '04.3':"y['files'][0]['version']=None",'05.1':"p['content']=None",
            '06.1':"del y['packages']['b']",'06.3':"del y['supplements']['b']",
            '09.1':"r['listed']=None",'09.2':"p['links_complete']=False",
            '09.3':"r['menu']=None",'10.1':"p['footer']=None",
            '19.1':"p['text']=None",'19.2':"p['emails'][0]['visible']=None",
            '20.1':"p['title']=None",'21.1':"p['rendered_h1'].append(dict(text='other',visible=None))",
            '23.1':"m['loading']=None",'23.2':"m['complete']=False",
            '27.1':"p['forms_complete']=False",'27.2':"f['fields'][0]['required']=None",
            '27.3':"f['recipient']=None",'27.4':"f['consent']=None"}
        self.assertEqual(len(holes),20)
        for code,edit in holes.items():
            y=deepcopy(x)
            p,r=y['pages'][1],y['reference'][1]
            for page in [p,r]:
                page['forms'].append(dict(deepcopy(page['forms'][0]),id='second'))
            exec(edit,{},dict(y=y,r=r,p=p,m=p['screens']['390'],f=p['forms'][1]))
            try:
                result=check(y,A)
            except ValueError:
                continue
            self.assertTrue(any(row['criterion']=='П'+code and row['status']==GAP for row in result),code)
        partial=check(dict(x,complete=False),A)
        self.assertTrue(all(r['rule_version']=='0.2.0' and r['status']==GAP for r in partial))
        self.assertTrue({'home','service'}<={r['object'] for r in partial})
        for wrong in (None,'wrong'):
            z=deepcopy(x)
            for item in (z['reference'][1],z['pages'][1]):
                item['forms'].append(dict(deepcopy(item['forms'][0]),id='second'))
            z['pages'][1]['forms'][1]['recipient']=wrong
            self.assertEqual([a['status'] for a in check(z,A) if a['criterion']=='П27.3'],[OK,GAP if wrong is None else FAIL])
        x['reference'][1]['forms'][0]['working']=False
        self.assertTrue(any(r['criterion']=='П27.3' and r['status']==FAIL and 'П30.2' in r['note'] for r in check(x,A)))
        x['pages'][1]['forms'][0]['working']='false'
        self.assertRaises(ValueError,check,x,A)

    def test_d3(self):
        x=read(A/'request.json')
        q=plan(dict(x,mode='quick',ids=['П14.2','П19.2']))
        self.assertEqual(q['excluded'][0]['id'],'П14.2')
        self.assertEqual(q['excluded'][0]['mode'],'topic')
        self.assertIn('stop',plan(dict(x,mode='repeat',baseline='old')))
        self.assertIn('stop',plan(dict(x,mode='repeat',baseline='old',topic='price')))
        y=plan(dict(x,mode='topic',topic='price'))
        self.assertEqual(set(y['pending']),{'П10','П11','П18','П27'})
        self.assertIn('П43.1',y['common'])
        x.update(models={'Astra':'Luna'},reason='alternate',budgets={'Luna':500})
        v=plan(x)
        self.assertEqual(v['counts'],{'Luna':75,'—':61})
        self.assertEqual(v['original_counts']['Astra'],31)
        self.assertTrue(all(r['budget']==(500 if r['model']=='Luna' else 0) for r in v['batches']))
        for budgets in [{'Astra':10},{'Luna':True},{'Luna':0}]:
            self.assertRaises(ValueError,plan,dict(x,budgets=budgets))

    def test_d4(self):
        x=read(A/'case.json')
        for edit in ["y['task']=read(A/'template.json')['task']","r['fragment']='line 999999'","r['actual']='other'"]:
            y=deepcopy(x)
            exec(edit,{'read':read,'A':A},dict(y=y,r=y['coverage'][0]))
            self.assertRaises(ValueError,close,y,A)
        y=deepcopy(x)
        y['reviews'].append(dict(y['reviews'][0],key='3',basis='Допуск отложен по решению владельца'))
        self.assertTrue(close(y,A)['data_usable'])
        for value in [0,[]]:
            y=deepcopy(x)
            y['coverage'][0].update(expected=value,actual=value,depends=None)
            self.assertTrue(close(y,A)['agrees'])
        y=deepcopy(x)
        y['coverage'][0]['fragment']='image section'
        self.assertIn('1',close(y,A)['manual'])
        y['coverage'][0].update(criterion='П11.1',actual='different wording',fragment='line 1',basis='meaning equivalent')
        y['scope'][0]['criterion']='П11.1'
        y['task']['ids'].append('П11.1')
        self.assertTrue(close(y,A)['agrees'])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            run('check',A/'snapshot.json',root/'rows.json')
            run('transfer',root/'rows.json',root/'draft.json')
            y=read(root/'draft.json')
            y['task']=dict(x['task'],ids=y['task']['ids'],sources=['raw'])
            n=len(y['coverage'])
            y.update(seed='local',conclusion='формальная сверка',declared=dict(done=n,applicable=n,statuses={OK:n},priorities={}))
            self.assertTrue(close(y,root)['agrees'])
            from audit import write
            write(root/'filled.json',y)
            run('close',root/'filled.json',root/'closed.json')
            self.assertEqual(read(root/'closed.json')['done'],n)
            y['coverage'][0]['fragment']='row 1'
            self.assertRaises(ValueError,close,y,root)

    def test_d5(self):
        x=read(A/'case.json')
        for k,val in [('ids',['П99.9']),('package','other'),('version','v3')]:
            y=deepcopy(x)
            y['usage'][0][k]=val
            self.assertRaises(ValueError,close,y,A)
        x['usage'].extend([dict(x['usage'][0],response='extra',kind='shared',ids=[],cached=None)]*2)
        self.assertEqual(close(x,A)['shared_usage']['analysis']['responses'],1)
        self.assertIsNone(close(x,A)['shared_usage']['analysis']['cached'])
        x['faults']=['raw']
        for r,dep in zip(x['coverage'],[['raw','2'],['1'],['raw'],[],None]):
            r['depends']=dep
        self.assertEqual(review(x)['expanded'],['1','2','3'])

    def test_d6(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ('key','journal','history'):
                (root/name).write_text('internal',encoding='utf8')
            src=root/'data.json'
            x=read(A/'allow.json')
            for raw in ['{"verdict":"fail","expected":"wrong"}','{"screens":[{"width":2,"scroll":2,"boxes":[{"left":0,"right":2,"status":"ok"}]}]}','{"screens":[{"width":2,"scroll":2,"boxes":[{"left":{"answer":0},"right":2}]}]}','{"screens":[{"width":2,"scroll":2,"boxes":[]}]}']:
                src.write_text(raw,'utf8')
                x['allow'][0].update(path=src.name,sha256=digest(src))
                if raw.endswith('"boxes":[]}]}'):
                    pack(x,root,root/'bundle')
                else:
                    self.assertRaises(ValueError,pack,x,root,root/'bundle')
            self.assertEqual([f.name for f in (root/'bundle').iterdir()],['object-0001.json'])
            self.assertEqual(digest(root/'bundle/object-0001.json'),digest(src))


if __name__=='__main__':
    unittest.main(verbosity=2)
