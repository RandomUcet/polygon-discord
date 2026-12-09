"""Personal onboarding and self-role controls. No extra privileged intents."""
import asyncio
import logging
import json
from pathlib import Path
import discord
from community_roles import GROUPS, label, mapped_roles, RoleFacts, validate_change
from verification_grant import raw_ids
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

    def personal_layout(title,body,controls,*,accent=GRAPHITE):
        view=discord.ui.LayoutView(timeout=180)
        view.add_item(v2_container(v2_text('-# CYLAB / OSOBNÍ PROSTOR\n## '+title),
            *[v2_text(line) for line in body],v2_sep(),*controls,accent=accent))
        return view

    def profile(i):
        uid=i.user.id
        owned=current_ids(i.user)
        body=['Tvé dobrovolné role · viditelnost podle nastavení Discordu.']
        count=0
        for title,keys in GROUPS.values():
            names=[label(k) for k in keys if k in available and available[k] in owned]
            count+=len(names)
            if any(k in available for k in keys):
                body.append('**'+title+'**\n'+(' · '.join(names) or 'Nevybráno'))
        if intelligence is not None:
            try:
                ach=intelligence.achievements(uid)
                earned=[r['label'] for r in ach if r['earned']]
                body.append('**Soukromé odznaky**\n'+(' · '.join(earned) if earned else 'Zatím bez odznaků')+f' ({len(earned)}/{len(ach)})')
            except Exception:
                body.append('Odznaky se nepodařilo načíst.')
        body.append(f'-# Dobrovolné role: {count}. Organizační role a ocenění spravuje tým.')
        buttons=[]
        if available:
            edit=discord.ui.Button(label='Upravit role',style=discord.ButtonStyle.primary)
            async def edit_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Profil není dostupný.')
                await open_roles(ev)
            edit.callback=edit_cb;buttons.append(edit)
        refresh=discord.ui.Button(label='Obnovit')
        async def reload(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Profil není dostupný.')
            await ev.response.edit_message(view=profile(ev),allowed_mentions=none)
            view.stop()
        refresh.callback=reload;buttons.append(refresh)
        view=personal_layout('Můj profil',body,[discord.ui.ActionRow(*buttons)],accent=SIGNAL_ORANGE)
        return view

    async def open_roles(i):
        if not eligible(i):return await respond(i,'Výběr rolí je dostupný členům po potvrzení pravidel, mimo režim omezení.')
        if not available:return await respond(i,'Výběr rolí zatím není nakonfigurovaný. Kontaktuj správce.')
        await i.response.send_message(view=category_view(i),ephemeral=True,allowed_mentions=none)

    def facts(role,g):
        return RoleFacts(role.id,role.position,role.permissions.value,role.managed,role.id==g.id)

    async def apply(i,key,desired):
        if not eligible(i):raise ValueError('Tato změna už není dostupná.')
        if key not in available:raise ValueError('Tato role není dostupná.')
        async with mutation_lock:
            g=i.guild
            # Use raw REST role IDs and ACLs: cached Discord role objects may omit unresolved entries.
            member=await asyncio.wait_for(g.fetch_member(i.user.id),timeout=15)
            me=await asyncio.wait_for(g.fetch_member(bot.user.id),timeout=15)
            role_rows=await asyncio.wait_for(g.fetch_roles(),timeout=15)
            fresh={r.id:r for r in role_rows}
            target=fresh.get(available[key])
            if not target or g.id not in fresh or len(fresh)!=len(role_rows):raise ValueError('Role není dostupná.')
            if member.id!=i.user.id or me.id!=bot.user.id or not me.bot:
                raise ValueError('Identita člena nebo bota nesouhlasí.')
            if member.bot or member.pending or member.is_timed_out() or not passes_gate(g,member):raise ValueError('Výběr rolí není nyní dostupný.')
            member_ids=raw_ids(member,fresh,g.id)
            bot_roles=[fresh[x] for x in raw_ids(me,fresh,g.id)]
            bot_top=max(bot_roles,key=lambda r:(r.position,-r.id))
            perm=0
            for r in bot_roles:perm|=r.permissions.value
            p=discord.Permissions(perm)
            overwrites=[];seen=set()
            for ch in await asyncio.wait_for(g.fetch_channels(),timeout=30):
                raw=getattr(ch,'_overwrites',None)
                if ch.guild.id!=g.id or ch.id in seen or raw is None:
                    raise ValueError('Kanálová oprávnění nelze ověřit.')
                seen.add(ch.id)
                for ow in raw:
                    if ow.id==target.id and ow.is_role():
                        overwrites.append((ow.allow,ow.deny))
            validate_change(key,roles,facts(target,g),facts(bot_top,g),p.manage_roles or p.administrator,overwrites)
            owned=target.id in member_ids
            if owned==desired:return 'Role už je nastavena podle tvé volby.'
            if not passes_gate(g,member):raise ValueError('Výběr rolí není nyní dostupný.')
            try:
                if desired:await asyncio.wait_for(member.add_roles(target,reason='CYLAB: dobrovolná profilová role',atomic=True),timeout=15)
                else:await asyncio.wait_for(member.remove_roles(target,reason='CYLAB: odebrání dobrovolné profilové role',atomic=True),timeout=15)
            except (discord.HTTPException,asyncio.TimeoutError):
                LOG.warning('Profile role write requires readback')
            # A lost response is not a reason to repeat a mutation.
            try:verified=await asyncio.wait_for(g.fetch_member(member.id),timeout=15)
            except (discord.HTTPException,asyncio.TimeoutError):
                raise ValueError('Discord změnu nepotvrdil. Ověř svůj profil před dalším pokusem.') from None
            if verified.id!=member.id or verified.bot or verified.pending or (target.id in raw_ids(verified,fresh,g.id))!=desired:
                raise ValueError('Discord změnu nepotvrdil. Ověř svůj profil před dalším pokusem.')
            return 'Role byla přidána.' if desired else 'Role byla odebrána.'

    def category_view(i):
        uid=i.user.id
        owned=current_ids(i.user)
        choices=[discord.SelectOption(label=title,value=k,
                    description=f'{sum(available[n] in owned for n in names if n in available)}/{sum(n in available for n in names)} vybráno')
                 for k,(title,names) in GROUPS.items() if any(n in available for n in names)]
        selector=discord.ui.Select(placeholder='Vyber oblast',options=choices)
        async def choose(ev):
            key=selector.values[0]
            if ev.user.id!=uid or not eligible(ev) or key not in GROUPS or not any(n in available for n in GROUPS[key][1]):
                return await respond(ev,'Tento výběr není dostupný.')
            await ev.response.edit_message(view=role_view(ev,key),allowed_mentions=none)
            view.stop()
        selector.callback=choose
        view=personal_layout('Přizpůsob si CYLAB',[
            'Zájmy, studium a odběry oznámení. Vyber oblast; další změnu vždy potvrdíš samostatně.',
            '-# Role jsou dobrovolné. Neudělují interní přístup ani odbornou kvalifikaci.'
        ],[discord.ui.ActionRow(selector)],accent=SIGNAL_ORANGE)
        return view

    def back_button(uid):
        button=discord.ui.Button(label='Zpět k oblastem')
        async def back(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Tento výběr není dostupný.')
            await ev.response.edit_message(view=category_view(ev),allowed_mentions=none)
            if button.view:button.view.stop()
        button.callback=back
        return button

    def role_view(i,category):
        uid=i.user.id;owned=current_ids(i.user)
        title,names=GROUPS[category]
        keys=tuple(k for k in names if k in available)
        selected=[label(k) for k in keys if available[k] in owned]
        selector=discord.ui.Select(placeholder='Vyber roli',options=[
            discord.SelectOption(label=label(k),value=k,description='Vybráno · odebrat' if available[k] in owned else 'Nevybráno · přidat')
            for k in keys])
        async def choose(ev):
            if ev.user.id!=uid or not eligible(ev) or selector.values[0] not in keys:return await respond(ev,'Tento výběr není dostupný.')
            key=selector.values[0]
            await ev.response.edit_message(view=confirmation(ev,category,key,available[key] not in current_ids(ev.user)),allowed_mentions=none)
            view.stop()
        selector.callback=choose
        view=personal_layout(title,['**Vybrané role**\n'+(' · '.join(selected) or 'Zatím žádné'),
            'Vyber jednu roli pro přidání nebo odebrání.'],[discord.ui.ActionRow(selector),discord.ui.ActionRow(back_button(uid))])
        return view

    def confirmation(i,category,key,desired):
        uid=i.user.id;used=False
        confirm=discord.ui.Button(label='Přidat roli' if desired else 'Odebrat roli',
                                 style=discord.ButtonStyle.primary if desired else discord.ButtonStyle.danger)
        cancel=discord.ui.Button(label='Zrušit')
        async def submit(ev):
            nonlocal used
            if used or ev.user.id!=uid or not eligible(ev):return await respond(ev,'Toto potvrzení není dostupné.')
            used=True;view.stop()
            await ev.response.defer(ephemeral=True,thinking=True)
            try:msg=await apply(ev,key,desired)
            except ValueError as exc:msg=str(exc)
            except (discord.HTTPException,asyncio.TimeoutError):
                LOG.warning('Role mutation could not be verified')
                msg='Změnu se nepodařilo ověřit. Zkontroluj profil; neopakuj akci naslepo.'
            back=back_button(uid)
            same=discord.ui.Button(label='Další role v této oblasti',style=discord.ButtonStyle.primary)
            async def same_cb(j):
                if j.user.id!=uid or not eligible(j):return await respond(j,'Tento výběr není dostupný.')
                await j.response.edit_message(view=role_view(j,category),allowed_mentions=none)
                result.stop()
            same.callback=same_cb
            prof=discord.ui.Button(label='Můj profil')
            async def prof_cb(j):
                if j.user.id!=uid or not eligible(j):return await respond(j,'Profil není dostupný.')
                await j.response.edit_message(view=profile(j),allowed_mentions=none)
                result.stop()
            prof.callback=prof_cb
            result=personal_layout('Výsledek změny',['**'+label(key)+'**',msg],[discord.ui.ActionRow(back,same,prof)])
            await ev.followup.send(view=result,ephemeral=True,allowed_mentions=none)
        async def cancel_cb(ev):
            nonlocal used
            if used or ev.user.id!=uid or not eligible(ev):return await respond(ev,'Toto potvrzení není dostupné.')
            used=True
            await ev.response.edit_message(view=category_view(ev),allowed_mentions=none)
            view.stop()
        confirm.callback=submit;cancel.callback=cancel_cb
        view=personal_layout('Potvrzení změny',[
            ('Přidat' if desired else 'Odebrat')+' roli **'+label(key)+'**?',
            'Bot před změnou ověří oprávnění role přímo v Discordu. Ostatní role nebudou změněny.'
        ],[discord.ui.ActionRow(confirm,cancel)],accent=SIGNAL_ORANGE)
        return view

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
        await i.response.send_message(view=profile(i),ephemeral=True,allowed_mentions=none)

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
