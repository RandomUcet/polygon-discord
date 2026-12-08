"""Private, actionable learning portfolio; no roles or public awards."""
import io
import discord
from design import TEAL,validate_embed
from challenges import PATHS
from learning_journey import snapshot,set_focus,report

def register(group,store,embed,respond,read,participate,open_paths,open_drills,open_detail):
    none=discord.AllowedMentions.none()
    def render(uid):
        d=snapshot(store,uid)
        e=embed('Můj studijní přehled','Soukromé výsledky a další krok ve vzdělávání.',TEAL,'LEARNING / PORTFOLIO')
        e.add_field(name='Výzvy',value=f"{d['accepted']} uznáno · {d['pending']} čeká",inline=True)
        e.add_field(name='Trénink',value=f"{d['quiz_passed']}/4 znalostních tras · {d['drills_passed']}/8 typů úloh",inline=True)
        for p in d['paths']:
            q='—' if p['quiz_best'] is None else f"{p['quiz_best']}/{p['quiz_total']}"
            value=f"Výzvy {p['solved']}/{p['total']} · znalosti {q} · trénink {p['drills_done']}/{p['drills_total']}"
            if p['next']:value+='\nDalší: '+discord.utils.escape_markdown(p['next']['title'][:100])
            e.add_field(name=('★ ' if d['focus']==p['key'] else '')+p['title'],value=value,inline=False)
        if d['milestones']:e.add_field(name='Dosažené milníky',value='\n'.join(name for _,name in d['milestones']),inline=False)
        v=discord.ui.View(timeout=300)
        focus=discord.ui.Select(placeholder='Vyber oblast, na kterou se chceš zaměřit',options=[
            discord.SelectOption(label=label[0],value=k,default=d['focus']==k) for k,label in PATHS.items()]+[
            discord.SelectOption(label='Bez preferované oblasti',value='none',default=d['focus'] is None)])
        async def change(i):
            if i.user.id!=uid or not participate(i):return await respond(i,'Volba není dostupná.')
            set_focus(store,uid,None if focus.values[0]=='none' else focus.values[0])
            updated,view=render(uid)
            await i.response.edit_message(embed=updated,view=view,allowed_mentions=none)
        focus.callback=change;v.add_item(focus)
        candidates=[p for p in d['paths'] if p['next']]
        candidates.sort(key=lambda p:p['key']!=d['focus'])
        if candidates:
            nxt=discord.ui.Button(label='Pokračovat další výzvou',style=discord.ButtonStyle.primary,row=1)
            async def next_challenge(i):
                if i.user.id!=uid or not read(i):return await respond(i,'Výzva není dostupná.')
                fresh=snapshot(store,uid)
                paths=[p for p in fresh['paths'] if p['next']]
                paths.sort(key=lambda p:p['key']!=fresh['focus'])
                if not paths:return await respond(i,'Další výzva zatím není dostupná.')
                await open_detail(i,paths[0]['next']['id'])
            nxt.callback=next_challenge;v.add_item(nxt)
        for label,action in (('Studijní trasy',open_paths),('Praktický trénink',open_drills)):
            b=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary,row=1)
            async def open_action(i,fn=action):
                if i.user.id!=uid or not read(i):return await respond(i,'Přehled není dostupný.')
                await fn(i)
            b.callback=open_action;v.add_item(b)
        export=discord.ui.Button(label='Stáhnout můj přehled',style=discord.ButtonStyle.secondary,row=2)
        async def download(i):
            if i.user.id!=uid or not read(i):return await respond(i,'Přehled není dostupný.')
            payload=report(snapshot(store,uid)).encode('utf-8')
            await i.response.send_message(file=discord.File(io.BytesIO(payload),filename='polygon-learning.txt'),ephemeral=True,allowed_mentions=none)
        export.callback=download;v.add_item(export)
        return validate_embed(e),v
    @group.command(name='pokrok',description='Osobní studijní přehled, milníky a další kroky')
    async def open_portfolio(i:discord.Interaction):
        if not read(i):return await respond(i,'Přehled není dostupný.')
        e,v=render(i.user.id)
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)
    return open_portfolio
