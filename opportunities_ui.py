"""Polygon Opportunities catalog UI with verified metadata, link actions and abuse reporting."""
import time
import discord
from discord import app_commands
from events import parse_time
from opportunities import OPP_KINDS
from publication_access import PublicationAccess
from permission_audit import effective,missing
from permission_audit_ui import acl
from design import SIGNAL_ORANGE,GRAPHITE,safe_text,validate_embed,v2_container,v2_text,v2_sep,v2_section

OPP_STATES={'pending':'Čeká na schválení','published':'Zveřejněno','rejected':'Zamítnuto','withdrawn':'Staženo','expired':'Ukončeno / po uzávěrce'}

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=bot.tree.get_command('akce',guild=guild)
    access=PublicationAccess(bot,guild.id,roles,channels)
    none=discord.AllowedMentions.none()
    async def ack(i):
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
    async def authorized(i,staff=False):
        if not check_guild(i) or not bot.installed or i.user.bot or i.user.pending or i.user.is_timed_out():return None
        try:
            snapshot=await access.snapshot(i.guild,[i.user.id])
            owner,inventory,members=snapshot
            if staff:await access.target(i.guild,'events',[i.user.id],snapshot)
            else:
                c=await bot.fetch_channel(channels['events'])
                if not isinstance(c,discord.TextChannel) or c.id!=channels['events'] or c.guild.id!=guild.id:return None
                if i.user.id!=owner and missing(effective(inventory,guild.id,members[i.user.id],i.user.id,acl(c),False),('view_channel','read_message_history')):return None
            return snapshot
        except (discord.HTTPException,ValueError,TypeError,KeyError,AttributeError):return None

    def card(r,staff=False):
        when='Průběžný / pravidelný program (ověř aktuální termín u pořadatele)' if r.get('ongoing') else f"<t:{r['starts']}:F> · uzávěrka <t:{r['deadline']}:F>"
        body=(
            f"-# {OPP_KINDS.get(r['kind'],r['kind'])} · {safe_text(r['organizer'],120)}\n\n"
            f"{safe_text(r['body'],1400)}\n\n"
            f"**Místo / forma:** {safe_text(r.get('location') or 'Online / dle pořadatele',120)}\n"
            f"**Pro koho:** {safe_text(r.get('eligibility') or 'Studenti a členové komunity',140)}\n"
            f"**Cena / podmínky:** {safe_text(r.get('cost') or 'Zdarma',100)}\n"
            f"**Termín:** {when}\n"
            f"**Oficiální stránka:** <{r['url']}>"
        )
        e=embed(f"#{r['id']} · "+safe_text(r['title'],200),body,SIGNAL_ORANGE,'COMMUNITY / OPPORTUNITIES')
        e.set_author(name='POLYGON  /  Příležitosti')
        if staff:
            e.add_field(name='Interní stav',value=OPP_STATES.get(r['status'],r['status']))
            if r['note']:e.add_field(name='Poznámka',value=safe_text(r['note'],900),inline=False)
        return validate_embed(e)

    def public_detail_layout(uid,r,back_cb=None):
        when='Průběžný / pravidelný program (aktuální termín ověř u pořadatele)' if r.get('ongoing') else f"<t:{r['starts']}:F> · uzávěrka <t:{r['deadline']}:F>"
        view=discord.ui.LayoutView(timeout=300)
        head=(
            f"-# POLYGON PŘÍLEŽITOSTI · {OPP_KINDS.get(r['kind'],r['kind']).upper()}\n"
            f"## {safe_text(r['title'],180)}\n"
            f"{safe_text(r['body'],1200)}"
        )
        open_btn=discord.ui.Button(label='Otevřít u pořadatele',style=discord.ButtonStyle.link,url=r['url'])
        meta=(
            f"**Pořadatel:** {safe_text(r['organizer'],140)}\n"
            f"**Místo / forma:** {safe_text(r.get('location') or 'Online / dle pořadatele',120)} · **Cena:** {safe_text(r.get('cost') or 'Zdarma',100)}\n"
            f"**Pro koho:** {safe_text(r.get('eligibility') or 'Studenti a členové komunity',140)}\n"
            f"**Termín:** {when}\n"
            f"-# Přihlášení a podmínky se vždy řídí původním pořadatelem."
        )
        btns=[]
        if r['status']=='published':
            rep=discord.ui.Button(label='Nahlásit chybnou nabídku',style=discord.ButtonStyle.secondary)
            async def rep_cb(ev):
                if ev.user.id!=uid:return await respond(ev,'Tato akce není dostupná.')
                m=discord.ui.Modal(title=f'Nahlásit příležitost #{r["id"]}',timeout=300)
                why=discord.ui.TextInput(label='Důvod hlášení (neplatný odkaz, poplatek, podvod)',style=discord.TextStyle.paragraph,min_length=5,max_length=400)
                m.add_item(why)
                async def on_sub(s):
                    if s.user.id!=uid:return await respond(s,'Formulář není dostupný.')
                    try:store.report(r['id'],s.user.id,str(why))
                    except ValueError as exc:return await respond(s,str(exc))
                    await respond(s,'Děkujeme za upozornění. Tým nabídku prověří.')
                m.on_submit=on_sub;await ev.response.send_modal(m)
            rep.callback=rep_cb;btns.append(rep)
        if back_cb:
            bk=discord.ui.Button(label='Zpět na přehled',style=discord.ButtonStyle.secondary)
            async def bk_cb(ev):
                if ev.user.id!=uid:return await respond(ev,'Přehled není dostupný.')
                view.stop();await back_cb(ev)
            bk.callback=bk_cb;btns.append(bk)
        parts=[v2_section(head,open_btn),v2_sep(),v2_text(meta)]
        if btns:
            parts.extend((v2_sep(),discord.ui.ActionRow(*btns)))
        view.add_item(v2_container(*parts,accent=SIGNAL_ORANGE))
        return view

    def render_public_list(uid,rows,page):
        view=discord.ui.LayoutView(timeout=300)
        items=[
            v2_text(f"-# POLYGON PŘÍLEŽITOSTI · STRANA {page}\n## Soutěže, CTF, studentské programy a open-source\n-# Registrace a podmínky se řídí původním pořadatelem."),
            v2_sep(),
        ]
        slice_rows=rows[:6]
        if slice_rows:
            for r in slice_rows:
                when='Průběžný program' if r.get('ongoing') else f"Do <t:{r['deadline']}:D>"
                line=f"**{safe_text(r['title'],110)}**\n-# {OPP_KINDS.get(r['kind'],r['kind'])} · {safe_text(r['organizer'],55)} · {when}"
                det=discord.ui.Button(label='Detail',style=discord.ButtonStyle.secondary)
                async def opened(ev,rec=r):
                    if ev.user.id!=uid:return await respond(ev,'Přehled není dostupný.')
                    view.stop()
                    async def go_back(bev):
                        await bev.response.edit_message(view=render_public_list(uid,rows,page),allowed_mentions=none)
                    await ev.response.edit_message(view=public_detail_layout(uid,rec,go_back),allowed_mentions=none)
                det.callback=opened
                items.append(v2_section(line,det))
        else:
            items.append(v2_text('Na této straně není žádná aktuální nabídka.'))
        if len(rows)>6:
            items.append(v2_sep())
            sel=discord.ui.Select(placeholder='Další příležitosti na této straně…',options=[
                discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=OPP_KINDS.get(r['kind'],r['kind']),value=str(r['id'])) for r in rows[6:]
            ])
            async def more_cb(ev):
                if ev.user.id!=uid:return await respond(ev,'Přehled není dostupný.')
                rec=store.get(int(sel.values[0]))
                view.stop()
                async def go_back(bev):
                    await bev.response.edit_message(view=render_public_list(uid,rows,page),allowed_mentions=none)
                await ev.response.edit_message(view=public_detail_layout(uid,rec,go_back),allowed_mentions=none)
            sel.callback=more_cb
            items.append(discord.ui.ActionRow(sel))
        view.add_item(v2_container(*items,accent=SIGNAL_ORANGE))
        return view

    def public_detail_view(uid,r):
        v=discord.ui.View(timeout=180)
        v.add_item(discord.ui.Button(label='Otevřít u pořadatele',style=discord.ButtonStyle.link,url=r['url']))
        if r['status']=='published':
            rep=discord.ui.Button(label='Nahlásit podezřelou nabídku',style=discord.ButtonStyle.secondary)
            async def rep_cb(ev):
                if ev.user.id!=uid:return await respond(ev,'Tato akce není dostupná.')
                m=discord.ui.Modal(title=f'Nahlásit příležitost #{r["id"]}',timeout=300)
                why=discord.ui.TextInput(label='Důvod hlášení (neplatný odkaz, poplatek, podvod)',style=discord.TextStyle.paragraph,min_length=5,max_length=400)
                m.add_item(why)
                async def on_sub(s):
                    if s.user.id!=uid:return await respond(s,'Formulář není dostupný.')
                    try:store.report(r['id'],s.user.id,str(why))
                    except ValueError as exc:return await respond(s,str(exc))
                    await respond(s,'Děkujeme za upozornění. Tým nabídku prověří.')
                m.on_submit=on_sub;await ev.response.send_modal(m)
            rep.callback=rep_cb;v.add_item(rep)
        return v

    class Confirm(discord.ui.View):
        def __init__(self,uid,oid,approve,note):
            super().__init__(timeout=180);self.uid=uid;self.oid=oid;self.approve=approve;self.note=note;self.used=False
        @discord.ui.button(label='Potvrdit rozhodnutí',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Potvrzení není dostupné.')
            self.used=True;self.stop();await ack(i)
            if not await authorized(i,True):return await respond(i,'Oprávnění již není dostupné.')
            try:store.review(self.oid,i.user.id,self.approve,self.note)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Příležitost byla zpřístupněna v katalogu.' if self.approve else 'Návrh byl zamítnut.')
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Potvrzení není dostupné.')
            self.used=True;self.stop();await i.response.edit_message(content='Rozhodnutí zrušeno.',embed=None,view=None)

    @group.command(name='prilezitost-pridat',description='Redakce: připravit bezplatnou externí příležitost')
    @app_commands.choices(typ=[app_commands.Choice(name=v,value=k) for k,v in list(OPP_KINDS.items())[:25]])
    async def create(i:discord.Interaction,typ:app_commands.Choice[str],nazev:str,popis:str,poradatel:str,odkaz:str,termin:str,uzaverka:str,zdarma:bool,misto:str='Online / dle pořadatele',pro_koho:str='Studenti a členové komunity'):
        await ack(i)
        if not await authorized(i,True):return await respond(i,'Redakce není dostupná.')
        try:r=store.create(i.user.id,typ.value,nazev,popis,poradatel,odkaz,parse_time(termin),parse_time(uzaverka),zdarma,location=misto,eligibility=pro_koho)
        except ValueError as exc:return await respond(i,str(exc))
        await i.followup.send('Koncept čeká na jiného redaktora. Zatím není veřejný.',embed=card(r,True),ephemeral=True,allowed_mentions=none)

    async def open_opportunities(i,mode='public',strana=1):
        await ack(i)
        if not await authorized(i,mode!='public'):return await respond(i,'Přehled není dostupný.')
        store.archive_expired()
        rows=store.list(mode,i.user.id,strana)
        if mode=='public':
            await i.followup.send(view=render_public_list(i.user.id,rows,strana),ephemeral=True,allowed_mentions=none)
            return
        e=embed('Polygon | Příležitosti','Soutěže, CTF, studentské programy, slevy, stáže a open-source. Registrace probíhá přímo u pořadatele.',SIGNAL_ORANGE,'COMMUNITY / OPPORTUNITIES')
        for r in rows:
            when='Průběžný program' if r.get('ongoing') else f"Termín <t:{r['starts']}:D> · uzávěrka <t:{r['deadline']}:D>"
            e.add_field(name=f"#{r['id']} · "+safe_text(r['title'],200),value=f"{OPP_KINDS.get(r['kind'],r['kind'])} · {safe_text(r['organizer'],80)} · {when}"+(f" · {OPP_STATES.get(r['status'],r['status'])}" if mode!='public' else ''),inline=False)
        if not rows:e.add_field(name='Žádné položky',value='Na této straně není žádná aktuální nabídka.')
        v=discord.ui.View(timeout=300)
        if rows:
            uid=i.user.id
            pick=discord.ui.Select(placeholder='Otevřít detail příležitosti…',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=OPP_KINDS.get(r['kind'],r['kind']),value=str(r['id'])) for r in rows])
            async def opened(j):
                if j.user.id!=uid:return await respond(j,'Přehled není dostupný.')
                await ack(j)
                if not await authorized(j,mode!='public'):return await respond(j,'Příležitost není dostupná.')
                try:r=store.get(int(pick.values[0]))
                except ValueError:return await respond(j,'Příležitost není dostupná.')
                dkw=dict(embed=card(r,mode!='public'),ephemeral=True,allowed_mentions=none)
                if mode=='pending' and r['status']=='pending' and r['author']!=str(j.user.id) and (r.get('ongoing') or r['deadline']>time.time()):
                    rv=discord.ui.View(timeout=180)
                    for lbl,ok,sty in (('Schválit příležitost',True,discord.ButtonStyle.success),('Zamítnout',False,discord.ButtonStyle.danger)):
                        b=discord.ui.Button(label=lbl,style=sty)
                        async def rev_cb(ev,approve=ok,oid=r['id'],title_lbl=lbl):
                            if ev.user.id!=uid:return await respond(ev,'Tento panel není dostupný.')
                            m=discord.ui.Modal(title=f'{title_lbl} #{oid}'[:45],timeout=300)
                            note=discord.ui.TextInput(label='Poznámka' if approve else 'Důvod zamítnutí',style=discord.TextStyle.paragraph,required=not approve,max_length=500)
                            m.add_item(note)
                            async def on_sub(s):
                                if s.user.id!=uid:return await respond(s,'Formulář není dostupný.')
                                await ack(s)
                                if not await authorized(s,True):return await respond(s,'Redakce není dostupná.')
                                try:cur=store.get(oid)
                                except ValueError:return await respond(s,'Návrh není dostupný.')
                                if cur['author']==str(s.user.id) or cur['status']!='pending' or (not cur.get('ongoing') and cur['deadline']<=time.time()):
                                    return await respond(s,'Návrh již nelze posoudit.')
                                await s.followup.send('Před potvrzením ověř skutečného pořadatele, veřejnou HTTPS stránku a podmínky.',embed=card(cur,True),view=Confirm(s.user.id,oid,approve,str(note).strip()),ephemeral=True,allowed_mentions=none)
                            m.on_submit=on_sub;await ev.response.send_modal(m)
                        b.callback=rev_cb;rv.add_item(b)
                    dkw['view']=rv
                else:
                    dkw['view']=public_detail_view(j.user.id,r)
                await j.followup.send(**dkw)
            pick.callback=opened;v.add_item(pick)
        kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if v.children:kw['view']=v
        await i.followup.send(**kw)

    @group.command(name='prilezitosti',description='Přehled ověřených soutěží, studentských programů a příležitostí')
    @app_commands.choices(rezim=[app_commands.Choice(name='Veřejný katalog',value='public'),app_commands.Choice(name='Redakční fronta',value='pending'),app_commands.Choice(name='Moje návrhy',value='mine')])
    async def listing(i:discord.Interaction,rezim:app_commands.Choice[str]|None=None,strana:app_commands.Range[int,1,100]=1):
        await open_opportunities(i,rezim.value if rezim else 'public',strana)

    @group.command(name='prilezitost-detail',description='Podmínky a oficiální odkaz externího pořadatele')
    async def detail(i:discord.Interaction,cislo:int):
        await ack(i)
        if not await authorized(i):return await respond(i,'Příležitost není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Příležitost není dostupná.')
        public=r['status']=='published' and (r.get('ongoing') or r['deadline']>time.time())
        if not public and not await authorized(i,True):return await respond(i,'Příležitost není dostupná.')
        if public:
            await i.followup.send(view=public_detail_layout(i.user.id,r),ephemeral=True,allowed_mentions=none)
            return
        await i.followup.send(embed=card(r,not public),view=public_detail_view(i.user.id,r),ephemeral=True,allowed_mentions=none)

    @group.command(name='prilezitost-schvalit',description='Nezávisle posoudit externí nabídku')
    async def review(i:discord.Interaction,cislo:int,schvalit:bool,poznamka:str=''):
        await ack(i)
        if not await authorized(i,True):return await respond(i,'Redakce není dostupná.')
        try:
            r=store.get(cislo)
            if r['author']==str(i.user.id) or r['status']!='pending' or (not r.get('ongoing') and r['deadline']<=time.time()):raise ValueError()
        except ValueError:return await respond(i,'Návrh není dostupný pro posouzení.')
        await i.followup.send('Před potvrzením ověř skutečného pořadatele, veřejnou HTTPS stránku, termín a podmínky účasti.',embed=card(r,True),view=Confirm(i.user.id,cislo,schvalit,poznamka),ephemeral=True,allowed_mentions=none)

    @group.command(name='prilezitost-stahnout',description='Stáhnout vlastní externí příležitost nebo chybnou nabídku')
    async def withdraw(i:discord.Interaction,cislo:int,duvod:str,potvrdit:bool=False):
        await ack(i);snapshot=await authorized(i,True)
        if not snapshot:return await respond(i,'Redakce není dostupná.')
        if not potvrdit:return await respond(i,'Potvrď stažení parametrem potvrdit:true.')
        try:store.withdraw(cislo,i.user.id,duvod,i.user.id==snapshot[0] or roles['Administrator'] in snapshot[2][i.user.id])
        except ValueError as exc:return await respond(i,str(exc))
        await respond(i,'Příležitost už není ve veřejném katalogu.')
    return open_opportunities
