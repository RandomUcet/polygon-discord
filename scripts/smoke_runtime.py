"""Import actual discord.py bot and inspect registered commands/views; no network or credentials."""
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import ROLE_KEYS, CHANNEL_KEYS
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp); state=root/'state'; state.mkdir(); guild=100000000000000000
    roles={k:str(guild+1+i) for i,k in enumerate(sorted(ROLE_KEYS))}
    # Verify runtime boots cleanly on the physically reduced 14-channel topology (no retired channels/stats).
    channels={k:str(guild+100+i) for i,k in enumerate(sorted(CHANNEL_KEYS | {'welcome','lobby','archive','challenges','projects','opportunities'}))}
    (state/f'{guild}.json').write_text(json.dumps(roles))
    (state/f'{guild}-server.json').write_text(json.dumps({'channels':channels}))
    os.environ.update(POLYGON_INSTALLER=tmp,POLYGON_GUILD=str(guild),POLYGON_DATA=str(root/'data'),POLYGON_WELCOME='0')
    for key in ('DISCORD_TOKEN','POLYGON_CYRIS_ORIGIN','POLYGON_INTRANET_ORIGIN','POLYGON_GITHUB_RELEASE','POLYGON_EVENT_DM','POLYGON_OBSERVATORY','POLYGON_AUDIT_MEMBERS','POLYGON_MOD_GUARD','POLYGON_GUARD_LINKS'):os.environ.pop(key,None)
    import asyncio
    async def verify():
        import bot
        commands={c.name for c in bot.bot.tree.get_commands(guild=bot.GUILD_OBJ)}
        expected={'cylab','polygon','napoveda','stav','ticket','ticket-info','ticket-close','ticket-prevzit','ticket-stav','ticket-fronta','redakce','publikovat','redakcni-fronta','moje-clanky','redakcni-detail','redakcni-rozhodnuti','redakcni-stahnout','redakcni-upravit','redakcni-overit','znalosti','uceni','zacni','role','profil','moderace','desk','napady','voice','akce','observatory','vyzvy','system','oceneni','prehledy','guard','jmenovat','rozcestnik','identita','overeni'}
        assert expected <= commands, expected-commands
        assert bot.bot.tree.get_command('overeni',guild=bot.GUILD_OBJ).get_command('spustit') is not None
        assert 'spark' in commands
        assert {p.name for p in bot.bot.tree.get_command('ticket-fronta',guild=bot.GUILD_OBJ).parameters}=={'strana','stav','moje'}
        for view in (bot.TicketPanel(),bot.ClosePanel(),bot.WelcomeView(),bot.IdeasPanel(),bot.EventsPanel(),bot.ChallengePanel(),bot.ChallengePanel.ForumView(),bot.KnowledgePanel(),bot.OpportunitiesPanel(),bot.OpenLabPanel(),bot.RulesPanel(),bot.DirectoryPanel(),bot.VERIFICATION.panel_view()):
            assert view.is_persistent(), type(view).__name__
        from unittest.mock import AsyncMock,patch
        from types import SimpleNamespace
        # The core ticket message has its own persistent ID. A generic entry
        # panel check must never overwrite that result or create a second desk.
        existing=AsyncMock(return_value=None)
        with patch.object(bot,'setup',AsyncMock(return_value='already-current')), \
             patch.object(bot,'sync_welcome_panel',AsyncMock(return_value='already-current')), \
             patch.object(bot,'sync_ideas_panel',AsyncMock(return_value='already-current')), \
             patch.object(bot,'sync_events_panel',AsyncMock(return_value='already-current')), \
             patch.object(bot,'sync_challenge_panel',AsyncMock(return_value='already-current')), \
             patch.object(bot.ENTRY_PANELS,'existing',existing):
            result=await bot.sync_all_panels(SimpleNamespace())
            assert result['desk']=='already-current'
            assert all(call.args[1]!='desk' for call in existing.await_args_list)
        rules=bot.rules_embed()
        assert len(rules)<=6000 and not rules.fields and all(f'`{n:02}`' in rules.description for n in range(1,10))
        assert rules.author.name=='CYLAB  /  Community Safety'
        e=bot.desk_embed(); assert not e.fields and len(e)<=6000
        assert len(bot.DirectoryPanel().children)==5
        assert 'https://www.instagram.com/sposdk_cylab/' in bot.public_entry('directory').description
        for key in ('welcome','directory','ideas','events','challenges','knowledge','opportunities','labaccess'):
            assert len(bot.public_entry(key))<=6000
        for field in e.fields: assert len(field.name)<=256 and len(field.value)<=1024
        group=bot.bot.tree.get_command('znalosti',guild=bot.GUILD_OBJ)
        assert {c.name for c in group.commands}=={'pridat','upravit','hledat','detail','moje','fronta','posoudit','odstranit'}
        assert bot.bot.tree.get_command('Moderace člena',guild=bot.GUILD_OBJ,type=bot.discord.AppCommandType.user) is not None
        mod=bot.bot.tree.get_command('moderace',guild=bot.GUILD_OBJ)
        assert {c.name for c in mod.commands}=={'zasah','moje','fronta','detail','historie','odvolani','posoudit','naprava','overit','mute','warn','centrum','kick','ban','unmute','unban'}
        assert {p.name for p in mod.get_command('fronta').parameters}=={'typ','strana','pred'}
        assert {p.name for p in mod.get_command('moje').parameters}=={'strana','pred'}
        desk=bot.bot.tree.get_command('desk',guild=bot.GUILD_OBJ)
        assert {c.name for c in desk.commands}=={'moje','uzavrit','otevrit','priorita','predat','historie','hodnoceni','overit','prehled','archiv-aktivovat','archivovat','vratit','presun-overit','odvolat-souhlas','moderace','retence-ochrana','minimalizovat','smazat','smazani-overit','rozsah-nahled'}
        assert {p.name for p in desk.get_command('rozsah-nahled').parameters}=={'ticket'}
        assert {p.name for p in desk.get_command('smazat').parameters}=={'duvod','potvrdit'}
        assert {p.name for p in desk.get_command('smazani-overit').parameters}=={'ticket'}
        assert len(bot.ClosePanel('open').children)==4 and len(bot.ClosePanel('closed').children)==2
        assert {p.name for p in desk.get_command('odvolat-souhlas').parameters}=={'potvrdit'}
        ideas=bot.bot.tree.get_command('napady',guild=bot.GUILD_OBJ)
        assert {c.name for c in ideas.commands}=={'pridat','upravit','prehled','moje','fronta','detail','posoudit','rozhodnout','stahnout','skryt'}
        voice=bot.bot.tree.get_command('voice',guild=bot.GUILD_OBJ)
        assert {c.name for c in voice.commands}=={'panel','nazev','limit','rezim','pristup','predat','prevzit','aktivovat','diagnostika','uvolnit-rezervaci','pripojit-kanal','overit-zmenu'}
        assert bot.bot.intents.voice_states
        assert not bot.bot.intents.members and not bot.bot.intents.message_content
        assert bot.bot._connection.member_cache_flags.voice and not bot.bot._connection.member_cache_flags.joined
        events=bot.bot.tree.get_command('akce',guild=bot.GUILD_OBJ)
        assert {c.name for c in events.commands}=={'pripravit','schvalit','prehled','discord','moje','fronta','poradam','detail','ucastnici','ukoncit','upozorneni','prilezitosti','prilezitost-pridat','prilezitost-detail','prilezitost-schvalit','prilezitost-stahnout'}
        obs=bot.bot.tree.get_command('observatory',guild=bot.GUILD_OBJ)
        assert {c.name for c in obs.commands}=={'fronta','detail','odlozit','stav','tyden','digest','novinky'}
        uceni=bot.bot.tree.get_command('uceni',guild=bot.GUILD_OBJ)
        assert {c.name for c in uceni.commands}=={'katalog','cesty','doporuceni','moje'}
        challenges=bot.bot.tree.get_command('vyzvy',guild=bot.GUILD_OBJ)
        assert {c.name for c in challenges.commands}=={'pripravit','upravit','schvalit','prehled','trasy','detail','fronta','moje','reseni','ohodnotit','stahnout','uzavrit','zebricek','viditelnost','lab','lab-rezim','startovni-balicek','procvicit','trenink','pokrok','forum','forum-pripojit'}
        system=bot.bot.tree.get_command('system',guild=bot.GUILD_OBJ)
        assert {c.name for c in system.commands}=={'centrum','role-prava','panely-obnovit','inicializovat-panely','panel-pripojit','vydavatel-pripojit','kontrola','opravneni','infrastruktura','automatizace','sluzby','audit','audit-aktivovat','audit-pauza','audit-overit','retence','retence-ochrana'}
        recog=bot.bot.tree.get_command('oceneni',guild=bot.GUILD_OBJ)
        assert {c.name for c in recog.commands}=={'nominovat','prehled','moje','nominace','odebrat','souhlas','fronta','schvalit','skryt'}
        reports=bot.bot.tree.get_command('prehledy',guild=bot.GUILD_OBJ)
        assert {c.name for c in reports.commands}=={'moje','odznaky','souhrn','provoz','moderace','digest'}
        assert all(r.state=='disabled' for r in bot.GATEWAY.report().values())
        assert {c.name for c in bot.bot.tree.get_command('guard',guild=bot.GUILD_OBJ).commands}=={'pravidla','nastavit','odkazy','pozvanky','domena','domeny','reakce','vyjimka','vyjimky','fronta','detail','falesny-poplach','minimalizovat','uzavrit','zpomalit','obnovit','omezeni-overit','omezeni'}
        guard=bot.bot.tree.get_command('guard',guild=bot.GUILD_OBJ)
        assert {p.name for p in guard.get_command('minimalizovat').parameters}=={'cislo','potvrdit'}
        assert {p.name for p in guard.get_command('fronta').parameters}=={'strana','stav','pravidlo','pred'}
        assert {p.name for p in guard.get_command('omezeni-overit').parameters}=={'cislo','potvrdit','ponechat'}
        assert not any(r['enabled'] for r in bot.GUARD_STORE.rules().values())
        assert not bot.GUARD_LINKS
        assert not any(p['enabled'] for p in bot.DIGESTS.policies().values())
        assert not bot.RETENTION.policy()['enabled']
        assert not bot.AUDIT.active() and not bot.MOD_GUARD
        assert not bot.NOTIFICATIONS.enabled
        assert set(bot.WORKERS)==set(bot.HEALTH.cycles)
        assert not bot.HEALTH.cycles['gateway'].enabled
        assert not bot.HEALTH.cycles['stats'].enabled
        await bot.bot.close()
        bot.CHALLENGES.db.close()
        bot.EVENTS.db.close()
        bot.VOICE_ROOMS.db.close()
        bot.CULTURE.db.close()
        bot.CASES.db.close();bot.ARTICLES.db.close();bot.KNOWLEDGE.db.close();bot.MODERATION.db.close()
        print(f'Runtime smoke: {len(commands)} guild commands, persistent views and desk embed')
    asyncio.run(verify())
