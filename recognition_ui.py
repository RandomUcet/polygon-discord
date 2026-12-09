"""Explicit nominations and consent; no message-content intent or copying."""
import discord
from discord import app_commands
from recognition import SOURCE_KEYS,FORUM_SOURCE_KEYS,LEGACY_SOURCE_KEYS,THRESHOLD,parse_link
from design import GOLD,validate_embed

def register(bot,guild,roles,channels,store,embed,respond,check_guild,*,member_guild_ok=None):
    group=app_commands.Group(name='oceneni',description='Starboard: hodnotné příspěvky komunity')
    none=discord.AllowedMentions.none()
    base_guild_ok=member_guild_ok or check_guild
    text_sources={channels[k] for k in (*SOURCE_KEYS,*LEGACY_SOURCE_KEYS) if k in channels}
    forum_sources={channels[k] for k in FORUM_SOURCE_KEYS if k in channels}
    team={roles[k] for k in ('Administrator','Moderator','Community Manager') if k in roles}
    def eligible(i):
        return check_guild(i) and bot.installed and not i.user.bot and not i.user.pending and not i.user.is_timed_out()
    def staff(i):return base_guild_ok(i) and bot.installed and not i.user.bot and not i.user.pending and not i.user.is_timed_out() and (i.user.id==i.guild.owner_id or bool(team & {r.id for r in i.user.roles}))
    async def current_staff(i):
        member=await i.guild.fetch_member(i.user.id)
        if member.id!=i.user.id or member.bot or member.pending or member.is_timed_out():return False
        raw=getattr(member,'_roles',None)
        role_ids=set(raw) if raw is not None else {r.id for r in member.roles}
        if hasattr(bot,'fetch_guild'):
            try:
                fresh=await bot.fetch_guild(i.guild.id)
                if fresh.id!=guild.id or fresh.owner_id!=i.guild.owner_id:return False
            except (discord.HTTPException,AttributeError):return False
        return member.id==i.guild.owner_id or bool(team & role_ids)
    async def ack(i):
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
    async def source(i,cid,mid,author=None,cache=None):
        if cid not in text_sources and not forum_sources:
            raise ValueError('Nominovat lze jen příspěvky z vybraných veřejných kanálů a fór.')
        c=cache.get(cid) if cache is not None else None
        if c is None:
            c=await bot.fetch_channel(cid)
            if cache is not None:cache[cid]=c
        if isinstance(c,discord.TextChannel) and cid in text_sources and c.guild.id==guild.id:
            perm_target=c
        elif isinstance(c,discord.Thread) and c.parent_id in forum_sources and c.guild.id==guild.id and not getattr(c,'is_private',lambda:False)():
            perm_target=c
        else:
            raise ValueError('Nominovat lze jen příspěvky z vybraných veřejných kanálů a fór.')
        for who in (i.guild.default_role,i.user,i.guild.me):
            p=perm_target.permissions_for(who)
            if not p.view_channel or not p.read_message_history:raise ValueError('Zdroj není veřejně přístupný.')
        m=await c.fetch_message(mid)
        if m.author.bot or m.webhook_id is not None or m.type not in (discord.MessageType.default,discord.MessageType.reply):
            raise ValueError('Nominovat lze běžný příspěvek člena, nikoli zprávu bota.')
        if author is not None and m.author.id!=int(author):raise ValueError('Zdroj již neodpovídá evidenci.')
        return m
    async def checked(i,r,cache=None):
        return await source(i,int(r['channel']),int(r['message']),r['author'],cache=cache)
    def revision(m):return m.edited_at.isoformat() if m.edited_at else 'original'
    def link(r):return f"https://discord.com/channels/{guild.id}/{r['channel']}/{r['message']}"
    async def list_rows(i,mode,page):
        if not eligible(i) or (mode=='queue' and not staff(i)):return await respond(i,'Přehled není dostupný.')
        await ack(i)
        e=embed({'public':'CYLAB Starboard','mine':'Nominace tvých příspěvků','queue':'Fronta ocenění','votes':'Moje nominace'}[mode],
            'Ocenění za přínos, nikoli za počet zpráv. Zobrazuje se pouze odkaz na originál; žádné kopie textu, příloh nebo obrázků.',GOLD,'COMMUNITY / RECOGNITION')
        ch_cache={};visible=[]
        for r in store.listing(mode,i.user.id,page):
            if mode=='public' and r['n']<THRESHOLD:continue
            try:m=await checked(i,r,cache=ch_cache)
            except (ValueError,discord.HTTPException):continue
            changed=r['status']=='published' and r['reviewed_revision']!=revision(m)
            if mode=='public' and changed:continue
            state='Změněný originál · nutná nová kontrola' if changed else {'pending':'Čeká','published':'Zveřejněno','hidden':'Skryto'}[r['status']]
            consent={-1:'Odmítnuto',0:'Čeká na autora',1:'Souhlas udělen'}[r['consent']]
            e.add_field(name=f"#{r['id']} · {r['n']} nominací",value=f"[Původní příspěvek]({link(r)})"+(f"\n{state} · {consent}" if mode!='public' else ''),inline=False)
            visible.append(r)
        if not e.fields:e.add_field(name='Žádné dostupné položky',value='Na této straně nejsou dostupné příspěvky. Smazaný nebo omezený zdroj se nezobrazí.')
        if mode=='mine':e.add_field(name='Tvůj souhlas',value='Vyber záznam níže nebo použij **/oceneni souhlas** — souhlas lze kdykoli udělit či odvolat.')
        v=discord.ui.View(timeout=300)
        if mode=='mine' and visible:
            uid=i.user.id
            pick=discord.ui.Select(placeholder='Upravit souhlas k nominaci',options=[discord.SelectOption(label=f"#{r['id']} · {r['n']} nominací",description={-1:'Odmítnuto',0:'Čeká na souhlas',1:'Souhlas udělen'}[r['consent']],value=str(r['id'])) for r in visible])
            async def pick_consent(j):
                if j.user.id!=uid:return await respond(j,'Tento přehled není dostupný.')
                hid=int(pick.values[0])
                cv=discord.ui.View(timeout=180)
                for lbl,val,sty in (('Udělit souhlas',True,discord.ButtonStyle.success),('Odmítnout / odvolat',False,discord.ButtonStyle.danger)):
                    b=discord.ui.Button(label=lbl,style=sty)
                    async def set_c(k,allow=val):
                        if k.user.id!=uid or (allow and not eligible(k)):return await respond(k,'Volba není dostupná.')
                        await ack(k)
                        try:
                            row=store.get(hid)
                            if row['author']!=str(k.user.id):raise ValueError()
                            if allow:await checked(k,row)
                            store.consent(hid,k.user.id,allow)
                        except (ValueError,discord.HTTPException):return await respond(k,'Volbu nelze ověřit.')
                        cv.stop();await respond(k,'Souhlas uložen. Odkaz ještě posoudí tým.' if allow else 'Souhlas odmítnut nebo odvolán.')
                    b.callback=set_c;cv.add_item(b)
                await j.response.send_message(f'Nominace #{hid}: povolit nebo odmítnout zveřejnění odkazu ve Starboardu?',view=cv,ephemeral=True,allowed_mentions=none)
            pick.callback=pick_consent;v.add_item(pick)
        if mode=='queue' and visible:
            uid=i.user.id
            st_lbl={'pending':'Čeká','published':'Zveřejněno','hidden':'Skryto'}
            qpick=discord.ui.Select(placeholder='Posoudit nominaci z fronty…',options=[discord.SelectOption(label=f"#{r['id']} · {r['n']} nominací",description=f"{st_lbl.get(r['status'],r['status'])} · souhlas {'ano' if r['consent']==1 else 'ne'}",value=str(r['id'])) for r in visible])
            async def pick_review(j):
                if j.user.id!=uid or not staff(j):return await respond(j,'Fronta není dostupná.')
                hid=int(qpick.values[0])
                try:row=store.get(hid)
                except ValueError:return await respond(j,'Nominace není dostupná.')
                rv=discord.ui.View(timeout=180)
                ab=discord.ui.Button(label='Schválit do Starboardu',style=discord.ButtonStyle.success)
                async def app_cb(k):
                    if k.user.id!=uid or not staff(k):return await respond(k,'Nominace není dostupná.')
                    await ack(k)
                    try:
                        cur=store.get(hid);m=await checked(k,cur)
                        if not await current_staff(k):raise ValueError('Oprávnění již není dostupné.')
                        store.approve(hid,k.user.id,revision(m))
                    except (ValueError,discord.HTTPException) as exc:return await respond(k,str(exc) if isinstance(exc,ValueError) else 'Zdroj nelze ověřit.')
                    rv.stop();await respond(k,f'Nominace #{hid} byla zveřejněna v /oceneni prehled.')
                hb=discord.ui.Button(label='Skrýt nominaci',style=discord.ButtonStyle.danger)
                async def hide_cb(k):
                    if k.user.id!=uid or not staff(k):return await respond(k,'Nominace není dostupná.')
                    await ack(k)
                    try:
                        if not await current_staff(k):raise ValueError('Oprávnění již není dostupné.')
                        store.hide(hid)
                    except (ValueError,discord.HTTPException):return await respond(k,'Nominace není dostupná.')
                    rv.stop();await respond(k,f'Nominace #{hid} skryta. Původní zpráva zůstala beze změny.')
                ab.callback=app_cb;hb.callback=hide_cb;rv.add_item(ab);rv.add_item(hb)
                await j.response.send_message(f"Nominace #{hid} · [Otevřít původní příspěvek]({link(row)})\nPřed schválením ověř originál v Discordu.",view=rv,ephemeral=True,allowed_mentions=none)
            qpick.callback=pick_review;v.add_item(qpick)
        kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if v.children:kw['view']=v
        await i.followup.send(**kw)
    @group.command(name='nominovat',description='Nominovat hodnotný příspěvek pomocí odkazu')
    async def nominate(i:discord.Interaction,odkaz:str):
        if not eligible(i):return await respond(i,'Nominace není dostupná.')
        await ack(i)
        try:
            cid,mid=parse_link(odkaz,guild.id);m=await source(i,cid,mid)
            n=store.nominate(cid,mid,m.author.id,i.user.id)
        except (ValueError,discord.HTTPException) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Zdroj nelze ověřit.')
        await respond(i,f'Nominace #{n} uložena. Ke zveřejnění odkazu jsou potřeba tři různí nominující, souhlas autora a nezávislá kontrola. Autor najde žádost v /oceneni moje; neposíláme automatické DM.')
    @group.command(name='prehled',description='Prohlédnout schválené komunitní příspěvky')
    async def board(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'public',strana)
    @group.command(name='moje',description='Nominace tvých příspěvků a souhlas autora')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'mine',strana)
    @group.command(name='nominace',description='Přehled příspěvků, které jsi nominoval/a')
    async def votes(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'votes',strana)
    @group.command(name='odebrat',description='Odebrat vlastní nominaci')
    async def unvote(i:discord.Interaction,cislo:int):
        if not eligible(i):return await respond(i,'Nominace není dostupná.')
        store.unvote(cislo,i.user.id);await respond(i,'Případná vlastní nominace byla odebrána.')
    @group.command(name='souhlas',description='Autor povolí nebo odmítne zveřejnění odkazu')
    async def consent(i:discord.Interaction,cislo:int,povolit:bool):
        if not base_guild_ok(i) or i.user.bot or (povolit and not eligible(i)):return await respond(i,'Volba není dostupná.')
        await ack(i)
        try:
            r=store.get(cislo)
            if r['author']!=str(i.user.id):raise ValueError('Volba není dostupná.')
            if povolit:await checked(i,r)
            store.consent(cislo,i.user.id,povolit)
        except (ValueError,discord.HTTPException):return await respond(i,'Volbu nelze ověřit.')
        await respond(i,'Souhlas uložen. Odkaz ještě posoudí tým.' if povolit else 'Souhlas odmítnut nebo odvolán. Odkaz není ve Starboardu.')
    @group.command(name='fronta',description='Nominace k posouzení včetně kontroly zveřejněných')
    async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'queue',strana)
    @group.command(name='schvalit',description='Nezávisle schválit odkaz po kontrole původního příspěvku')
    async def approve(i:discord.Interaction,cislo:int,potvrdit:bool=False):
        if not staff(i):return await respond(i,'Nominace není dostupná.')
        if not potvrdit:return await respond(i,'Nejprve otevři originál přes /oceneni fronta. Zveřejněné změněné příspěvky vyžadují nové schválení. Ověř přínos, soukromí a pravidla. Pak použij potvrdit:true.')
        await ack(i)
        try:
            r=store.get(cislo);m=await checked(i,r)
            if not await current_staff(i):raise ValueError('Oprávnění již není dostupné.')
            store.approve(cislo,i.user.id,revision(m))
        except (ValueError,discord.HTTPException) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Zdroj nelze ověřit.')
        await respond(i,'Odkaz byl zveřejněn v /oceneni prehled.')
    @group.command(name='skryt',description='Skrýt nevhodnou nominaci nebo zveřejněný odkaz')
    async def hide(i:discord.Interaction,cislo:int,potvrdit:bool=False):
        if not staff(i) or not potvrdit:return await respond(i,'Pouze pověřený tým s potvrdit:true.')
        await ack(i)
        try:
            if not await current_staff(i):raise ValueError('Oprávnění již není dostupné.')
            store.hide(cislo)
        except (ValueError,discord.HTTPException):return await respond(i,'Nominace není dostupná.')
        await respond(i,'Odkaz skryt. Původní zpráva nebyla změněna.')
    bot.tree.add_command(group,guild=guild)
    @app_commands.context_menu(name='Nominovat do Starboardu')
    async def ctx_nominate(i:discord.Interaction,message:discord.Message):
        if not eligible(i):return await respond(i,'Nominace není dostupná.')
        await ack(i)
        try:
            m=await source(i,message.channel.id,message.id)
            n=store.nominate(message.channel.id,message.id,m.author.id,i.user.id)
        except (ValueError,discord.HTTPException) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Zdroj nelze ověřit.')
        await respond(i,f'Nominace #{n} uložena. Ke zveřejnění odkazu jsou potřeba tři různí nominující, souhlas autora (/oceneni moje) a nezávislá kontrola.')
    bot.tree.add_command(ctx_nominate,guild=guild)
    return group
