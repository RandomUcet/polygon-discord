"""Create a separate compact production candidate for the eleven empty-channel wave.
No Discord requests. Old runtime and installer maps remain untouched.
"""
import argparse,json,os,shutil
from pathlib import Path
from core import GUILD,load_install
from recovery import backup,verify,read_json,private_copy,write_json,new_target,stage_for,publish,validate_installer,validate_state
from prepare_upgrade import prepare
from challenges import Challenges
from scripts.prune_empty_channels import targets
from scripts.prune_dependencies import build as scan_dependencies,map_references

def compact_server_map(server,rows):
    import copy
    out=copy.deepcopy(server)
    ids={str(x['id']) for x in rows}
    for row in rows:
        key=row['key']
        if str(out['channels'].get(key))!=str(row['id']):
            raise ValueError('Nesouhlasí identita kanálu: '+key)
        if key in out.get('hooks',{}):raise ValueError('Existuje evidovaný webhook: '+key)
        out['channels'].pop(key)
        for group in ('messages','forums'):
            out.get(group,{}).pop(key,None)
    if 'archived' in out:out['archived']=[v for v in out['archived'] if str(v) not in ids]
    if list(map_references(out,ids)):raise ValueError('Zůstává neznámý odkaz na rušený kanál.')
    return out

def rollout(data,installer,inventory_path,baseline_path,owner,target):
    data=Path(data).resolve();installer=Path(installer).resolve()
    target=new_target(target)
    if any(target.resolve().is_relative_to(p) or p.is_relative_to(target.resolve()) for p in (data,installer)):
        raise ValueError('Nová instalace musí být oddělená od původní.')
    inventory=read_json(inventory_path);baseline=read_json(baseline_path)
    rows=targets(inventory,baseline,GUILD)
    stage=stage_for(target)
    try:
        # A complete immutable old snapshot remains available even if preparation fails.
        original=stage/'original'
        backup(data,installer,GUILD,original)
        manifest=verify(original,GUILD)
        new_data=stage/'data';new_installer=stage/'installer'
        for path in manifest['files']:
            dst=stage/('data/'+path.removeprefix('runtime/') if path.startswith('runtime/') else path)
            dst.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            if path==f'installer/state/{GUILD}-server.json':
                write_json(dst,compact_server_map(read_json(original/path),rows))
            else:private_copy(original/path,dst)
        validate_installer(new_installer,GUILD)
        validate_state(new_data/'state.json',GUILD)
        ids={x['id'] for x in rows}
        deps=scan_dependencies(new_data,new_installer,inventory)
        if not deps['complete'] or any(x['id'] in ids and (x['maps'] or x['db_reference_locations']) for x in deps['objects']):
            raise ValueError('Zůstává databázová nebo mapová závislost.')
        # Persist the requested pause on the new runtime, not on the original.
        lab=Challenges(new_data/'challenges.sqlite3')
        try:lab.set_lab_enabled(False,owner)
        finally:lab.db.close()
        # Candidate-bound rehearsal uses the actual post-map, pre-deletion data.
        backup(new_data,new_installer,GUILD,stage/'snapshot')
        prepare(stage/'snapshot',stage/'rehearsal',GUILD)
        write_json(stage/'retirement-plan.json',{'guild':GUILD,'channel_ids':rows,'roles_changed':False,
                   'open_lab_paused':True,'discord_mutations':False})
        publish(stage,target)
        return {'status':'prepared','target':str(target),'channels_to_delete':len(rows),'roles_changed':False,'open_lab_paused':True}
    finally:
        if stage.exists():shutil.rmtree(stage,ignore_errors=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('data','installer','inventory','baseline','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    a=p.parse_args()
    print(json.dumps(rollout(a.data,a.installer,a.inventory,a.baseline,a.owner_id,a.out),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
