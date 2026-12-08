"""Private reviewer workbench with oldest-first queue and actionable feedback."""
import discord
from design import TEAL,validate_embed
from challenges import LEVELS
from learning_review import queue,claim,release,active

def register(store,embed,respond,staff,safe,grade_modal):
    none=discord.AllowedMentions.none()
    MODES={'available':'Volná řešení','mine':'Moje rezervace','all':'Všechna čekající'}
    def render(uid,mode='available',page=1):
        rows,total=queue(store,uid,mode,page)
        e=embed('Hodnocení výzev',f'{MODES[mode]} · {total} řešení · nejstarší jako první',TEAL,'LEARNING / REVIEW')
        for r in rows:
            status='Volné' if not r['assigned'] else ('Moje rezervace' if r['assigned']==str(uid) else 'Převzato jiným hodnotitelem')
            e.add_field(name=f"#{r['id']} · {safe(r['title'],100)}",value=f"{LEVELS[r['level']]} · {status} · <t:{r['created']}:R>",inline=False)
        if not rows:e.description+='\nŽádná řešení v tomto filtru.'
        v=discord.ui.View(timeout=300)
        filt=discord.ui.Select(placeholder='Filtrovat frontu',options=[discord.SelectOption(label=label,value=k,default=k==mode) for k,label in MODES.items()])
        async def change(i):
            if i.user.id!=uid or not staff(i):return await respond(i,'Fronta není dostupná.')
            e2,v2=render(uid,filt.values[0],1)
            await i.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        filt.callback=change;v.add_item(filt)
        if rows:
            pick=discord.ui.Select(placeholder='Otevřít řešení',row=1,options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],value=str(r['id'])) for r in rows])
            async def opened(i):
                if i.user.id!=uid or not staff(i):return await respond(i,'Fronta není dostupná.')
                await open_review(i,int(pick.values[0]),mode,page)
            pick.callback=opened;v.add_item(pick)
        for label,target in (('Předchozí',page-1),('Další',page+1),('Obnovit',page)):
            if target<1 or target>100 or (label=='Další' and total<=page*10):continue
            b=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary,row=2)
            async def jump(i,p=target):
                if i.user.id!=uid or not staff(i):return await respond(i,'Fronta není dostupná.')
                e2,v2=render(uid,mode,p);await i.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
            b.callback=jump;v.add_item(b)
        return validate_embed(e),v
    async def open_review(i,aid,mode='available',page=1):
        if not staff(i):return await respond(i,'Hodnocení není dostupné.')
        uid=i.user.id
        try:a=store.attempt(aid);ch=store.get(a['challenge'])
        except ValueError:return await respond(i,'Řešení není dostupné.')
        if a['member']==str(uid) or a['status']!='pending':return await respond(i,'Toto řešení již nelze hodnotit.')
        lease=active(store.db,aid)
        e=embed(f"#{aid} · {safe(ch['title'],150)}",safe(a['answer'],1800),TEAL,'LEARNING / REVIEW')
        e.add_field(name='Zadání',value=safe(ch['task'],1000),inline=False)
        e.add_field(name='Hodnoticí kritéria',value=safe(ch['rubric'],1000),inline=False)
        e.add_field(name='Odevzdáno',value=f"<t:{a['created']}:R>",inline=True)
        e.add_field(name='Rezervace',value='Volné' if not lease else ('Tvoje' if lease['reviewer']==str(uid) else 'Jiný hodnotitel')+f" · do <t:{lease['expires']}:t>",inline=True)
        v=discord.ui.View(timeout=300)
        if not lease or lease['reviewer']==str(uid):
            if not lease:
                b=discord.ui.Button(label='Převzít k hodnocení',style=discord.ButtonStyle.primary)
                async def take(j):
                    if j.user.id!=uid or not staff(j):return await respond(j,'Hodnocení není dostupné.')
                    try:claim(store,aid,uid)
                    except ValueError as exc:return await respond(j,str(exc))
                    await open_review(j,aid,mode,page)
                b.callback=take;v.add_item(b)
            else:
                for label,accept,sty in (('Uznat řešení',True,discord.ButtonStyle.success),('Vrátit k dopracování',False,discord.ButtonStyle.danger)):
                    b=discord.ui.Button(label=label,style=sty)
                    async def grade(j,ok=accept):
                        if j.user.id!=uid or not staff(j):return await respond(j,'Hodnocení není dostupné.')
                        r=active(store.db,aid)
                        if not r or r['reviewer']!=str(uid):return await respond(j,'Rezervace vypršela. Převezmi řešení znovu.')
                        await j.response.send_modal(grade_modal(uid,aid,ok))
                    b.callback=grade;v.add_item(b)
                for label,renew in (('Prodloužit rezervaci',True),('Uvolnit řešení',False)):
                    b=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary,row=1)
                    async def manage(j,extend=renew):
                        if j.user.id!=uid or not staff(j):return await respond(j,'Hodnocení není dostupné.')
                        try:
                            if extend:claim(store,aid,uid)
                            else:release(store,aid,uid)
                        except ValueError as exc:return await respond(j,str(exc))
                        await open_review(j,aid,mode,page)
                    b.callback=manage;v.add_item(b)
        back=discord.ui.Button(label='Zpět do fronty',style=discord.ButtonStyle.secondary,row=2)
        async def back_cb(j):
            if j.user.id!=uid or not staff(j):return await respond(j,'Fronta není dostupná.')
            e2,v2=render(uid,mode,page);await j.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        back.callback=back_cb;v.add_item(back)
        await i.response.edit_message(embed=validate_embed(e),view=v,allowed_mentions=none)
    async def open_queue(i,page=1):
        if not staff(i):return await respond(i,'Fronta není dostupná.')
        e,v=render(i.user.id,'available',page)
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)
    return open_queue
