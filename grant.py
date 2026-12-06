"""Optional one-time scoped publishing access, using original installer bot locally."""
import getpass,json,time,urllib.request,urllib.error,datetime,os
from pathlib import Path
from core import load_install,PUBLISH
API='https://discord.com/api/v10'
ALLOW=(1<<10)|(1<<11)|(1<<14)|(1<<16)

def request(token,method,path,body=None):
    for attempt in range(5):
        data=json.dumps(body).encode() if body is not None else None
        req=urllib.request.Request(API+path,data=data,method=method,headers={'Authorization':'Bot '+token,'Content-Type':'application/json','User-Agent':'PolygonBotSetup/1.0'})
        try:
            with urllib.request.urlopen(req,timeout=30) as r:
                raw=r.read();return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code==429:
                time.sleep(float(json.loads(e.read()).get('retry_after',1)));continue
            raise RuntimeError(f'Discord HTTP {e.code} / {method} {path}') from None
    raise RuntimeError('Discord rate limit; zkus znovu')

def plan_overwrite(existing):
    allow=int(existing.get('allow',0));deny=int(existing.get('deny',0))
    return {'type':1,'allow':str(allow|ALLOW),'deny':str(deny&~ALLOW)}

def grant(guild,installer,newtoken,storage):
    _,channels=load_install(installer,guild)
    oldtoken=getpass.getpass('Původní instalační bot token (hidden): ').strip()
    if not oldtoken:raise RuntimeError('Chybí instalační token')
    me=request(newtoken,'GET','/users/@me');old=request(oldtoken,'GET','/users/@me')
    if not me.get('bot') or not old.get('bot') or me['id']==old['id']:raise RuntimeError('Použij dva různé boty.')
    base=f'/guilds/{guild}'
    g=request(oldtoken,'GET',base);request(oldtoken,'GET',base+'/members/'+me['id'])
    member=request(oldtoken,'GET',base+'/members/'+old['id']);roles=request(oldtoken,'GET',base+'/roles')
    if not any(int(r['permissions'])&8 for r in roles if r['id']==str(guild) or r['id'] in member['roles']):raise RuntimeError('Původní instalační bot musí mít dočasně Administrator.')
    plan=[]
    for k in PUBLISH:
        c=request(oldtoken,'GET',f'/channels/{channels[k]}')
        if c.get('guild_id')!=str(guild) or c['type']!=0:raise RuntimeError('Chybný cílový kanál '+k)
        oldow=next((o for o in c['permission_overwrites'] if o['id']==me['id']),None)
        if oldow and oldow['type']!=1:raise RuntimeError('Kolize ACL')
        newow=plan_overwrite(oldow or {})
        if oldow and all(str(oldow[k])==str(newow[k]) for k in ('type','allow','deny')):continue
        plan.append((c['id'],oldow,newow))
    print(f'{g["name"]}: {len(plan)} lokálních ACL pro publikačního bota {me["username"]}.')
    if not plan:return
    if input('Potvrď ID serveru pro nastavení redakčního přístupu: ').strip()!=str(guild):raise RuntimeError('Zrušeno')
    storage.mkdir(parents=True,exist_ok=True)
    path=storage/('publishing-backup-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:json.dump({'guild':guild,'bot_id':me['id'],'changes':plan},f,indent=2)
    for cid,_,new in plan:
        request(oldtoken,'PUT',f'/channels/{cid}/permissions/{me["id"]}',new)
        c=request(oldtoken,'GET',f'/channels/{cid}');actual=next(o for o in c['permission_overwrites'] if o['id']==me['id'])
        if any(str(actual[k])!=str(new[k]) for k in ('type','allow','deny')):raise RuntimeError('Ověření ACL selhalo')
    print('VERIFIED: redakční přístup. Záloha:',path)
