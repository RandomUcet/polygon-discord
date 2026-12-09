"""Apply the actual CYLAB channel layout in place, retaining every ID and ACL."""
import argparse,asyncio,getpass,json,os,sys
from pathlib import Path
import discord
from core import GUILD,load_install
from recovery import read_json
from runtime_lock import exclusive_runtime
from topology_migration import _norm_overwrites,_write_private
from scripts.prune_empty_channels import bounded,WRITE

# Keep the server's original framed emoji language; replace old Polygon branding.
# Parent keys deliberately exclude private project and ticket moves.
CATEGORIES={
 'info':'━━・🧭 CYLAB・━━','commons':'━━・💬 KOMUNITA・━━',
 'knowledge':'━━・📚 VZDĚLÁVÁNÍ・━━','lab':'━━・🧪 PROJEKTY A AKCE・━━',
 'network':'━━・🌐 PŘÍLEŽITOSTI・━━','feedback':'━━・🛟 PODPORA・━━',
 'staff':'━━・⚙️ PROVOZ・━━','internal':'━━・🔒 INTERNÍ PROJEKTY・━━',
}
PUBLIC={
 'welcome':('「👋」začni-zde','info'),'rules':('「📜」pravidla','info'),
 'news':('「📢」oznámení','info'),'directory':('「🧭」rozcestník','info'),
 'general':('「💬」komunita','commons'),'help':('「🧩」poradna','commons'),
 'lobby':('「🎙」 Atrium','commons'),
 'archive':('「📚」znalostní-báze','knowledge'),'challenges':('「🚩」výzvy','knowledge'),
 'brief':('「📰」observatory','knowledge'),'security':('「📡」security-radar','knowledge'),
 'projects':('「🧪」projekty','lab'),'events':('「📅」akce','lab'),
 'opportunities':('「💼」příležitosti','network'),
 'panel':('「🎫」community-desk','feedback'),
}
PRIVATE_RENAMES={'internal-chat':'「🔒」interní-koordinace'}

def facts(c):
    return {'id':c.id,'name':c.name,'parent':getattr(c,'category_id',None),'acl':_norm_overwrites(c)}

def make_plan(cm,state,channels):
    mapped={**cm,'panel':state.get('panel')}
    rows=[]
    for key,name in CATEGORIES.items():
        c=channels.get(cm.get(key))
        if not isinstance(c,discord.CategoryChannel):raise ValueError('Chybí kategorie '+key)
        if c.name!=name:rows.append({'key':key,'before':facts(c),'after':{**facts(c),'name':name}})
    for key,(name,parent) in PUBLIC.items():
        c=channels.get(mapped.get(key));p=channels.get(cm.get(parent))
        if not isinstance(c,(discord.TextChannel,discord.VoiceChannel,discord.ForumChannel)) or not isinstance(p,discord.CategoryChannel):
            raise ValueError('Chybí kanál/kategorie '+key)
        if key=='panel' and c.category_id!=p.id:raise ValueError('Nečekané umístění panelu.')
        if c.category_id!=p.id and c.category_id not in {cm[k] for k in ('info','commons','knowledge','lab','network','feedback')}:
            raise ValueError('Přesun z neveřejné nebo neznámé kategorie: '+key)
        before=facts(c);after={**before,'name':name,'parent':p.id}
        if before!=after:rows.append({'key':key,'before':before,'after':after})
    for key,name in PRIVATE_RENAMES.items():
        c=channels.get(cm.get(key))
        if not isinstance(c,discord.TextChannel) or c.category_id!=cm.get('internal'):raise ValueError('Nečekaný interní kanál '+key)
        before=facts(c);after={**before,'name':name}
        if before!=after:rows.append({'key':key,'before':before,'after':after})
    if len({x['before']['id'] for x in rows})!=len(rows):raise ValueError('Kolize ID.')
    return rows

async def run(a,token):
    rm,cm=load_install(a.installer,GUILD)
    local=read_json(a.data/'state.json')
    if local['guild']!=GUILD:raise ValueError('Nesouhlasí runtime.')
    state={k:int(v) for k,v in local['objects'].items()}
    async with discord.Client(intents=discord.Intents.none()) as client:
        await bounded(client.login(token))
        guild=await bounded(client.fetch_guild(GUILD))
        if guild.id!=GUILD or guild.owner_id!=a.owner_id or not client.user.bot:raise ValueError('Nesouhlasí server/vlastník/bot.')
        channels={c.id:c for c in await bounded(guild.fetch_channels())}
        rows=make_plan(cm,state,channels)
        for row in rows:
            old,new=row['before'],row['after']
            move=' → '+channels[new['parent']].name if old['parent']!=new['parent'] else ''
            print(row['key']+': '+old['name']+' → '+new['name']+move,flush=True)
        if not rows:return {'status':'already_applied','changed':0}
        if input('Potvrď přesuny a názvy (napiš CYLAB): ').strip()!='CYLAB':return {'status':'cancelled'}
        journal={'guild':GUILD,'rows':rows,'steps':[]}
        _write_private(a.backup,journal,initial=True)
        for row in rows:
            old,new=row['before'],row['after'];cid=old['id']
            step={'key':row['key'],'id':cid,'status':'pending'}
            journal['steps'].append(step);_write_private(a.backup,journal)
            try:
                c=await bounded(guild.fetch_channel(cid))
                if facts(c)!=old:raise ValueError('Objekt se změnil od náhledu.')
                opts={}
                if old['name']!=new['name']:opts['name']=new['name']
                if old['parent']!=new['parent']:
                    parent=await bounded(guild.fetch_channel(new['parent']))
                    if not isinstance(parent,discord.CategoryChannel):raise ValueError('Cíl není kategorie.')
                    opts.update(category=parent,sync_permissions=False)
                await asyncio.wait_for(c.edit(**opts,reason='CYLAB: schválené uspořádání kanálů'),timeout=WRITE)
                actual=facts(await bounded(guild.fetch_channel(cid)))
                if actual!=new:raise ValueError('Nesouhlasí výsledek nebo ACL.')
                step['status']='verified';_write_private(a.backup,journal)
                print('Hotovo: '+row['key'],flush=True)
            except Exception as exc:
                step.update(status='uncertain',error_type=type(exc).__name__)
                _write_private(a.backup,journal)
                return {'status':'partial_failure','last_step':step,'backup':str(a.backup)}
        return {'status':'applied','changed':len(rows),'backup':str(a.backup)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('installer','data','backup'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    a=p.parse_args()
    if a.backup.exists():p.error('Zvol nový soubor zálohy.')
    with exclusive_runtime(a.data):
        result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
