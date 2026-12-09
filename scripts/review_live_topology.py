"""Read-only live topology review, including objects outside the compact installer map."""
import argparse,asyncio,getpass,json,os
from pathlib import Path
import discord
from core import GUILD,load_install
from scripts.prune_inventory import holders
from topology_migration import _norm_overwrites

def summarize(roles,channels,role_map,channel_map,counts,complete):
    role_keys={v:k for k,v in role_map.items()}
    channel_keys={v:k for k,v in channel_map.items()}
    acl={}
    channel_rows=[]
    for c in sorted(channels,key=lambda c:(c.position,c.id)):
        overwrites=_norm_overwrites(c)
        for ow in overwrites:
            if ow['type']=='role':
                acl.setdefault(ow['id'],[]).append({'channel':c.id,'allow':ow['allow'],'deny':ow['deny']})
        channel_rows.append({'id':c.id,'name':c.name,'key':channel_keys.get(c.id),
            'category':getattr(c,'category_id',None),'type':str(c.type),'position':c.position,
            'role_overwrites':sum(o['type']=='role' for o in overwrites),
            'member_overwrites':sum(o['type']!='role' for o in overwrites)})
    role_rows=[]
    for r in sorted(roles,key=lambda r:(r.position,-r.id),reverse=True):
        role_rows.append({'id':r.id,'name':r.name,'key':role_keys.get(r.id),'position':r.position,
            'managed':r.managed,'hoist':r.hoist,'color':str(r.colour),
            'permissions':[k for k,v in r.permissions if v],'permission_mask':r.permissions.value,
            'holders':counts.get(r.id,0) if complete else None,'acl':acl.get(r.id,[])})
    return {'roles':role_rows,'channels':channel_rows,'membership_complete':complete,
        'unmapped_roles':sum(r['key'] is None for r in role_rows),
        'unmapped_channels':sum(c['key'] is None for c in channel_rows)}

async def run(a,token):
    rm,cm=load_install(a.installer,GUILD)
    async with discord.Client(intents=discord.Intents.none()) as client:
        await asyncio.wait_for(client.login(token),90)
        g=await asyncio.wait_for(client.fetch_guild(GUILD),90)
        if g.id!=GUILD or g.owner_id!=a.owner_id or not client.user.bot:
            raise ValueError('Nesouhlasí identita serveru.')
        roles=await asyncio.wait_for(g.fetch_roles(),90)
        channels=await asyncio.wait_for(g.fetch_channels(),90)
        membership=await holders(g,{r.id:r for r in roles})
        return {'guild':g.id,'read_only':True,'members_scanned':membership['scanned'],
                **summarize(roles,channels,rm,cm,membership['counts'],membership['complete'])}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--installer',type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    if a.out.exists():p.error('Zvol nový soubor reportu.')
    result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    fd=os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump(result,out,ensure_ascii=False,indent=2)
    print('Kategorie a kanály:')
    for c in result['channels']:
        if c['type']=='category':
            print(c['name'])
            for child in result['channels']:
                if child['category']==c['id']:print('  '+child['name'])
    print('Bez kategorie:')
    for c in result['channels']:
        if c['type']!='category' and c['category'] is None:print('  '+c['name'])
    print('Role (shora dolů):')
    for r in result['roles']:
        print(f"{r['name']} | členů={r['holders']} | ACL={len(r['acl'])} | globální maska={r['permission_mask']} | mapa={r['key']} | managed={r['managed']}")
    print('Úplné členství: '+str(result['membership_complete']))
    print('Report: '+str(a.out))

if __name__=='__main__':main()
