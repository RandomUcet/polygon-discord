"""Comprehensive regression tests for the CYLAB public publication & editorial experience."""
import asyncio
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import discord

from design import DARK_ORANGE, GRAPHITE, PALETTE, SIGNAL_ORANGE, validate_embed
from editorial import Editorial
from editorial_delivery import matches, matches_any, receipt_footer, valid_receipt_footers
from experience import EDITORIAL
from identity import IDENTITIES
from observatory import Observatory, RADAR_CATEGORIES, SEVERITY_LABELS, SOURCES, TECH_LABELS
from observatory_ui import ObservatoryService, format_auto_embed, format_daily_digest
from publication_hooks import PublicationHooks
from publications import (
    INSTAGRAM_URL,
    article_reconciliation_candidates,
    editorial_briefing,
    editorial_queue_layout,
    format_source_link,
    render_article_embed,
    render_article_embed_v1,
    render_article_embed_v2,
    render_daily_digest,
    render_event_embed,
    render_observatory_item,
    render_opportunity_embed,
    render_security_radar_item,
)

GUILD_ID = 100000000000000001
CHANNEL_ID = 100000000000000002
BOT_ID = 100000000000000003
WEBHOOK_ID = 100000000000000004
AUTHOR_ID = 100000000000000010
REVIEWER_ID = 100000000000000011


class PublicationRenderingTests(unittest.TestCase):
    def test_all_editorial_services_have_distinct_cylab_compositions(self):
        kickers = set()
        for key in ('news', 'brief', 'security', 'journal', 'events', 'labaccess'):
            src = 'https://example.org/reference' if key in ('brief', 'security', 'journal', 'news') else ''
            e = render_article_embed(key, f'Nadpis pro {key}', 'Věcný obsah publikace pro komunitu.', src)
            validate_embed(e)
            self.assertEqual(e.author.name, IDENTITIES[key])
            self.assertIn(e.color.value, PALETTE)
            self.assertNotIn('polygon', str(e.to_dict()).lower())
            first_line = (e.description or '').splitlines()[0]
            self.assertTrue(first_line.startswith('-# '))
            kickers.add(first_line)
        # Every service gets its own editorial rubric rather than a single generic template.
        self.assertEqual(len(kickers), 6)
        # Events editorial includes official Instagram link; Security Radar does not.
        ev = render_article_embed('events', 'Workshop DNS', 'Praktický večer.', 'https://sposdk.cz/akce')
        sec = render_article_embed('security', 'CVE-2026-0001', 'Obranný kontext.', 'https://www.cisa.gov/adv')
        self.assertIn(INSTAGRAM_URL, str(ev.to_dict()))
        self.assertNotIn(INSTAGRAM_URL, str(sec.to_dict()))
        self.assertEqual(ev.color.value, SIGNAL_ORANGE)
        self.assertEqual(sec.color.value, DARK_ORANGE)

    def test_observatory_vs_security_radar_distinct_layouts(self):
        obs_row = {
            'feed': 'cloudflare_blog',
            'title': 'Jak chránit DNSSEC před chybnou rotací klíčů',
            'url': 'https://blog.cloudflare.com/dnssec-key-rotation/',
            'published': 1765200000,
            'summary': 'Technický rozbor bezpečné rotace KSK a ZSK.',
        }
        sec_row = {
            'feed': 'kev',
            'title': 'CISA přidala kritickou zranitelnost v síťovém prvku do KEV',
            'url': 'https://www.cisa.gov/known-exploited-vulnerabilities-catalog',
            'published': 1765200000,
            'summary': 'Zdroj potvrzuje aktivní zneužití v provozu.',
            'category': 'exploited',
            'severity': 'critical',
            'technologies': 'network,linux',
        }
        obs = format_auto_embed(obs_row)
        sec = format_auto_embed(sec_row)
        # Observatory is a clean fieldless reader card; Security Radar is a structured advisory.
        self.assertEqual(obs.color.value, GRAPHITE)
        self.assertEqual(obs.fields, [])
        self.assertIn('Cloudflare Blog', obs.author.name)
        self.assertIn('blog.cloudflare.com', obs.description)
        self.assertEqual(sec.color.value, DARK_ORANGE)
        self.assertEqual(sec.author.name, 'CYLAB | Security Radar')
        sec_fields = {f.name: f.value for f in sec.fields}
        self.assertEqual(sec_fields['Kategorie'], RADAR_CATEGORIES['exploited'])
        self.assertEqual(sec_fields['Závažnost podle zdroje'], SEVERITY_LABELS['critical'])
        self.assertIn(TECH_LABELS['network'], sec_fields['Dotčené oblasti'])
        self.assertIn(TECH_LABELS['linux'], sec_fields['Dotčené oblasti'])

    def test_unknown_and_missing_security_severity_never_fabricated(self):
        for sev in (None, '', 'unknown', 'invented_value'):
            row = {
                'feed': 'csirt_sec',
                'title': 'Upozornění bez závažnosti',
                'url': 'https://www.csirt.cz/cs/example',
                'published': 1765200000,
                'summary': '',
                'category': None,
                'severity': sev,
                'technologies': '',
            }
            e = format_auto_embed(row)
            fields = {f.name: f.value for f in e.fields}
            self.assertEqual(fields['Závažnost podle zdroje'], 'Neuvedeno zdrojem')
            self.assertEqual(fields['Kategorie'], 'Bezpečnostní informace')
            self.assertNotIn('Dotčené oblasti', fields)
            self.assertIn('Originální oznámení neobsahuje textový výtah', e.description)

    def test_long_and_malformed_content_respects_discord_limits(self):
        evil_title = '@everyone @here <@123456> \x00\x07' + ('Dlouhý nadpis ' * 40)
        evil_body = 'Odstavec s řídicími znaky \x00\x0b\x1f a textem. ' * 250
        src = 'https://www.example.org/very/long/path/' + ('a' * 200)
        for key in EDITORIAL:
            e = render_article_embed(key, evil_title, evil_body, src)
            validate_embed(e)
            self.assertLessEqual(len(e.title), 256)
            self.assertLessEqual(len(e.description), 4096)
            self.assertLessEqual(len(e), 6000)
            self.assertNotIn('\x00', e.title + e.description)
            self.assertNotIn('@everyone', e.title)
            self.assertNotIn('@here', e.title)

        # Untrusted RSS feed with mention attempts, markdown injection and extreme length.
        bad_row = {
            'feed': 'github',
            'title': '@everyone <@&999> [podvod](https://evil.test) ' + ('X' * 400),
            'url': 'https://github.blog/changelog/test/',
            'published': 1765200000,
            'summary': '@here <@123> **tučně** ' + ('Y' * 2000),
        }
        obs = format_auto_embed(bad_row)
        validate_embed(obs)
        self.assertNotIn('<@&999>', obs.title)
        self.assertNotIn('@everyone', obs.title)
        self.assertNotIn('@here', obs.description)
        self.assertNotIn('<@123>', obs.description)

        # Daily digest bounds cleanly even with 60 long items.
        many = [
            {
                'feed': 'root_cz',
                'title': f'Technický článek číslo {idx} ' + ('Z' * 120),
                'url': f'https://www.root.cz/clanky/item-{idx}/',
                'published': 1765200000 + idx,
            }
            for idx in range(60)
        ]
        dig = format_daily_digest('2026-12-09', many)
        self.assertIsNotNone(dig)
        validate_embed(dig)
        self.assertIn('09.12.2026', dig.title)
        self.assertLessEqual(len(dig.description), 4096)

    def test_missing_optional_metadata_events_and_opportunities(self):
        ev = render_event_embed(
            {'id': 4, 'kind': 'workshop', 'status': 'open', 'title': 'Úvod do WireGuardu', 'body': 'Praktická dílna.', 'place': '', 'starts': 1900000000, 'ends': 1900007200, 'capacity': 20, 'note': ''},
            kind_label='Workshop',
            status_label='Otevřená registrace',
            counts={'confirmed': 5, 'waiting': 0},
            own_registration=None,
            now=1800000000,
        )
        validate_embed(ev)
        self.assertEqual(ev.author.name, 'CYLAB | Events · Workshop')
        self.assertNotIn('Poznámka pořadatele', {f.name for f in ev.fields})
        self.assertNotIn('polygon', str(ev.to_dict()).lower())

        opp = render_opportunity_embed(
            {'id': 7, 'kind': 'ctf', 'status': 'published', 'title': 'Studentská CTF výzva', 'body': 'Týmová soutěž.', 'organizer': 'Univerzita', 'url': 'https://example.org/ctf', 'ongoing': 1, 'location': '', 'cost': '', 'eligibility': '', 'note': ''},
            kind_label='CTF soutěž',
            staff=False,
        )
        validate_embed(opp)
        self.assertEqual(opp.author.name, 'CYLAB | Příležitosti')
        self.assertIn('example.org', str(opp.to_dict()))
        self.assertNotIn('Redakční stav', {f.name for f in opp.fields})

    def test_source_link_formatting_preserves_exact_url(self):
        link = format_source_link('https://www.cisa.gov/advisories/icsa-26-001', 'CISA [ICS]')
        self.assertIn('(https://www.cisa.gov/advisories/icsa-26-001)', link)
        self.assertIn('cisa.gov', link)
        self.assertNotIn('[ICS]', link)


class DeliveryCompatibilityAndEditorialWorkflowTests(unittest.IsolatedAsyncioTestCase):
    def _msg(self, embed_obj, *, mid=500, wid=None):
        return SimpleNamespace(
            id=mid,
            channel=SimpleNamespace(id=CHANNEL_ID),
            guild=SimpleNamespace(id=GUILD_ID),
            author=SimpleNamespace(id=wid if wid is not None else BOT_ID),
            webhook_id=wid,
            content='',
            attachments=[],
            components=[],
            embeds=[embed_obj.copy()],
            created_at=datetime.fromtimestamp(200, timezone.utc),
        )

    def test_versioned_receipt_reconciliation_v1_v2_v3_and_webhook_integrity(self):
        article = {'id': 12, 'service': 'brief', 'revision': 1, 'created': 100}
        title, body, src = 'Novinky v jádru Linuxu', 'Stručný český kontext změn.', 'https://www.root.cz/clanky/linux/'
        candidates = article_reconciliation_candidates('brief', title, body, src)

        # v3 current (webhook delivered)
        v3 = render_article_embed('brief', title, body, src)
        v3.set_footer(text=receipt_footer(article))
        m_v3 = self._msg(v3, wid=WEBHOOK_ID)
        self.assertTrue(matches_any(m_v3, article, candidates, BOT_ID, GUILD_ID, CHANNEL_ID, 500, webhook_id=WEBHOOK_ID))
        self.assertFalse(matches_any(m_v3, article, candidates, BOT_ID, GUILD_ID, CHANNEL_ID, 500))  # wrong webhook=None
        self.assertFalse(matches_any(m_v3, article, candidates, BOT_ID, GUILD_ID, CHANNEL_ID, 500, webhook_id=WEBHOOK_ID + 1))

        # v2 previous (webhook delivered with legacy CYLAB / Polygon Brief footer)
        v2 = render_article_embed_v2('brief', title, body, src)
        v2.set_footer(text='CYLAB / Polygon Brief / článek #12 / revize 1')
        m_v2 = self._msg(v2, wid=WEBHOOK_ID)
        self.assertTrue(matches_any(m_v2, article, candidates, BOT_ID, GUILD_ID, CHANNEL_ID, 500, webhook_id=WEBHOOK_ID))

        # v1 legacy (bot delivered with POLYGON rev-1 no-revision footer)
        v1 = render_article_embed_v1('brief', title, body, src)
        v1.set_footer(text='POLYGON / Polygon Brief / článek #12')
        m_v1 = self._msg(v1, wid=None)
        self.assertTrue(matches_any(m_v1, article, candidates, BOT_ID, GUILD_ID, CHANNEL_ID, 500))

        # Tampered description or wrong revision must fail closed.
        m_v3.embeds[0].description = 'Podvržený text'
        self.assertFalse(matches_any(m_v3, article, candidates, BOT_ID, GUILD_ID, CHANNEL_ID, 500, webhook_id=WEBHOOK_ID))
        wrong_rev = dict(article, revision=2)
        self.assertNotIn('POLYGON / Polygon Brief / článek #12', valid_receipt_footers(wrong_rev))

    def test_editorial_briefing_and_v2_queue_limits(self):
        blocked = {
            'id': 9,
            'service': 'security',
            'title': 'Kritická oprava OpenSSH',
            'revision': 2,
            'status': 'blocked',
            'author': str(AUTHOR_ID),
            'reviewer': str(REVIEWER_ID),
            'reason': 'Timeout při odesílání.',
            'publish_at': None,
            'message_id': None,
            'channel_id': None,
        }
        brief = editorial_briefing(
            stage='Redakční detail · #9',
            service='security',
            channel_mention=f'<#{CHANNEL_ID}>',
            publisher_status='Evidováno',
            title='Kritická oprava OpenSSH',
            body='Doporučené kroky pro správce.',
            source='https://www.cisa.gov/advisories/test',
            article=blocked,
            status_label='Pozastaveno — nutná kontrola',
            guild_id=GUILD_ID,
        )
        self.assertIn('CYLAB | Security Radar', brief)
        self.assertIn(f'<#{CHANNEL_ID}>', brief)
        self.assertIn('bez zmínek rolí ani @everyone', brief)
        self.assertIn('/redakcni-overit cislo:9', brief)
        self.assertLessEqual(len(brief), 1950)

        sel = discord.ui.Select(options=[discord.SelectOption(label='#9 · OpenSSH', value='9')])
        view = editorial_queue_layout([blocked], own=False, status_labels={'blocked': 'Pozastaveno'}, select_control=sel)
        self.assertIsInstance(view, discord.ui.LayoutView)
        self.assertLessEqual(view.total_children_count, 40)
        for item in view.walk_children():
            if isinstance(item, discord.ui.ActionRow):
                self.assertLessEqual(len(item.children), 5)
            elif isinstance(item, discord.ui.Container):
                self.assertIn(item.accent_colour.value, PALETTE)
        payload = str(view.to_components())
        self.assertIn('blokováno: 1', payload)
        self.assertIn('Security Radar', payload)

    async def test_uncertain_auto_publish_and_mention_safety(self):
        with tempfile.TemporaryDirectory() as td:
            ed = Editorial(Path(td) / 'ed.sqlite3')
            obs = Observatory(ed)
            now = int(time.time())
            obs.ingest('github', [('github', 'gh-1', 'Release @everyone', 'https://github.blog/changelog/gh-1/', now)])
            obs.set_feed('github', enabled=True, mode='auto')
            obs.update_config(quiet_start=0, quiet_end=0, brief_daily_limit=5, notify_brief_role=None)

            ch = MagicMock(spec=discord.TextChannel)
            ch.id = CHANNEL_ID
            ch.permissions_for.return_value = SimpleNamespace(send_messages=True)
            ch.send = AsyncMock(side_effect=asyncio.TimeoutError())
            g = SimpleNamespace(id=GUILD_ID, unavailable=False, me=SimpleNamespace(id=BOT_ID), get_channel=lambda cid: ch if cid == CHANNEL_ID else None)
            ch.guild = g
            bot = SimpleNamespace(get_guild=lambda gid: g if gid == GUILD_ID else None)
            svc = ObservatoryService(bot, discord.Object(id=GUILD_ID), obs, lambda t, d, c, s: discord.Embed(title=t, description=d, color=c), AsyncMock(), lambda i: True, AsyncMock(), True, channels={'brief': CHANNEL_ID})

            # First attempt times out -> marked uncertain, never retried automatically on second run.
            await svc._publish_auto(g)
            await svc._publish_auto(g)
            ch.send.assert_awaited_once()
            kwargs = ch.send.call_args.kwargs
            self.assertIsNone(kwargs['content'])
            self.assertFalse(kwargs['allowed_mentions'].everyone)
            self.assertFalse(kwargs['allowed_mentions'].roles)
            self.assertEqual(obs.get(1)['status'], 'uncertain')
            ed.db.close()

    def test_editorial_independent_review_and_no_duplicate_claim(self):
        with tempfile.TemporaryDirectory() as td:
            ed = Editorial(Path(td) / 'ed.sqlite3')
            a = ed.submit('news', AUTHOR_ID, 'Oznámení', 'Text oznámení.', '', now=100)
            with self.assertRaises(ValueError):
                ed.review(a['id'], AUTHOR_ID, True, now=100)
            ed.review(a['id'], REVIEWER_ID, True, publish_at=100, now=100)
            self.assertTrue(ed.claim(a['id'], 100))
            self.assertFalse(ed.claim(a['id'], 100))
            ed.fail(a['id'], 'Neověřeno')
            self.assertEqual(ed.due(200), [])
            ed.db.close()


if __name__ == '__main__':
    unittest.main()
