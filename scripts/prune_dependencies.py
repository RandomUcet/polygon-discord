"""Offline follow-up to prune_inventory; no Discord login or writes to runtime.
Reports IDs and counts only. No message bodies, credentials or database values.
A reference is not proof of a live dependency; absence is not deletion approval.
"""
import argparse,collections,json,os,re,sqlite3
from pathlib import Path
from recovery import DATABASES,read_json
from core import GUILD

MAX_ROWS=200000
MAX_TEXT=2*1024*1024
SNOWFLAKE=re.compile(r'(?<![0-9])[0-9]{17,22}(?![0-9])')

def quoted(name):
    return '"'+name.replace('"','""')+'"'

def matched(value,ids):
    if isinstance(value,int):return {str(value)}&ids
    if isinstance(value,str):
        if len(value)>MAX_TEXT:raise ValueError('oversize_text')
        return set(SNOWFLAKE.findall(value))&ids
    if isinstance(value,bytes):
        if len(value)>MAX_TEXT:raise ValueError('oversize_blob')
        # Opaque blobs may contain encoded data not safely inspectable.
        if value:raise ValueError('opaque_blob')
    return set()

def scan_db(path,ids):
    result={'database':path.name,'complete':False,'references':[],'issues':[]}
    if not path.is_file() or path.is_symlink():
        result['issues'].append('missing_or_unsafe_file');return result
    db=None
    try:
        db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        tables=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        total=0
        for (table,) in tables:
            cols=[x[1] for x in db.execute('PRAGMA table_info('+quoted(table)+')')]
            counts=collections.Counter()
            for row in db.execute('SELECT '+','.join(map(quoted,cols))+' FROM '+quoted(table)):
                total+=1
                if total>MAX_ROWS:raise ValueError('row_limit')
                for col,value in zip(cols,row):
                    for rid in matched(value,ids):counts[rid,col]+=1
            for (rid,col),count in sorted(counts.items()):
                result['references'].append({'id':rid,'table':table,'column':col,'count':count})
        result['complete']=True
    except (sqlite3.Error,OSError,ValueError,TypeError) as exc:
        result['issues'].append(type(exc).__name__ if not isinstance(exc,ValueError) else str(exc))
    finally:
        if db is not None:db.close()
    return result

def map_references(value,ids,path=()):
    if isinstance(value,dict):
        for k,v in value.items():
            yield from map_references(v,ids,path+(str(k),))
    elif isinstance(value,list):
        for n,v in enumerate(value):yield from map_references(v,ids,path+(str(n),))
    elif isinstance(value,(int,str)):
        rid=str(value)
        if rid in ids:yield {'id':rid,'path':'.'.join(path)}

def build(data,installer,report):
    if report.get('guild')!=GUILD or report.get('read_only') is not True:
        raise ValueError('Report neodpovídá serveru.')
    rows=[*report['channel_candidates'],*report['role_candidates']]
    ids={str(x['id']) for x in rows if x.get('id')}
    state=read_json(data/'state.json')
    if state['guild']!=GUILD:raise ValueError('Nesprávný runtime stav.')
    roots=[('runtime',state),('roles',read_json(installer/'state'/f'{GUILD}.json')),
           ('server',read_json(installer/'state'/f'{GUILD}-server.json'))]
    maps=[{'file':name,**row} for name,value in roots for row in map_references(value,ids)]
    dbs=[scan_db(data/name,ids) for name in DATABASES]
    unknown=sorted(p.name for p in data.iterdir() if p.suffix in ('.sqlite3','.sqlite','.db') and p.name not in DATABASES)
    refs=collections.Counter(x['id'] for db in dbs for x in db['references'])
    out=[]
    for row in rows:
        rid=str(row.get('id'))
        source=row.get('source_files',[])
        runtime=[x for x in source if not x.startswith('installer/')]
        out.append({'key':row['key'],'id':row.get('id'),'findings':row.get('findings',[]),
                    'runtime_source':runtime,'installer_source':[x for x in source if x.startswith('installer/')],
                    'db_reference_locations':refs[rid],
                    'maps':[x for x in maps if x['id']==rid]})
    return {'guild':GUILD,'read_only':True,'delete_authorized':False,
            'complete':all(x['complete'] for x in dbs) and not unknown,
            'unknown_databases':unknown,'databases':dbs,'objects':out,
            'limitations':['Raw snowflake references only; symbolic keys and encoded references require code review.',
                           'Database rows can be historical, not live dependencies. No automatic deletion approval.',
                           'Independent read transactions; stop runtime for final snapshot and recheck live state.']}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inventory',type=Path,required=True)
    p.add_argument('--installer',type=Path,required=True)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    result=build(a.data,a.installer,read_json(a.inventory))
    fd=os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print('Databáze: '+str(sum(d['complete'] for d in result['databases']))+'/'+str(len(result['databases']))+' úplně načteno')
    for row in result['objects']:
        if row['db_reference_locations'] or row['runtime_source']:
            print(row['key']+': DB lokace='+str(row['db_reference_locations'])+'; runtime='+', '.join(row['runtime_source']))
    for db in result['databases']:
        if not db['complete']:print(db['database']+': '+', '.join(db['issues']))
    print('Úplný report: '+str(a.out))

if __name__=='__main__':main()
