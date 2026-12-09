#!/usr/bin/env python3
"""Polygon Server Builder: explicit role reconciliation; no user account automation."""
import argparse, datetime, getpass, json, os, re, sys, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from permissions import BITS, mask
ROOT=Path(__file__).resolve().parent
API='https://discord.com/api/v10'

def api(token, method, path, body=None):
    req=Request(API+path, data=None if body is None else json.dumps(body).encode(), method=method, headers={'Authorization':'Bot '+token,'Content-Type':'application/json','User-Agent':'DiscordBot (https://github.com/RandomUcet, 0.2.0)','X-Audit-Log-Reason':'Polygon%20Server%20Builder%200.2.0'})
    for _ in range(10):
        try:
            with urlopen(req, timeout=30) as resp:
                raw=resp.read(); return json.loads(raw) if raw else None
        except HTTPError as exc:
            raw=exc.read().decode(errors='replace')
            if exc.code==429:
                time.sleep(float(json.loads(raw).get('retry_after',1))+0.25); continue
            raise RuntimeError(f'{method} {path}: HTTP {exc.code}: {raw[:500]}') from None
    raise RuntimeError('Rate limit: stopped after 10 retries.')

def key(r): return (int(r['position']),-int(r['id']))
def display_name(name):return 'CYLAB Fellow' if name=='Polygon Fellow' else name

def desired(r):
    return {'name':display_name(r['name']),'colors':{'primary_color':int(r['color'][1:],16) if r['color'] else 0,'secondary_color':None,'tertiary_color':None},'hoist':r['hoist'],'mentionable':r['mentionable'],'permissions':str(mask(r['permissions']))}
def actual(r):
    colors=r.get('colors') or {'primary_color':r.get('color',0)}
    return {'name':r['name'],'colors':{'primary_color':colors.get('primary_color',0),'secondary_color':colors.get('secondary_color'),'tertiary_color':colors.get('tertiary_color')},'hoist':r['hoist'],'mentionable':r['mentionable'],'permissions':str(r['permissions'])}
def write_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n'); tmp.replace(path)
def load_manifest(phase):
    d=json.loads((ROOT/'roles.json').read_text()); rows=[r for r in d['roles'] if r['phase']<=phase]
    if len({r['name'] for r in rows})!=len(rows): raise RuntimeError('Duplicate manifest names')
    for r in rows:
        desired(r)
        if r['assignment'] in ('self','never') and r['permissions']: raise RuntimeError('Self/marker role has permissions: '+r['name'])
        if 'ADMINISTRATOR' in r['permissions']: raise RuntimeError('Administrator bit prohibited by this version')
    return rows,d['everyone_permissions']
def ordered_ids(roles,ids): return [r['id'] for r in sorted(roles,key=key,reverse=True) if r['id'] in ids]
def resolve(roles,rows,known,guild):
    names={}; byid={r['id']:r for r in roles}
    for r in roles: names.setdefault(r['name'],[]).append(r)
    out={}
    for row in rows:
        n=row['name']; matches=names.get(n,[])+(names.get(display_name(n),[]) if display_name(n)!=n else [])
        if len(matches)>1: raise RuntimeError('Duplicate role name: '+n)
        if n in known:
            r=byid.get(known[n]);
            if not r or r['name'] not in (n,display_name(n)): raise RuntimeError('Recorded role missing or renamed: '+n+'; review local state before proceeding')
        else: r=matches[0] if matches else None
        if r and (r.get('managed') or r['id']==guild): raise RuntimeError('Managed or @everyone role collision: '+n)
        out[n]=r
    return out

def run(args, token, rows, everyone, call=None, storage=ROOT):
    call=call or (lambda method,path,body=None: api(token,method,path,body))
    gid=args.guild; base='/guilds/'+gid
    guild=call('GET',base); me=call('GET','/users/@me'); member=call('GET',base+'/members/'+me['id']); roles=call('GET',base+'/roles')
    statepath=storage/'state'/f'{gid}.json'; known=json.loads(statepath.read_text()) if statepath.exists() else {}
    botroles=[r for r in roles if r['id'] in member['roles'] or r['id']==gid]
    highest=max(botroles,key=key); eff=0
    for r in botroles: eff|=int(r['permissions'])
    wanted=mask(['MANAGE_ROLES'])
    for row in rows: wanted|=mask(row['permissions'])
    if args.configure_everyone: wanted|=mask(everyone)
    if not eff & mask(['ADMINISTRATOR']) and wanted & ~eff:
        missing=[n for n,b in BITS.items() if (wanted & ~eff)&(1<<b)]
        raise RuntimeError('Bot lacks permissions: '+', '.join(missing))
    matches=resolve(roles,rows,known,gid)
    adopted=[]; creates=0
    print(f"Server: {guild['name']} ({gid}); bot: {me['username']} ({me['id']})")
    for row in rows:
        n=row['name']; r=matches[n]
        if not r: creates+=1; print('CREATE',n); continue
        if key(r)>=key(highest): raise RuntimeError('Role above/equal bot: '+n)
        if n not in known: adopted.append(n)
        drift=[k for k,v in desired(row).items() if actual(r)[k]!=v]
        print('UPDATE' if drift else 'KEEP  ',n,', '.join(drift))
    if len(roles)+creates>250: raise RuntimeError('Role capacity would exceed 250')
    print(f'Create: {creates}; existing untracked: {len(adopted)}; target roles: {len(rows)}')
    if args.configure_everyone: print('WARNING: @everyone permissions will be replaced by the public community baseline.')
    if adopted: print('WARNING: adoption can change the permissions of current role holders; audit members before using --adopt-existing.')
    if not args.apply: print('Read-only plan. No Discord changes.'); return
    if adopted and not args.adopt_existing: raise RuntimeError('Existing untracked names. Review holders and rerun with --adopt-existing if intended.')
    if not args.yes and input(f'Type target server ID {gid} to apply: ').strip()!=gid: raise RuntimeError('Confirmation mismatch; no changes.')
    backup=storage/'backups'/f'{gid}-{datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")}.json'
    write_json(backup,{'guild':guild['name'],'guild_id':gid,'roles':roles}); print('Backup:',backup)
    # Persist adopted IDs before writes; after a partial run, repeat safely.
    for n in adopted: known[n]=matches[n]['id']
    write_json(statepath,known)
    for row in rows:
        n=row['name']
        if matches[n]: continue
        body=desired(row); body['permissions']='0'
        obj=call('POST',base+'/roles',body); known[n]=obj['id']; write_json(statepath,known); print('CREATED',n,flush=True)
    ids=[known[r['name']] for r in rows]; fresh=call('GET',base+'/roles')
    if ordered_ids(fresh,set(ids))!=ids:
        # Put managed catalog at the bottom, above @everyone, preserving unrelated roles' relative order.
        call('PATCH',base+'/roles',[{'id':i,'position':len(ids)-p} for p,i in enumerate(ids)])
        fresh=call('GET',base+'/roles')
        if ordered_ids(fresh,set(ids))!=ids:
            # Sequential fallback only if bulk sorting did not converge.
            for i in ids: call('PATCH',base+'/roles',[{'id':i,'position':1}])
            fresh=call('GET',base+'/roles')
        if ordered_ids(fresh,set(ids))!=ids: raise RuntimeError('Discord role ordering verification failed; no further permissions applied.')
    byid={r['id']:r for r in fresh}
    for row in rows:
        n=row['name']; r=byid[known[n]]; target=desired(row); current=actual(r)
        changes={k:v for k,v in target.items() if current[k]!=v}
        if changes: call('PATCH',base+'/roles/'+r['id'],changes); print('SYNC',n,', '.join(changes),flush=True)
    if args.configure_everyone:
        existing=next(r for r in fresh if r['id']==gid)
        if int(existing['permissions'])!=mask(everyone): call('PATCH',base+'/roles/'+gid,{'permissions':str(mask(everyone))})
    final=call('GET',base+'/roles'); byid={r['id']:r for r in final}
    errors=[r['name'] for r in rows if actual(byid[known[r['name']]])!=desired(r)]
    if ordered_ids(final,set(ids))!=ids: errors.append('hierarchy')
    if args.configure_everyone and int(byid[gid]['permissions'])!=mask(everyone): errors.append('@everyone')
    if errors: raise RuntimeError('Verification failed: '+', '.join(errors))
    print(f'VERIFIED: {len(rows)} roles; no role assignments or deletions. Remove bootstrap privileges after use.')

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--phase',type=int,choices=[1,2],default=2); p.add_argument('--guild',default=os.getenv('DISCORD_GUILD_ID')); p.add_argument('--configure-everyone',action='store_true'); p.add_argument('--adopt-existing',action='store_true'); p.add_argument('--yes',action='store_true',help='Skip typed ID confirmation (for reviewed CI runs)')
    g=p.add_mutually_exclusive_group();g.add_argument('--check',action='store_true');g.add_argument('--apply',action='store_true');g.add_argument('--invite',metavar='APPLICATION_ID')
    args=p.parse_args();rows,everyone=load_manifest(args.phase)
    if args.invite:
        if not re.fullmatch(r'\d{17,22}',args.invite): raise RuntimeError('Invalid application ID')
        bits=mask(['MANAGE_ROLES'])|mask(everyone)
        for row in rows:bits|=mask(row['permissions'])
        print(f'https://discord.com/oauth2/authorize?client_id={args.invite}&scope=bot&permissions={bits}');return
    if not(args.check or args.apply):
        for i,r in enumerate(rows,1):print(f"{i:02} {r['name']:<32} {r['color'] or 'default':<8} {'hoist' if r['hoist'] else '-':<5} {','.join(r['permissions']) or '-'}")
        print(f'{len(rows)} roles; offline plan.');return
    if not args.guild:args.guild=input('Discord server ID: ').strip()
    if not re.fullmatch(r'\d{17,22}',args.guild):raise RuntimeError('Invalid guild ID')
    if args.guild=='1579192544305221632':raise RuntimeError('Development builder must not target the existing production guild.')
    token=os.getenv('DISCORD_BOT_TOKEN','').strip() or getpass.getpass('Discord bot token (hidden): ').strip()
    if not token:raise RuntimeError('Missing token')
    run(args,token,rows,everyone)
if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,KeyError) as exc:print('ERROR:',exc,file=sys.stderr);sys.exit(1)
