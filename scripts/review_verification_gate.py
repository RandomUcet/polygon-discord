"""Read-only production verification readiness; no gateway, writes, or message reads."""
import argparse,asyncio,getpass,json,os
from pathlib import Path
import discord
from core import GUILD,State,load_install
from topology_migration import KEEP,_norm_overwrites,effective_bits,_fetch_onboarding_safe,_plan_onboarding
from verification_service import member_coverage,bot_grant_findings,observed_grant_policy

def review(gid,owner,rm,cm,sm,roles,channels,onboarding):
    targets={k:cm.get(k) for k in sorted(KEEP)}
    targets['panel']=sm.get('panel')
    blockers=[];rows=[]
    community=rm.get('Community')
    if community not in roles or gid not in roles:raise ValueError('Chybí Community nebo @everyone.')
    if any(v is None or v not in channels for v in targets.values()) or len(set(targets.values()))!=len(targets):
        raise ValueError('Neúplná nebo duplicitní mapa veřejných kanálů.')
    if any(ch.guild.id!=gid or ch.id!=cid or getattr(ch,'_overwrites',None) is None for cid,ch in channels.items()):
        raise ValueError('Neúplná inventura kanálů.')
    def visible(ch,ids):return discord.Permissions(effective_bits(gid,ids,roles,_norm_overwrites(ch))).view_channel
    for key,cid in targets.items():
        ch=channels[cid]
        before,after=visible(ch,set()),visible(ch,{community})
        expected=(True,False) if key=='welcome' else (True,True) if key in ('rules','panel') else (False,False) if key=='labaccess' else (False,True)
        rows.append({'key':key,'channel':ch.name,'current':[before,after],'expected':list(expected)})
        if (before,after)!=expected:blockers.append(key+': viditelnost neodpovídá bráně.')
    outside=[]
    for cid,ch in channels.items():
        if cid not in targets.values() and str(ch.type)!='category' and (visible(ch,set()) or visible(ch,{community})):
            outside.append({'channel':ch.name,'new_member':visible(ch,set()),'community':visible(ch,{community})})
    if outside:blockers.append('Další kanály jsou dostupné mimo veřejnou mapu; vyžadují revizi, nikoli automatické změny.')
    try:observed_grant_policy(gid,owner,rm,cm,sm,roles,channels)
    except ValueError as exc:blockers.append(str(exc))
    ob=_plan_onboarding(onboarding,rm,cm,sm)
    if not ob['available']:blockers.append('Nativní onboarding nelze ověřit.')
    elif ob['protected_role_bypasses'] or ob['community_bypass_detected']:blockers.append('Nativní onboarding umožňuje přidělit chráněnou roli.')
    return {'channels':rows,'outside_visible':outside,'onboarding_available':ob['available'],'onboarding_enabled':ob['enabled'],'blockers':blockers}

async def run(a,token):
    rm,cm=load_install(a.installer,GUILD)
    sm=State(a.data/'state.json',GUILD).data['objects']
    async with discord.Client(intents=discord.Intents.none()) as client:
        await asyncio.wait_for(client.login(token),90)
        g=await asyncio.wait_for(client.fetch_guild(GUILD),90)
        if g.id!=GUILD or g.owner_id!=a.owner_id or not client.user.bot:raise ValueError('Identita serveru nesouhlasí.')
        rr=await asyncio.wait_for(g.fetch_roles(),90)
        cc=await asyncio.wait_for(g.fetch_channels(),90)
        roles={r.id:r for r in rr};channels={c.id:c for c in cc}
        if len(roles)!=len(rr) or len(channels)!=len(cc):raise ValueError('Duplicitní inventura.')
        ob=await _fetch_onboarding_safe(g,timeout=90)
        result=review(g.id,g.owner_id,rm,cm,sm,roles,channels,ob)
        me=await asyncio.wait_for(g.fetch_member(client.user.id),90)
        result['blockers'].extend(bot_grant_findings(g.id,rm,roles,me,client.user.id))
        counts=await member_coverage(g,roles,rm)
        result['membership']=counts
        if counts['unverified'] or counts['pending']:result['blockers'].append('Stávající členství vyžaduje ruční revizi.')
        return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--installer',type=Path,required=True)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    a=p.parse_args()
    result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    print('Pouze čtení; žádné změny Discordu nebo databází. Nejde o schválení aktivace.')
if __name__=='__main__':main()
