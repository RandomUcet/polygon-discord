"""Personal onboarding and self-role controls. No extra privileged intents."""
import asyncio
import logging
import json
from pathlib import Path
import discord
from community_roles import GROUPS, COMPACT_GROUPS, label, mapped_roles, RoleFacts, validate_change
from design import command_links,validate_embed,v2_text,v2_sep,v2_container,SIGNAL_ORANGE,GRAPHITE

LOG=logging.getLogger('polygon.community')
COLOR=0x313131
WELCOME_IDS=frozenset({'polygon:community:start:v1','polygon:community:roles:v1','polygon:community:navigator:v1'})
WELCOME_FOOTERS=frozenset({'POLYGON / FOUNDATION / WELCOME','POLYGON / START','CYLAB / FOUNDATION / WELCOME','CYLAB / START'})

def register(bot,guild,roles,channels,embed,respond,check_guild,open_navigator=None,intelligence=None,lab_enabled=None,member_verified=None):
    none=discord.AllowedMentions.none()
    available=mapped_roles(roles)
    mutation_lock=asyncio.Lock()
    def is_lab_open():
        if lab_enabled is None:return True
        return bool(lab_enabled() if callable(lab_enabled) else lab_enabled)

    def passes_gate(g,member):
        return member_verified is None or bool(member_verified(g,member))

    def eligible(i):
        return check_guild(i) and not getattr(i.user,'bot',False) and not getattr(i.user,'pending',False) and not i.user.is_timed_out() and passes_gate(i.guild,i.user)

    def current_ids(member):return {r.id for r in member.roles}

    def guide(i):
        """Personal guide; do not suggest actions that the current gate denies."""
        uid=i.user.id
        def links(*keys):
            visible=[]
            for key in keys:
                if key not in channels:continue
                c=i.guild.get_channel(channels[key])
                if isinstance(c,(discord.TextChannel,discord.ForumChannel,discord.VoiceChannel)) and c.id==channels[key] and c.guild.id==guild.id and c.permissions_for(i.user).view_channel:
                    visible.append(c.mention)
            return ' · '.join(visible)
        def copy(text):return command_links(text,getattr(bot,'command_ids',{}))
        pending=getattr(i.user,'pending',False)
        ready=eligible(i)
        view=discord.ui.LayoutView(timeout=300)
        items=[v2_text('-# CYLAB / VSTUP\n## '+('Začni v CYLAB' if ready else 'Dokonči vstup do CYLAB'))]
        rules=links('rules')
        if rules:items.append(v2_text('**Pravidla**\n'+rules))
        if pending:
            items.append(v2_text('Nejdřív dokonči nativní vstupní obrazovku Discordu a přijmi pravidla serveru.'))
        elif i.user.is_timed_out():
            items.append(v2_text('Účet má dočasně omezené interakce. Po skončení omezení otevři průvodce znovu.'))
        elif not ready:
            welcome=links('welcome')
            items.append(v2_text('**Ověření přístupu**\n'+('Otevři '+welcome+' a použij ověřovací panel.' if welcome else 'Ověřovací kanál není dostupný. Kontaktuj Community Desk.')))
        else:
            items.append(v2_text(copy('**Zorientuj se**\n'+(links('directory','general','help') or 'Otevři **/cylab** pro aktuálně dostupné služby.'))))
            study=links('archive','challenges')
            if study:items.append(v2_text('**Vzdělávání a výzvy**\n'+study))
            projects=links('projects',*(['labaccess'] if is_lab_open() else []),'lobby')
            if projects:items.append(v2_text('**Projekty a komunita**\n'+projects))
            if available:items.append(v2_text(copy('**Zájmy a odběry**\nVyber dobrovolné role přes **/role**. Neudělují interní přístup ani kvalifikaci.')))
        items.extend([v2_sep(),v2_text(copy('**Potřebuješ pomoc?**\nSoukromou žádost otevři přes **/ticket**. Neposílej hesla ani tokeny.'))])
        buttons=[]
        if ready and open_navigator:
            nav=discord.ui.Button(label='Otevřít CYLAB',style=discord.ButtonStyle.primary)
            async def nav_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přístup se změnil. Otevři průvodce znovu.')
                await open_navigator(ev)
            nav.callback=nav_cb;buttons.append(nav)
        if ready and available:
            roles_btn=discord.ui.Button(label='Zájmy a odběry',style=discord.ButtonStyle.secondary)
            async def roles_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přístup se změnil. Otevři průvodce znovu.')
                await open_roles(ev)
            roles_btn.callback=roles_cb;buttons.append(roles_btn)
        refresh=discord.ui.Button(label='Obnovit',style=discord.ButtonStyle.secondary)
        async def refresh_cb(ev):
            if ev.user.id!=uid or not check_guild(ev) or ev.user.bot:return await respond(ev,'Průvodce není dostupný.')
            await ev.response.edit_message(view=guide(ev),allowed_mentions=none)
            view.stop()
        refresh.callback=refresh_cb;buttons.append(refresh)
        items.append(discord.ui.ActionRow(*buttons))
        view.add_item(v2_container(*items,accent=SIGNAL_ORANGE if ready else GRAPHITE))
        return view

    def profile(member):
        owned=current_ids(member)
        e=embed('Můj profil','Soukromý náhled tvých dobrovolných rolí na tomto serveru. Tento přehled nevytváří další profilovou databázi. Samotné role jsou viditelné podle nastavení Discordu.',COLOR,'COMMUNITY / PROFILE')
        count=0
        for title,keys in GROUPS.values():
            names=[label(k) for k in keys if available.get(k) in owned]
            count+=len(names)
            e.add_field(name=title,value=' · '.join(names) or 'Zatím nevybráno',inline=False)
        if intelligence is not None:
            try:
                ach=intelligence.achievements(member.id)
                earned=[r['label'] for r in ach if r['earned']]
                e.add_field(name='Soukromé odznaky',value=(' · '.join(earned) if earned else 'Zatím bez odznaků')+f' ({len(earned)}/{len(ach)}) · přehled v `/prehledy odznaky`',inline=False)
            except Exception:pass
        e.add_field(name='Správa profilu',value=f'{count} dobrovolných rolí. Tlačítkem níže je můžeš upravit. Organizační role a ocenění přiděluje tým.',inline=False)
        return validate_embed(e)

    def roles_card():
        e=embed('Přizpůsob si CYLAB','Vyber oblast, potom konkrétní roli. Před změnou uvidíš její význam a samostatné potvrzení. Role nezvyšují oprávnění a nejsou podmínkou členství.',COLOR,'COMMUNITY / ROLES')
        for title,body in [
            ('Kdo jsem','Dobrovolné označení studia, profese nebo zájmu. Nejde o ověření identity.'),
            ('Odborné oblasti','Najdi lidi s podobnými zájmy. Role nevyjadřují úroveň znalostí.'),
            ('Odebíraná oznámení','Vyber si témata, o kterých chceš dostávat upozornění, až je redakce používá.'),
            ('Bezpečnost','Bot nepřiděluje týmové, systémové, historické ani interní přístupové role.'),
        ]:e.add_field(name=title,value=body,inline=False)
        return validate_embed(e)
    async def open_roles(i):
        if not eligible(i):return await respond(i,'Výběr rolí je dostupný členům po potvrzení pravidel, mimo režim omezení.')
        if not available:return await respond(i,'Výběr rolí zatím není nakonfigurovaný. Použij Kanály a role nebo kontaktuj správce.')
        await i.response.send_message(embed=roles_card(),view=CategoryView(i.user.id),ephemeral=True,allowed_mentions=none)
    def back_button(uid):
        button=discord.ui.Button(label='Zpět k oblastem',style=discord.ButtonStyle.secondary,row=1)
        async def back(i):
            if i.user.id!=uid or not eligible(i):return await respond(i,'Tento výběr není dostupný.')
            if button.view:button.view.stop()
            await i.response.edit_message(content=None,embed=roles_card(),view=CategoryView(uid),allowed_mentions=none)
        button.callback=back
        return button

    def facts(role,g):
        return RoleFacts(role.id,role.position,role.permissions.value,role.managed,role.id==g.id)

    async def apply(i,key,desired):
        if not eligible(i):raise ValueError('Tato změna už není dostupná.')
        if key not in available:raise ValueError('Tato role není dostupná.')
        async with mutation_lock:
            g=i.guild
            # Re-read Discord state; never derive authority from names or a stale picker.
            member=await g.fetch_member(i.user.id)
            me=await g.fetch_member(bot.user.id)
            fresh={r.id:r for r in await g.fetch_roles()}
            target=fresh.get(available[key])
            if not target or g.id not in fresh:raise ValueError('Role není dostupná.')
            if member.bot or member.pending or member.is_timed_out() or not passes_gate(g,member):raise ValueError('Výběr rolí není nyní dostupný.')
            bot_roles=[fresh[x] for x in current_ids(me) if x in fresh]
            if not bot_roles:raise ValueError('Bot nemá dostupnou roli.')
            bot_top=max(bot_roles,key=lambda r:(r.position,-r.id))
            perm=0
            for r in bot_roles:perm|=r.permissions.value
            p=discord.Permissions(perm)
            # All channels, including categories and forums. Threads inherit their parent.
            overwrites=[]
            for ch in await g.fetch_channels():
                for subject,ow in ch.overwrites.items():
                    if subject.id==target.id:
                        allow,deny=ow.pair();overwrites.append((allow.value,deny.value))
            validate_change(key,roles,facts(target,g),facts(bot_top,g),p.manage_roles or p.administrator,overwrites)
            owned=target.id in current_ids(member)
            if owned==desired:return 'Role už je nastavena podle tvé volby.'
            if desired:await member.add_roles(target,reason='CYLAB: dobrovolná profilová role',atomic=True)
            else:await member.remove_roles(target,reason='CYLAB: odebrání dobrovolné profilové role',atomic=True)
            verified=await g.fetch_member(member.id)
            if (target.id in current_ids(verified))!=desired:
                raise ValueError('Discord změnu nepotvrdil. Ověř svůj profil před dalším pokusem.')
            return 'Role byla přidána.' if desired else 'Role byla odebrána.'

    class RoleConfirm(discord.ui.View):
        def __init__(self,uid,key,desired,category=None):
            super().__init__(timeout=180);self.uid=uid;self.key=key;self.desired=desired;self.category=category;self.used=False
        @discord.ui.button(label='Potvrdit změnu',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not eligible(i):return await respond(i,'Toto potvrzení není dostupné.')
            self.used=True;self.stop()
            await i.response.defer(ephemeral=True,thinking=True)
            try:msg=await apply(i,self.key,self.desired)
            except ValueError as exc:msg=str(exc)
            except discord.HTTPException:
                LOG.warning('Role mutation could not be verified')
                msg='Změnu se nepodařilo ověřit. Zkontroluj profil; neopakuj akci naslepo.'
            v=discord.ui.View(timeout=180)
            v.add_item(back_button(self.uid))
            if self.category and self.category in GROUPS:
                same=discord.ui.Button(label='Další role v této oblasti',style=discord.ButtonStyle.primary,row=1)
                async def same_cb(ev):
                    if ev.user.id!=self.uid or not eligible(ev):return await respond(ev,'Tento výběr není dostupný.')
                    try:fresh_m=await ev.guild.fetch_member(ev.user.id);owned=current_ids(fresh_m)
                    except (discord.HTTPException,ValueError):owned=current_ids(ev.user)
                    e2=embed(GROUPS[self.category][0],'Vyber další roli v této oblasti.',COLOR,'COMMUNITY / ROLES')
                    v2=discord.ui.View(timeout=180);v2.add_item(RoleSelect(self.uid,self.category,owned));v2.add_item(back_button(self.uid))
                    v.stop();await ev.response.edit_message(content=None,embed=validate_embed(e2),view=v2,allowed_mentions=none)
                same.callback=same_cb;v.add_item(same)
            prof=discord.ui.Button(label='Můj profil',style=discord.ButtonStyle.secondary,row=1)
            async def prof_cb(ev):
                if ev.user.id!=self.uid or not eligible(ev):return await respond(ev,'Profil není dostupný.')
                try:fresh_m=await ev.guild.fetch_member(ev.user.id)
                except discord.HTTPException:fresh_m=ev.user
                await ev.response.send_message(embed=profile(fresh_m),view=WelcomeView(),ephemeral=True,allowed_mentions=none)
            prof.callback=prof_cb;v.add_item(prof)
            await i.followup.send(msg,view=v,ephemeral=True,allowed_mentions=none)
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Toto potvrzení není dostupné.')
            self.used=True;self.stop()
            if not eligible(i):return await respond(i,'Tento výběr není dostupný.')
            await i.response.edit_message(content='Změna zrušena.',embed=roles_card(),view=CategoryView(self.uid),allowed_mentions=none)

    class RoleSelect(discord.ui.Select):
        def __init__(self,uid,category,owned,show_all=False):
            source=GROUPS if show_all else COMPACT_GROUPS
            self.uid=uid;self.category=category;self.show_all=show_all
            self.keys=tuple(k for k in source[category][1] if k in available)
            super().__init__(placeholder='Vyber jednu roli',min_values=1,max_values=1,
                options=[discord.SelectOption(label=label(k),value=k,description='Máš tuto roli · nabídne odebrání' if available[k] in owned else 'Nemáš tuto roli · nabídne přidání') for k in self.keys])
        async def callback(self,i):
            if i.user.id!=self.uid or not eligible(i) or self.values[0] not in self.keys:return await respond(i,'Tento výběr není dostupný.')
            key=self.values[0];desired=available[key] not in current_ids(i.user)
            e=embed('Potvrzení změny',('Přidat' if desired else 'Odebrat')+' roli **'+label(key)+'**?',COLOR,'COMMUNITY / ROLES')
            e.add_field(name='Dopad',value='Změní se pouze tato dobrovolná role. Ostatní role a oprávnění zůstanou beze změny. Bot ještě ověří bezpečnost role přímo v Discordu.',inline=False)
            if self.view:self.view.stop()
            await i.response.edit_message(content=None,embed=validate_embed(e),view=RoleConfirm(self.uid,key,desired,self.category if self.category in GROUPS else None))

    class CategorySelect(discord.ui.Select):
        def __init__(self,uid,show_all=False):
            self.uid=uid;self.show_all=show_all
            source=GROUPS if show_all else COMPACT_GROUPS
            super().__init__(placeholder='Vyber oblast',options=[discord.SelectOption(label=title,value=k,description=f'{sum(n in available for n in names)} dostupných rolí') for k,(title,names) in source.items() if any(n in available for n in names)])
        async def callback(self,i):
            source=GROUPS if self.show_all else COMPACT_GROUPS
            category=self.values[0]
            if i.user.id!=self.uid or not eligible(i) or category not in source or not any(k in available for k in source[category][1]):return await respond(i,'Tento výběr není dostupný.')
            e=embed(source[category][0],'Vyber jednu roli. Další změnu provedeš opět přes /role; můžeš mít více odborných i notifikačních rolí současně.',COLOR,'COMMUNITY / ROLES')
            v=discord.ui.View(timeout=180);v.add_item(RoleSelect(self.uid,category,current_ids(i.user),show_all=self.show_all));v.add_item(back_button(self.uid))
            if self.view:self.view.stop()
            await i.response.edit_message(content=None,embed=validate_embed(e),view=v)

    class CategoryView(discord.ui.View):
        def __init__(self,uid,show_all=False):
            super().__init__(timeout=180)
            self.add_item(CategorySelect(uid,show_all=show_all))

    class WelcomeView(discord.ui.View):
        """Public persistent entry point; all personal content is ephemeral."""
        def __init__(self):super().__init__(timeout=None)
        @discord.ui.button(label='Jak začít',style=discord.ButtonStyle.primary,custom_id='polygon:community:start:v1')
        async def start(self,i,button):
            if not check_guild(i) or i.user.bot:return await respond(i,'Pouze na CYLAB.')
            await i.response.send_message(view=guide(i),ephemeral=True,allowed_mentions=none)
        @discord.ui.button(label='Vybrat role',style=discord.ButtonStyle.secondary,custom_id='polygon:community:roles:v1')
        async def role(self,i,button):await open_roles(i)
        @discord.ui.button(label='Otevřít CYLAB',style=discord.ButtonStyle.secondary,custom_id='polygon:community:navigator:v1')
        async def navigator(self,i,button):
            if not eligible(i):return await respond(i,'Rozcestník je dostupný po dokončení vstupu.')
            if open_navigator is None:return await respond(i,'Otevři /cylab.')
            await open_navigator(i)

    @bot.tree.command(name='zacni',description='Osobní průvodce prvními kroky na CYLAB',guild=guild)
    async def start_command(i:discord.Interaction):
        if not check_guild(i) or i.user.bot:return await respond(i,'Pouze na CYLAB.')
        await i.response.send_message(view=guide(i),ephemeral=True,allowed_mentions=none)

    @bot.tree.command(name='role',description='Vybrat nebo odebrat dobrovolnou profilovou roli',guild=guild)
    async def role_command(i:discord.Interaction):await open_roles(i)

    @bot.tree.command(name='profil',description='Soukromý přehled tvých dobrovolných rolí',guild=guild)
    async def profile_command(i:discord.Interaction):
        if not eligible(i):return await respond(i,'Profil je dostupný po dokončení vstupu, mimo režim omezení.')
        await i.response.send_message(embed=profile(i.user),view=WelcomeView(),ephemeral=True,allowed_mentions=none)

    return WelcomeView


async def sync_welcome_panel(g,installer,channel_id,view_factory):
    """Attach controls to the exact installer message, without altering its content."""
    try:
        if channel_id is None:return 'not-configured'
        state=json.loads((Path(installer)/'state'/f'{g.id}-server.json').read_text())
        mid=state.get('messages',{}).get('welcome')
        if not mid:return 'not-configured'
        if str(state.get('channels',{}).get('welcome'))!=str(channel_id):
            return 'state-mismatch'
        ch=g.get_channel(channel_id)
        if not isinstance(ch,discord.TextChannel) or ch.guild.id!=g.id:return 'channel-unavailable'
        m=await ch.fetch_message(int(mid))
        if m.author.id!=g.me.id or m.webhook_id is not None or not any(e.footer.text in WELCOME_FOOTERS for e in m.embeds):
            return 'unmanaged-message'
        if any(not getattr(row,'children',None) for row in m.components):return 'custom-components-preserved'
        components=[child for row in m.components for child in getattr(row,'children',())]
        ids={getattr(child,'custom_id',None) for child in components}
        if (m.components and not components) or ids-WELCOME_IDS or len(ids)!=len(components):
            return 'custom-components-preserved'
        if ids==WELCOME_IDS:return 'already-current'
        await m.edit(view=view_factory(),allowed_mentions=discord.AllowedMentions.none())
        return 'updated'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,discord.HTTPException):
        LOG.warning('Welcome panel could not be reconciled; existing message preserved')
        return 'unavailable'
