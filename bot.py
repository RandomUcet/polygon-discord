import asyncio, logging, os, sys, math, sqlite3
from editorial import Editorial
from editorial_delivery import receipt_footer,matches as matches_delivery,matches_any as matches_any_delivery
from publication_hooks import PublicationHooks,IDENTITIES
from publication_access import PublicationAccess
from publications import (
    article_reconciliation_candidates,
    editorial_briefing,
    editorial_queue_layout,
    render_article_embed,
    render_article_embed_v1,
)
from design import embed, footer, GOLD as ACCENT, command_index, panel_lines, panels_complete, validate_embed, command_links
from audit_stream import AuditStream
from audit_stream_ui import AuditService
from audit_sources import Sources
from audit_retention import Retention,RetentionService
from guard import Guard
from guard_containment import Containment,ContainmentService
from guard_ui import GuardService
from guard_reactions import Reactions
from worker_health import WorkerHealth, stop_workers
from identity import IdentityStore, IdentityService, ProfileCatalog, health_state
from identity_ui import register as register_identity
from worker_health_ui import register as register_worker_health
from navigator_ui import register as register_navigator, safe_ticket_panel, register_control_centre
from directory_ui import register as register_directory, visible_public_channels
from spark import SparkStore, SparkIntelligence
from spark_ui import register as register_spark
from verification_service import VerificationStore, VerificationService
from entry_panels import EntryPanels
from permission_audit_ui import register as register_permission_audit
from challenges import Challenges
from challenge_ui import register as register_challenges, sync_challenge_panel
from learning import Learning
from learning_ui import register as register_learning
from observatory import Observatory
from observatory_ui import ObservatoryService
from events import Events
from opportunities import Opportunities
from opportunities_ui import register as register_opportunities
from opportunities_access import opportunities_visible
from event_notifications import Notices
from event_notifications_ui import NotificationService
from events_ui import register as register_events, sync_events_panel
from voice import VoiceRooms
from voice_ui import DynamicVoice
from culture import Culture
from recognition import Recognition
from intelligence import Intelligence
from digests import Digests
from digest_ui import DigestService
from gateway import Gateway,config as gateway_config
from gateway_ui import register as register_gateway
from intelligence_ui import register as register_intelligence
from recognition_ui import register as register_recognition
from culture_ui import register as register_culture, sync_ideas_panel
from desk import Desk, PHASES, PRIORITIES, ROUTING, SPECIALISTS, route_ids,CATEGORY_LIMIT,category_usage
from desk_ui import register as register_desk, ticket_acl, detect_acl, service_staff, verified_queue_actor, queue_rows, queue_page, case_override
from desk import desk_base_ids,case_base_ids,desk_rank,blocks_case_lane
from moderation import Moderation
from moderation_ui import register as register_moderation
from knowledge import Knowledge
from knowledge_ui import register as register_knowledge
from community_ui import register as register_community, sync_welcome_panel
from pathlib import Path
import discord
from discord import app_commands
from discord.ext import tasks
from discord_channel_compat import install_channel_compat
from core import *
from experience import VERSION, SERVICES, STATUS, EDITORIAL, valid_source
from service_status import status_layout
LOG=logging.getLogger('polygon')
GUILD_ID=int(os.environ.get('POLYGON_GUILD', GUILD))
GUILD_OBJ=discord.Object(id=GUILD_ID)
INSTALL=Path(os.environ['POLYGON_INSTALLER'])
ROLES, CHANNELS=load_install(INSTALL,GUILD_ID)
STATE=State(Path(os.environ.get('POLYGON_DATA','data'))/'state.json',GUILD_ID)
CASES=Desk(Path(os.environ.get('POLYGON_DATA','data'))/'cases.sqlite3')
ARTICLES=Editorial(Path(os.environ.get('POLYGON_DATA','data'))/'editorial.sqlite3')
KNOWLEDGE=Knowledge(Path(os.environ.get('POLYGON_DATA','data'))/'knowledge.sqlite3')
MODERATION=Moderation(Path(os.environ.get('POLYGON_DATA','data'))/'moderation.sqlite3')
MODERATION.recover()
CULTURE=Culture(Path(os.environ.get('POLYGON_DATA','data'))/'culture.sqlite3')
VOICE_ROOMS=VoiceRooms(Path(os.environ.get('POLYGON_DATA','data'))/'voice.sqlite3')
EVENTS=Events(Path(os.environ.get('POLYGON_DATA','data'))/'events.sqlite3')
CHALLENGES=Challenges(Path(os.environ.get('POLYGON_DATA','data'))/'challenges.sqlite3')
WELCOME=os.environ.get('POLYGON_WELCOME','0')=='1'
AUDIT_MEMBERS=os.environ.get('POLYGON_AUDIT_MEMBERS','0')=='1'
MOD_GUARD=os.environ.get('POLYGON_MOD_GUARD','0')=='1'
GUARD_LINKS=os.environ.get('POLYGON_GUARD_LINKS','0')=='1'
NO_MENTIONS=discord.AllowedMentions.none()


class CYLAB(discord.Client):
    def __init__(self):
        install_channel_compat()
        intents=discord.Intents.none();intents.guilds=True;intents.members=WELCOME or AUDIT_MEMBERS;intents.voice_states=True;intents.guild_messages=True;intents.invites=True;intents.message_content=GUARD_LINKS
        super().__init__(intents=intents,allowed_mentions=NO_MENTIONS,member_cache_flags=discord.MemberCacheFlags(voice=True,joined=AUDIT_MEMBERS),chunk_guilds_at_startup=False)
        self.tree=app_commands.CommandTree(self); self.lock=asyncio.Lock();self.installed=False;self.command_ids={};self.panel_results={};self.panel_checked_at=None
    async def setup_hook(self):
        self.add_view(TicketPanel()); self.add_view(ClosePanel()); self.add_view(WelcomeView()); self.add_view(IdeasPanel()); self.add_view(EventsPanel()); self.add_view(ChallengePanel()); self.add_view(ChallengePanel.ForumView())
        self.add_view(KnowledgePanel()); self.add_view(OpportunitiesPanel()); self.add_view(OpenLabPanel()); self.add_view(RulesPanel()); self.add_view(DirectoryPanel()); self.add_view(VERIFICATION.panel_view())
        # Never sync global commands or touch another guild.
        self.command_ids=command_index(await self.tree.sync(guild=GUILD_OBJ))
    async def on_ready(self):
        try:
            async with self.lock:
                if not self.installed:
                    g=self.get_guild(GUILD_ID)
                    if not g: raise RuntimeError('Bot není na cílovém serveru')
                    await sync_all_panels(g)
                    if not panels_complete(self.panel_results):LOG.warning('Některé panely nejsou ověřeny nebo byly zachovány na žádost správce. Zkontroluj /stav.')
                    await GUARD.refresh_invites(g)
                    self.installed=True
            if has_legacy_stats() and not stats.is_running():stats.start()
            if not presence_worker.is_running():presence_worker.start()
            if not profile_worker.is_running():profile_worker.start()
            if not audit_worker.is_running():audit_worker.start()
            if not retention_worker.is_running():retention_worker.start()
            if not digest_worker.is_running():digest_worker.start()
            if any(e.url for e in GATEWAY.endpoints.values()) and not gateway_worker.is_running():gateway_worker.start()
            if NOTIFICATIONS.enabled and not notification_worker.is_running():notification_worker.start()
            if not voice_worker.is_running():voice_worker.start()
            if OBSERVATORY.enabled and not observatory_worker.is_running():observatory_worker.start()
            if SPARK.is_background_active() and not spark_worker.is_running():spark_worker.start()
            if not editorial_worker.is_running():
                ARTICLES.recover();editorial_worker.start()
        except Exception:
            LOG.exception('Inicializace selhala. Ukončuji; stav zůstává uložen.')
            await self.close();raise
        LOG.info('CYLAB ONLINE / version %s / guild %s',VERSION,GUILD_ID)
    async def close(self):
        await stop_workers([*WORKERS.values(),presence_worker,profile_worker])
        await super().close()
    async def on_disconnect(self):
        IDENTITY.last=None
        VOICE_ROOMS.reset_observations()
        GUARD_STORE.reset()
        GUARD.invites.reset()
    async def on_voice_state_update(self,member,before,after):
        AUDIT.voice_change(member,before,after)
        await VOICE.joined(member,before,after)
    async def on_message(self,message):
        if not GUARD_STORE.rules().get('flood',{}).get('enabled'):
            AUDIT.message(message)
        ids=GUARD.message(message) or []
        for cid in ids:await GUARD_REACTIONS.apply(message.guild,cid)
    async def on_message_edit(self,before,after):GUARD.edited(before,after)
    async def on_raw_message_edit(self,payload):AUDIT.raw_message(payload,'message_edit')
    async def on_raw_message_delete(self,payload):AUDIT.raw_message(payload,'message_delete')
    async def on_raw_bulk_message_delete(self,payload):AUDIT.bulk_message(payload)
    async def on_invite_create(self,invite):
        AUDIT_SOURCES.invite(invite,'invite_created')
        GUARD.invites.created(invite)
    async def on_invite_delete(self,invite):
        AUDIT_SOURCES.invite(invite,'invite_deleted')
        GUARD.invites.deleted(invite)
    async def on_guild_role_update(self,before,after):AUDIT_SOURCES.role(before,after)
    async def on_guild_channel_update(self,before,after):AUDIT_SOURCES.channel(before,after)
    async def on_member_remove(self,member):
        if AUDIT_MEMBERS:AUDIT.member_event(member,'member_leave')
    async def on_member_update(self,before,after):
        if AUDIT_MEMBERS:AUDIT.roles_changed(before,after)
    async def on_member_join(self, member):
        if AUDIT_MEMBERS:AUDIT.member_event(member,'member_join')
        await GUARD.join_with_attribution(member)
        if not WELCOME or member.guild.id!=GUILD_ID or member.bot or not self.installed or VERIFICATION.is_enabled():return
        try:
            ch=member.guild.get_channel(CHANNELS['general'])
            if isinstance(ch,discord.TextChannel):
                await ch.send(embed=welcome_embed(member),view=WelcomeView(),allowed_mentions=NO_MENTIONS)
        except discord.HTTPException: LOG.warning('Uvítání se nepodařilo odeslat.')

bot=CYLAB()
PUBLISHERS=PublicationHooks(bot,STATE,CHANNELS)

async def sync_all_panels(g):
    bot.panel_results.clear();bot.panel_checked_at=None
    bot.panel_results['desk']=await setup(g)
    checks=[
        ('welcome',lambda:sync_welcome_panel(g,INSTALL,CHANNELS.get('welcome'),WelcomeView)),
        ('events',lambda:sync_events_panel(g,INSTALL,CHANNELS.get('events'),EventsPanel)),
        ('challenges',lambda:sync_challenge_panel(bot,g,INSTALL,CHANNELS.get('challenges'),ChallengePanel)),
    ]
    if 'suggestions' in CHANNELS:
        checks.insert(1,('ideas',lambda:sync_ideas_panel(bot,g,INSTALL,CHANNELS.get('suggestions'),IdeasPanel)))
    for name,check in checks:
        try:bot.panel_results[name]=await asyncio.wait_for(check(),timeout=30)
        except asyncio.TimeoutError:bot.panel_results[name]='timeout'
        LOG.info('Panel %s: %s',name,bot.panel_results[name])
    for key in ENTRY_PANELS.views:
        # setup() owns panel_message and is the authoritative Community Desk check.
        # Preserve any old entry_desk message without replacing the canonical result.
        if key=='desk':continue
        mapped_ch=ENTRY_PANELS.CHANNEL_MAP.get(key,key)
        if mapped_ch not in CHANNELS:continue
        status=await ENTRY_PANELS.existing(g,key)
        if status is not None:bot.panel_results[key]=status
        else:bot.panel_results.setdefault(key,'not-configured')
    bot.panel_checked_at=discord.utils.utcnow()
    return dict(bot.panel_results)

async def initialize_entry_panels(g):
    async with bot.lock:
        await sync_all_panels(g)
        for key in ENTRY_PANELS.views:
            if key in ('rules','desk'):continue  # Rules need explicit approval; setup owns Desk.
            if bot.panel_results.get(key)=='already-current' and STATE.get('entry_'+key):
                try:
                    status=await asyncio.wait_for(ENTRY_PANELS.refresh_known_legacy(g,key),timeout=30)
                    if status:bot.panel_results[key]=status
                except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError):bot.panel_results[key]='unavailable'
            if bot.panel_results.get(key) in ('not-configured','custom-components-preserved','unmanaged-message','unmanaged-thread','archived-or-locked','entry-tag-required'):
                bot.panel_results[key]=await ENTRY_PANELS.publish(g,key)
        bot.panel_checked_at=discord.utils.utcnow()
        return dict(bot.panel_results)

def check_guild(i):return i.guild is not None and i.guild.id==GUILD_ID and isinstance(i.user,discord.Member)
def check_verified(i):return check_guild(i) and VERIFICATION.member_verified(i.guild,i.user)
def is_staff(i):return check_guild(i) and authorized(i.user.id,i.guild.owner_id,[r.id for r in i.user.roles],ROLES,STAFF)
def staff_roles(g):
    rs=[g.get_role(ROLES[n]) for n in STAFF]
    if any(r is None or r.is_default() for r in rs):raise RuntimeError('Chybí bezpečnostní role.')
    return rs

def read_ow():return discord.PermissionOverwrite(view_channel=True,read_message_history=True)
def write_ow():return discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True,embed_links=True,attach_files=True)
def private_ows(g, requester=None):
    d={g.default_role:discord.PermissionOverwrite(view_channel=False),g.me:write_ow()}
    for r in staff_roles(g):d[r]=write_ow()
    if requester is not None:d[requester]=write_ow()
    return d

def public_ows(g, voice=False):
    d={g.default_role:discord.PermissionOverwrite(view_channel=True,connect=False) if voice else discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=False,create_public_threads=False,create_private_threads=False,send_messages_in_threads=False),g.me:write_ow()}
    return d

async def ensure(g,key,kind,name,create,parent=None):
    existing=STATE.get(key)
    if existing:
        obj=g.get_channel(existing)
        if not isinstance(obj,kind):raise RuntimeError(f'Chybí spravovaný objekt {key}. Zkontroluj data/state.json.')
        if parent is not None and obj.category_id!=parent.id:raise RuntimeError(f'Změněná kategorie {key}.')
        return obj
    # Never adopt unknown channels by name; stop rather than duplicate after a partial crash.
    if any(c.name==name and (parent is None or c.category_id==parent.id) for c in g.channels):raise RuntimeError(f'Kolize názvu {name}; nejprve ověř existující objekt.')
    obj=await create();STATE.put(key,obj.id);return obj

async def setup(g):
    if g.id!=GUILD_ID:raise RuntimeError('Nesprávný server')
    if g.me is None:raise RuntimeError('Bot není členem serveru')
    p=g.me.guild_permissions
    required=['manage_channels','view_channel','send_messages','read_message_history','embed_links','attach_files','connect','create_public_threads','create_private_threads','send_messages_in_threads']
    if any(not getattr(p,x) for x in required):raise RuntimeError('Chybí práva: '+', '.join(x for x in required if not getattr(p,x)))
    if p.administrator:LOG.warning('Bot má Administrator; doporučuji odebrat po ověření.')
    staff_roles(g)
    # Existing role and channel maps must match; never modify their ACLs.
    for k in ROLE_KEYS:
        r=g.get_role(ROLES[k]);
        if r is None or r.is_default():raise RuntimeError('Chybí role '+k)
    for k in CHANNEL_KEYS-{'feedback'}:
        if k not in ('feedback',) and not isinstance(g.get_channel(CHANNELS[k]),(discord.TextChannel,discord.ForumChannel)):raise RuntimeError('Chybí viditelný kanál '+k)
    feedback=g.get_channel(desk_parent(CHANNELS))
    if not isinstance(feedback,discord.CategoryChannel):raise RuntimeError('Chybí Community Desk')
    # CYLAB LIVE stats voice channels are retired in favor of Identity & Presence; never create them.
    private_name='━━・🎫 COMMUNITY CASES・━━';cases=await ensure(g,'cases',discord.CategoryChannel,private_name,lambda:g.create_category(private_name,overwrites=private_ows(g),reason='CYLAB private cases'))
    log_name='「📋」ticket-log';log=await ensure(g,'ticketlog',discord.TextChannel,log_name,lambda:g.create_text_channel(log_name,category=cases,overwrites=private_ows(g),reason='CYLAB case metadata'),cases)
    panel_name='「🎫」otevřít-ticket';panel=await ensure(g,'panel',discord.TextChannel,panel_name,lambda:g.create_text_channel(panel_name,category=feedback,overwrites=public_ows(g),reason='CYLAB support desk'),feedback)
    # Refuse private-channel drift (extra role/member allows, public visibility).
    verify_private(g,cases);verify_private(g,log)
    if not panel.permissions_for(g.default_role).view_channel or panel.permissions_for(g.default_role).send_messages:raise RuntimeError('Panel musí být veřejný a pouze pro čtení.')
    if not STATE.get('panel_message'):
        m=await panel.send(embed=desk_embed(),view=TicketPanel());STATE.put('panel_message',m.id)
        panel_result='created'
    else:
        m=await panel.fetch_message(STATE.get('panel_message'))
        if m.author.id!=g.me.id:raise RuntimeError('Panel nevlastní tento bot.')
        def comparable(e):
            return {k:v for k,v in e.to_dict().items() if k not in ('type','flags')}
        known=[desk_embed(),previous_desk_embed(),*old_entry_embeds('desk')]
        if safe_ticket_panel(m,g.me.id) and any(comparable(m.embeds[0])==comparable(e) or comparable(m.embeds[0])==comparable(e.copy().set_footer(text=e.footer.text.replace('CYLAB','POLYGON',1))) for e in known):
            await m.edit(embed=desk_embed(),view=TicketPanel(),allowed_mentions=NO_MENTIONS)
            panel_result='updated'
        else:
            LOG.warning('Ticket panel contains custom content or components; preserved without changes.')
            panel_result='custom-components-preserved'
    LOG.info('Setup verified: ticket panel, private log and category')
    return panel_result

def verify_private(g,ch,requester=None):
    expected={g.default_role.id,g.me.id,*[r.id for r in staff_roles(g)]}
    if requester is not None:expected.add(requester)
    actual={target.id:ow for target,ow in ch.overwrites.items()}
    if set(actual)!=expected:raise RuntimeError('Neočekávaný nebo chybějící ACL v '+str(ch.id))
    if actual[g.default_role.id].view_channel is not False:raise RuntimeError('Chybí explicitní zákaz veřejného přístupu')
    for target_id in expected-{g.default_role.id}:
        if not all(getattr(actual[target_id],k) is True for k in ('view_channel','send_messages','read_message_history')):raise RuntimeError('Chybí explicitní soukromý přístup')

def has_legacy_stats():
    return all(STATE.get(k) for k in ('live','members','online'))

@tasks.loop(minutes=10)
async def stats():
    if bot.installed and bot.is_ready() and has_legacy_stats():await HEALTH.run('stats',update_stats)

async def update_stats():
    if not has_legacy_stats():return
    g=bot.get_guild(GUILD_ID)
    if g is None or g.unavailable:raise RuntimeError('Guild unavailable')
    if not isinstance(g.get_channel(STATE.get('live')),discord.CategoryChannel):return
    fresh=await bot.fetch_guild(GUILD_ID,with_counts=True)
    for k,name in stat_names(fresh.approximate_member_count,fresh.approximate_presence_count).items():
        c=g.get_channel(STATE.get(k))
        if not isinstance(c,discord.VoiceChannel) or c.category_id!=STATE.get('live'):return
        if c.name!=name:await c.edit(name=name,reason='CYLAB statistics')

async def respond(i,text):
    if i.response.is_done():await i.followup.send(text,ephemeral=True)
    else:await i.response.send_message(text,ephemeral=True)

async def open_ticket(i,kind,subject,details,specialist=False):
    if not check_guild(i) or not bot.installed or kind not in TICKET_TYPES:return await respond(i,'Služba není dostupná.')
    if kind=='lab' and not CHALLENGES.lab_enabled():return await respond(i,'Open Lab je dočasně pozastaven. Nové žádosti nepřijímáme.')
    if not (3<=len(subject)<=100 and 10<=len(details)<=1500):return await respond(i,'Vyplň předmět (3–100 znaků) a popis (10–1500 znaků).')
    if i.user.bot or getattr(i.user,'pending',False):return await respond(i,'Nejdřív dokonči vstup na server.')
    await i.response.defer(ephemeral=True,thinking=True)
    async with bot.lock:
        g=i.guild
        try:requester=await g.fetch_member(i.user.id)
        except discord.HTTPException:return await respond(i,'Členství nelze ověřit.')
        if requester.id!=i.user.id or requester.bot or requester.pending:return await respond(i,'Nejdřív dokonči vstup na server.')
        try:
            fresh={r.id:r for r in await asyncio.wait_for(g.fetch_roles(),timeout=10)}
            base=staff_roles(g)
            if not {r.id for r in base}<=fresh.keys():raise ValueError('Chybí bezpečnostní role.')
            # New tickets use scoped delegated staff; legacy channels keep their ACL.
            specialist=bool(specialist and kind=='lab')
            team=service_staff([],fresh.values(),desk_base_ids(kind,ROLES,2)|route_ids(kind,ROLES,specialist))
        except (ValueError,RuntimeError,KeyError,discord.HTTPException,asyncio.TimeoutError):
            return await respond(i,'Tým pro tuto službu nelze ověřit. Kontaktuj moderaci; žádný ticket nebyl vytvořen.')
        cat=await bot.fetch_channel(STATE.get('cases'))
        if not isinstance(cat,discord.CategoryChannel) or cat.guild.id!=g.id:return await respond(i,'Ticket systém není připraven.')
        verify_private(g,cat)
        if CASES.intake_pending(i.user.id,kind):
            return await respond(i,'Předchozí vytvoření ticketu čeká na ruční ověření. Kontaktuj moderaci; bot nevytvoří další kanál naslepo.')
        current=await g.fetch_channels()
        for row in CASES.db.execute("SELECT d.id FROM desk_cases d JOIN desk_archive a ON a.id=d.id WHERE d.owner=? AND a.pending IS NOT NULL",(str(i.user.id),)):
            return await respond(i,'Předchozí ticket čeká na ověření přesunu.')
        if CASES.db.execute('SELECT 1 FROM desk_cases d JOIN desk_routing r ON r.id=d.id WHERE d.owner=? AND r.revoking=1 LIMIT 1',(str(i.user.id),)).fetchone():
            return await respond(i,'Předchozí ticket čeká na ověření odvolání souhlasu.')
        tickets=[c for c in current if isinstance(c,discord.TextChannel) and c.category_id==cat.id and parse_ticket(c.topic)]
        for c in tickets:
            if parse_ticket(c.topic)[0]==i.user.id:
                try:existing_team=service_staff([],fresh.values(),case_base_ids(CASES,c.id,parse_ticket(c.topic)[1],ROLES)|CASES.route(c.id,parse_ticket(c.topic)[1],ROLES))
                except ValueError:return await respond(i,'Předchozí ticket čeká na ověření přístupu.')
                m=CASES.meta(c.id)
                if m and (m['owner']!=str(i.user.id) or m['kind']!=parse_ticket(c.topic)[1] or m['channel_deleted'] or m['delete_actor']):
                    return await respond(i,'Předchozí ticket čeká na ověření evidence.')
                if CASES.phase(c.id)=='closed':
                    if m['owner']!=str(i.user.id) or m['kind']!=parse_ticket(c.topic)[1]:return await respond(i,'Evidence případu neodpovídá kanálu. Kontaktuj správce.')
                    try:
                        if not detect_acl(c.overwrites,ticket_acl(g,requester,existing_team,False),ticket_acl(g,requester,existing_team,True)):raise ValueError('ACL')
                    except ValueError:return await respond(i,'Uzavřený případ nemá očekávaná oprávnění. Kontaktuj správce.')
                    continue
                if CASES.phase(c.id)!='open':return await respond(i,'Předchozí ticket čeká na ověření správce.')
                try:
                    if detect_acl(c.overwrites,ticket_acl(g,requester,existing_team,False),ticket_acl(g,requester,existing_team,True)):raise ValueError('ACL')
                except ValueError:return await respond(i,'Otevřený případ nemá očekávaná oprávnění. Kontaktuj správce.')
                existing_kind=parse_ticket(c.topic)[1]
                # Urgent safety reports are never blocked by an unrelated open routine ticket.
                if not blocks_case_lane(existing_kind,kind,'open'):continue
                if not CASES.db.execute('SELECT 1 FROM cases WHERE id=?',(str(c.id),)).fetchone():
                    return await respond(i,'Předchozí kanál nemá ověřenou evidenci. Kontaktuj moderaci.')
                if not CASES.get(c.id)['intro']:
                    return await respond(i,f'Ticket již existuje: {c.mention}. Úvodní zpráva není ověřena; pokud chybí, napiš žádost přímo do ticketu. Bot ji nebude posílat znovu.')
                return await respond(i,f'Již máš otevřený ticket: {c.mention}')
        if category_usage(current,cat.id)>=CATEGORY_LIMIT:return await respond(i,'Ticket systém je naplněn. Zkus to později.')
        if kind=='lab' and not CHALLENGES.lab_enabled():return await respond(i,'Open Lab je dočasně pozastaven.')
        # Reserve durably before any remote create; never replay an ambiguous write.
        try:
            CASES.intake_begin(i.user.id,kind)
        except (ValueError,sqlite3.Error):
            return await respond(i,'Vytvoření ticketu nelze bezpečně zahájit. Kontaktuj moderaci.')
        try:
            try:
                created=await asyncio.wait_for(g.create_text_channel(f'ticket-{i.user.id}',category=cat,topic=ticket_topic(i.user.id,kind),overwrites=ticket_acl(g,requester,team,False),reason='CYLAB private support request'),timeout=15)
            except (discord.Forbidden,discord.NotFound):
                # Explicit rejection of the create itself, not its later readback.
                CASES.intake_rejected(i.user.id,kind)
                return await respond(i,'Discord vytvoření ticketu odmítl. Kontaktuj moderaci.')
            CASES.intake_observe(i.user.id,kind,created.id)
            c=await asyncio.wait_for(bot.fetch_channel(created.id),timeout=10)
            if not isinstance(c,discord.TextChannel) or c.id!=created.id or c.guild.id!=g.id or c.category_id!=cat.id or c.topic!=ticket_topic(i.user.id,kind):raise ValueError('Identita nového ticketu nebyla ověřena.')
            if detect_acl(c.overwrites,ticket_acl(g,requester,team,False),ticket_acl(g,requester,team,True)):raise ValueError('Nový ticket není otevřený.')
            CASES.register_new(c.id,i.user.id,kind,ROLES,specialist=specialist,reserved=True)
        except (discord.HTTPException,asyncio.TimeoutError,sqlite3.Error,ValueError,RuntimeError,AttributeError):
            LOG.warning('Desk creation requires manual reconciliation')
            return await respond(i,'Vytvoření ticketu nebylo ověřeno. Kontaktuj moderaci; bot nebude vytváření opakovat naslepo.')
        # From here the case exists. A failed send/readback must not claim that
        # the case failed or resend private intake content.
        panel_ok=True
        try:
            m=await asyncio.wait_for(c.send(embed=case_embed(c.id,kind,intake=intake_embed(subject,details).description),view=ClosePanel('open'),allowed_mentions=NO_MENTIONS),timeout=15)
            CASES.save(c.id,'open',intro=m.id)
        except (discord.HTTPException,asyncio.TimeoutError,sqlite3.Error,ValueError,RuntimeError,AttributeError):
            panel_ok=False;LOG.warning('Ticket %s exists; intake message not verified',c.id)
        try:
            await asyncio.wait_for(audit(g,f'Otevřen ticket `{c.id}` | žadatel `{i.user.id}` | typ `{kind}`'),timeout=15)
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError):
            LOG.warning('Ticket %s exists; audit presentation unavailable',c.id)
        await respond(i,f'✅ Žádost byla přijata: {c.mention}. Přehled a další postup najdeš přímo v ticketu.' if panel_ok else f'Ticket byl vytvořen: {c.mention}. Úvodní zprávu nelze ověřit. Pokud chybí, napiš žádost přímo do ticketu; bot ji nebude opakovat.')

async def audit(g,text):
    c=await bot.fetch_channel(STATE.get('ticketlog'))
    if isinstance(c,discord.TextChannel):
        verify_private(g,c);e=embed('Záznam komunitní služby',text,0x6B6B66,'OPERATIONS / AUDIT');e.timestamp=discord.utils.utcnow();await c.send(embed=e,allowed_mentions=NO_MENTIONS)

def readable_ticket(i):
    parents={STATE.get('cases'),STATE.get('cases_archive')}-{None}
    if not check_guild(i) or not bot.installed or i.user.bot or getattr(i.user,'pending',False) or not isinstance(i.channel,discord.TextChannel) or i.channel.category_id not in parents:return False
    data=parse_ticket(i.channel.topic)
    if not data:return False
    try:extra=CASES.route(i.channel_id,data[1],ROLES,allow_pending=True)
    except ValueError:extra=set()
    try:allowed=case_base_ids(CASES,i.channel_id,data[1],ROLES)|extra
    except ValueError:return False
    return data[0]==i.user.id or i.user.id==i.guild.owner_id or bool(allowed & {r.id for r in i.user.roles})

def closable(i):
    if not check_guild(i) or not bot.installed or i.user.bot or getattr(i.user,'pending',False) or i.user.is_timed_out() or not isinstance(i.channel,discord.TextChannel) or i.channel.category_id!=STATE.get('cases'):return False
    data=parse_ticket(i.channel.topic)
    if not data or CASES.phase(i.channel_id)!='open':return False
    try:extra=CASES.route(i.channel_id,data[1],ROLES)
    except ValueError:return False
    try:allowed=case_base_ids(CASES,i.channel_id,data[1],ROLES)|extra
    except ValueError:return False
    return data[0]==i.user.id or bool(desk_rank({r.id for r in i.user.roles},ROLES,allowed))

class DeskLifecycleModal(discord.ui.Modal):
    def __init__(self,action):
        super().__init__(title='Uzavřít ticket' if action=='uzavrit' else 'Znovu otevřít ticket',timeout=300)
        self.action=action
        self.note=discord.ui.TextInput(label='Důvod viditelný účastníkům',style=discord.TextStyle.paragraph,min_length=3,max_length=500,placeholder='Co bylo vyřešeno nebo proč pokračovat? Bez citlivých údajů.')
        self.add_item(self.note)
    async def on_submit(self,i):
        await DESK_GROUP.get_command(self.action).callback(i,self.note.value)

async def close_ticket(i):
    if not closable(i):return await respond(i,'Ticket není dostupný pro uzavření.')
    await i.response.send_modal(DeskLifecycleModal('uzavrit'))

async def refresh_case_panel(c,kind):
    case=CASES.get(c.id)
    if not case['intro']:return False
    try:
        m=await asyncio.wait_for(c.fetch_message(int(case['intro'])),timeout=10)
        if m.author.id==bot.user.id:
            intake=None
            others=list(m.embeds[1:])
            if m.embeds:
                _,marker,body=(m.embeds[0].description or '').partition(CASE_INTAKE_MARKER)
                if marker:intake=body
            if intake is None and len(others)==1 and others[0].title=='Podklady k žádosti':
                intake=others[0].description;others=[]
            placement=CASES.archive_state(c.id)
            phase=CASES.phase(c.id)
            if placement['pending'] or CASES.route_pending(c.id):phase='pending'
            elif placement['location']=='archive':phase='archived'
            await asyncio.wait_for(m.edit(embeds=[case_embed(c.id,kind,intake=intake),*others],view=ClosePanel(phase),allowed_mentions=NO_MENTIONS),timeout=10)
            return True
    except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError):
        LOG.warning('Ticket panel update failed: %s',c.id)
    return False

def legacy_desk_embed():
    e=embed('Community Desk | Jak ti můžeme pomoci?','Jedno místo pro podporu, bezpečnost, spolupráci i laboratorní žádosti. Vyber službu, vyplň krátký formulář a Polygon ti založí soukromý ticket.',ACCENT,'COMMUNITY SERVICES / 01')
    for service in SERVICES.values():
        e.add_field(name=f'{service.emoji}  {service.title}',value=f'{service.summary}\n*Příklady:* {service.examples}',inline=False)
    e.add_field(name='01 / Jak to probíhá',value='Výběr služby → formulář → soukromý kanál → převzetí moderátorem → vyřešení a uzavření. Reagujeme podle možností týmu; nejde o nepřetržitou pohotovost.',inline=False)
    e.add_field(name='02 / Kdy ticket nepoužívat',value=f'Běžné odborné otázky patří do <#{CHANNELS["help"]}>. Veřejné nápady pošli přes **/napady pridat**'+(f' nebo v <#{CHANNELS["suggestions"]}>.' if 'suggestions' in CHANNELS else '.'),inline=False)
    e.add_field(name='03 / Soukromí a bezpečnost',value='Případ vidí žadatel, pověření moderátoři, bot a správci s oprávněním Administrator. U spolupráce a laboratoře lze výslovně přizvat odborný tým už ve formuláři. Neposílej hesla, tokeny ani citlivé osobní údaje. Při bezprostředním ohrožení kontaktuj příslušnou pomoc. Po uzavření zůstane soukromý kanál pouze pro čtení; lze jej znovu otevřít. Bot nevytváří přepis. Evidence obsahuje stav, důvody a hodnocení.',inline=False)
    return e

def previous_desk_embed():
    copy=(
        'Potřebuješ pomoc, chceš něco nahlásit nebo máš návrh na spolupráci? Vyber důvod kontaktu v nabídce pod zprávou.\n\n'
        '**Pomoc a dotazy**\n'
        'Role, přístup do kanálů a orientace na serveru.\n\n'
        '**Bezpečnost a moderace**\n'
        'Obtěžování, podvod, porušení pravidel nebo citlivé hlášení.\n\n'
        '**Spolupráce**\n'
        'Školy, přednášející, společné projekty a workshopy.\n\n'
        '**Laboratoř a přístup**\n'
        'Žádost o izolované prostředí nebo pomoc s laboratorním přístupem.\n\n'
        f'Běžné technické otázky patří do <#{CHANNELS["help"]}>.\n\n'
        '-# Po odeslání formuláře vznikne soukromý kanál (vidí jej žadatel, moderátoři, bot a správci; odborný tým pouze po tvém souhlasu). Uzavřený kanál zůstává pro čtení, bot nevytváří přepis. Neposílej hesla ani tokeny. Nejde o pohotovostní službu.'
    )
    e=embed('Community Desk | Jak ti můžeme pomoci?',copy,ACCENT,'COMMUNITY SERVICES / 01')
    e.set_author(name='CYLAB  /  Community Desk')
    return validate_embed(e)

def desk_embed():
    e=previous_desk_embed()
    e.description=('Vyber důvod a vyplň krátký formulář. Vznikne soukromý ticket.\n\n'
        '**Pomoc a dotazy / Spolupráce** — moderace, Community Manager, Directorate.\n'
        '**Bezpečnost / Laboratoř** — moderace, Community Manager. Infrastructure pouze se souhlasem u labu.\n\n'
        '-# Neposílej hesla ani tokeny. Uzavřený ticket lze archivovat nebo odstranit; odstranění kanálu smaže jeho zprávy, ne evidenci.')
    return validate_embed(e)

def welcome_embed(member):
    name=discord.utils.escape_markdown(member.display_name)
    copy=(
        f'Vítej, **{name}**. CYLAB spojuje lidi kolem technologií, bezpečnosti a bezplatného vzdělávání.\n\n'
        f'`01`　Projdi si <#{CHANNELS["rules"]}> a <#{CHANNELS["directory"]}>.\n'
        '`02`　Nastav si oblasti zájmu přes tlačítko **Vybrat role** nebo `/role`.\n'
        f'`03`　Začni diskusí v <#{CHANNELS["general"]}>, dotazem v <#{CHANNELS["help"]}> nebo kurzy v **Otevřít CYLAB**.\n\n'
        '-# Představení je dobrovolné. Nemusíš být expert ani sdílet osobní údaje.'
    )
    return validate_embed(embed('Vítej v CYLAB',copy,ACCENT,'WELCOME / COMMUNITY'))

CASE_INTAKE_MARKER='\n\n**Žádost**\n'

def case_embed(cid,kind,intake=None):
    service=SERVICES[kind];case=CASES.get(cid)
    meta=CASES.meta(cid);phase=CASES.phase(cid)
    try:routed=CASES.route(cid,kind,ROLES,allow_pending=True)
    except ValueError:routed=set()
    team_label='Moderace' if not meta or meta.get('staff_scope',1)==1 else 'Moderace, Community Manager'+(', Directorate' if kind in ('support','collab') else '')
    if routed:team_label+=', '+', '.join(SPECIALISTS[kind])+(' (čeká na odvolání)' if CASES.route_pending(cid) else '')
    state_label=STATUS[case['status']] if phase=='open' else PHASES[phase]
    placement=CASES.archive_state(cid)
    if placement['pending']:state_label='Přesun čeká na ověření'
    elif CASES.route_pending(cid):state_label='Odvolání souhlasu čeká na ověření'
    elif meta and meta['delete_actor']:state_label='Mazání čeká na ověření'
    elif meta and meta['channel_deleted']:state_label='Kanál odstraněn'
    elif placement['location']=='archive':state_label+=' · Archiv'
    prio_label=PRIORITIES[meta['priority']] if meta else PRIORITIES['normal']
    owner_label=f'<@{case["assignee"]}>' if case['assignee'] else 'Dosud nepřevzato'
    body=f'**Stav:** {state_label} · **Priorita:** {prio_label}\n'
    if meta:body+=f'**Žadatel:** <@{meta["owner"]}>\n'
    body+=f'**Řešitel:** {owner_label} · **Tým:** {team_label}'
    if intake is not None:body+=CASE_INTAKE_MARKER+intake
    e=embed(f'Ticket · {service.title}',body,service.color,f'CASE / {cid}')
    e.set_author(name='CYLAB  /  Community Desk')
    return validate_embed(e)

def intake_embed(subject,details):
    body=f'**{discord.utils.escape_markdown(subject)}**\n\n{discord.utils.escape_markdown(details)}'
    return validate_embed(embed('Podklady k žádosti',body,0x6B6B66,'CASE / INTAKE'))

async def begin_ticket(i,kind):
    if not check_guild(i) or not bot.installed or kind not in SERVICES:return await respond(i,'Služba není dostupná.')
    if kind=='lab' and not CHALLENGES.lab_enabled():return await respond(i,'Open Lab je dočasně pozastaven. Nové žádosti nepřijímáme.')
    if i.user.bot or getattr(i.user,'pending',False):return await respond(i,'Nejdřív dokonči vstup na server.')
    await i.response.send_modal(Intake(kind))

class Intake(discord.ui.Modal):
    def __init__(self,kind):
        super().__init__(title=SERVICES[kind].title,timeout=600);self.kind=kind
        self.subject=discord.ui.TextInput(label='Stručný předmět',placeholder='Jednou větou: s čím potřebuješ pomoci?',min_length=3,max_length=100)
        self.details=discord.ui.TextInput(label='Popis · moderace, CM, Directorate' if kind in ('support','collab') else 'Popis · moderace, Community Manager',placeholder=SERVICES[kind].prompt[:100],style=discord.TextStyle.paragraph,min_length=10,max_length=1500)
        self.add_item(self.subject);self.add_item(self.details)
        self.consent=None
        if kind=='lab':
            self.consent=discord.ui.TextInput(label='Zapojit odborný tým? Napiš ANO',required=False,max_length=3,placeholder=', '.join(SPECIALISTS[kind])+' uvidí celý ticket. Prázdné = bez Infrastructure.')
            self.add_item(self.consent)
    async def on_submit(self,i):
        await open_ticket(i,self.kind,str(self.subject).strip(),str(self.details).strip(),bool(self.consent and self.consent.value.strip().upper()=='ANO'))
    async def on_error(self,i,error):
        LOG.error('Intake: %s',type(error).__name__);await respond(i,'Žádost se nepodařilo dokončit. Pokud již vznikl ticket, najdeš jej v seznamu kanálů.')

async def case_action(i,action):
    if not closable(i):return await respond(i,'Tato akce je pouze pro pověřený tým v ticketu.')
    await i.response.defer(ephemeral=True,thinking=True)
    async with bot.lock:
        g=i.guild
        try:
            actor,fresh,base,raw=await verified_queue_actor(bot,g,i.user.id,GUILD_ID,ROLES)
            c=await asyncio.wait_for(bot.fetch_channel(i.channel_id),timeout=10)
            if not isinstance(c,discord.TextChannel) or c.id!=i.channel_id or c.guild.id!=GUILD_ID or c.category_id!=STATE.get('cases'):raise ValueError('Neplatný ticket.')
            data=parse_ticket(c.topic)
            if not data or CASES.phase(c.id)!='open' or CASES.archive_state(c.id)!={'location':'active','pending':None}:raise ValueError('Případ není dostupný.')
            extra=CASES.route(c.id,data[1],ROLES)
            allowed=case_base_ids(CASES,c.id,data[1],ROLES)|extra
            if not desk_rank(raw,ROLES,allowed) or actor.id==data[0] or not c.permissions_for(actor).view_channel:
                raise ValueError('Tento případ musí řešit jiný oprávněný člen týmu.')
            team=service_staff([],fresh.values(),allowed)
            requester=await asyncio.wait_for(g.fetch_member(data[0]),timeout=10)
            requester_raw=getattr(requester,'_roles',None)
            if requester.id!=data[0] or requester.bot or requester.pending or requester_raw is None or not set(requester_raw)<=fresh.keys():raise ValueError('Žadatele nelze ověřit.')
            if detect_acl(c.overwrites,ticket_acl(g,requester,team,False),ticket_acl(g,requester,team,True)):raise ValueError('Ticket je uzavřený.')
            CASES.track(c.id,*data)
            override=await case_override(g,actor,CASES.get(c.id),fresh,ROLES,allowed)
            case=CASES.change(c.id,action,actor.id,override)
        except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error,KeyError,AttributeError) as exc:
            return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Případ nebo oprávnění nelze ověřit.')
        # The local workflow and history are already committed. A failed
        # presentation must not misreport the state or repeat the transition.
        presented=True
        try:
            presented=await asyncio.wait_for(refresh_case_panel(c,data[1]),timeout=25)
            await asyncio.wait_for(audit(g,f'Stav ticketu `{c.id}` | akce `{action}` | člen `{i.user.id}`'),timeout=15)
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError):
            presented=False;LOG.warning('Ticket workflow presentation unavailable: %s',c.id)
        await respond(i,'Stav ticketu byl aktualizován.' if presented else 'Stav a historie byly uloženy. Zobrazení se nepodařilo plně obnovit; ověř aktuální stav před další akcí.')

class TicketPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        select=discord.ui.Select(placeholder='Vyber důvod kontaktu',custom_id='polygon:ticket:open:v1',options=[discord.SelectOption(label=v.title,value=k,emoji=v.emoji,description=v.summary[:100]) for k,v in SERVICES.items()])
        async def chosen(i):
            if i.channel_id!=STATE.get('panel'):return await respond(i,'Neplatný panel.')
            await begin_ticket(i,select.values[0])
        select.callback=chosen;self.add_item(select)
    async def on_error(self,i,error,item):LOG.error('Ticket panel: %s',type(error).__name__);await respond(i,'Operace selhala. Kontaktuj moderátora.')

class ClosePanel(discord.ui.View):
    def __init__(self,phase=None):
        super().__init__(timeout=None)
        if phase=='open':self.remove_item(self.reopen)
        elif phase is not None:
            for item in (self.close,self.claim,self.workflow):self.remove_item(item)
            if phase!='closed':self.remove_item(self.reopen)
    @discord.ui.button(label='Uzavřít ticket',style=discord.ButtonStyle.secondary,custom_id='polygon:ticket:close:v1')
    async def close(self,i,button):
        if not closable(i):return await respond(i,'Tento ticket nemůžeš uzavřít.')
        await close_ticket(i)
    @discord.ui.button(label='Znovu otevřít',style=discord.ButtonStyle.secondary,custom_id='polygon:case:reopen:v3')
    async def reopen(self,i,button):
        if not readable_ticket(i) or CASES.phase(i.channel_id)!='closed':return await respond(i,'Případ není uzavřený nebo není dostupný.')
        if i.channel.category_id!=STATE.get('cases') or CASES.archive_state(i.channel_id)['location']!='active':
            return await respond(i,'Archivovaný případ musí vedoucí nejprve vrátit do aktivní kategorie (/desk vratit).')
        await i.response.send_modal(DeskLifecycleModal('otevrit'))
    @discord.ui.button(label='Převzít',emoji='🙋',style=discord.ButtonStyle.primary,custom_id='polygon:case:claim:v2')
    async def claim(self,i,button):await case_action(i,'claim')
    @discord.ui.button(label='Stav případu',emoji='📋',style=discord.ButtonStyle.secondary,custom_id='polygon:case:status:v2')
    async def case_status(self,i,button):
        if not readable_ticket(i):return await respond(i,'Ticket není dostupný.')
        await i.response.send_message(embed=case_embed(i.channel_id,parse_ticket(i.channel.topic)[1]),ephemeral=True)
    @discord.ui.select(placeholder='Moderace: změnit stav případu',custom_id='polygon:case:workflow:v2',row=1,options=[discord.SelectOption(label='V řešení',value='active'),discord.SelectOption(label='Čeká na žadatele',value='waiting'),discord.SelectOption(label='Předáno k posouzení',value='review'),discord.SelectOption(label='Uvolnit převzetí',value='release')])
    async def workflow(self,i,select):await case_action(i,select.values[0])
    async def on_error(self,i,error,item):LOG.error('Close panel: %s',type(error).__name__);await respond(i,'Operace selhala.')

@bot.tree.command(name='cylab',description='Rozcestník a služby CYLAB',guild=GUILD_OBJ)
async def cylab(i:discord.Interaction):
    await NAVIGATOR(i)

@bot.tree.command(name='polygon',description='Starší alias rozcestníku CYLAB',guild=GUILD_OBJ)
async def polygon(i:discord.Interaction):
    await NAVIGATOR(i)

@bot.tree.command(name='ticket',description='Otevřít soukromý ticket',guild=GUILD_OBJ)
@app_commands.choices(duvod=[app_commands.Choice(name=v,value=k) for k,v in TICKET_TYPES.items()])
async def ticket(i:discord.Interaction,duvod:app_commands.Choice[str]):await begin_ticket(i,duvod.value)

@bot.tree.command(name='ticket-close',description='Uzavřít tento ticket po potvrzení',guild=GUILD_OBJ)
async def ticket_close(i:discord.Interaction):
    if not closable(i):return await respond(i,'Tento ticket nemůžeš uzavřít.')
    await close_ticket(i)

@bot.tree.command(name='publikovat',description='Připravit příspěvek k nezávislému redakčnímu schválení',guild=GUILD_OBJ)
@app_commands.choices(kanal=[app_commands.Choice(name=v[0],value=k) for k,v in PUBLISH.items() if k in CHANNELS])
async def publish(i:discord.Interaction,kanal:app_commands.Choice[str],nadpis:str,text:str,zdroj:str=''):
    if not check_guild(i) or not bot.installed or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Služba není dostupná.')
    key=kanal.value
    if key not in PUBLISH:return await respond(i,'Neplatná služba.')
    if not authorized(i.user.id,i.guild.owner_id,[r.id for r in i.user.roles],ROLES,PUBLISH[key][2]):return await respond(i,'Nemáš redakční oprávnění pro tuto službu.')
    await preview_article(i,key,nadpis,text,zdroj)

async def publication_target(i,key):
    if not check_guild(i) or not bot.installed or key not in PUBLISH:return None
    try:return await PublicationAccess(bot,GUILD_ID,ROLES,CHANNELS).target(i.guild,key,[i.user.id])
    except (discord.HTTPException,ValueError,TypeError,KeyError,AttributeError):return None

def legacy_article_embed(key,title,text,source):
    return render_article_embed_v1(key,title,text,source)

def article_embed(key,title,text,source):
    return render_article_embed(key,title,text,source)

def _channel_mention(key):
    cid=CHANNELS.get(key)
    return f'<#{cid}>' if cid else '(kanál není namapován)'

async def preview_article(i,key,title,text,source):
    if key=='labaccess' and not CHALLENGES.lab_enabled():return await respond(i,'Open Lab je dočasně pozastaven. Publikování do Open Lab je pozastavené (vlastník může obnovit přes /vyzvy lab-rezim).')
    if not (1<=len(title.strip())<=200 and 1<=len(text.strip())<=3500):return await respond(i,'Nadpis 1–200 znaků, text 1–3500 znaků.')
    try:source=valid_source(source)
    except ValueError as e:return await respond(i,str(e))
    if key in ('brief','security') and not source:return await respond(i,'Pro tuto službu je veřejný HTTPS zdroj povinný. Použij `/redakce`.')
    await i.response.defer(ephemeral=True,thinking=True)
    c=await publication_target(i,key)
    if c is None:return await respond(i,'Nemáš aktuální oprávnění publikovat do této služby.')
    brief=editorial_briefing(
        stage='Náhled před předáním ke schválení — zatím nepublikováno',
        service=key,
        channel_mention=c.mention,
        publisher_status=PUBLISHERS.status(key),
        title=title,
        body=text,
        source=source,
    )
    await i.followup.send(
        brief+'\nZkontroluj fakta, odkazy, osobní údaje a jazyk. Potvrzením koncept uložíš pro nezávislé schválení jiným redaktorem.',
        embed=article_embed(key,title,text,source),
        view=PublishConfirm(i.user.id,key,title,text,source),
        ephemeral=True,
        allowed_mentions=NO_MENTIONS,
    )

class PublishConfirm(discord.ui.View):
    def __init__(self,uid,key,title,text,source):
        super().__init__(timeout=300);self.uid=uid;self.key=key;self.title=title;self.text=text;self.source=source;self.used=False
    @discord.ui.button(label='Předat ke schválení',style=discord.ButtonStyle.success)
    async def publish(self,i,button):
        if i.user.id!=self.uid or self.used:return await respond(i,'Tento náhled již není dostupný.')
        self.used=True
        await i.response.defer(ephemeral=True,thinking=True)
        c=await publication_target(i,self.key)
        if c is None:return await respond(i,'Oprávnění nebo kanál již nejsou dostupné. Vytvoř nový náhled.')
        article=ARTICLES.submit(self.key,i.user.id,self.title,self.text,self.source)
        self.stop();await respond(i,f'Koncept **#{article["id"]}** byl uložen. Jiný oprávněný redaktor jej posoudí ve `/redakcni-fronta`. Stav najdeš v `/moje-clanky`.')
    @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
    async def cancel(self,i,button):
        if i.user.id!=self.uid or self.used:return await respond(i,'Náhled není dostupný.')
        self.used=True;self.stop();await i.response.edit_message(content='Publikování zrušeno.',embed=None,view=None)
    async def on_error(self,i,error,item):LOG.error('Publication: %s',type(error).__name__);await respond(i,'Publikování se nepodařilo potvrdit. Nejdřív ověř cílový kanál.')

class ArticleForm(discord.ui.Modal):
    def __init__(self,key):
        super().__init__(title=(EDITORIAL[key][0]+' | Nový příspěvek')[:45],timeout=600);self.key=key
        req_src=key in ('brief','security')
        self.head=discord.ui.TextInput(label='Nadpis',max_length=200)
        self.body=discord.ui.TextInput(label='Text a kontext',style=discord.TextStyle.paragraph,max_length=3500,placeholder=EDITORIAL[key][1][:100])
        self.source=discord.ui.TextInput(label='Veřejný HTTPS zdroj (povinný)' if req_src else 'Veřejný HTTPS zdroj (volitelný)',required=req_src,max_length=500)
        for item in (self.head,self.body,self.source):self.add_item(item)
    async def on_submit(self,i):await preview_article(i,self.key,str(self.head),str(self.body),str(self.source))
    async def on_error(self,i,error):LOG.error('Article form: %s',type(error).__name__);await respond(i,'Náhled se nepodařilo vytvořit.')

@bot.tree.command(name='redakce',description='Vytvořit článek přes formulář a zobrazit náhled',guild=GUILD_OBJ)
@app_commands.choices(sluzba=[app_commands.Choice(name=v[0],value=k) for k,v in PUBLISH.items() if k in CHANNELS])
async def editorial(i:discord.Interaction,sluzba:app_commands.Choice[str]):
    key=sluzba.value
    if not check_guild(i) or not bot.installed or i.user.bot or i.user.pending or i.user.is_timed_out() or key not in PUBLISH or not authorized(i.user.id,i.guild.owner_id,[r.id for r in i.user.roles],ROLES,PUBLISH[key][2]):return await respond(i,'Tato redakční služba není pro tvou roli dostupná.')
    if key=='labaccess' and not CHALLENGES.lab_enabled():return await respond(i,'Open Lab je dočasně pozastaven. Nová oznámení pro Open Lab nelze připravit.')
    await i.response.send_modal(ArticleForm(key))

@bot.tree.command(name='ticket-info',description='Zobrazit aktuální stav tohoto ticketu',guild=GUILD_OBJ)
async def case_info(i:discord.Interaction):
    if not readable_ticket(i):return await respond(i,'Použij uvnitř svého ticketu.')
    await i.response.send_message(embed=case_embed(i.channel_id,parse_ticket(i.channel.topic)[1]),ephemeral=True)

@bot.tree.command(name='ticket-prevzit',description='Převzít tento ticket jako člen pověřeného týmu',guild=GUILD_OBJ)
async def case_claim(i:discord.Interaction):await case_action(i,'claim')

@bot.tree.command(name='ticket-stav',description='Změnit stav řešení ticketu',guild=GUILD_OBJ)
@app_commands.choices(stav=[app_commands.Choice(name=v,value=k) for k,v in {'active':'V řešení','waiting':'Čeká na žadatele','review':'Předáno k posouzení','release':'Uvolnit převzetí'}.items()])
async def case_status_command(i:discord.Interaction,stav:app_commands.Choice[str]):await case_action(i,stav.value)

@bot.tree.command(name='napoveda',description='Stručný přehled příkazů CYLAB podle tvé role',guild=GUILD_OBJ)
async def help_command(i:discord.Interaction):
    await DIRECTORY_OPEN.open_help(i)

@bot.tree.command(name='stav',description='Zobrazit aktuální stav služeb CYLAB Bota',guild=GUILD_OBJ)
async def status_command(i:discord.Interaction):
    if not check_guild(i):return await respond(i,'Pouze na CYLAB.')
    await i.response.defer(ephemeral=True,thinking=True)
    members=online=None
    try:
        fresh=await asyncio.wait_for(bot.fetch_guild(GUILD_ID,with_counts=True),timeout=10)
        if fresh.id==GUILD_ID:
            members=fresh.approximate_member_count
            online=fresh.approximate_presence_count
    except (discord.HTTPException,asyncio.TimeoutError):pass
    view=status_layout(version=VERSION,ready=bot.is_ready(),
        latency=bot.latency,installed=bot.installed,
        health=IDENTITY.last.health if IDENTITY.last else None,
        results=bot.panel_results,checked_at=bot.panel_checked_at,
        lab_enabled=CHALLENGES.lab_enabled(),
        verification_enabled=VERIFICATION.is_enabled(),
        gate_enabled=VERIFICATION.is_command_gate_active(),
        observatory_enabled=OBSERVATORY.enabled,members=members,online=online)
    await i.followup.send(view=view,ephemeral=True,allowed_mentions=NO_MENTIONS)

async def render_desk_queue(i,page,status_val,mine):
    if not bot.installed or not check_guild(i):return await respond(i,'Fronta není dostupná.')
    if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
    g=i.guild
    try:
        actor,fresh,base,raw=await verified_queue_actor(bot,g,i.user.id,GUILD_ID,ROLES)
        category_id=STATE.get('cases')
        if not category_id:raise ValueError()
        cat=await asyncio.wait_for(bot.fetch_channel(category_id),timeout=10)
        if not isinstance(cat,discord.CategoryChannel) or cat.id!=category_id or cat.guild.id!=g.id:raise ValueError()
        verify_private(g,cat)
        channels=await asyncio.wait_for(g.fetch_channels(),timeout=10)
        rows,skipped=queue_rows(g,actor,fresh,base,raw,channels,category_id,CASES,ROLES)
        selected,total=queue_page(rows,page,status_val if status_val and status_val!='all' else None,actor.id if mine else None)
    except (discord.HTTPException,ValueError,RuntimeError,AttributeError,KeyError,TypeError,sqlite3.Error,asyncio.TimeoutError):return await respond(i,'Frontu nelze ověřit.')
    pages=max(1,(total+9)//10)
    e=embed('Community Desk | Fronta případů',f'{total} případů pro zvolený filtr · strana {page}/{pages} · '+('Moje přidělené případy' if mine else 'Dostupné případy týmu')+'. Řazení: priorita, potom nejstarší evidence.',ACCENT,'OPERATIONS / QUEUE')
    for r in selected:
        age=f" · <t:{r['created']}:R>" if r['created'] else ' · starší evidence'
        assignment=' · tvoje' if r['assignee']==str(actor.id) else ' · přiděleno' if r['assignee'] else ' · nepřevzato'
        e.add_field(name=f"{PRIORITIES[r['priority']]} · {SERVICES[r['kind']].title}",value=f"<#{r['id']}> · {STATUS[r['status']]}"+assignment+age,inline=False)
    if not selected:e.add_field(name='Žádné položky',value='Na této straně nejsou případy.',inline=False)
    if skipped:e.add_field(name='Kontrola přístupu',value=f'{skipped} případů bylo vynecháno kvůli neověřené evidenci nebo ACL. Správce musí ověřit jejich nastavení.',inline=False)
    e.add_field(name='Další postup',value=command_links('Otevři dostupný kanál případu. **/ticket-prevzit** · **/desk priorita** · **/desk predat**.',bot.command_ids),inline=False)
    uid=i.user.id
    v=discord.ui.View(timeout=300)
    async def nav(j,new_page,new_mine):
        if j.user.id!=uid:return await respond(j,'Tento přehled není dostupný.')
        v.stop();await render_desk_queue(j,new_page,status_val,new_mine)
    if page>1:
        prev_b=discord.ui.Button(label='Předchozí',style=discord.ButtonStyle.secondary)
        prev_b.callback=lambda j:nav(j,page-1,mine);v.add_item(prev_b)
    if page<pages and page<4:
        next_b=discord.ui.Button(label='Další',style=discord.ButtonStyle.secondary)
        next_b.callback=lambda j:nav(j,page+1,mine);v.add_item(next_b)
    toggle_b=discord.ui.Button(label='Všechny případy' if mine else 'Pouze moje',style=discord.ButtonStyle.primary)
    toggle_b.callback=lambda j:nav(j,1,not mine);v.add_item(toggle_b)
    ref_b=discord.ui.Button(label='Obnovit',style=discord.ButtonStyle.secondary)
    ref_b.callback=lambda j:nav(j,page,mine);v.add_item(ref_b)
    await i.followup.send(embed=validate_embed(e),view=v,ephemeral=True,allowed_mentions=NO_MENTIONS)

@bot.tree.command(name='ticket-fronta',description='Přehled otevřených případů pro pověřené týmy',guild=GUILD_OBJ)
@app_commands.choices(stav=[app_commands.Choice(name='Všechny stavy',value='all'),*[app_commands.Choice(name=v,value=k) for k,v in STATUS.items()]])
async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,4]=1,stav:app_commands.Choice[str]|None=None,moje:bool=False):
    await render_desk_queue(i,strana,stav.value if stav else None,moje)


# Editorial workflow: all bot publication paths pass independent review.
def editorial_services(i):
    if not check_guild(i) or not bot.installed or i.user.bot or i.user.pending or i.user.is_timed_out():return []
    return [k for k,p in PUBLISH.items() if k in CHANNELS and authorized(i.user.id,i.guild.owner_id,[r.id for r in i.user.roles],ROLES,p[2])]

ARTICLE_STATUS={'pending':'Čeká na posouzení','approved':'Schváleno / naplánováno','rejected':'Vráceno','sending':'Odesílá se','published':'Publikováno','blocked':'Pozastaveno — nutná kontrola','withdrawn':'Staženo'}

def article_detail_view(uid,r):
    v=discord.ui.View(timeout=300)
    is_author=str(uid)==r['author']
    if r['status']=='pending' and not is_author:
        app_b=discord.ui.Button(label='Schválit ihned',style=discord.ButtonStyle.success)
        async def app_cb(i):
            if i.user.id!=uid:return await respond(i,'Tento panel není dostupný.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:cur=ARTICLES.get(r['id'])
            except ValueError:return await respond(i,'Článek není dostupný.')
            c=await publication_target(i,cur['service'])
            if cur['status']!='pending' or str(i.user.id)==cur['author'] or c is None:
                return await respond(i,'Článek už nelze posoudit.')
            brief=editorial_briefing(
                stage='Nezávislé posouzení — schválit k okamžité publikaci',
                service=cur['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(cur['service']),
                title=cur['title'],body=cur['body'],source=cur['source'],article=cur,
                status_label=ARTICLE_STATUS[cur['status']],guild_id=GUILD_ID,reviewer_id=i.user.id,delay_minutes=0,approve=True,
            )
            await i.followup.send(brief,embed=article_embed(cur['service'],cur['title'],cur['body'],cur['source']),view=ReviewDecision(i.user.id,cur['id'],True,'',0,cur['revision']),ephemeral=True,allowed_mentions=NO_MENTIONS)
        app_b.callback=app_cb;v.add_item(app_b)
        sch_b=discord.ui.Button(label='Naplánovat',style=discord.ButtonStyle.primary)
        async def sch_cb(i):
            if i.user.id!=uid:return await respond(i,'Tento panel není dostupný.')
            m=discord.ui.Modal(title=f'Naplánovat článek #{r["id"]}',timeout=300)
            mins=discord.ui.TextInput(label='Odklad publikace v minutách (1–43200)',default='60',max_length=5)
            note=discord.ui.TextInput(label='Poznámka (volitelná)',required=False,max_length=300)
            m.add_item(mins);m.add_item(note)
            async def on_sub(j):
                if j.user.id!=uid:return await respond(j,'Formulář není dostupný.')
                try:
                    delay=int(str(mins).strip())
                    if not 1<=delay<=43200:raise ValueError('Odklad musí být 1–43200 minut.')
                    cur=ARTICLES.get(r['id'])
                except ValueError as exc:return await respond(j,str(exc))
                await j.response.defer(ephemeral=True,thinking=True)
                c=await publication_target(j,cur['service'])
                if cur['status']!='pending' or str(j.user.id)==cur['author'] or c is None:
                    return await respond(j,'Článek už nelze posoudit.')
                brief=editorial_briefing(
                    stage=f'Nezávislé posouzení — naplánovat (+{delay} min)',
                    service=cur['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(cur['service']),
                    title=cur['title'],body=cur['body'],source=cur['source'],article=cur,
                    status_label=ARTICLE_STATUS[cur['status']],guild_id=GUILD_ID,reviewer_id=j.user.id,delay_minutes=delay,approve=True,
                )
                await j.followup.send(brief,embed=article_embed(cur['service'],cur['title'],cur['body'],cur['source']),view=ReviewDecision(j.user.id,cur['id'],True,str(note).strip(),delay,cur['revision']),ephemeral=True,allowed_mentions=NO_MENTIONS)
            m.on_submit=on_sub;await i.response.send_modal(m)
        sch_b.callback=sch_cb;v.add_item(sch_b)
        ret_b=discord.ui.Button(label='Vrátit autorovi',style=discord.ButtonStyle.danger)
        async def ret_cb(i):
            if i.user.id!=uid:return await respond(i,'Tento panel není dostupný.')
            m=discord.ui.Modal(title=f'Vrátit článek #{r["id"]}',timeout=300)
            note=discord.ui.TextInput(label='Důvod vrácení autorovi',style=discord.TextStyle.paragraph,min_length=3,max_length=400)
            m.add_item(note)
            async def on_sub(j):
                if j.user.id!=uid:return await respond(j,'Formulář není dostupný.')
                await j.response.defer(ephemeral=True,thinking=True)
                try:cur=ARTICLES.get(r['id'])
                except ValueError:return await respond(j,'Článek není dostupný.')
                c=await publication_target(j,cur['service'])
                if cur['status']!='pending' or str(j.user.id)==cur['author'] or c is None:
                    return await respond(j,'Článek už nelze posoudit.')
                brief=editorial_briefing(
                    stage='Nezávislé posouzení — vrátit autorovi',
                    service=cur['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(cur['service']),
                    title=cur['title'],body=cur['body'],source=cur['source'],article=cur,
                    status_label=ARTICLE_STATUS[cur['status']],guild_id=GUILD_ID,reviewer_id=j.user.id,approve=False,
                )
                await j.followup.send(brief,embed=article_embed(cur['service'],cur['title'],cur['body'],cur['source']),view=ReviewDecision(j.user.id,cur['id'],False,str(note).strip(),0,cur['revision']),ephemeral=True,allowed_mentions=NO_MENTIONS)
            m.on_submit=on_sub;await i.response.send_modal(m)
        ret_b.callback=ret_cb;v.add_item(ret_b)
    if is_author and r['status'] in ('rejected','withdrawn'):
        rev_b=discord.ui.Button(label='Upravit a předat znovu',style=discord.ButtonStyle.primary)
        async def rev_cb(i):
            if i.user.id!=uid:return await respond(i,'Tento panel není dostupný.')
            try:cur=ARTICLES.get(r['id'])
            except ValueError:return await respond(i,'Článek není dostupný.')
            if cur['status'] not in ('rejected','withdrawn') or str(i.user.id)!=cur['author']:
                return await respond(i,'Koncept už nelze upravit.')
            marker='\n\n**Výběr ze zdroje — nikoli úplný soupis**'
            is_digest=marker in cur['body']
            m=discord.ui.Modal(title=f'Upravit koncept #{cur["id"]}',timeout=600)
            head=None;src=None
            if not is_digest:
                head=discord.ui.TextInput(label='Nadpis',max_length=200,default=cur['title'][:200])
                m.add_item(head)
            body=discord.ui.TextInput(label='Český kontext' if is_digest else 'Text a kontext',style=discord.TextStyle.paragraph,max_length=1200 if is_digest else 3500,default=(cur['body'].partition(marker)[0] if is_digest else cur['body'])[:1200 if is_digest else 3500])
            m.add_item(body)
            if not is_digest:
                src=discord.ui.TextInput(label='Veřejný HTTPS zdroj (volitelný)',required=False,max_length=500,default=(cur['source'] or '')[:500])
                m.add_item(src)
            async def on_sub(j):
                if j.user.id!=uid:return await respond(j,'Formulář není dostupný.')
                await j.response.defer(ephemeral=True,thinking=True)
                t_val=None if is_digest else str(head)
                s_val=None if is_digest else str(src)
                try:
                    fresh,title,btxt,source=ARTICLES.revision_content(cur['id'],j.user.id,str(body),t_val,s_val)
                    c=await publication_target(j,fresh['service'])
                    if c is None:return await respond(j,'Oprávnění není dostupné.')
                except ValueError as exc:return await respond(j,str(exc))
                brief=editorial_briefing(
                    stage=f"Náhled nové revize konceptu #{cur['id']} — čeká na nové schválení",
                    service=fresh['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(fresh['service']),
                    title=title,body=btxt,source=source,article=fresh,
                    status_label=ARTICLE_STATUS[fresh['status']],guild_id=GUILD_ID,
                )
                await j.followup.send(brief,embed=article_embed(fresh['service'],title,btxt,source),view=RevisionDecision(j.user.id,cur['id'],fresh['revision'],str(body),t_val,s_val),ephemeral=True,allowed_mentions=NO_MENTIONS)
            m.on_submit=on_sub;await i.response.send_modal(m)
        rev_b.callback=rev_cb;v.add_item(rev_b)
    if is_author and r['status'] in ('pending','approved'):
        wd_b=discord.ui.Button(label='Stáhnout koncept',style=discord.ButtonStyle.danger)
        async def wd_cb(i):
            if i.user.id!=uid:return await respond(i,'Tento panel není dostupný.')
            m=discord.ui.Modal(title=f'Stáhnout koncept #{r["id"]}',timeout=300)
            why=discord.ui.TextInput(label='Důvod stažení',min_length=3,max_length=400)
            m.add_item(why)
            async def on_sub(j):
                if j.user.id!=uid:return await respond(j,'Formulář není dostupný.')
                await j.response.defer(ephemeral=True,thinking=True)
                try:
                    cur=ARTICLES.get(r['id'])
                    access=PublicationAccess(bot,GUILD_ID,ROLES,CHANNELS)
                    snapshot=await access.snapshot(j.guild,[j.user.id])
                    await access.target(j.guild,cur['service'],[j.user.id],snapshot)
                    override=j.user.id==snapshot[0] or ROLES['Administrator'] in snapshot[2][j.user.id]
                    ARTICLES.withdraw(cur['id'],j.user.id,str(why),override)
                except ValueError as exc:return await respond(j,str(exc))
                except (discord.HTTPException,TypeError,KeyError,AttributeError):return await respond(j,'Aktuální oprávnění nelze ověřit.')
                await respond(j,f'Koncept #{cur["id"]} byl stažen. Bot jej nezveřejní.')
            m.on_submit=on_sub;await i.response.send_modal(m)
        wd_b.callback=wd_cb;v.add_item(wd_b)
    return v if v.children else None

async def article_listing(i,own):
    services=editorial_services(i)
    if not services:return await respond(i,'Redakce je dostupná jen oprávněným týmům.')
    await i.response.defer(ephemeral=True,thinking=True)
    access=PublicationAccess(bot,GUILD_ID,ROLES,CHANNELS)
    try:snapshot=await access.snapshot(i.guild,[i.user.id])
    except (discord.HTTPException,ValueError,TypeError,KeyError,AttributeError):return await respond(i,'Aktuální oprávnění nelze ověřit.')
    verified=[]
    for key in services:
        try:await access.target(i.guild,key,[i.user.id],snapshot)
        except (discord.HTTPException,ValueError,TypeError,KeyError,AttributeError):continue
        verified.append(key)
    if not verified:return await respond(i,'Redakce není dostupná.')
    services=verified
    rows=ARTICLES.list(services,author=i.user.id if own else None,pending_only=not own)
    pick=None
    if rows:
        uid=i.user.id
        pick=discord.ui.Select(placeholder='Otevřít náhled a akce konceptu…',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=f"{EDITORIAL[r['service']][0]} · {ARTICLE_STATUS[r['status']]}"[:100],value=str(r['id'])) for r in rows])
        async def open_art(j):
            if j.user.id!=uid:return await respond(j,'Tento přehled není dostupný.')
            await j.response.defer(ephemeral=True,thinking=True)
            try:r=ARTICLES.get(int(pick.values[0]))
            except ValueError:return await respond(j,'Článek není dostupný.')
            c=await publication_target(j,r['service']) if r['service'] in editorial_services(j) else None
            if c is None:return await respond(j,'Článek není dostupný.')
            brief=editorial_briefing(
                stage=f"Redakční detail a přesný veřejný náhled · #{r['id']}",
                service=r['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(r['service']),
                title=r['title'],body=r['body'],source=r['source'],article=r,
                status_label=ARTICLE_STATUS[r['status']],guild_id=GUILD_ID,
            )
            ae=article_embed(r['service'],r['title'],r['body'],r['source'])
            dv=article_detail_view(j.user.id,r)
            dkw=dict(content=brief,embed=validate_embed(ae),ephemeral=True,allowed_mentions=NO_MENTIONS)
            if dv is not None:dkw['view']=dv
            await j.followup.send(**dkw)
        pick.callback=open_art
    view=editorial_queue_layout(rows,own=own,status_labels=ARTICLE_STATUS,select_control=pick)
    await i.followup.send(view=view,ephemeral=True,allowed_mentions=NO_MENTIONS)

@bot.tree.command(name='redakcni-fronta',description='Zobrazit koncepty čekající na nezávislé schválení',guild=GUILD_OBJ)
async def review_queue(i:discord.Interaction):await article_listing(i,False)

@bot.tree.command(name='moje-clanky',description='Zobrazit stav vlastních redakčních konceptů',guild=GUILD_OBJ)
async def my_articles(i:discord.Interaction):await article_listing(i,True)

@bot.tree.command(name='redakcni-detail',description='Zobrazit text, zdroj a stav redakčního konceptu',guild=GUILD_OBJ)
async def editorial_detail(i:discord.Interaction,cislo:int):
    services=editorial_services(i)
    if not services:return await respond(i,'Redakce není dostupná.')
    await i.response.defer(ephemeral=True,thinking=True)
    try:r=ARTICLES.get(cislo)
    except ValueError:return await respond(i,'Článek není dostupný.')
    c=await publication_target(i,r['service']) if r['service'] in services else None
    if c is None:return await respond(i,'Článek není dostupný.')
    brief=editorial_briefing(
        stage=f"Redakční detail a přesný veřejný náhled · #{cislo}",
        service=r['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(r['service']),
        title=r['title'],body=r['body'],source=r['source'],article=r,
        status_label=ARTICLE_STATUS[r['status']],guild_id=GUILD_ID,
    )
    e=article_embed(r['service'],r['title'],r['body'],r['source'])
    dv=article_detail_view(i.user.id,r)
    dkw=dict(content=brief,embed=validate_embed(e),ephemeral=True,allowed_mentions=NO_MENTIONS)
    if dv is not None:dkw['view']=dv
    await i.followup.send(**dkw)

@bot.tree.command(name='redakcni-rozhodnuti',description='Schválit nebo vrátit cizí koncept po kontrole obsahu',guild=GUILD_OBJ)
@app_commands.describe(cislo='Číslo konceptu z fronty',schvalit='Ano = schválit, ne = vrátit',poznamka='U vrácení povinné vysvětlení',za_minut='Odklad publikace v minutách, 0 = co nejdříve')
async def editorial_review(i:discord.Interaction,cislo:int,schvalit:bool,poznamka:str='',za_minut:app_commands.Range[int,0,43200]=0):
    if not editorial_services(i):return await respond(i,'Redakce není dostupná.')
    await i.response.defer(ephemeral=True,thinking=True)
    try:r=ARTICLES.get(cislo)
    except ValueError:return await respond(i,'Článek není dostupný.')
    c=await publication_target(i,r['service'])
    if c is None:return await respond(i,'Článek není dostupný.')
    # Explicit second step with the exact current content.
    if str(i.user.id)==r['author']:return await respond(i,'Vlastní článek musí posoudit jiný redaktor.')
    if r['status']!='pending':return await respond(i,'Článek už není ve frontě ke schválení.')
    brief=editorial_briefing(
        stage=f'Nezávislé posouzení — {"schválit" if schvalit else "vrátit autorovi"}',
        service=r['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(r['service']),
        title=r['title'],body=r['body'],source=r['source'],article=r,
        status_label=ARTICLE_STATUS[r['status']],guild_id=GUILD_ID,reviewer_id=i.user.id,delay_minutes=za_minut,approve=schvalit,
    )
    await i.followup.send(brief,embed=article_embed(r['service'],r['title'],r['body'],r['source']),view=ReviewDecision(i.user.id,cislo,schvalit,poznamka,za_minut,r['revision']),ephemeral=True,allowed_mentions=NO_MENTIONS)

class ReviewDecision(discord.ui.View):
    def __init__(self,uid,aid,approve,note,delay,revision):
        super().__init__(timeout=300);self.uid=uid;self.aid=aid;self.approve=approve;self.note=note;self.delay=delay;self.revision=revision;self.used=False
    @discord.ui.button(label='Potvrdit rozhodnutí',style=discord.ButtonStyle.primary)
    async def confirm(self,i,button):
        if self.used or i.user.id!=self.uid:return await respond(i,'Toto rozhodnutí není dostupné.')
        self.used=True
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            r=ARTICLES.get(self.aid)
            if await publication_target(i,r['service']) is None:return await respond(i,'Oprávnění již není dostupné.')
            import time
            now=int(time.time())
            r=ARTICLES.review(self.aid,i.user.id,self.approve,self.note,now+self.delay*60,now=now,expected_revision=self.revision)
        except ValueError as exc:return await respond(i,str(exc))
        self.stop();await respond(i,f'Článek #{self.aid}: {ARTICLE_STATUS[r["status"]]}.')
    @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
    async def cancel(self,i,button):
        if self.used or i.user.id!=self.uid:return await respond(i,'Toto rozhodnutí není dostupné.')
        self.used=True;self.stop();await i.response.edit_message(content='Posouzení zrušeno.',embed=None,view=None)

class RevisionDecision(discord.ui.View):
    def __init__(self,uid,aid,rev,body,title,source):
        super().__init__(timeout=300);self.uid=uid;self.aid=aid;self.rev=rev;self.body=body;self.title=title;self.source=source;self.used=False
    @discord.ui.button(label='Předat novou revizi',style=discord.ButtonStyle.success)
    async def confirm(self,i,button):
        if self.used or i.user.id!=self.uid:return await respond(i,'Náhled není dostupný.')
        self.used=True;self.stop();await i.response.defer(ephemeral=True,thinking=True)
        try:
            r=ARTICLES.get(self.aid)
            if await publication_target(i,r['service']) is None:return await respond(i,'Oprávnění již není dostupné.')
            result=ARTICLES.revise(self.aid,i.user.id,self.body,self.title,self.source,self.rev)
        except ValueError as exc:return await respond(i,str(exc))
        await respond(i,f"Koncept #{self.aid}, revize {result['revision']}, čeká na nové nezávislé schválení.")
    @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
    async def cancel(self,i,button):
        if self.used or i.user.id!=self.uid:return await respond(i,'Náhled není dostupný.')
        self.used=True;self.stop();await i.response.edit_message(content='Úprava revize zrušena.',embed=None,view=None)
@bot.tree.command(name='redakcni-upravit',description='Upravit vlastní vrácený či stažený koncept a předat znovu',guild=GUILD_OBJ)
async def editorial_revise(i:discord.Interaction,cislo:int,text:str,nadpis:str|None=None,zdroj:str|None=None):
    if not editorial_services(i):return await respond(i,'Redakce není dostupná.')
    await i.response.defer(ephemeral=True,thinking=True)
    try:
        r,title,body,source=ARTICLES.revision_content(cislo,i.user.id,text,nadpis,zdroj)
        c=await publication_target(i,r['service'])
        if c is None:return await respond(i,'Oprávnění není dostupné.')
    except ValueError as exc:return await respond(i,str(exc))
    brief=editorial_briefing(
        stage=f'Náhled nové revize konceptu #{cislo} — čeká na nové schválení',
        service=r['service'],channel_mention=c.mention,publisher_status=PUBLISHERS.status(r['service']),
        title=title,body=body,source=source,article=r,
        status_label=ARTICLE_STATUS[r['status']],guild_id=GUILD_ID,
    )
    await i.followup.send(brief+'\nU týdenního digestu zůstává původní výběr a odkazy, mění se pouze český kontext. Potvrzením se koncept vrátí do fronty, nikoli do veřejného kanálu.',embed=article_embed(r['service'],title,body,source),view=RevisionDecision(i.user.id,cislo,r['revision'],text,nadpis,zdroj),ephemeral=True,allowed_mentions=NO_MENTIONS)

@bot.tree.command(name='redakcni-stahnout',description='Zastavit vlastní koncept nebo naplánovanou publikaci',guild=GUILD_OBJ)
async def editorial_withdraw(i:discord.Interaction,cislo:int,duvod:str):
    if not editorial_services(i):return await respond(i,'Redakce není dostupná.')
    await i.response.defer(ephemeral=True,thinking=True)
    try:
        r=ARTICLES.get(cislo)
        access=PublicationAccess(bot,GUILD_ID,ROLES,CHANNELS)
        snapshot=await access.snapshot(i.guild,[i.user.id])
        await access.target(i.guild,r['service'],[i.user.id],snapshot)
        override=i.user.id==snapshot[0] or ROLES['Administrator'] in snapshot[2][i.user.id]
        ARTICLES.withdraw(cislo,i.user.id,duvod,override)
    except ValueError as exc:return await respond(i,str(exc))
    except (discord.HTTPException,TypeError,KeyError,AttributeError):return await respond(i,'Aktuální oprávnění nelze ověřit.')
    await respond(i,f'Koncept #{cislo} byl stažen. Bot jej nezveřejní.')

@bot.tree.command(name='redakcni-overit',description='Vlastník: ověřit doručenou zprávu nebo uzavřít neodeslaný blokovaný článek',guild=GUILD_OBJ)
async def editorial_reconcile(i:discord.Interaction,cislo:int,zprava:str='',potvrdit:bool=False,neodeslano:bool=False):
    if not check_guild(i) or not bot.installed or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Pouze vlastník serveru.')
    await i.response.defer(ephemeral=True,thinking=True)
    try:
        r=ARTICLES.get(cislo)
        if r['status']!='blocked' or not r['reviewer'] or r['reviewer']==r['author']:raise ValueError('Článek nečeká na ověření.')
        access=PublicationAccess(bot,GUILD_ID,ROLES,CHANNELS)
        snapshot=await access.snapshot(i.guild,[i.user.id])
        if i.user.id!=snapshot[0]:raise ValueError('Oprávnění již není dostupné.')
        if neodeslano:
            if not potvrdit:return await respond(i,f'Označení blokovaného článku #{cislo} jako neodeslaného jej přesune do stavu staženo bez dalšího odesílání. Nejprve ověř cílový kanál a potvrď potvrdit:true.')
            ARTICLES.discard_blocked(cislo,i.user.id,zprava or 'Ověřeno vlastníkem — zpráva v kanálu neexistuje.')
            return await respond(i,f'Blokovaný článek #{cislo} uzavřen jako neodeslaný. Autor jej nyní může upravit přes /redakcni-upravit.')
        mid=snowflake(zprava)
        c=await access.target(i.guild,r['service'],[i.user.id],snapshot)
        m=await asyncio.wait_for(c.fetch_message(mid),timeout=15)
        candidates=article_reconciliation_candidates(r['service'],r['title'],r['body'],r['source'])
        wid=STATE.get(PUBLISHERS.key(r['service']))
        native=matches_any_delivery(m,r,candidates,bot.user.id,GUILD_ID,c.id,mid)
        branded=bool(wid and matches_any_delivery(m,r,candidates,bot.user.id,GUILD_ID,c.id,mid,webhook_id=wid))
        if not (native or branded):
            raise ValueError('Zpráva neodpovídá evidovanému článku a revizi.')
        if not potvrdit:return await respond(i,'Přesná zpráva ověřena. Opakuj s potvrdit:true pro zaevidování doručení. Bot nic neodešle.')
        if i.guild.owner_id!=i.user.id:raise ValueError('Oprávnění již není dostupné.')
        ARTICLES.reconcile_delivered(cislo,r['revision'],i.user.id,c.id,mid)
    except ValueError as exc:return await respond(i,str(exc))
    except (discord.HTTPException,asyncio.TimeoutError,TypeError,KeyError,AttributeError):return await respond(i,'Zprávu nelze spolehlivě ověřit.')
    await respond(i,'Existující doručená zpráva zaevidována. Nic nebylo znovu odesláno.')

@tasks.loop(seconds=60)
async def editorial_worker():
    if bot.installed and bot.is_ready():await HEALTH.run('editorial',publish_due_articles)

async def publish_due_articles():
    g=bot.get_guild(GUILD_ID)
    if g is None or g.unavailable:raise RuntimeError('Guild unavailable')
    for r in ARTICLES.due():
        if not bot.is_ready() or g.unavailable:break
        if not ARTICLES.claim(r['id']):continue
        try:
            if r['author']==r['reviewer']:raise ValueError('Chybí nezávislé schválení.')
            c=await PublicationAccess(bot,GUILD_ID,ROLES,CHANNELS).target(g,r['service'],[int(r['author']),int(r['reviewer'])])
            e=article_embed(r['service'],r['title'],r['body'],r['source'])
            e.set_footer(text=receipt_footer(r))
            hook=await PUBLISHERS.resolve(g,r['service'],c)
            m=await asyncio.wait_for(PUBLISHERS.send(c,hook,embed=e,allowed_mentions=NO_MENTIONS),timeout=20)
            ARTICLES.finish(r['id'],c.id,m.id)
        except asyncio.CancelledError:
            ARTICLES.fail(r['id'],'Odeslání přerušeno. Před novým pokusem ověř cílový kanál.')
            raise
        except Exception as exc:
            LOG.warning('Editorial article %s paused: %s',r['id'],type(exc).__name__)
            ARTICLES.fail(r['id'],'Odeslání neověřeno nebo oprávnění nedostupná. Před novým pokusem ověř cílový kanál; automatické opakování je vypnuté.')

VERIFICATION_STORE=VerificationStore(MODERATION)
VERIFICATION=VerificationService(bot,GUILD_ID,ROLES,CHANNELS,STATE,VERIFICATION_STORE)
VERIFICATION_GROUP=VERIFICATION.register(GUILD_OBJ,respond,check_guild)

register_knowledge(bot,GUILD_OBJ,ROLES,CHANNELS,KNOWLEDGE,embed,respond,check_verified)
INTELLIGENCE=Intelligence(CASES,ARTICLES,KNOWLEDGE,CULTURE,EVENTS,CHALLENGES,VOICE_ROOMS,MODERATION)
WelcomeView=register_community(bot,GUILD_OBJ,ROLES,CHANNELS,embed,respond,check_guild,lambda i:NAVIGATOR(i),intelligence=INTELLIGENCE,lab_enabled=CHALLENGES.lab_enabled,member_verified=lambda g,m:VERIFICATION.member_verified(g,m))

register_moderation(bot,GUILD_OBJ,ROLES,MODERATION,embed,respond,check_guild)
from staff_appointments import register as register_appointments
APPOINTMENTS=register_appointments(bot,GUILD_OBJ,ROLES,respond)
DESK_GROUP=register_desk(bot,GUILD_OBJ,ROLES,STATE,CASES,embed,respond,check_guild,staff_roles,refresh_case_panel,MODERATION)

CULTURE_GROUP,IdeasPanel=register_culture(bot,GUILD_OBJ,ROLES,CHANNELS,CULTURE,embed,respond,check_verified)

VOICE=DynamicVoice(bot,GUILD_OBJ,STATE,VOICE_ROOMS,embed,respond,check_verified)
VERIFICATION.voice=VOICE
VERIFICATION.lab_enabled=CHALLENGES.lab_enabled
VOICE.member_verified=VERIFICATION.member_verified
VOICE.verification_role=lambda: (p.role_id if (p:=VERIFICATION.active_policy()) and p.dynamic_voice_category else None)
VOICE.register()

@tasks.loop(seconds=30)
async def voice_worker():
    g=bot.get_guild(GUILD_ID)
    if g is not None and bot.is_ready() and not g.unavailable:await HEALTH.run('voice',lambda:VOICE.sweep(g))

EVENTS_GROUP,EventsPanel=register_events(bot,GUILD_OBJ,ROLES,CHANNELS,EVENTS,embed,respond,check_verified)
OPPORTUNITIES=Opportunities(EVENTS)
OPEN_OPPORTUNITIES=register_opportunities(bot,GUILD_OBJ,ROLES,CHANNELS,OPPORTUNITIES,embed,respond,check_verified)

CHALLENGE_GROUP,ChallengePanel=register_challenges(bot,GUILD_OBJ,ROLES,CHANNELS,CHALLENGES,embed,respond,check_verified)
LEARNING=Learning(CHALLENGES)
LEARNING_UI=register_learning(bot,GUILD_OBJ,ROLES,CHANNELS,LEARNING,embed,respond,check_verified,knowledge=KNOWLEDGE)

OBSERVATORY_STORE=Observatory(ARTICLES)
SPARK_STORE=SparkStore(ARTICLES)
SPARK=SparkIntelligence(SPARK_STORE,sources={'learning':LEARNING,'knowledge':KNOWLEDGE,'challenges':CHALLENGES,'events':EVENTS,'opportunities':OPPORTUNITIES,'lab_enabled':CHALLENGES.lab_enabled})
OBSERVATORY=ObservatoryService(bot,GUILD_OBJ,OBSERVATORY_STORE,embed,respond,check_verified,publication_target,(os.environ.get('POLYGON_OBSERVATORY','0')=='1' or bool(OBSERVATORY_STORE.enabled_feeds())),channels=CHANNELS,publishers=PUBLISHERS,spark=SPARK)
OBSERVATORY.register()

@tasks.loop(minutes=30)
async def observatory_worker():
    if bot.installed:await HEALTH.run('observatory',OBSERVATORY.collect)


@tasks.loop(minutes=5)
async def spark_worker():
    if bot.installed and SPARK.is_background_active():
        await HEALTH.run('spark',lambda:SPARK.run_background_cycle(OBSERVATORY_STORE))

NAVIGATOR=register_navigator(bot,GUILD_OBJ,ROLES,CHANNELS,STATE,embed,respond,check_verified,lambda:OBSERVATORY.enabled,actions={
    'roles':lambda i:bot.tree.get_command('role',guild=GUILD_OBJ).callback(i),
    'profile':lambda i:bot.tree.get_command('profil',guild=GUILD_OBJ).callback(i),
    'tickets':lambda i:DESK_GROUP.get_command('moje').callback(i),
    'control':lambda i:CONTROL_CENTRE(i),
    'learning':lambda i:LEARNING_UI['open'](i),
    'recommend':lambda i:LEARNING_UI['recommend'](i),
    'radar':lambda i:OBSERVATORY.open_reader(i,'security'),
    'opportunities':lambda i:OPEN_OPPORTUNITIES(i,'public',1),
    'ask':lambda i:SPARK_GROUP.open_ask_modal(i),
},content={
    'learning':LEARNING,'challenges':CHALLENGES,'events':EVENTS,
    'opportunities':OPPORTUNITIES,'observatory':OBSERVATORY_STORE,'knowledge':KNOWLEDGE,
    'lab_enabled':CHALLENGES.lab_enabled,
})

DIRECTORY_OPEN=register_directory(bot,GUILD_OBJ,CHANNELS,STATE,respond,check_verified,actions={
    'learning':lambda i:LEARNING_UI['open'](i),
    'challenges':lambda i:CHALLENGE_GROUP.get_command('pokrok').callback(i),
    'opportunities':lambda i:OPEN_OPPORTUNITIES(i,'public',1),
    'radar':lambda i:OBSERVATORY.open_reader(i,'security'),
    'navigator':lambda i:NAVIGATOR(i),
    'lab':lambda i:begin_ticket(i,'lab'),
    'ticket':lambda i:begin_ticket(i,'support'),
    'ask':lambda i:SPARK_GROUP.open_ask_modal(i),
},lab_enabled=CHALLENGES.lab_enabled,roles_map=ROLES)

async def sync_spark_worker():
    active=SPARK.is_background_active()
    HEALTH.cycles['spark'].enabled=active
    if active and bot.installed and not spark_worker.is_running():
        spark_worker.start()
    elif not active and spark_worker.is_running():
        await stop_workers([spark_worker])

def spark_allowed_actions(g,m):
    vis=visible_public_channels(g,m,CHANNELS,STATE.data['objects'],lab_enabled=CHALLENGES.lab_enabled)
    allowed={'directory','learning','ticket'}
    if 'challenges' in vis:allowed.add('challenges')
    if 'security' in vis:allowed.add('radar')
    if 'events' in vis:allowed.add('events')
    if opportunities_visible(g,m,CHANNELS,vis):allowed.add('opportunities')
    return allowed

SPARK_OPS_CTX={'intelligence':INTELLIGENCE}
SPARK_GROUP=register_spark(bot,GUILD_OBJ,SPARK,OBSERVATORY_STORE,respond,check_verified,actions={
    'directory':lambda i:DIRECTORY_OPEN(i),
    'learning':lambda i:LEARNING_UI['open'](i),
    'challenges':lambda i:CHALLENGE_GROUP.get_command('pokrok').callback(i),
    'radar':lambda i:OBSERVATORY.open_reader(i,'security'),
    'events':lambda i:bot.tree.get_command('akce',guild=GUILD_OBJ).get_command('prehled').callback(i),
    'opportunities':lambda i:OPEN_OPPORTUNITIES(i,'public',1),
    'ticket':lambda i:begin_ticket(i,'support'),
},visible_channels_fn=lambda g,m:', '.join(
    f'#{c.name}' for c in visible_public_channels(g,m,CHANNELS,STATE.data['objects'],lab_enabled=CHALLENGES.lab_enabled).values()
),sync_worker_fn=sync_spark_worker,ops_context=SPARK_OPS_CTX,owner_check_guild=check_guild,allowed_actions_fn=spark_allowed_actions)

register_permission_audit(bot,GUILD_OBJ,ROLES,CHANNELS,STATE,CASES,embed,respond,check_guild)

RECOGNITION=Recognition(CULTURE)
register_recognition(bot,GUILD_OBJ,ROLES,CHANNELS,RECOGNITION,embed,respond,check_verified,member_guild_ok=check_guild)

register_intelligence(bot,GUILD_OBJ,INTELLIGENCE,embed,respond,check_verified,ROLES,owner_check_guild=check_guild)
DIGESTS=Digests(CULTURE)
DIGESTS.recover()
DIGEST_SERVICE=DigestService(bot,GUILD_OBJ,DIGESTS,INTELLIGENCE,embed,respond,check_guild)
DIGEST_SERVICE.register()

GATEWAY=Gateway(gateway_config(os.environ))
register_gateway(bot,GUILD_OBJ,GATEWAY,embed,respond,check_guild)

@tasks.loop(minutes=5)
async def gateway_worker():
    if bot.installed:await HEALTH.run('gateway',GATEWAY.collect)

NOTICES=Notices(EVENTS)
NOTICES.recover()
NOTIFICATIONS=NotificationService(bot,GUILD_OBJ,CHANNELS.get('events'),NOTICES,os.environ.get('POLYGON_EVENT_DM','0')=='1')
NOTIFICATIONS.register(embed,respond,check_guild,member_verified=check_verified)

@tasks.loop(seconds=30)
async def notification_worker():
    g=bot.get_guild(GUILD_ID)
    if g is not None and bot.is_ready() and not g.unavailable:await HEALTH.run('notifications',lambda:NOTIFICATIONS.collect(g))

AUDIT_STORE=AuditStream(MODERATION,CASES)
AUDIT_STORE.recover()
AUDIT=AuditService(bot,GUILD_OBJ,STATE,ROLES,CHANNELS,AUDIT_STORE,MOD_GUARD)
AUDIT.register(embed,respond,check_guild)
RETENTION=Retention(AUDIT_STORE)
RETENTION_SERVICE=RetentionService(bot,GUILD_OBJ,AUDIT,RETENTION)
RETENTION_SERVICE.register(embed,respond,check_guild)
AUDIT_SOURCES=Sources(AUDIT_STORE,AUDIT,GUILD_OBJ)
KNOWLEDGE.audit=AUDIT_STORE
RECOGNITION.audit=AUDIT_STORE
GUARD_STORE=Guard(AUDIT_STORE)
GUARD=GuardService(bot,GUILD_OBJ,AUDIT,GUARD_STORE,ROLES,AUDIT_MEMBERS,GUARD_LINKS)
GUARD.register(embed,respond,check_guild)
CONTAINMENT=Containment(GUARD_STORE)
ContainmentService(bot,GUILD_OBJ,AUDIT,CONTAINMENT).register(embed,respond,check_guild)
GUARD_REACTIONS=Reactions(bot,GUILD_OBJ,AUDIT,GUARD_STORE,ROLES)

@tasks.loop(seconds=30)
async def audit_worker():
    g=bot.get_guild(GUILD_ID)
    if g is not None and bot.is_ready() and not g.unavailable:
        await HEALTH.run('audit',lambda:collect_audit(g))

async def collect_audit(g):
    AUDIT_SOURCES.poll(GATEWAY,HEALTH,WORKERS,NOTICES)
    await AUDIT.collect(g,embed)

@tasks.loop(minutes=5)
async def retention_worker():
    g=bot.get_guild(GUILD_ID)
    if g is not None and bot.is_ready() and not g.unavailable:await HEALTH.run('retention',lambda:RETENTION_SERVICE.sweep(g))

@tasks.loop(minutes=5)
async def digest_worker():
    g=bot.get_guild(GUILD_ID)
    if g is not None and bot.is_ready() and not g.unavailable:await HEALTH.run('digest',lambda:DIGEST_SERVICE.collect(g))

HEALTH=WorkerHealth()
WORKERS={'digest':digest_worker,'retention':retention_worker,'audit':audit_worker,'stats':stats,'gateway':gateway_worker,'voice':voice_worker,'editorial':editorial_worker,'observatory':observatory_worker,'spark':spark_worker,'notifications':notification_worker}
for name,interval,enabled in (
    ('digest',300,True),('retention',300,True),('audit',30,True),('stats',600,has_legacy_stats()),('gateway',300,any(e.url for e in GATEWAY.endpoints.values())),('voice',30,True),
    ('editorial',60,True),('observatory',1800,OBSERVATORY.enabled),('spark',300,SPARK.is_background_active()),('notifications',30,NOTIFICATIONS.enabled)):
    HEALTH.add(name,interval,enabled)
SPARK_OPS_CTX.update({'health':HEALTH,'workers':WORKERS})
register_worker_health(bot,GUILD_OBJ,HEALTH,WORKERS,embed,respond,check_guild)
IDENTITY=IdentityService(bot,GUILD_ID,IdentityStore(EVENTS.db,GUILD_ID),
    ProfileCatalog(Path(__file__).resolve().parent/'assets'/'brand',os.environ.get('CYLAB_IDENTITY_CONFIG')))
register_identity(bot,GUILD_OBJ,ROLES,IDENTITY,respond,check_guild)

@tasks.loop(seconds=30)
async def presence_worker():
    if not bot.is_ready():return
    try:
        g=bot.get_guild(GUILD_ID)
        rows=HEALTH.report({k:w.is_running() for k,w in WORKERS.items() if k!='presence'})
        health=health_state(IDENTITY.store.policy()['maintenance'],g is not None and not g.unavailable,bot.installed,rows,panels_complete(bot.panel_results))
        # Gateway member count if available; published future community events only.
        members=g.member_count if g is not None else None
        events=EVENTS.db.execute("SELECT COUNT(*) FROM events WHERE status='open' AND starts>?",(int(discord.utils.utcnow().timestamp()),)).fetchone()[0]
        await IDENTITY.tick(health,members,events)
    except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError,sqlite3.Error,AttributeError) as exc:
        LOG.warning('Presence cycle failed: %s',type(exc).__name__)

@tasks.loop(seconds=300)
async def profile_worker():
    if bot.is_ready() and bot.installed:
        await IDENTITY.sync_profile()


class KnowledgePanel(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    @discord.ui.button(label='Prohlédnout znalosti',style=discord.ButtonStyle.primary,custom_id='polygon:knowledge:browse:v1')
    async def browse(self,i,button):
        cmd=bot.tree.get_command('znalosti',guild=GUILD_OBJ).get_command('hledat')
        await cmd.callback(i)
    @discord.ui.button(label='Kurzy a studijní cesty',style=discord.ButtonStyle.secondary,custom_id='polygon:knowledge:learning:v1')
    async def learn(self,i,button):
        await LEARNING_UI['open'](i)

class OpportunitiesPanel(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    @discord.ui.button(label='Prohlédnout příležitosti',style=discord.ButtonStyle.primary,custom_id='polygon:opportunities:browse:v1')
    async def browse(self,i,button):
        await OPEN_OPPORTUNITIES(i,'public',1)
    @discord.ui.button(label='Kurzy a certifikace',style=discord.ButtonStyle.secondary,custom_id='polygon:opportunities:learning:v1')
    async def learn(self,i,button):
        await LEARNING_UI['open'](i)

class OpenLabPanel(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    @discord.ui.button(label='Žádost o prostředí (Open Lab)',style=discord.ButtonStyle.primary,custom_id='polygon:lab:request:v1')
    async def req(self,i,button):
        await begin_ticket(i,'lab')
    @discord.ui.button(label='Praktické výzvy',style=discord.ButtonStyle.secondary,custom_id='polygon:lab:challenges:v1')
    async def ch(self,i,button):
        await CHALLENGE_GROUP.get_command('prehled').callback(i)

from culture_ui import SEED_TEXT as IDEAS_SEED
from challenge_ui import SEED_TEXT as CHALLENGE_SEED
KNOWLEDGE_SEED='Ověřené české návody a technické zdroje komunity CYLAB. Použij tlačítka níže.'
def rules_embed():
    # Editorial composition: single reading column, stable numbering, zero Unicode dividers.
    copy=(
        '-# Platí pro všechny členy serveru bez výjimky, včetně členů týmu.\n\n'
        '`01`　**Respektuj ostatní.** Věcný nesouhlas je v pořádku; obtěžování, diskriminace, výhrůžky a ponižování ne.\n\n'
        '`02`　**Dodržuj účel kanálů.** Bez spamu, zneužívání zmínek, podvodů, nevyžádané reklamy a explicitního obsahu.\n\n'
        '`03`　**Chraň soukromí.** Bez svolení nesdílej osobní údaje, soukromé konverzace, přístupy ani neveřejné materiály.\n\n'
        '`04`　**Nepřekračuj oprávnění.** Bezpečnostní testy patří výhradně do vlastních nebo písemně povolených izolovaných prostředí.\n\n'
        '`05`　**Pracuj poctivě se zdroji.** Respektuj licence a jasně odlišuj ověřená fakta od vlastních domněnek.\n\n'
        '`06`　**Nezneužívej jméno CYLAB.** Základní komunitní vzdělávání je zdarma; nevydávej neověřené nabídky za oficiální spolupráci.\n\n'
        '`07`　Dodržuj **platné právo** a pravidla platformy: [Discord ToS](https://discord.com/terms) · [Community Guidelines](https://discord.com/guidelines).\n\n'
        '`08`　**Citlivé věci řeš neveřejně.** Hlášení patří do soukromého ticketu přes Community Desk, ne do veřejného sporu.\n\n'
        '`09`　**Přiměřená moderace a přezkum.** Každé opatření odpovídá okolnostem případu a lze proti němu podat odvolání.\n\n'
        '-# Postupuje se podle závažnosti konkrétního případu, nikoli mechanicky podle počtu prohřešků.'
    )
    e=embed('Pravidla komunity',copy,0xAB400D,'ENTRY / RULES')
    e.set_author(name='CYLAB  /  Community Safety')
    return validate_embed(e)

class RulesPanel(discord.ui.View):
    def __init__(self):super().__init__(timeout=None)
    def valid(self,i):
        return check_guild(i) and i.channel_id==CHANNELS.get('rules') and i.message is not None and i.message.id==STATE.get('entry_rules') and i.message.author.id==bot.user.id
    @discord.ui.button(label='Moderování a odvolání',style=discord.ButtonStyle.secondary,custom_id='polygon:rules:moderation:v1')
    async def moderation(self,i,button):
        if not self.valid(i):return await respond(i,'Neověřený panel.')
        e=embed('Moderování v CYLAB','Cílem je bezpečná komunita a přiměřená reakce na porušení pravidel.',ACCENT,'COMMUNITY / MODERATION')
        e.add_field(name='Jak se postupuje',value='Tým posuzuje okolnosti. Evidované varování nebo dočasný timeout má konkrétní důvod. Závažné porušení může vyžadovat další opatření správců.',inline=False)
        e.add_field(name='Přezkoumání rozhodnutí',value='Vlastní evidované případy najdeš přes **/moderace moje**. V detailu případu můžeš podat odvolání. Přezkoumání provádí oprávněný hodnotitel; při uznání se eviduje náprava.',inline=False)
        desk_ref=f'<#{STATE.get("panel")}>' if STATE.get('panel') else 'Community Desk'
        e.add_field(name='Kontakt',value=f'{desk_ref} · soukromý ticket. Pokud nemáš přístup, kontaktuj vedení dostupným způsobem.',inline=False)
        await i.response.send_message(embed=validate_embed(e),ephemeral=True,allowed_mentions=NO_MENTIONS)
    @discord.ui.button(label='Nahlásit problém',style=discord.ButtonStyle.primary,custom_id='polygon:rules:report:v1')
    async def report(self,i,button):
        if not self.valid(i):return await respond(i,'Neověřený panel.')
        await begin_ticket(i,'safety')

async def publish_rules(g):
    async with bot.lock:
        status=await ENTRY_PANELS.publish(g,'rules')
        bot.panel_results['rules']=status
        return status

def public_entry(key):
    # Each public message is individually composed for its channel purpose under CYLAB.
    link=lambda k:f'<#{CHANNELS[k]}>' if k in CHANNELS else 'v rozcestníku'
    links=lambda *ks:' · '.join(f'<#{CHANNELS[k]}>' for k in ks if k in CHANNELS)
    desk_ref=f'<#{STATE.get("panel")}>' if STATE.get('panel') else 'Community Desk'
    lab_open=CHALLENGES.lab_enabled()
    lab_keys=('projects','journal','labaccess') if lab_open else ('projects','journal')
    lab_refs=links(*lab_keys) or link('projects')
    lab_dir_line=(
        f'### Laboratoř a projekty\n{lab_refs}\nSdílený vývoj, ukázky tvorby, technický deník a žádosti o Open Lab.\n\n'
        if lab_open and 'labaccess' in CHANNELS else
        f'### Projekty a tvorba\n{lab_refs}\nSdílený vývoj, ukázky tvorby, CzechCybertron a technický deník CYLAB.\n\n'
    )
    comm_refs=links('general','help','suggestions','lobby')
    edu_refs=links('archive','challenges','brief','security','news')
    net_refs=' · '.join(x for x in (links('opportunities','events'),desk_ref) if x)
    lab_body=(
        'Izolovaná výuková prostředí a funkční scénáře pro praktický nácvik a schválené technické projekty.\n\n'
        'V žádosti uveď účel, potřebné zdroje a odhadovanou dobu využití. Tým posoudí bezpečnost i volnou kapacitu.\n\n'
        '-# Samotná žádost ani účast v Discord výzvách neuděluje přístup do CYLAB. Neposílej přihlašovací údaje.'
        if lab_open else
        'Open Lab je aktuálně pozastaven a nové žádosti o laboratorní prostředí nyní nepřijímáme.\n\n'
        'Zatím můžeš využít bezplatné kurzy v CYLAB Learning, praktické výzvy a sdílené projekty komunity.\n\n'
        '-# O opětovném otevření Open Lab budeme informovat v oznámeních.'
    )
    entries={
        'welcome':('Vítej v CYLAB',
            'Česko-slovenská technologická komunita, bezplatné vzdělávání a otevřená laboratoř.\n\n'
            f'`01`　Projdi si {link("rules")} — stručná pravidla a právo na odvolání.\n'
            '`02`　Nastav si zájmy a oznámení tlačítkem **Vybrat role**.\n'
            f'`03`　V {link("directory")} najdeš kurzy, praktické výzvy, články i příležitosti.\n\n'
            '-# Nemusíš být expert. Základní komunitní vzdělávání je zdarma.',ACCENT),
        'directory':('Rozcestník CYLAB',
            f'### Komunita\n{comm_refs}\nKaždodenní diskuse, technická poradna a hlasové místnosti.\n\n'
            f'### Vzdělávání a zpravodajství\n{edu_refs}\nBezplatné kurzy, praktické výzvy, technologický výběr a Security Radar.\n\n'
            +lab_dir_line+
            f'### Příležitosti, akce a podpora\n{net_refs}\nInteraktivní přehled všech tobě dostupných kanálů otevřeš příkazem **/rozcestnik**.\n\n'
            '### Sleduj CYLAB\n[Instagram · @sposdk_cylab](https://www.instagram.com/sposdk_cylab/) · [Web SPOŠ](https://sposdk.cz/) · [CzechCybertron](https://www.czechcybertron.cz/)',ACCENT),
        'ideas':('Komunitní návrhy',
            'Máš konkrétní nápad, jak CYLAB zlepšit? Popiš problém, koho se týká a navrhované řešení.\n\n'
            'Než přidáš nový návrh, projdi si stávající — můžeš je podpořit hlasem nebo doplnit.\n\n'
            '-# Bezpečnostní a citlivá hlášení patří do soukromého ticketu v Community Desk.',0x313131),
        'events':('Kalendář akcí',
            'Bezplatné workshopy, přednášky a komunitní setkání. V přehledu níže najdeš program, kapacitu a soukromou registraci.\n\n'
            '-# Chceš uspořádat workshop nebo přednášku? Ozvi se přes Community Desk → Spolupráce.',ACCENT),
        'challenges':('Výzvy a praktický trénink',
            'Vyber si studijní trasu, procvič klíčové dovednosti s okamžitou kontrolou a odevzdej vlastní řešení ke zpětné vazbě vzdělávacího týmu.\n\n'
            '-# Testuj pouze vlastní nebo výslovně povolené izolované cíle. Řešení se odevzdávají neveřejně.',ACCENT),
        'knowledge':('Znalostní báze',
            'Praktické české průvodce k Linuxu, sítím, bezpečnosti, Gitu a kariéře v IT, doplněné o ověřené studijní materiály.\n\n'
            '-# Kurzy a certifikační cesty otevřeš přímo tlačítkem Kurzy a studijní cesty v CYLAB Learning.',0x313131),
        'opportunities':('Příležitosti',
            'Ověřené soutěže, CTF, studentské programy, slevy a open-source iniciativy pro Česko, Slovensko a Evropu.\n\n'
            '-# Registrace a podmínky se vždy řídí původním pořadatelem. Podezřelou nabídku můžeš v detailu nahlásit.',ACCENT),
        'labaccess':('Open Lab · CYLAB',lab_body,ACCENT),
    }
    title,body,color=entries[key]
    return validate_embed(embed(title,body,color,'ENTRY / '+key.upper()))

class DirectoryPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        actions=(
            ('Kurzy a certifikace','learning',lambda i:LEARNING_UI['open'](i)),
            ('Výzvy a trénink','training',lambda i:CHALLENGE_GROUP.get_command('pokrok').callback(i)),
            ('Příležitosti','opportunities',lambda i:OPEN_OPPORTUNITIES(i,'public',1)),
            ('Security Radar','radar',lambda i:OBSERVATORY.open_reader(i,'security')),
            ('Můj CYLAB','navigator',lambda i:NAVIGATOR(i)),
        )
        for label,key,fn in actions:
            btn=discord.ui.Button(label=label,style=discord.ButtonStyle.primary if key in ('learning','training') else discord.ButtonStyle.secondary,custom_id='polygon:directory:'+key+':v1')
            async def clicked(i,action=fn):
                if not check_guild(i) or i.user.bot or i.user.pending or i.user.is_timed_out() or i.channel_id!=CHANNELS.get('directory') or not i.message or i.message.id!=STATE.get('entry_directory') or i.message.author.id!=bot.user.id:
                    return await respond(i,'Rozcestník není dostupný.')
                await action(i)
            btn.callback=clicked
            self.add_item(btn)

def pre_cylab_entry(key):
    # Each public message is editorial copy with actual destinations, not
    # a uniform collection of dashboard fields.
    link=lambda k:f'<#{CHANNELS[k]}>' if k in CHANNELS else 'v rozcestníku'
    entries={
        'welcome':('Vítej v Polygonu',
            'Otevřená česko-slovenská technologická komunita. Základní komunitní vzdělávání je zdarma.\n\n'
            f'`01`　Přečti si {link("rules")}.\n\n'
            '`02`　Vyber si témata a oznámení pomocí tlačítka **Vybrat role**.\n\n'
            f'`03`　V {link("directory")} najdeš kurzy, praktické výzvy, články i příležitosti.\n\n'
            '*Nemusíš být expert. Začni tím, co tě zajímá.*',ACCENT),
        'directory':('Kam dál?',
            f'**Chci se učit**\n{link("archive")} · {link("challenges")}\nKurzy, certifikační příprava, vlastní praktické úlohy.\n\n'
            f'**Chci vědět, co se děje**\n{link("brief")} · {link("security")} · {link("news")}\n\n'
            f'**Chci něco tvořit**\n{link("projects")} · {link("labaccess")} · {link("show")}\n\n'
            f'**Hledám příležitosti**\n{link("opportunities")} · {link("events")} · {link("schools")}\n\n'
            f'**Potřebuji pomoc**\n{link("help")} · <#{STATE.get("panel")}>',ACCENT),
        'ideas':('Co můžeme zlepšit?',
            'Popiš konkrétní problém, koho ovlivňuje a jak by se dal řešit.\n\n'
            '**Než přidáš návrh**, prohlédni si existující. Můžeš jej podpořit nebo doplnit. Citlivá hlášení patří do soukromého ticketu.',0x313131),
        'events':('Akce a workshopy',
            'Najdi termín, podmínky účasti a přihlášení v přehledu akcí.\n\n'
            'Chceš uspořádat vlastní workshop? Připrav návrh a předej jej týmu ke schválení.',ACCENT),
        'challenges':('Výzvy & praktický trénink',
            '**Vyber zadání. Vyřeš ho. Získej zpětnou vazbu.**\n\n'
            'Ve studijních trasách najdeš základy i případové studie. Praktický trénink můžeš opakovat s okamžitou kontrolou výsledků.\n\n'
            '*Pracuj pouze ve vlastním nebo výslovně povoleném izolovaném prostředí. Řešení odevzdávej neveřejně.*',ACCENT),
        'knowledge':('Znalostní báze',
            'Návody a ověřené zdroje k Linuxu, sítím, bezpečnosti, vývoji a kariéře v IT.\n\n'
            'Hledej podle tématu nebo přidej vlastní materiál ke schválení. Kurzy a certifikační přípravu najdeš v Polygon Learning.',0x313131),
        'opportunities':('Příležitosti',
            'Soutěže, vzdělávací programy, stáže a open-source projekty.\n\n'
            '**Před přihlášením** si zkontroluj termín, cenu a podmínky pořadatele. Přihlášení probíhá u původního organizátora.',ACCENT),
        'labaccess':('Open Lab',
            'Potřebuješ izolované prostředí pro výuku nebo schválený technický projekt?\n\n'
            'V žádosti popiš účel, požadované zdroje a předpokládanou dobu využití. Tým posoudí kapacitu a bezpečnost.\n\n'
            '*Žádost sama o sobě neuděluje přístup. Neposílej přihlašovací údaje.*',ACCENT),
    }
    title,body,color=entries[key]
    return validate_embed(embed(title,body,color,'ENTRY / '+key.upper()))


def cylab_v1_entry(key):
    # Exact prior CYLAB integration copy (9f2cdd2) preserved for safe in-place upgrade to banners.
    link=lambda k:f'<#{CHANNELS[k]}>' if k in CHANNELS else 'v rozcestníku'
    entries={
        'welcome':('Vítej v CYLAB',
            'Otevřená česko-slovenská technologická komunita. Základní komunitní vzdělávání je zdarma.\n\n'
            f'`01`　Přečti si {link("rules")}.\n\n'
            '`02`　Vyber si témata a oznámení pomocí tlačítka **Vybrat role**.\n\n'
            f'`03`　V {link("directory")} najdeš kurzy, praktické výzvy, články i příležitosti.\n\n'
            '*Nemusíš být expert. Začni tím, co tě zajímá.*',ACCENT),
        'directory':('Kam dál?',
            f'**Chci se učit**\n{link("archive")} · {link("challenges")}\nKurzy, certifikační příprava, vlastní praktické úlohy.\n\n'
            f'**Chci vědět, co se děje**\n{link("brief")} · {link("security")} · {link("news")}\n\n'
            f'**Chci něco tvořit**\n{link("projects")} · {link("labaccess")} · {link("show")}\n\n'
            f'**Hledám příležitosti**\n{link("opportunities")} · {link("events")} · {link("schools")}\n\n'
            f'**Potřebuji pomoc**\n{link("help")} · <#{STATE.get("panel")}>\n\n'
            '**Sleduj CYLAB**\n[Instagram · @sposdk_cylab](https://www.instagram.com/sposdk_cylab/) · [Web SPOŠ](https://sposdk.cz/) · [CzechCybertron](https://www.czechcybertron.cz/)',ACCENT),
        'ideas':('Co můžeme zlepšit?',
            'Popiš konkrétní problém, koho ovlivňuje a jak by se dal řešit.\n\n'
            '**Než přidáš návrh**, prohlédni si existující. Můžeš jej podpořit nebo doplnit. Citlivá hlášení patří do soukromého ticketu.',0x313131),
        'events':('Akce a workshopy',
            'Najdi termín, podmínky účasti a přihlášení v přehledu akcí.\n\n'
            'Chceš uspořádat vlastní workshop? Připrav návrh a předej jej týmu ke schválení.',ACCENT),
        'challenges':('Výzvy & praktický trénink',
            '**Vyber zadání. Vyřeš ho. Získej zpětnou vazbu.**\n\n'
            'Ve studijních trasách najdeš základy i případové studie. Praktický trénink můžeš opakovat s okamžitou kontrolou výsledků.\n\n'
            '*Pracuj pouze ve vlastním nebo výslovně povoleném izolovaném prostředí. Řešení odevzdávej neveřejně.*',ACCENT),
        'knowledge':('Znalostní báze',
            'Návody a ověřené zdroje k Linuxu, sítím, bezpečnosti, vývoji a kariéře v IT.\n\n'
            'Hledej podle tématu nebo přidej vlastní materiál ke schválení. Kurzy a certifikační přípravu najdeš v CYLAB Learning.',0x313131),
        'opportunities':('Příležitosti',
            'Soutěže, vzdělávací programy, stáže a open-source projekty.\n\n'
            '**Před přihlášením** si zkontroluj termín, cenu a podmínky pořadatele. Přihlášení probíhá u původního organizátora.',ACCENT),
        'labaccess':('Open Lab',
            'Potřebuješ izolované prostředí pro výuku nebo schválený technický projekt?\n\n'
            'V žádosti popiš účel, požadované zdroje a předpokládanou dobu využití. Tým posoudí kapacitu a bezpečnost.\n\n'
            '*Žádost sama o sobě neuděluje přístup. Neposílej přihlašovací údaje.*',ACCENT),
    }
    title,body,color=entries[key]
    return validate_embed(embed(title,body,color,'ENTRY / '+key.upper()))


def old_entry_embeds(key):
    # Exact shipped copy across releases (pre-brand, pre-CYLAB, 9f2cdd2) for safe in-place refresh.
    if key=='desk':
        original=legacy_desk_embed()
        old=original.copy();old.color=discord.Color(0xE6C57C)
        v2_copy=(
            'Potřebuješ pomoc, chceš něco nahlásit nebo máš návrh na spolupráci? Vyber důvod kontaktu pod zprávou.\n\n'
            '**Pomoc a dotazy**\n'
            'Role, přístup do kanálů, orientace na serveru.\n\n'
            '**Bezpečnost a moderace**\n'
            'Obtěžování, podvod, porušení pravidel nebo citlivé hlášení.\n\n'
            '**Spolupráce**\n'
            'Školy, přednášející, společné projekty a workshopy.\n\n'
            '**Laboratoř a přístup**\n'
            'Žádost o izolované prostředí nebo pomoc s laboratorním přístupem.\n\n'
            '━━━━━━━━━━━━━━━━━━━━\n'
            '*Po odeslání formuláře vznikne soukromý kanál. Uvidíš jej ty, pověření moderátoři, bot a správci; odborný tým pouze po tvém souhlasu. Uzavřený kanál zůstává pro čtení, bot nevytváří přepis. Neposílej hesla ani tokeny. Nejde o pohotovostní službu.*\n\n'
            f'Běžné technické otázky: <#{CHANNELS["help"]}>.'
        )
        v2=embed('Community Desk | Jak ti můžeme pomoci?',v2_copy,ACCENT,'COMMUNITY SERVICES / 01')
        return [original,old,v2]
    if key=='rules':
        base_rules=(
            '*Pro všechny členy serveru, včetně členů týmu.*\n\n'
            '`01`　**Respektuj ostatní.** Nesouhlas je v pořádku, obtěžování, diskriminace, výhrůžky a ponižování ne.\n\n'
            '`02`　**Dodržuj účel kanálů.** Bez spamu, zneužívání zmínek, podvodů, nevyžádané reklamy a explicitního sexuálního obsahu.\n\n'
            '`03`　**Chraň soukromí.** Bez oprávnění nesdílej osobní údaje, soukromé konverzace, přístupové údaje ani neveřejné informace.\n\n'
            '`04`　**Nepřekračuj oprávnění.** Bezpečnostní testy patří pouze do vlastních nebo výslovně povolených izolovaných prostředí, v dohodnutém rozsahu.\n\n'
            '`05`　**Pracuj se zdroji.** Respektuj licence a odlišuj ověřené informace od domněnek.\n\n'
            '`06`　**Nezneužívej jméno {brand}.** Základní komunitní vzdělávání je bezplatné. Nevydávej neověřené nabídky za oficiální spolupráci.\n\n'
            '`07`　Dodržuj **platné právní předpisy** a pravidla platformy: [Discord ToS](https://discord.com/terms) · [Community Guidelines](https://discord.com/guidelines).\n\n'
            '`08`　**Citlivá hlášení řeš neveřejně.** K oznámení problému slouží Community Desk, nikoliv veřejný spor v chatu.\n\n'
            '`09`　Moderátorská opatření musí být **přiměřená okolnostem**. Rozhodnutí lze nechat přezkoumat.\n\n'
            '━━━━━━━━━━━━━━━━━━━━\n'
            '*Při porušení pravidel se postupuje podle závažnosti případu; nikoli podle pevného počtu prohřešků.*'
        )
        r_cylab=embed('Pravidla serveru',base_rules.format(brand='CYLAB'),ACCENT,'ENTRY / RULES')
        r_cylab.set_author(name='CYLAB  /  Community Safety')
        r_poly=embed('Pravidla serveru',base_rules.format(brand='Polygonu'),ACCENT,'ENTRY / RULES')
        r_poly.set_author(name='POLYGON  /  Community Safety')
        return [r_cylab,r_poly]
    previous={
        'welcome':('Vítej v Polygonu','Otevřená česko-slovenská technologická komunita, bezplatné vzdělávání, výzvy a otevřená laboratoř. Vyber si další krok níže.',ACCENT),
        'ideas':('Komunitní návrhy','Prohlédni si návrhy, hlasuj a navrhni zlepšení Polygonu.',0x313131),
        'events':('Kalendář akcí','Bezplatné workshopy, setkání, registrace a události na Discordu.',ACCENT),
        'challenges':('Výzvy a studijní trasy','Praktické úlohy v izolovaném prostředí a přehled tvého postupu.',ACCENT),
        'knowledge':('Znalostní báze Polygonu','České průvodce kyberbezpečností, sítěmi, Linuxem, Gitem a kariérou v IT i ověřené studijní zdroje.',0x313131),
        'opportunities':('Příležitosti pro studenty a komunitu','Ověřené soutěže, CTF, studentské programy, slevy a open-source iniciativy.',ACCENT),
        'labaccess':('Open Lab · CYLAB & Polygon','Izolovaná výuková prostředí a funkční modely pro praktický nácvik. Nikdy netestuj cizí ani živé produkční systémy.',ACCENT),
    }
    old={
        'welcome':'Začni pravidly a průvodcem, nastav si své zájmy a najdi cestu k odborné komunitě. Použij tlačítka níže.',
        'ideas':'Prohlédni si návrhy, hlasuj a zjisti, jak přispět ke zlepšení Polygonu.',
        'events':'Najdi bezplatné akce, registrace a události přímo na Discordu.',
        'challenges':'Vyber praktickou výzvu, sleduj vlastní postup a rozvíjej své znalosti.',
    }
    if key=='directory':
        link=lambda k:f'<#{CHANNELS[k]}>' if k in CHANNELS else 'v rozcestníku'
        desk_ref=f'<#{STATE.get("panel")}>' if STATE.get('panel') else 'Community Desk'
        v2_dir=validate_embed(embed('Rozcestník CYLAB',
            f'### Vzdělávání a praxe\n{link("archive")} · {link("challenges")}\nOvěřené bezplatné kurzy, studijní cesty, praktický trénink a výzvy se zpětnou vazbou.\n\n'
            f'### Aktuality a bezpečnost\n{link("brief")} · {link("security")} · {link("news")}\nTechnologický výběr a ověřená bezpečnostní upozornění ze Security Radaru.\n\n'
            f'### Laboratoř a projekty\n{link("projects")} · {link("labaccess")} · {link("show")}\nSdílený vývoj, ukázky projektů a žádosti o izolované prostředí Open Lab.\n\n'
            f'### Akce, příležitosti a podpora\n{link("events")} · {link("opportunities")} · {link("schools")} · {link("help")} · {desk_ref}\n\n'
            '### Sleduj CYLAB\n[Instagram · @sposdk_cylab](https://www.instagram.com/sposdk_cylab/) · [Web SPOŠ](https://sposdk.cz/) · [CzechCybertron](https://www.czechcybertron.cz/)',ACCENT,'ENTRY / DIRECTORY'))
        return [v2_dir,cylab_v1_entry(key),pre_cylab_entry(key)]
    if key not in previous:return []
    title,body,color=previous[key];section='ENTRY / '+key.upper()
    result=[embed(title,body,color,section),pre_cylab_entry(key),cylab_v1_entry(key)]
    if key in old:result.append(embed(title,old[key],0xE6C57C,section))
    return result

ENTRY_PANELS=EntryPanels(bot,STATE,CHANNELS,
    {'desk':TicketPanel,'welcome':WelcomeView,'ideas':IdeasPanel,'events':EventsPanel,'challenges':ChallengePanel,
     'knowledge':KnowledgePanel,'opportunities':OpportunitiesPanel,'labaccess':OpenLabPanel,'rules':RulesPanel,'directory':DirectoryPanel},
    {'desk':desk_embed,'rules':rules_embed,**{k:(lambda key=k:public_entry(key)) for k in ('welcome','ideas','events','challenges','knowledge','opportunities','labaccess','directory')}},
    {'ideas':IDEAS_SEED,'challenges':CHALLENGE_SEED,'knowledge':KNOWLEDGE_SEED,
     'opportunities':'Přehled ověřených příležitostí CYLAB.'},
    brands={k:'banner:'+k for k in ('welcome','rules','directory','ideas','events','challenges','knowledge','opportunities','labaccess')},
    legacy_embeds=old_entry_embeds)
CONTROL_CENTRE=register_control_centre(bot,GUILD_OBJ,ROLES,STATE.path.parent,{
    'intelligence':INTELLIGENCE,'desk':CASES,'voice':VOICE_ROOMS,'voice_service':VOICE,'state':STATE,'articles':ARTICLES,
    'audit_store':AUDIT_STORE,'audit':AUDIT,'notices':NOTICES,'digests':DIGESTS,'health':HEALTH,'workers':WORKERS,
    'guard_store':GUARD_STORE,'retention':RETENTION,'gateway':GATEWAY,'challenges':CHALLENGES,
    'learning':LEARNING,'knowledge':KNOWLEDGE,'opportunities':OPPORTUNITIES,'observatory':OBSERVATORY,'channels':CHANNELS,
    'spark':SPARK,'open_spark_admin':lambda i:SPARK_GROUP.open_spark_admin(i),
    'initialize_panels':initialize_entry_panels,'entry_panels':ENTRY_PANELS,'publishers':PUBLISHERS,'rules_preview':rules_embed,'rules_publish':publish_rules,
    'flags':lambda:{
        'Uvítání nových členů':WELCOME,
        'Sledování příchodů členů':AUDIT_MEMBERS,
        'Analýza obsahu zpráv':GUARD_LINKS,
        'Observatory a Security Radar':OBSERVATORY.enabled,
        'Soukromá upozornění na akce':NOTIFICATIONS.enabled,
    },
},embed,respond,check_guild,sync_all_panels)

from role_permissions import register as register_role_permissions
register_role_permissions(bot,GUILD_OBJ,ROLES,CHANNELS,STATE,VERIFICATION,respond)

@bot.tree.error
async def error(i,err):
    cmd=getattr(getattr(i,'command',None),'qualified_name','unknown')
    LOG.error('Command %s failed: %s',cmd,type(err).__name__)
    if isinstance(err,app_commands.CommandOnCooldown):
        msg=f'Příkaz byl použit příliš rychle. Zkus to znovu za {max(1,int(err.retry_after))} s.'
    elif isinstance(err,(app_commands.MissingPermissions,app_commands.CheckFailure)):
        msg='K této akci nemáš potřebné oprávnění.'
    elif isinstance(err,app_commands.TransformerError):
        msg='Zadaná hodnota parametru není platná. Zkontroluj vstup a zkus to znovu.'
    else:
        msg='Operace selhala. Zkus to znovu nebo otevři /cylab pro přehled dostupných služeb.'
    try:await respond(i,msg)
    except discord.HTTPException:pass

if __name__=='__main__':
    sys.exit('Použij start.py nebo run.py; runtime vyžaduje zámek stavu.')
