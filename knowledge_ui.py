"""Czech Discord interface; no changes to channel ACLs or role memberships."""
import asyncio,re
import discord
from discord import app_commands
from knowledge import TOPICS, LANGUAGES, KINDS, STATES,public_link
from design import TEAL,GRAPHITE,validate_embed,v2_container,v2_text,v2_sep

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=app_commands.Group(name='znalosti',description='Otevřený český a slovenský katalog znalostí')
    none=discord.AllowedMentions.none()
    def can_read(i):
        if not check_guild(i) or getattr(i.user,'pending',False) or getattr(i.user,'bot',False):return False
        ch=i.guild.get_channel(channels.get('archive',0))
        return isinstance(ch,discord.ForumChannel) and ch.permissions_for(i.user).view_channel
    def can_participate(i):
        return can_read(i) and not getattr(i.user,'is_timed_out',lambda:False)()
    def can_review(i):
        return can_participate(i) and (i.user.id==i.guild.owner_id or bool({r.id for r in i.user.roles}&{roles[n] for n in ('Administrator','Education Team') if n in roles}))
    def can_remove(i):
        return can_review(i) or (can_participate(i) and bool({r.id for r in i.user.roles}&{roles[n] for n in ('Moderator','Community Manager') if n in roles}))
    async def fresh_staff_check(i,*,allow_mod=False):
        if not (can_remove(i) if allow_mod else can_review(i)):return False
        if not hasattr(i.guild,'fetch_member'):return True
        try:
            m=await asyncio.wait_for(i.guild.fetch_member(i.user.id),timeout=10)
            if m.id!=i.user.id or m.bot or m.pending or m.is_timed_out():return False
            raw=getattr(m,'_roles',None)
            ids=set(raw) if raw is not None else {r.id for r in m.roles}
            if hasattr(bot,'fetch_guild'):
                fg=await asyncio.wait_for(bot.fetch_guild(i.guild.id),timeout=10)
                if fg.id!=guild.id or fg.owner_id!=i.guild.owner_id:return False
            if m.id==i.guild.owner_id:return True
            allowed={roles[n] for n in (('Administrator','Education Team','Moderator','Community Manager') if allow_mod else ('Administrator','Education Team')) if n in roles}
            return bool(ids & allowed)
        except (discord.HTTPException,asyncio.TimeoutError,AttributeError,ValueError):
            return False
    async def verify_forum_link(i,url):
        url=public_link(url)
        # Native Discord catalogue references may point only to an existing
        # public post of this guild's mapped knowledge forum. No message fetch.
        from urllib.parse import urlsplit
        u=urlsplit(url)
        if u.hostname not in ('discord.com','www.discord.com','discordapp.com','www.discordapp.com','canary.discord.com','ptb.discord.com'):return url
        match=re.fullmatch(r'/channels/([0-9]{17,22})/([0-9]{17,22})/?',u.path)
        if not match or int(match[1])!=i.guild.id:raise ValueError('Odkaz musí vést na veřejný příspěvek ve znalostním fóru CYLAB, nikoli do jiné místnosti.')
        post=await asyncio.wait_for(bot.fetch_channel(int(match[2])),timeout=10)
        forum=await asyncio.wait_for(bot.fetch_channel(channels['archive']),timeout=10)
        if not isinstance(post,discord.Thread) or post.type!=discord.ChannelType.public_thread or post.id!=int(match[2]) or post.guild.id!=i.guild.id or post.parent_id!=channels['archive'] or not isinstance(forum,discord.ForumChannel) or forum.id!=channels['archive'] or forum.guild.id!=i.guild.id:
            raise ValueError('Odkaz nevede na ověřený veřejný příspěvek znalostního fóra.')
        permissions=forum.permissions_for(i.guild.default_role)
        if not permissions.view_channel or not permissions.read_message_history:
            raise ValueError('Fórum není dostupné všem členům.')
        return f'https://discord.com/channels/{i.guild.id}/{post.id}'
    def safe(text,limit):
        return discord.utils.escape_mentions(discord.utils.escape_markdown(text,ignore_links=False)).replace('<','‹').replace('>','›')[:limit]
    def resource(r,private=False):
        meta=(
            f"-# {TOPICS[r['topic']]} · {LANGUAGES[r['language']]} · {KINDS[r['kind']]} · #{r['id']} (rev. {r['revision']}, {STATES[r['status']]})\n\n"
            f"{safe(r['summary'],1400)}\n\n"
            f"**Autorství:** {safe(r['attribution'],160) or 'Bez veřejného uvedení přezdívky'}\n"
            f"**Licence:** {safe(r['rights'],200)}\n"
            f"**Zdroj:** {r['url']}"
        )
        if r['status']=='published':
            meta+='\n\n-# '+('Recenzent potvrdil kontrolu licence; nejde o právní ověření.' if r['rights_reviewed'] else 'Starší záznam bez samostatného potvrzení kontroly práv.')
        e=embed(safe(r['title'],200),meta,0x313131,'KNOWLEDGE')
        e.set_author(name='CYLAB  /  Znalostní báze')
        if private and r['note']:e.add_field(name='Poznámka k posouzení',value=safe(r['note'],1000),inline=False)
        return e
    class Intake(discord.ui.Modal,title='Přidat materiál do katalogu'):
        heading=discord.ui.TextInput(label='Název materiálu',max_length=100)
        summary=discord.ui.TextInput(label='Čím je užitečný?',style=discord.TextStyle.paragraph,max_length=700,placeholder='Pro koho je, co vysvětluje, jak byl ověřen a které verze používá.')
        url=discord.ui.TextInput(label='Veřejný HTTPS odkaz',max_length=500)
        credit=discord.ui.TextInput(label='Veřejné autorství (nepovinné)',required=False,max_length=80,placeholder='Přezdívka, legitimní kredit zdroje, nebo prázdné.')
        rights=discord.ui.TextInput(label='Licence / oprávnění k použití',max_length=100,placeholder='Např. CC BY 4.0, vlastní text; u cizího zdroje jen odkaz.')
        def __init__(self,user,topic,language,kind,revision=None):
            super().__init__(timeout=300);self.user,self.topic,self.language,self.kind=user,topic,language,kind
            self.revision=revision
            if revision:
                self.heading.default=revision['title'];self.summary.default=revision['summary']
                self.url.default=revision['url'];self.credit.default=revision['attribution'];self.rights.default=revision['rights']
        async def on_submit(self,i):
            if i.user.id!=self.user or not can_participate(i):return await respond(i,'Formulář už není dostupný.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                url=await verify_forum_link(i,self.url.value)
                if self.revision:
                    r=store.revise(self.revision['id'],i.user.id,self.revision['revision'],self.heading.value,self.summary.value,url,self.credit.value,self.rights.value,True)
                else:r=store.submit(i.user.id,self.heading.value,self.summary.value,url,self.topic,self.language,self.kind,self.credit.value,self.rights.value,True)
            except ValueError as exc:return await respond(i,str(exc))
            except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Příspěvek ve fóru nelze ověřit.')
            await i.followup.send('Návrh je uložený a zatím neveřejný. Jiný člen vzdělávacího týmu ověří zdroj, práva a přínos. Stav zjistíš přes /znalosti moje; návrh můžeš stáhnout přes /znalosti odstranit.',embed=resource(r,True),ephemeral=True,allowed_mentions=none)
    class Consent(discord.ui.View):
        def __init__(self,user,topic,language,kind,revision=None):
            super().__init__(timeout=180);self.user=user;self.args=(topic,language,kind,revision);self.used=False
        @discord.ui.button(label='Souhlasím a vyplním návrh',style=discord.ButtonStyle.primary)
        async def agree(self,i,button):
            if self.used or i.user.id!=self.user or not can_participate(i):return await respond(i,'Tento formulář není dostupný.')
            self.used=True;self.stop();await i.response.send_modal(Intake(self.user,*self.args))
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.user:return await respond(i,'Tato akce není dostupná.')
            self.used=True;self.stop();await i.response.edit_message(content='Návrh nebyl vytvořen.',embed=None,view=None)
    @group.command(name='pridat',description='Navrhnout vlastní návod nebo užitečný veřejný zdroj')
    @app_commands.choices(oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()],jazyk=[app_commands.Choice(name=v,value=k) for k,v in LANGUAGES.items()],typ=[app_commands.Choice(name=v,value=k) for k,v in KINDS.items()])
    async def submit(i:discord.Interaction,oblast:app_commands.Choice[str],jazyk:app_commands.Choice[str],typ:app_commands.Choice[str]):
        if not can_participate(i):return await respond(i,'Znalostní katalog není dostupný.')
        e=embed('Znalosti patří všem','Navrhni materiál, který pomůže ostatním. Katalog není automatický přepis diskusí.',0x313131,'KNOWLEDGE')
        e.add_field(name='Co zveřejníme',value='Po nezávislém posouzení název, tvoje vlastní shrnutí, veřejný odkaz, vybraný kredit a údaj o licenci. Discord ID autora zůstane neveřejné.',inline=False)
        e.add_field(name='Co neposílat',value='Soukromé zprávy, neveřejné odkazy, osobní údaje, tajné klíče nebo kopie cizích textů bez svolení. U doporučeného zdroje sdílej odkaz a vlastní popis, ne kopii článku.',inline=False)
        e.add_field(name='Tvoje volba',value='Souhlasíš se zveřejněním těchto údajů uvnitř komunity. Záznam můžeš později odstranit; již pořízené kopie a zálohy tím automaticky nezmizí.',inline=False)
        await i.response.send_message(embed=e,view=Consent(i.user.id,oblast.value,jazyk.value,typ.value),ephemeral=True,allowed_mentions=none)
    @group.command(name='upravit',description='Opravit vlastní vrácený návrh pod stejným číslem')
    async def revise(i:discord.Interaction,cislo:int):
        if not can_participate(i):return await respond(i,'Znalostní katalog není dostupný.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Položka není dostupná.')
        if r['author']!=str(i.user.id) or r['status']!='returned':return await respond(i,'Upravit lze pouze vlastní vrácený návrh.')
        await i.response.send_message('Upravíš stejný návrh a znovu jej odešleš k nezávislé kontrole. Potvrď souhlas se zveřejněním upraveného názvu, shrnutí, odkazu, kreditu a licence. Předchozí posouzení už nebude platit.',embed=resource(r,True),view=Consent(i.user.id,r['topic'],r['language'],r['kind'],r),ephemeral=True,allowed_mentions=none)
    def article_pages(text,chunk=1900):
        paras=str(text or '').strip().split('\n\n')
        pages=[];buf=''
        for p in paras:
            if buf and len(buf)+2+len(p)>chunk:
                pages.append(buf);buf=p
            else:
                buf=(buf+'\n\n'+p) if buf else p
        if buf:pages.append(buf)
        return pages or ['']
    def detail_view(j,r):
        v=discord.ui.View(timeout=300)
        uid=j.user.id;own=r['author']==str(uid)
        if r.get('body'):
            pages=article_pages(r['body'],chunk=2200)
            read_b=discord.ui.Button(label='Číst celý článek',style=discord.ButtonStyle.primary)
            def reader_layout(idx):
                rv=discord.ui.LayoutView(timeout=300)
                btns=[]
                if idx>0:
                    pb=discord.ui.Button(label='Předchozí část',style=discord.ButtonStyle.secondary)
                    pb.callback=lambda k:show_page(k,idx-1,True);btns.append(pb)
                if idx+1<len(pages):
                    nb=discord.ui.Button(label='Další část',style=discord.ButtonStyle.primary)
                    nb.callback=lambda k:show_page(k,idx+1,True);btns.append(nb)
                btns.append(discord.ui.Button(label='Otevřít zdroj',style=discord.ButtonStyle.link,url=r['url']))
                rv.add_item(v2_container(
                    v2_text(f"-# ZNALOSTNÍ BÁZE · {TOPICS[r['topic']].upper()} · ČÁST {idx+1}/{len(pages)}\n## {safe(r['title'],180)}"),
                    v2_sep(),
                    v2_text(pages[idx]),
                    v2_sep(),
                    v2_text(f"-# Autorství: {safe(r['attribution'],120) or 'Komunita CYLAB'} · Licence: {safe(r['rights'],120)}"),
                    discord.ui.ActionRow(*btns),
                    accent=GRAPHITE,
                ))
                return rv
            async def show_page(ev,idx=0,editing=False):
                if ev.user.id!=uid or not can_read(ev):return await respond(ev,'Článek není dostupný.')
                rv=reader_layout(idx)
                if ev.response.is_done():await ev.followup.send(view=rv,ephemeral=True,allowed_mentions=none)
                elif editing:await ev.response.edit_message(view=rv,allowed_mentions=none)
                else:await ev.response.send_message(view=rv,ephemeral=True,allowed_mentions=none)
            read_b.callback=lambda ev:show_page(ev,0,False);v.add_item(read_b)
        if r.get('url'):
            v.add_item(discord.ui.Button(label='Otevřít odkaz',style=discord.ButtonStyle.link,url=r['url']))
        if r['status']=='pending' and can_review(j) and not own:
            app_b=discord.ui.Button(label='Schválit do katalogu',style=discord.ButtonStyle.success)
            async def app_cb(ev):
                if ev.user.id!=uid or not can_review(ev):return await respond(ev,'Redakce znalostí není dostupná.')
                try:cur=store.get(r['id'])
                except ValueError:return await respond(ev,'Položka není dostupná.')
                if cur['status']!='pending' or cur['author']==str(ev.user.id):return await respond(ev,'Položku již nelze posoudit.')
                await ev.response.send_message('**Potvrzení odborného posouzení**\nPotvrzením výslovně zaznamenáš, že jsi ověřil veřejnost, bezpečnost, přínos a deklarovanou licenci/oprávnění. Po potvrzení bude návrh dohledatelný v katalogu.',embed=validate_embed(resource(cur,True)),view=Confirm(ev.user.id,cur['id'],'approve','',cur['revision']),ephemeral=True,allowed_mentions=none)
            app_b.callback=app_cb;v.add_item(app_b)
            ret_b=discord.ui.Button(label='Vrátit autorovi',style=discord.ButtonStyle.danger)
            async def ret_cb(ev):
                if ev.user.id!=uid or not can_review(ev):return await respond(ev,'Redakce znalostí není dostupná.')
                m=discord.ui.Modal(title=f'Vrátit návrh #{r["id"]}',timeout=300)
                why=discord.ui.TextInput(label='Důvod vrácení autorovi',style=discord.TextStyle.paragraph,min_length=3,max_length=500)
                m.add_item(why)
                async def on_sub(s):
                    if s.user.id!=uid or not can_review(s):return await respond(s,'Redakce znalostí není dostupná.')
                    try:cur=store.get(r['id'])
                    except ValueError:return await respond(s,'Položka není dostupná.')
                    if cur['status']!='pending' or cur['author']==str(s.user.id):return await respond(s,'Položku již nelze posoudit.')
                    await s.response.send_message('**Potvrzení vrácení návrhu**\nNávrh zůstane neveřejný a autor uvidí důvod vrácení.',embed=validate_embed(resource(cur,True)),view=Confirm(s.user.id,cur['id'],'return',str(why).strip(),cur['revision']),ephemeral=True,allowed_mentions=none)
                m.on_submit=on_sub;await ev.response.send_modal(m)
            ret_b.callback=ret_cb;v.add_item(ret_b)
        if r['status']=='returned' and own:
            rev_b=discord.ui.Button(label='Upravit a předat znovu',style=discord.ButtonStyle.primary)
            async def rev_cb(ev):
                if ev.user.id!=uid or not can_read(ev):return await respond(ev,'Znalostní katalog není dostupný.')
                try:cur=store.get(r['id'])
                except ValueError:return await respond(ev,'Položka není dostupná.')
                if cur['author']!=str(ev.user.id) or cur['status']!='returned':return await respond(ev,'Upravit lze pouze vlastní vrácený návrh.')
                await ev.response.send_message('Upravíš stejný návrh a znovu jej odešleš k nezávislé kontrole. Potvrď souhlas se zveřejněním upraveného názvu, shrnutí, odkazu, kreditu a licence.',embed=validate_embed(resource(cur,True)),view=Consent(ev.user.id,cur['topic'],cur['language'],cur['kind'],cur),ephemeral=True,allowed_mentions=none)
            rev_b.callback=rev_cb;v.add_item(rev_b)
        can_del=own or (r['status']=='published' and can_remove(j)) or (r['status']!='published' and can_review(j))
        if can_del:
            del_b=discord.ui.Button(label='Odstranit záznam',style=discord.ButtonStyle.secondary)
            async def del_cb(ev):
                if ev.user.id!=uid or not can_read(ev):return await respond(ev,'Znalostní katalog není dostupný.')
                try:cur=store.get(r['id'])
                except ValueError:return await respond(ev,'Položka není dostupná.')
                await ev.response.send_message('**Odstranit záznam z katalogu?**\nZměna je nevratná. Originální materiál ani případné zálohy tím nemažeme.',embed=validate_embed(resource(cur,True)),view=Confirm(ev.user.id,cur['id'],'remove',revision=cur['revision']),ephemeral=True,allowed_mentions=none)
            del_b.callback=del_cb;v.add_item(del_b)
        return v if v.children else None
    def list_view(uid,rows,page,page_size,fetcher):
        v=discord.ui.View(timeout=300)
        if rows:
            pick=discord.ui.Select(placeholder='Otevřít detail a akce zdroje',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=f"{TOPICS[r['topic']]} · {STATES[r['status']]}"[:100],value=str(r['id'])) for r in rows])
            async def opened(j):
                if j.user.id!=uid or not can_read(j):return await respond(j,'Znalostní katalog není dostupný.')
                try:r=store.get(int(pick.values[0]))
                except ValueError:return await respond(j,'Položka není dostupná.')
                own=r['author']==str(j.user.id)
                if r['status']!='published' and not (own or can_review(j)):return await respond(j,'Položka není dostupná.')
                dv=detail_view(j,r)
                dkw=dict(embed=validate_embed(resource(r,own or can_review(j))),ephemeral=True,allowed_mentions=none)
                if dv is not None:dkw['view']=dv
                await j.response.send_message(**dkw)
            pick.callback=opened;v.add_item(pick)
        if page>1:
            pb=discord.ui.Button(label='Předchozí',style=discord.ButtonStyle.secondary,row=1)
            async def prev_cb(j):
                if j.user.id!=uid or not can_read(j):return await respond(j,'Přehled není dostupný.')
                await fetcher(j,page-1)
            pb.callback=prev_cb;v.add_item(pb)
        if len(rows)==page_size and page<100:
            nb=discord.ui.Button(label='Další',style=discord.ButtonStyle.secondary,row=1)
            async def next_cb(j):
                if j.user.id!=uid or not can_read(j):return await respond(j,'Přehled není dostupný.')
                await fetcher(j,page+1)
            nb.callback=next_cb;v.add_item(nb)
        return v if v.children else None
    @group.command(name='hledat',description='Najít odborně posouzené návody a zdroje')
    @app_commands.choices(oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()],jazyk=[app_commands.Choice(name=v,value=k) for k,v in LANGUAGES.items()])
    async def search(i:discord.Interaction,dotaz:str='',oblast:app_commands.Choice[str]|None=None,jazyk:app_commands.Choice[str]|None=None,strana:app_commands.Range[int,1,100]=1):
        async def run_search(j,p):
            if not can_read(j):return await respond(j,'Znalostní katalog není dostupný.')
            try:rows=store.search(dotaz,oblast.value if oblast else None,jazyk.value if jazyk else None,p)
            except ValueError as exc:return await respond(j,str(exc))
            e=embed('Znalostní katalog',f'Strana {p} · až 5 výsledků. Vyber zdroj ze seznamu níže nebo použij /znalosti detail.',TEAL,'KNOWLEDGE')
            if not rows:e.description='Nic jsme nenašli. Zkus obecnější výraz, jiný filtr nebo nabídni materiál přes /znalosti pridat.'
            for r in rows:e.add_field(name=f"#{r['id']} · "+safe(r['title'],200),value=TOPICS[r['topic']]+' · '+LANGUAGES[r['language']]+'\n'+safe(r['summary'],450),inline=False)
            v=list_view(j.user.id,rows,p,5,run_search)
            kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
            if v is not None:kw['view']=v
            await j.response.send_message(**kw)
        await run_search(i,strana)
    @group.command(name='detail',description='Zobrazit detail schváleného nebo vlastního návrhu')
    async def detail(i:discord.Interaction,cislo:int):
        if not can_read(i):return await respond(i,'Znalostní katalog není dostupný.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Položka není dostupná.')
        own=r['author']==str(i.user.id)
        if r['status']!='published' and not (own or can_review(i)):return await respond(i,'Položka není dostupná.')
        dv=detail_view(i,r)
        dkw=dict(embed=validate_embed(resource(r,own or can_review(i))),ephemeral=True,allowed_mentions=none)
        if dv is not None:dkw['view']=dv
        await i.response.send_message(**dkw)
    async def listing(i,review,page):
        if not can_read(i) or (review and not can_review(i)):return await respond(i,'Tento přehled není dostupný.')
        rows=store.listing(author=i.user.id,pending=review,page=page)
        e=embed('Fronta odborného posouzení' if review else 'Moje návrhy',f'Strana {page} · Vyber položku níže pro celý detail. '+('Před schválením ověř veřejnost zdroje, přínos, bezpečnost a práva autora.' if review else 'Vrácený návrh opravíš přes /znalosti upravit; záznam můžeš stáhnout.'),TEAL,'KNOWLEDGE')
        for r in rows:e.add_field(name=f"#{r['id']} · "+safe(r['title'],200),value=STATES[r['status']]+' · '+TOPICS[r['topic']],inline=False)
        if not rows:e.add_field(name='Žádné položky',value='Na této straně není žádný záznam.',inline=False)
        v=list_view(i.user.id,rows,page,10,lambda j,p:listing(j,review,p))
        kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if v is not None:kw['view']=v
        await i.response.send_message(**kw)
    @group.command(name='moje',description='Stav vlastních návrhů')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,False,strana)
    @group.command(name='fronta',description='Návrhy čekající na odborné posouzení')
    async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,True,strana)
    class Confirm(discord.ui.View):
        def __init__(self,uid,aid,action,note='',revision=1):
            super().__init__(timeout=180);self.uid=uid;self.aid=aid;self.action=action;self.note=note;self.revision=revision;self.used=False
        @discord.ui.button(label='Potvrdit rozhodnutí',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not can_participate(i):return await respond(i,'Toto rozhodnutí není dostupné.')
            self.used=True;self.stop()
            try:
                if self.action=='remove':
                    r=store.get(self.aid)
                    own=r['author']==str(i.user.id)
                    staff=await fresh_staff_check(i,allow_mod=(r['status']=='published'))
                    if not (own or staff):return await respond(i,'Oprávnění už není dostupné.')
                    store.remove(self.aid,i.user.id,staff,self.revision);msg='Záznam byl odstraněn z katalogu.'
                else:
                    if not await fresh_staff_check(i,allow_mod=False):return await respond(i,'Oprávnění už není dostupné.')
                    r=store.get(self.aid)
                    if r['revision']!=self.revision or r['status']!='pending':raise ValueError('Návrh se mezitím změnil.')
                    if self.action=='approve':
                        # Defer only for a native forum link requiring REST verification.
                        from urllib.parse import urlsplit
                        if urlsplit(r['url']).hostname in ('discord.com','www.discord.com','discordapp.com','www.discordapp.com','canary.discord.com','ptb.discord.com'):
                            await i.response.defer(ephemeral=True,thinking=True)
                            await verify_forum_link(i,r['url'])
                            if not await fresh_staff_check(i,allow_mod=False):raise ValueError('Oprávnění už není dostupné.')
                    r=store.review(self.aid,i.user.id,self.action=='approve',self.note,self.revision,rights_checked=self.action=='approve');msg=f"Návrh #{self.aid}: {STATES[r['status']]}."
            except ValueError as exc:return await respond(i,str(exc))
            except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Příspěvek ve fóru nelze ověřit.')
            if i.response.is_done():await i.edit_original_response(content=msg,embed=None,view=None)
            else:await i.response.edit_message(content=msg,embed=None,view=None)
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Tato akce není dostupná.')
            self.used=True;self.stop();await i.response.edit_message(content='Rozhodnutí zrušeno.',embed=None,view=None)
    @group.command(name='posoudit',description='Schválit nebo vrátit cizí návrh po odborné kontrole')
    async def review(i:discord.Interaction,cislo:int,schvalit:bool,poznamka:str=''):
        if not can_review(i):return await respond(i,'Redakce znalostí není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Položka není dostupná.')
        if r['status']!='pending' or r['author']==str(i.user.id):return await respond(i,'Posoudit lze pouze cizí návrh čekající na kontrolu.')
        if len(poznamka)>500 or (not schvalit and not poznamka.strip()):return await respond(i,'Při vrácení uveď důvod, maximálně 500 znaků.')
        await i.response.send_message('**Potvrzení odborného posouzení**\n'+('Potvrzením výslovně zaznamenáš, že jsi ověřil veřejnost, bezpečnost, přínos a deklarovanou licenci/oprávnění. U cizího zdroje jde pouze o odkaz a vlastní popis. Po potvrzení bude návrh dohledatelný v katalogu.' if schvalit else 'Návrh zůstane neveřejný a autor uvidí důvod vrácení.'),embed=resource(r,True),view=Confirm(i.user.id,cislo,'approve' if schvalit else 'return',poznamka,r['revision']),ephemeral=True,allowed_mentions=none)
    @group.command(name='odstranit',description='Stáhnout vlastní materiál nebo moderovat nevhodný záznam')
    async def remove(i:discord.Interaction,cislo:int):
        if not can_read(i):return await respond(i,'Znalostní katalog není dostupný.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Položka není dostupná.')
        if r['author']!=str(i.user.id) and not can_remove(i):return await respond(i,'Položka není dostupná.')
        if r['status']!='published' and r['author']!=str(i.user.id) and not can_review(i):return await respond(i,'Položka není dostupná.')
        await i.response.send_message('**Odstranit záznam z katalogu?**\nZměna je nevratná. Originální materiál ani případné zálohy tím nemažeme.',embed=resource(r,True),view=Confirm(i.user.id,cislo,'remove',revision=r['revision']),ephemeral=True,allowed_mentions=none)
    bot.tree.add_command(group,guild=guild)
    return group
