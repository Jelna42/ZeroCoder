"""Read a saved Tilda manifest without accessing Tilda. Never infer visibility."""
import csv
import re
import sys
from pathlib import Path
from audit import local, digest, read, write, require


def extract(folder):
    rows = []
    objects = []
    with (folder/'manifest.csv').open(encoding='utf-8-sig') as src:
        for row in csv.DictReader(src, delimiter=';'):
            name = row['Файл'].replace('\\','/')
            path = local(folder,name)
            valid = path.is_file() and digest(path) == row['SHA256'].lower()
            rows.append(dict(path=name, id=row['ID'], version=row['Версия Tilda'], verified=valid))
            if not valid or path.suffix != '.md':
                continue
            text = path.read_text('utf-8-sig')
            fields = dict(re.findall(r'^(\w+)=(.*)$',text,re.M))
            blocks = re.findall(r'^rec(\d+)\b',text,re.M)
            links = re.findall(r'\[((?:https?://|/|#|mailto:|tel:|\.\.?/)[^\]\s]*)\]',text)
            links += re.findall(r'href\s*=\s*["\']([^"\']+)["\']',text,re.I)
            measurements = {}
            for prefix in ('measure-', 'measure-wide-'):
                m = local(folder,prefix+row['ID']+'.json')
                if m.exists():
                    measurements[m.name] = dict(sha256=digest(m), observations={
                        width:{k:v.get(k) for k in ('width','scroll','head','over','tel','inputs')}
                        for width,v in read(m).items() if isinstance(v,dict)})
            objects.append(dict(id=row['ID'], route=row['Страница'], version=fields.get('changed'),
                version_matches=fields.get('changed')==row['Версия Tilda'], blocks=blocks,
                blocks_match=blocks==row['Блоки страницы'].split(), links=links,links_complete=False,
                title=fields.get('meta_title'),description=fields.get('meta_descr'),
                fallback=dict(title=fields.get('title'),description=fields.get('descr')),
                measurements=measurements, forms_complete=False))
    require(rows,'empty manifest')
    return dict(files=rows, objects=objects, complete=False,
                missing='Эталоны, полнота ссылок и форм, видимость H1, повторные замеры, подтверждение получателя')


if __name__=='__main__':
    write(Path(sys.argv[2]),extract(Path(sys.argv[1])))
