"""Compact private navigator and read-only operator permission diagnostics."""
import discord,math
from discord import app_commands
from navigator import SECTIONS,capabilities,missing_permissions
from design import command_links,validate_embed,footer,GOLD

def register(bot,guild,roles,channels,state,embed,respond,check_guild,observatory):
    none=discord.AllowedMentions.none()
    def eligible(i):
        return check_guild(i) and not i.user.bot and not i.user.pending
    def snapshot(i):
        visible=set();writable=set();objects={}
        for k,cid in channels.items():
            c=i.guild.get_channel(cid)
            if not isinstance(c,(discord.TextChannel,discord.ForumChannel,discord.VoiceChannel)):continue
            if c.guild.id!=guild.id:continue
            p=c.permissions_for(i.user)
            if p.view_channel:
                visible.add(k);objects[k]=c
                if isinstance(c,discord.TextChannel) and p.send_messages and i.guild.me and c.permissions_for(i.guild.me).send_messages:writable.add(k)
        active=bool(state.get('voice_category') and state.get('voice_entry'))
        sections,team=capabilities({r.id for r in i.user.roles},i.user.id==i.guild.owner_id,roles,visible,writable,bot.installed,not i.user.is_timed_out(),active)
        return sections,team,visible,objects,active
    def link(objects,*keys):
        return ' · '.join(objects[k].mention for k in keys if k in objects)
    def render(i,key):
        sections,team,visible,objects,active=snapshot(i)
        if key not in sections:key='start'
        s=SECTIONS[key]
        e=embed('Polygon | '+s.label,s.description,s.color,'NAVIGATOR')
        def field(name,value,links=''):
            e.add_field(name=name,value=command_links(value,getattr(bot,'command_ids',{}))+('\n'+links if links else ''),inline=False)
        if not bot.installed:field('Provozní stav','Bot zatím nedokončil inicializaci. Některé služby nebudou dostupné.')
        if i.user.is_timed_out():field('Omezení účtu','Některé interakce jsou při timeoutu nedostupné.')
        if key=='start':
            field('Začni tady','**/zacni** — průvodce prvními kroky.',link(objects,'rules','directory'))
            field('Tvůj profil','**/role** — dobrovolné zájmy a oznámení.\n**/profil** — přehled tvých rolí.')
            field('Můj pokrok','**/prehledy moje** — osobní souhrn.\n**/prehledy odznaky** — soukromá ocenění.')
            if 'general' in visible:field('Potkej ostatní','Představ se, sdílej projekty nebo se zapoj do diskuse.',link(objects,'general','intro','show'))
        elif key=='learn':
            if 'help' in visible:field('Poradna','Zeptej se komunity, pokud potřebuješ poradit.',link(objects,'help'))
            if 'archive' in visible:field('Znalostní katalog','**/znalosti hledat** — schválené materiály.\n**/znalosti pridat** — vlastní zdroj.\n**/znalosti upravit** — oprava vráceného návrhu.',link(objects,'archive'))
            if 'challenges' in visible:field('Challenge Engine','**/vyzvy prehled** — praktické výzvy.\n**/vyzvy moje** — soukromý pokrok.',link(objects,'challenges'))
        elif key=='lab':
            if visible&{'projects','development','journal'}:field('Tvoříme společně','Projekty, vývoj a poznatky z laboratoře.',link(objects,'projects','development','journal'))
            if 'labaccess' in visible:field('Open Lab','**/ticket** — zvol Laboratoř a přístup. Žádost sama neuděluje přístup.',link(objects,'labaccess'))
            if visible&{'cyris','cylab'}:field('Interní projekty','Viditelné projektové kanály podle tvého přístupu.',link(objects,'cyris','cylab'))
            field('Infrastruktura','Provozní přehled je neveřejný. Dostupnost integrací ověřuje vlastník serveru.')
        elif key=='community':
            if visible&{'show','discussion','development','general'}:field('Starboard','**/oceneni prehled** — oceněné příspěvky.\n**/oceneni nominovat** — nominuj hodnotný příspěvek.\n**/oceneni moje** — souhlas autora.')
            if 'suggestions' in visible:field('Nápady','**/napady prehled** — návrhy a hlasování.\n**/napady pridat** — vlastní podnět.',link(objects,'suggestions'))
            if 'events' in visible:field('Akce a příležitosti','**/akce prehled** · **/akce prilezitosti** — bezplatné akce.\n**/akce discord** — nativní události a podmínky pořadatele.\n**/akce moje** — registrace.\n**/akce upozorneni** — dobrovolné DM.',link(objects,'events'))
            if 'opportunities' in visible:field('Příležitosti','Školy, spolupráce a komunitní příležitosti.',link(objects,'opportunities'))
            field('Dynamic Voice','**/voice panel** — ovládání místnosti.' if active else 'Zatím neaktivováno vlastníkem serveru.')
        elif key=='support':
            field('Community Desk','**/ticket** — pomoc, bezpečnost, spolupráce nebo laboratoř. Citlivé údaje nevkládej do veřejného kanálu.')
            field('V existujícím ticketu','**/ticket-info** — stav.\n**/desk historie** — historie.\n**/desk uzavrit** / **/desk otevrit** — změna stavu.')
            field('Moderátorská rozhodnutí','**/moderace moje** — vlastní případy.\n**/moderace odvolani** — požádej o nové posouzení.')
            field('Dostupnost','**/stav** — stav tohoto bota, nikoli pohotovost moderátorů.')
        elif key=='team':
            if 'moderation' in team:field('Moderace a podpora','**/prehledy moderace** — pracovní přehled.\n**/moderace fronta** · **/moderace zasah** · **/moderace naprava**\n**/guard fronta** · **/guard pravidla**\n**/ticket-fronta** · **/desk prehled** · **/desk moderace**')
            if 'knowledge' in team:field('Znalostní redakce','**/znalosti fronta**')
            if 'challenges' in team:field('Vzdělávací tým','**/vyzvy fronta** · **/vyzvy pripravit**')
            if 'events' in team:field('Pořádání akcí','**/akce pripravit** · **/akce fronta**')
            if 'ideas' in team:field('Komunitní návrhy','**/napady fronta** · **/napady rozhodnout**')
            if 'editorial' in team:field('Redakce','**/redakce** · **/redakcni-fronta** · **/moje-clanky**')
            if 'observatory' in team:field('Observatory','**/observatory fronta** · **/observatory stav**')
            if 'control' in team and i.user.id!=i.guild.owner_id:field('Diagnostika','**/system kontrola** — globální diagnostika dostupná správci.')
        elif key=='control':
            field('Provoz','**/system kontrola** · **/system sluzby**\n**/system infrastruktura** · **/system automatizace**')
            field('Bezpečnost','**/system opravneni** · **/guard pravidla**\n**/guard nastavit** · **/guard reakce** · **/guard odkazy**')
            field('Audit a soukromí','**/system audit** · **/system audit-aktivovat**\n**/system audit-pauza** · **/system retence**')
            field('Community Intelligence','**/prehledy souhrn** · **/prehledy provoz**\n**/prehledy digest** — automatické souhrny do DM.')
        field('Orientace','Nabídka vychází z aktuálně dostupného stavu Discordu. Každá akce má vlastní kontrolu oprávnění.')
        return validate_embed(e),key,sections
    class Navigation(discord.ui.View):
        def __init__(self,uid,key,sections):
            super().__init__(timeout=300);self.uid=uid
            options=[discord.SelectOption(label=s.label,value=k,description=s.description[:100],emoji=s.icon,default=k==key) for k,s in SECTIONS.items() if k in sections]
            select=discord.ui.Select(placeholder='Přejít do jiné části Polygonu',options=options)
            async def chosen(i):
                if i.user.id!=self.uid or not eligible(i):return await respond(i,'Tento rozcestník není dostupný.')
                e,current,available=render(i,select.values[0])
                self.stop()
                await i.response.edit_message(embed=e,view=Navigation(self.uid,current,available),allowed_mentions=none)
            select.callback=chosen;self.add_item(select)
            refresh=discord.ui.Button(label='Obnovit',emoji='🔄',style=discord.ButtonStyle.secondary,row=1)
            async def reload(i):
                if i.user.id!=self.uid or not eligible(i):return await respond(i,'Tento rozcestník není dostupný.')
                e,current,available=render(i,key)
                self.stop()
                await i.response.edit_message(embed=e,view=Navigation(self.uid,current,available),allowed_mentions=none)
            refresh.callback=reload;self.add_item(refresh)
    async def open_nav(i):
        if not eligible(i):return await respond(i,'Rozcestník je dostupný členům Polygonu po dokončení vstupu.')
        e,key,sections=render(i,'start')
        await i.response.send_message(embed=e,view=Navigation(i.user.id,key,sections),ephemeral=True,allowed_mentions=none)
    def admin(i):
        return eligible(i) and not i.user.is_timed_out() and (i.user.id==i.guild.owner_id or roles.get('Administrator') in {r.id for r in i.user.roles})
    group=app_commands.Group(name='system',description='Provozní kontrola Polygon Bota')
    @group.command(name='kontrola',description='Neveřejný přehled globálních práv bota a konfigurace')
    async def diagnostics(i:discord.Interaction):
        if not admin(i):return await respond(i,'Diagnostika je dostupná správci.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            member=await i.guild.fetch_member(i.user.id)
            me=await i.guild.fetch_member(bot.user.id)
        except discord.HTTPException:return await respond(i,'Aktuální členství nelze ověřit.')
        if member.bot or member.pending or member.is_timed_out() or (member.id!=i.guild.owner_id and roles.get('Administrator') not in {r.id for r in member.roles}):
            return await respond(i,'Oprávnění již není dostupné.')
        e=embed('Polygon | Control Centre','Diagnostika globálních práv, nikoliv kompletní audit oprávnění kanálů a hierarchie rolí.',GOLD,'SYSTEM / PREFLIGHT')
        p=me.guild_permissions
        if p.administrator:e.add_field(name='Administrator',value='Bot má Administrator. Výsledky níže nejsou důkazem provozu s minimálními oprávněními.',inline=False)
        for label,missing in missing_permissions(p).items():
            e.add_field(name=label,value='Globální bity dostupné' if not missing else 'Chybí: '+', '.join(missing),inline=False)
        e.add_field(name='Inicializace',value='Dokončena' if bot.installed else 'Nedokončena')
        e.add_field(name='Gateway',value=f'{round(bot.latency*1000)} ms' if bot.is_ready() and math.isfinite(bot.latency) else 'Neověřeno')
        e.add_field(name='Observatory',value='Povoleno konfigurací' if observatory() else 'Vypnuto konfigurací')
        e.add_field(name='Dynamic Voice',value='ID zapsána; živý stav vyžaduje kontrolu' if state.get('voice_entry') and state.get('voice_category') else 'Neaktivováno')
        e.add_field(name='Další postup',value='Před odebráním Administrator ověř skutečná ACL kanálů, hierarchii rolí a jednotlivé operace v odděleném testovacím serveru.',inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
    bot.tree.add_command(group,guild=guild)
    return open_nav


def safe_ticket_panel(message,bot_id):
    """Only known bot-authored embed/select panels; preserve unknown custom additions."""
    if message.author.id!=bot_id or message.webhook_id is not None or message.content or message.attachments:return False
    if len(message.embeds)!=1:return False
    e=message.embeds[0]
    if e.title!='Community Desk | Jak ti můžeme pomoci?':return False
    if e.footer.text!=footer('COMMUNITY SERVICES / 01'):return False
    if any(not getattr(row,'children',None) for row in message.components):return False
    children=[child for row in message.components for child in row.children]
    return len(children)<=1 and all(getattr(c,'custom_id',None)=='polygon:ticket:open:v1' for c in children)
