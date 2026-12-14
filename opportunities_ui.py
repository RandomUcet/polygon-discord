"""CYLAB Opportunities catalog UI with verified metadata, link actions and abuse reporting."""
import time
import discord
from discord import app_commands
from events import parse_time
from opportunities import OPP_KINDS
from opportunities_access import opportunities_key,matches_opportunities_channel
from publication_access import PublicationAccess
from permission_audit import effective,missing
from permission_audit_ui import acl
from design import SIGNAL_ORANGE,GRAPHITE,safe_text,validate_embed,v2_container,v2_text,v2_sep,v2_section
from publications import render_opportunity_embed,source_host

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
                key=opportunities_key(channels)
                cid=channels.get(key)
                if type(cid) is not int or cid<=0:return None
                c=await bot.fetch_channel(cid)
                if not matches_opportunities_channel(c,guild.id,channels):return None
                if i.user.id!=owner and missing(effective(inventory,guild.id,members[i.user.id],i.user.id,acl(c),False),('view_channel','read_message_history')):return None
            return snapshot
        except (discord.HTTPException,discord.InvalidData,ValueError,TypeError,KeyError,AttributeError):return None

    def current_public(oid):
        try:
            r=store.get(oid)
        except ValueError:
            return None
        return r if r['status']=='published' and (r.get('ongoing') or r['deadline']>time.time()) else None

    async def report_submission(s,uid,oid,reason):
        if s.user.id!=uid:return await respond(s,'Formulář není dostupný.')
        await ack(s)
        if not await authorized(s) or current_public(oid) is None:
            return await respond(s,'Příležitost již není dostupná.')
        try:store.report(oid,s.user.id,reason)
        except ValueError as exc:return await respond(s,str(exc))
        await respond(s,'Děkujeme za upozornění. Tým nabídku prověří.')

    def card(r,staff=False):
        return render_opportunity_embed(
            r,
            kind_label=OPP_KINDS.get(r['kind'],r['kind']),
            status_label=OPP_STATES.get(r['status'],r['status']),
            staff=staff,
        )

    def public_detail_layout(uid,r,back_cb=None):
        when='Průběžný / pravidelný program (aktuální termín ověř u pořadatele)' if r.get('ongoing') else f"<t:{r['starts']}:D> · uzávěrka <t:{r['deadline']}:D>"
        host=source_host(r.get('url') or '')
        view=discord.ui.LayoutView(timeout=300)
        head=(
            f"-# CYLAB  /  PŘÍLEŽITOSTI  ·  {OPP_KINDS.get(r['kind'],r['kind']).upper()}\n"
            f"## {safe_text(r['title'],180)}\n"
            f"{safe_text(r['body'],1200)}"
        )
        open_btn=discord.ui.Button(label=f'Otevřít ({host})'[:80] if host else 'Otevřít u pořadatele',style=discord.ButtonStyle.link,url=r['url'])
        meta=(
            f"**Pořadatel:** {safe_text(r['organizer'],140)}\n"
            f"**Místo / forma:** {safe_text(r.get('location') or 'Online / dle pořadatele',120)} · **Cena:** {safe_text(r.get('cost') or 'Zdarma',100)}\n"
            f"**Pro koho:** {safe_text(r.get('eligibility') or 'Studenti a členové komunity',140)}\n"
            f"**Termín:** {when}\n"
            f"-# Registrace a podmínky se vždy řídí původním pořadatelem."
        )
        btns=[]
        if r['status']=='published':
            rep=discord.ui.Button(label='Nahlásit chybnou nabídku',style=discord.ButtonStyle.secondary)
            async def rep_cb(ev):
                if ev.user.id!=uid:return await respond(ev,'Tato akce není dostupná.')
                m=discord.ui.Modal(title=f'Nahlásit příležitost #{r["id"]}',timeout=300)
                why=discord.ui.TextInput(label='Důvod hlášení',style=discord.TextStyle.paragraph,min_length=5,max_length=400)
                m.add_item(why)
                async def on_sub(s):
                    await report_submission(s,uid,r['id'],str(why))
                m.on_submit=on_sub;await ev.response.send_modal(m)
            rep.callback=rep_cb;btns.append(rep)
        if back_cb:
            bk=discord.ui.Button(label='Zpět na přehled',style=discord.ButtonStyle.secondary)
            async def bk_cb(ev):
                if ev.user.id!=uid:return await respond(ev,'Přehled není dostupný.')
                await back_cb(ev,view)
            bk.callback=bk_cb;btns.append(bk)
        parts=[v2_section(head,open_btn),v2_sep(),v2_text(meta)]
        if btns:
            parts.extend((v2_sep(),discord.ui.ActionRow(*btns)))
        view.add_item(v2_container(*parts,accent=SIGNAL_ORANGE))
        return view

    def render_public_list(uid,rows,page):
        view=discord.ui.LayoutView(timeout=300)
        items=[
            v2_text(f"-# CYLAB  /  PŘÍLEŽITOSTI\n## Soutěže a studentské programy\n-# Strana {page} · Registrace u pořadatele."),
            v2_sep(),
        ]

        async def change_page(ev,target,previous_view):
            if ev.user.id!=uid:return await respond(ev,'Přehled není dostupný.')
            await ev.response.defer()
            if not await authorized(ev):return await respond(ev,'Přehled není dostupný.')
            fresh=store.list('public',uid,target)
            await ev.edit_original_response(view=render_public_list(uid,fresh,target),allowed_mentions=none)
            previous_view.stop()

        for r in rows:
            when='Průběžný program' if r.get('ongoing') else f"Do <t:{r['deadline']}:D>"
            line=f"**{safe_text(r['title'],110)}**\n-# {OPP_KINDS.get(r['kind'],r['kind'])} · {safe_text(r['organizer'],55)} · {when}"
            det=discord.ui.Button(label='Detail',style=discord.ButtonStyle.secondary)
            async def opened(ev,oid=r['id']):
                if ev.user.id!=uid:return await respond(ev,'Přehled není dostupný.')
                await ev.response.defer()
                if not await authorized(ev):return await respond(ev,'Přehled není dostupný.')
                rec=current_public(oid)
                if rec is None:
                    fresh=store.list('public',uid,page)
                    await ev.edit_original_response(view=render_public_list(uid,fresh,page),allowed_mentions=none)
                    view.stop()
                    return await respond(ev,'Příležitost již není dostupná. Přehled byl obnoven.')
                async def go_back(bev,detail_view):
                    await change_page(bev,page,detail_view)
                await ev.edit_original_response(view=public_detail_layout(uid,rec,go_back),allowed_mentions=none)
                view.stop()
            det.callback=opened
            items.append(v2_section(line,det))
        if not rows:
            items.append(v2_text('Žádné aktuální nabídky na této straně.'))

        nav=[]
        for label,target,disabled in (
            ('Předchozí',page-1,page==1),
            ('Další',page+1,page>=100 or not bool(store.list('public',uid,page+1))),
        ):
            b=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary,disabled=disabled)
            async def page_cb(ev,target_page=target):
                if not 1<=target_page<=100:return await respond(ev,'Neplatná strana.')
                await change_page(ev,target_page,view)
            b.callback=page_cb
            nav.append(b)
        items.extend((v2_sep(),discord.ui.ActionRow(*nav)))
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
                why=discord.ui.TextInput(label='Důvod hlášení',style=discord.TextStyle.paragraph,min_length=5,max_length=400)
                m.add_item(why)
                async def on_sub(s):
                    await report_submission(s,uid,r['id'],str(why))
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
        e=embed('CYLAB | Příležitosti','Soutěže, CTF, studentské programy, slevy, stáže a open-source. Registrace probíhá přímo u pořadatele.',SIGNAL_ORANGE,'COMMUNITY / OPPORTUNITIES')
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
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Příležitost není dostupná.')
        public=r['status']=='published' and (r.get('ongoing') or r['deadline']>time.time())
        if not await authorized(i,not public):return await respond(i,'Příležitost není dostupná.')
        # Publication state may have changed during fresh access checks.
        if public:
            r=current_public(cislo)
            if r is None:return await respond(i,'Příležitost není dostupná.')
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
