#!/usr/bin/env python3
"""CYLAB / in-place server redesign. Run beside the original install.py and state/."""
import argparse, datetime, getpass, json, os, re, sys
from pathlib import Path
from builder import api, key, actual, desired, load_manifest, display_name
from permissions import BITS, mask
from config import CATEGORIES, SEEDS
ROOT=Path(__file__).resolve().parent
BITS.update(CREATE_PRIVATE_THREADS=36,USE_EMBEDDED_ACTIVITIES=39,SEND_VOICE_MESSAGES=46,SEND_POLLS=49,USE_EXTERNAL_APPS=50,PIN_MESSAGES=51,BYPASS_SLOWMODE=52,MENTION_EVERYONE=17,SEND_TTS_MESSAGES=12)
# Keep all IDs, role names and channel types. No deletion, no new channels, no new roles.
CAT=[('info','01 ━ CYLAB'),('commons','02 ━ KOMUNITA'),('knowledge','03 ━ ZNALOSTI'),('lab','04 ━ LABORATOŘ'),('network','05 ━ PŘÍLEŽITOSTI'),('feedback','06 ━ COMMUNITY DESK'),('staff','90 ━ PROVOZ'),('internal','91 ━ PROJEKTY')]
# Ordered keys within each category. Reuse channel IDs, no loss of history.
ORDER={ 'info':['welcome','rules','news','directory'], 'commons':['general','discussion','intro','show','off','lobby','after'], 'knowledge':['help','archive','brief','security','talks'], 'lab':['projects','development','challenges','journal','labaccess','workroom'], 'network':['schools','opportunities','events','cct'], 'feedback':['suggestions','support'], 'staff':['staff-chat','modlog','discordupdates','editorial','staffvoice'], 'internal':['internal-chat','cylab','cyris','excon','beta'] }
NAMES=dict(welcome='vítej',rules='pravidla',news='oznámení',directory='rozcestník',general='komunita',discussion='technologie',intro='představení',show='co-tvoříme',off='mimo-téma',lobby='Atrium',after='After Hours',help='poradna',archive='znalostní-báze',brief='cylab-brief',security='security-radar',talks='Workshop',projects='projekty',development='vývoj',challenges='výzvy-a-ctf',journal='lab-journal',labaccess='open-lab',workroom='Project Room',schools='školy-a-spolupráce',opportunities='příležitosti',events='kalendář-akcí',cct='czechcybertron',suggestions='nápady-a-feedback',support='kontakt-a-bezpečnost',**{'staff-chat':'koordinace','modlog':'moderace-log','discordupdates':'discord-updates','editorial':'redakce','staffvoice':'Operations','internal-chat':'cylab-team','cylab':'cylab','cyris':'cyris','excon':'czechcybertron-excon','beta':'beta-testing'})
CHANNELS={c['key']:c for _,_,_,cs in CATEGORIES for c in cs}
READ=set(['VIEW_CHANNEL','READ_MESSAGE_HISTORY'])
WRITE=set(['SEND_MESSAGES','SEND_MESSAGES_IN_THREADS','CREATE_PUBLIC_THREADS','ATTACH_FILES','EMBED_LINKS','SEND_POLLS','ADD_REACTIONS','USE_APPLICATION_COMMANDS','USE_EXTERNAL_EMOJIS','USE_EXTERNAL_STICKERS'])
VOICE=set(['CONNECT','SPEAK','STREAM','USE_VAD','USE_EMBEDDED_ACTIVITIES'])
BLOCK=WRITE|{'CREATE_PRIVATE_THREADS','SEND_VOICE_MESSAGES','SEND_TTS_MESSAGES','USE_EXTERNAL_APPS','MENTION_EVERYONE'}
MOD={'MANAGE_MESSAGES','MANAGE_THREADS','PIN_MESSAGES','BYPASS_SLOWMODE'}
ADMIN='Administrator'; CM='Community Manager'; MODERATOR='Moderator'
STAFF={ADMIN,CM,MODERATOR,'Community Staff'}
CORE={ADMIN,'Core Team','Directorate','ACL · Internal'}
PRIVATE={ 'staff-chat':STAFF, 'modlog':{ADMIN,MODERATOR}, 'discordupdates':{ADMIN,CM}, 'editorial':{ADMIN,CM,'Media & Design','Education Team','Events Team','ACL · Editorial'}, 'staffvoice':STAFF, 'internal-chat':CORE, 'cylab':{ADMIN,'Infrastructure','ACL · CYLAB'}, 'cyris':{ADMIN,'Engineering','ACL · CYRIS'}, 'excon':{ADMIN,'Events Team','ACL · EXCON'}, 'beta':{ADMIN,'ACL · Beta Testing'} }
PUBLISH={ 'welcome':{ADMIN,CM}, 'rules':{ADMIN,CM}, 'news':{ADMIN,CM,'Media & Design','ACL · Editorial'}, 'directory':{ADMIN,CM,'ACL · Editorial'}, 'brief':{ADMIN,CM,'Media & Design','ACL · Editorial'}, 'security':{ADMIN,CM,'Research','ACL · Editorial'}, 'journal':{ADMIN,CM,'Infrastructure','Engineering','ACL · Editorial'}, 'labaccess':{ADMIN,CM,'Infrastructure','ACL · Editorial'}, 'events':{ADMIN,CM,'Events Team','ACL · Editorial'}, 'support':{ADMIN,CM,MODERATOR} }
LOCAL_MOD={ 'help':{'Education Team'},'archive':{'Education Team','ACL · Editorial'},'projects':{'Engineering'},'challenges':{'Education Team','Events Team'},'opportunities':{'Partnerships'},'schools':{'Partnerships'},'suggestions':{CM,'Community Staff'} }
# Only appointed roles obtain scoped powers; self-selected roles always remain zero-bit.
BASELINE=READ|WRITE|VOICE|{'CHANGE_NICKNAME'}
COLORS={'Founder':'#E6C57C','Directorate':'#E29A85','Administrator':'#E18484','Community Manager':'#DAB17B','Moderator':'#81B9B0','Core Team':'#D6C08A','Community Staff':'#81B9B0','Polygon Fellow':'#C2AFE8','Honorary Member':'#D9C6A0','Mentor':'#9ACDB3','Contributor':'#92B6DA'}
def role_targets():
    rows,_=load_manifest(2)
    for r in rows:
        n=r['name']; r['color']=COLORS.get(n,r['color'])
        if n in (ADMIN,MODERATOR):r['permissions']=sorted(set(r['permissions'])|MOD)
        if n==CM:r['permissions']=sorted(set(r['permissions'])|{'CREATE_EVENTS','MANAGE_EVENTS'})
        if n=='Events Team':r['permissions']=['CREATE_EVENTS']
        if n=='Media & Design':r['permissions']=[] # content rights, not server-wide expression management
        if n in ('Administrator','Moderator','Community Manager'):r['hoist']=True
        if n in ('Mentor','Contributor','Community Staff'):r['hoist']=False
        if r['assignment'] in ('self','never') and r['permissions']:raise RuntimeError('Unsafe role: '+n)
    return rows

def overwrites(k,gid,roles):
    grants={}; denies={}
    def add(n,a=(),d=()):
        grants.setdefault(n,set()).update(a); denies.setdefault(n,set()).update(d)
    # Category visibility is the union of its explicitly authorized children.
    if k in ('staff','internal'):
        add('@everyone',d=READ|BLOCK|VOICE)
        for n in set().union(*(PRIVATE[x] for x in ORDER[k])):add(n,READ)
    elif k=='legacy':
        add('@everyone',d=READ|BLOCK|VOICE)
        for n in (ADMIN,'ACL · Internal'):add(n,READ|WRITE|VOICE)
    elif k in PRIVATE:
        add('@everyone',d=READ|BLOCK|VOICE)
        for n in PRIVATE[k]:
            add(n,READ|WRITE|VOICE if k=='staffvoice' else READ|WRITE)
        if k in ('modlog','discordupdates'):
            # Logs stay append-only for humans; staff may read, but not post or start threads.
            for n in PRIVATE[k]:grants[n]=READ.copy()
            add('@everyone',d=MOD|{'MANAGE_WEBHOOKS'})
    elif k in PUBLISH:
        add('@everyone',READ,d=BLOCK)
        for n in PUBLISH[k]:add(n,{'SEND_MESSAGES','ATTACH_FILES','EMBED_LINKS','PIN_MESSAGES'})
        if k in ('news','brief','security','journal','labaccess','events'):add('@everyone',{'ADD_REACTIONS'},d=())
    elif k in CHANNELS:
        add('@everyone',READ| (VOICE|{'SEND_MESSAGES','ADD_REACTIONS','ATTACH_FILES','EMBED_LINKS'} if CHANNELS[k]['type']==2 else WRITE))
        if k in LOCAL_MOD:
            for n in LOCAL_MOD[k]:add(n,MOD)
    else: # public category; each child has explicit policy
        add('@everyone',READ|WRITE|VOICE)
    out=[]
    for n in sorted(grants.keys()|denies.keys()):
        a=grants.get(n,set());d=denies.get(n,set())-a
        out.append(dict(id=gid if n=='@everyone' else roles[n],type=0,allow=str(mask(a)),deny=str(mask(d))))
    return out

def norm(items):return sorted((str(i['id']),int(i['type']),int(i['allow']),int(i['deny'])) for i in items)
def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True); os.chmod(path.parent,0o700)
    tmp=path.with_suffix('.tmp');fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')
    tmp.replace(path)

def effective(gid,role_ids,base,ows):
    p=base; allw={str(o['id']):o for o in ows}
    if gid in allw:
        o=allw[gid];p=(p&~int(o['deny']))|int(o['allow'])
    a=d=0
    for rid in role_ids:
        if rid in allw:a|=int(allw[rid]['allow']);d|=int(allw[rid]['deny'])
    return (p&~d)|a

def plan(call,gid,storage=ROOT):
    base='/guilds/'+gid
    guild=call('GET',base); me=call('GET','/users/@me'); member=call('GET',base+'/members/'+me['id']); current=call('GET',base+'/roles'); channels=call('GET',base+'/channels')
    rp=storage/'state'/f'{gid}.json';sp=storage/'state'/f'{gid}-server.json'
    if not rp.exists() or not sp.exists():raise RuntimeError('Chybí původní state/. Ulož upgrade.py do původní instalační složky, ne do nové.')
    roles=json.loads(rp.read_text());state=json.loads(sp.read_text()); ids=state['channels']; rows=role_targets(); byrole={x['id']:x for x in current}; bychan={x['id']:x for x in channels}
    assigned=[r for r in current if r['id'] in member['roles'] or r['id']==gid]
    if not any(int(r['permissions'])&mask(['ADMINISTRATOR']) for r in assigned):raise RuntimeError('Instalační bot potřebuje dočasně Administrator.')
    highest=max(assigned,key=key)
    if set(roles)!=set(r['name'] for r in rows) or len(set(roles.values()))!=len(rows):raise RuntimeError('Neúplná nebo neznámá mapa rolí. Zastavuji bez změn.')
    for n,rid in roles.items():
        r=byrole.get(rid)
        if not r or r['name'] not in (n,display_name(n)) or r.get('managed') or key(r)>=key(highest):raise RuntimeError('Role chybí, je přejmenovaná, spravovaná aplikací nebo příliš vysoko: '+n)
    needed=set(ORDER)|set(CHANNELS)
    if not needed<=ids.keys() or len(set(ids.values()))!=len(ids):raise RuntimeError('Původní instalace není kompletní nebo mapa kanálů není jednoznačná.')
    # Extra unknown permissions are not silently erased. Known-role overwrites are reconciled after confirmation.
    valid_ids=set(roles.values())|{gid}; edits=[]
    def prepare(k,name,kind,position,parent=None):
        cid=ids[k];old=bychan.get(cid)
        if not old or old['type']!=kind:raise RuntimeError('Chybí kanál / nesouhlasí typ: '+k)
        if any(int(o['type'])!=0 or str(o['id']) not in valid_ids for o in old.get('permission_overwrites',[])):
            raise RuntimeError('Vlastní ACL (člen/bot/cizí role) vyžaduje ruční kontrolu: '+old['name'])
        patch={'name':name,'permission_overwrites':overwrites(k,gid,roles)}
        if parent:patch['parent_id']=parent
        if kind in (0,15):
            patch['topic']=CHANNELS[k]['topic'];patch['rate_limit_per_user']=2 if k in ('general','off','discussion') else 0
        if kind==15:patch.update(default_forum_layout=1,default_sort_order=0)
        if kind==2:patch['user_limit']=0
        changes={a:v for a,v in patch.items() if (norm(old.get(a,[]))!=norm(v) if a=='permission_overwrites' else old.get(a)!=v)}
        edits.append((k,cid,patch,changes,position))
    for i,(k,n) in enumerate(CAT):
        prepare(k,n,4,i)
        for j,c in enumerate(ORDER[k]):prepare(c,NAMES[c],CHANNELS[c]['type'],j,ids[k])
    if 'legacy' in ids:prepare('legacy','99 ━ ARCHIV',4,len(CAT))
    return guild,me,rows,roles,state,current,channels,edits

def run(call,gid,apply=False,storage=ROOT,confirm=True):
    guild,me,rows,roles,state,current,channels,edits=plan(call,gid,storage);base='/guilds/'+gid;byrole={r['id']:r for r in current}
    role_edits=[]
    for r in rows:
        target=desired(r);old=actual(byrole[roles[r['name']]])
        changes={k:v for k,v in target.items() if old[k]!=v}
        if changes:role_edits.append((roles[r['name']],r['name'],changes))
    everyone=str(mask(BASELINE));print(f"TARGET: {guild['name']} ({gid}) — {len(rows)} roles, {len(edits)} channels/categories")
    print('Role changes:',len(role_edits),'| Channel changes:',sum(bool(e[3]) for e in edits),'| @everyone:',byrole[gid]['permissions']!=everyone)
    for _,n,p in role_edits:print('ROLE',n,', '.join(p))
    for k,_,target,p,_ in edits:
        if p:print('CHANNEL',k,'→',target['name'],', '.join(p))
    if not apply:print('CHECK ONLY — no changes.');return
    if confirm and input('Type server ID to apply redesign: ').strip()!=gid:raise RuntimeError('Confirmation mismatch; no changes.')
    backup=storage/'backups'/f'{gid}-redesign-{datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")}.json'
    save(backup,{'guild':guild,'roles':current,'channels':channels}); print('Backup:',backup,flush=True)
    # Apply restrictions first on sensitive channels, then role permission changes, then public channels.
    for k,cid,_,p,_ in edits:
        if p and (k in PRIVATE or k in ('staff','internal','legacy') or k in PUBLISH):call('PATCH','/channels/'+cid,p);print('ACL',k,flush=True)
    for rid,n,p in role_edits:call('PATCH',base+'/roles/'+rid,p);print('SYNC ROLE',n,flush=True)
    if byrole[gid]['permissions']!=everyone:call('PATCH',base+'/roles/'+gid,{'permissions':everyone})
    for k,cid,_,p,_ in edits:
        if p and not (k in PRIVATE or k in ('staff','internal','legacy') or k in PUBLISH):call('PATCH','/channels/'+cid,p);print('SYNC CHANNEL',k,flush=True)
    call('PATCH',base+'/channels',[{'id':cid,'position':pos} for _,cid,_,_,pos in edits])
    updated,skipped=refresh_foundation(call,me,state)
    # Verify actual persisted role and ACL data before reporting success.
    rr={r['id']:r for r in call('GET',base+'/roles')};cc={c['id']:c for c in call('GET',base+'/channels')};errors=[]
    for r in rows:
        if actual(rr[roles[r['name']]])!=desired(r):errors.append('role '+r['name'])
    if rr[gid]['permissions']!=everyone:errors.append('@everyone')
    for k,cid,t,_,_ in edits:
        x=cc[cid]
        if any(norm(x.get(a,[]))!=norm(v) if a=='permission_overwrites' else x.get(a)!=v for a,v in t.items()):errors.append('channel '+k)
    if errors:raise RuntimeError('Read-back verification failed: '+', '.join(errors))
    save(storage/'state'/f'{gid}-redesign-verified.json',{'roles':len(rows),'channels_and_categories':len(edits),'backup':str(backup),'foundation_updated':updated,'foundation_skipped':skipped,'verified':['role properties','everyone','channel names','ACL','parent','topics','forum layout'],'not_verified':['client sidebar order','actual user memberships','live non-staff accounts']})
    print('VERIFIED: roles, permissions, names, ACL and forum layout. Existing IDs and messages preserved. Review with non-staff account.')

def refresh_foundation(call,me,state):
    """Edit only original installer-authored messages; never create or delete posts."""
    ids=state['channels']; updated=0; skipped=[]
    labels={'welcome':('CYLAB / START','Technologie patří všem.'),'rules':('CYLAB / COMMUNITY STANDARD','Pravidla komunity'),'directory':('CYLAB / DIRECTORY','Kam se vydat dál?'),'news':('CYLAB / BULLETIN','Oznámení'),'brief':('CYLAB / BRIEF','Technologie v souvislostech'),'security':('CYLAB / RADAR','Bezpečnostní přehled'),'journal':('CYLAB / LAB JOURNAL','Z laboratoře'),'labaccess':('CYLAB / OPEN LAB','Přístup do laboratoře'),'events':('CYLAB / EVENTS','Kalendář komunity'),'support':('CYLAB / COMMUNITY DESK','Potřebuješ pomoc?'),'intro':('CYLAB / COMMUNITY','Představ se'),'show':('CYLAB / SHOWCASE','Co právě tvoříš?')}
    for k,mid in state.get('messages',{}).items():
        if k not in labels or k not in SEEDS:continue
        path='/channels/'+ids[k]+'/messages/'+mid
        try:old=call('GET',path)
        except RuntimeError as e:
            if 'HTTP 404' in str(e):skipped.append(k);continue
            raise
        if not isinstance(old,dict) or old.get('author',{}).get('id')!=me['id'] or not any(e.get('footer',{}).get('text') in ('CYLAB / FOUNDATION / '+k.upper(),labels[k][0],'POLYGON / FOUNDATION / '+k.upper(),labels[k][0].replace('CYLAB','POLYGON',1)) for e in old.get('embeds',[])):
            skipped.append(k);continue
        footer,title=labels[k];text=re.sub(r'\{([a-z-]+)\}',lambda m:ids[m.group(1)],SEEDS[k][1])
        if k=='welcome':text='Otevřená česko-slovenská technologická komunita. Bezplatné znalosti, skutečné projekty a prostor zkoušet nové věci.\n\n**01 / ZORIENTUJ SE**\nPřečti si <#{rules}> a prohlédni <#{directory}>.\n\n**02 / NASTAV SI CYLAB**\nV Kanály a role vyber témata a upozornění.\n\n**03 / ZAPOJ SE**\nPřijď do <#{general}>, zeptej se v <#{help}> nebo ukaž, co tvoříš v <#{show}>.\n\n*Nemusíš být expert. Zvědavost stačí.*';text=re.sub(r'\{([a-z-]+)\}',lambda m:ids[m.group(1)],text)
        color=0xE6C57C if k in ('welcome','rules','directory','news') else 0x81B9B0 if k in ('journal','labaccess') else 0xE18484 if k=='security' else 0x92B6DA
        embed={'title':title,'description':text,'color':color,'footer':{'text':footer}}
        previous=old.get('embeds',[{}])[0]
        if any(previous.get(a)!=v for a,v in embed.items()):call('PATCH',path,{'embeds':[embed],'allowed_mentions':{'parse':[]}});updated+=1
    print('Foundation embeds updated:',updated,'| skipped:',', '.join(skipped) or 'none',flush=True)
    return updated,skipped

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--guild',default=os.getenv('DISCORD_GUILD_ID'));p.add_argument('--check',action='store_true');a=p.parse_args();gid=a.guild or input('Discord server ID: ').strip()
    if not re.fullmatch(r'\d{17,22}',gid):raise RuntimeError('Invalid server ID')
    token=os.getenv('DISCORD_BOT_TOKEN','').strip() or getpass.getpass('Bot token (hidden): ').strip()
    if not token:raise RuntimeError('Missing token')
    run(lambda m,p,b=None:api(token,m,p,b),gid,not a.check)
if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,KeyError) as e:print('UPGRADE FAILED:',e,file=sys.stderr);sys.exit(1)
