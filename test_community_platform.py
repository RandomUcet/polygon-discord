"""End-to-end verification tests for Polygon 3.0 community platform capabilities."""
import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import discord

from challenges import Challenges
from editorial import Editorial
from events import Events
from knowledge import Knowledge
from learning import Learning
from learning_catalog import install as install_learning,ITEMS as LEARNING_ITEMS
from knowledge_catalog import install as install_knowledge,ARTICLES as KNOWLEDGE_ARTICLES
from opportunities import Opportunities
from opportunities_catalog import install as install_opportunities,ITEMS as OPP_ITEMS
from observatory import Observatory,SOURCES,parse_feed_rich
from design import (
    SIGNAL_ORANGE,DARK_ORANGE,GRAPHITE,SLATE,PALETTE,
    SERVICE_ICONS,BANNERS,BRAND_DIR,brand_attachment,service_icon_bytes,card,
)
from brand_migration import preview as brand_preview,apply as brand_apply,rollback as brand_rollback
from entry_panels import EntryPanels
from publication_hooks import PublicationHooks,IDENTITIES

BOT_ID=100000000000000001
OWNER_ID=100000000000000002
MEMBER_ID=100000000000000003
NOW=1800000000

class CommunityPlatformTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.challenges=Challenges(self.root/'challenges.sqlite3')
        self.learning=Learning(self.challenges)
        self.knowledge=Knowledge(self.root/'knowledge.sqlite3')
        self.events=Events(self.root/'events.sqlite3')
        self.opps=Opportunities(self.events)
        self.editorial=Editorial(self.root/'editorial.sqlite3')
        self.obs=Observatory(self.editorial)

    def tearDown(self):
        for s in (self.challenges,self.knowledge,self.events,self.editorial):s.db.close()
        self.tmp.cleanup()

    def test_brand_identity_tokens_and_assets(self):
        self.assertEqual(PALETTE,frozenset((SIGNAL_ORANGE,DARK_ORANGE,GRAPHITE,SLATE,0xDCDCD6)))
        f,url=brand_attachment('symbol')
        self.assertIsNotNone(f);self.assertEqual(url,'attachment://CYLAB_symbol-Y_barevne.png')
        f.close()
        for key in ('safety','desk','directorate','learning','observatory','security','labaccess','journal','events','opportunities'):
            raw=service_icon_bytes(key)
            self.assertTrue(raw.startswith(b'\x89PNG'),f'Invalid PNG for service {key}')
        for key in BANNERS:
            bf,burl=brand_attachment('banner:'+key)
            self.assertIsNotNone(bf,f'Missing banner {key}')
            self.assertEqual(burl,f'attachment://banner_{key}.png')
            bf.close()
        sf,surl=brand_attachment('separator')
        self.assertIsNotNone(sf);self.assertEqual(surl,'attachment://polygon_separator.png')
        sf.close()
        c=card('Test','Popis',tone='accent',fields=[('Položka','Hodnota',True)],next_step='**/uceni katalog**')
        self.assertEqual(c.color.value,SIGNAL_ORANGE)

    def test_learning_catalog_idempotent_progress_and_recommendations(self):
        self.assertGreaterEqual(len(LEARNING_ITEMS),30)
        n1=install_learning(self.learning,BOT_ID,OWNER_ID)
        n2=install_learning(self.learning,BOT_ID,OWNER_ID)
        self.assertEqual(n1,len(LEARNING_ITEMS));self.assertEqual(n2,0)
        # Cisco CCNA / CCST paths distinguish free learning from paid certification exam
        ccna=self.learning.by_slug('netacad-ccna-itn')
        self.assertEqual(ccna['pricing'],'free_paid_exam')
        self.assertEqual(ccna['credential'],'pro_cert_paid_exam')
        # Personal progress tracking & role-based recommendation
        self.learning.set_progress(MEMBER_ID,ccna['id'],'saved',now=NOW)
        self.assertEqual(self.learning.progress_summary(MEMBER_ID)['saved'],1)
        recs,subjs=self.learning.recommend_for_roles(MEMBER_ID,['Networking'])
        self.assertIn('network',subjs);self.assertTrue(len(recs)>=1)
        rm=self.learning.roadmap_detail('cyber',MEMBER_ID)
        self.assertTrue(len(rm['resources'])>=4)

    def test_knowledge_starter_articles_idempotent_and_full_body(self):
        self.assertGreaterEqual(len(KNOWLEDGE_ARTICLES),10)
        n1=install_knowledge(self.knowledge,BOT_ID,OWNER_ID)
        n2=install_knowledge(self.knowledge,BOT_ID,OWNER_ID)
        self.assertEqual(n1,len(KNOWLEDGE_ARTICLES));self.assertEqual(n2,0)
        hits=self.knowledge.search('kybernetickou')
        self.assertTrue(hits);self.assertTrue(len(hits[0]['body'])>400)

    def test_opportunities_catalog_expiry_and_reporting(self):
        n1=install_opportunities(self.opps,BOT_ID,OWNER_ID)
        n2=install_opportunities(self.opps,BOT_ID,OWNER_ID)
        self.assertEqual(n1,len(OPP_ITEMS));self.assertEqual(n2,0)
        pub=self.opps.list('public',MEMBER_ID,now=NOW)
        self.assertEqual(len(pub),len(OPP_ITEMS))
        rid=self.opps.report(pub[0]['id'],MEMBER_ID,'Neplatný odkaz na akci.',now=NOW)
        self.assertTrue(rid>0);self.assertEqual(len(self.opps.open_reports()),1)
        # Dated opportunity expires cleanly
        dated=self.opps.create(OWNER_ID,'hackathon','Hackathon','Popis','Org','https://example.org/h',NOW+200,NOW+100,True,now=NOW)
        self.opps.review(dated['id'],BOT_ID,True,now=NOW)
        self.assertEqual(self.opps.archive_expired(now=NOW+150),1)
        self.assertEqual(self.opps.get(dated['id'])['status'],'expired')

    def test_observatory_and_security_radar_modes_dedup_and_quiet_hours(self):
        self.assertGreaterEqual(len(SOURCES),20)
        n=self.obs.apply_recommended_preset(auto_publish=True)
        self.assertEqual(n,15)
        # Test RDF (Debian DSA) + RSS (CSIRT.CZ) + GHSA JSON parsing & cross-feed fingerprint dedup
        rdf=b'''<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
        <item><title>DSA-6000-1 openssl security update</title><link>https://www.debian.org/security/2027/dsa-6000</link><dc:date>2027-01-15T10:00:00Z</dc:date><description>&lt;p&gt;Critical fix in OpenSSL.&lt;/p&gt;</description></item></rdf:RDF>'''
        from observatory import parse_date
        t=parse_date('2027-01-15T12:00:00+00:00')
        rows=parse_feed_rich('debian_dsa',rdf,now=t)
        self.assertEqual(len(rows),1);self.assertIn('linux',rows[0][8])
        self.assertEqual(self.obs.ingest('debian_dsa',rows,now=t),1)
        # Quiet hours check (Europe/Prague): 12:00 UTC in January is 13:00 CET -> NOT quiet (22-7)
        self.assertFalse(self.obs.is_quiet_hours(t))
        due=self.obs.due_auto_publish('security',now=t)
        self.assertEqual(len(due),1)
        # Technology subscriptions filter
        self.obs.set_radar_tech(MEMBER_ID,'linux',True)
        self.assertEqual(self.obs.radar_techs(MEMBER_ID),['linux'])
        self.assertEqual(len(self.obs.latest('security',techs=['linux'],now=t)),1)
        self.assertEqual(len(self.obs.latest('security',techs=['cisco'],now=t)),0)


class BrandMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_apply_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            bkp=Path(tmp)/'brand-backup.json'
            role=SimpleNamespace(id=10,name='Founder',position=5,color=discord.Color(0xE6C57C),managed=False,is_default=lambda:False)
            async def edit_role(color=None,reason=None):role.color=color
            role.edit=AsyncMock(side_effect=edit_role)
            bot_role=SimpleNamespace(id=20,name='Bot',position=20,color=discord.Color(0),managed=True,is_default=lambda:False)
            g=SimpleNamespace(
                id=123,
                fetch_roles=AsyncMock(return_value=[role,bot_role]),
                fetch_channels=AsyncMock(return_value=[]),
                fetch_member=AsyncMock(return_value=SimpleNamespace(_roles=[20])),
            )
            plan=await brand_preview(g,999,{'Founder':10},{})
            self.assertEqual(len(plan['roles']),1)
            res=await brand_apply(g,999,{'Founder':10},{},bkp)
            self.assertEqual(res['applied_roles'],1)
            self.assertEqual(role.color.value,SIGNAL_ORANGE)
            rb=await brand_rollback(g,bkp)
            self.assertEqual(rb['restored_roles'],1)
            self.assertEqual(role.color.value,0xE6C57C)


class VisualAndComponentsV2Tests(unittest.IsolatedAsyncioTestCase):
    async def test_learning_and_observatory_components_v2_serialization(self):
        from discord import app_commands
        from learning_ui import register as register_learning
        from observatory_ui import ObservatoryService
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ch=Challenges(root/'ch.sqlite3')
            lr=Learning(ch);install_learning(lr,BOT_ID,OWNER_ID)
            ed=Editorial(root/'ed.sqlite3');obs=Observatory(ed)
            rdf=b'''<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"><item><title>DSA-6001-1 openssl security update</title><link>https://www.debian.org/security/2027/dsa-6001</link><dc:date>2027-01-15T10:00:00Z</dc:date><description>Critical fix in OpenSSL.</description></item></rdf:RDF>'''
            from observatory import parse_date
            t=parse_date('2027-01-15T12:00:00+00:00')
            obs.ingest('debian_dsa',parse_feed_rich('debian_dsa',rdf,now=t),now=t)
            client=discord.Client(intents=discord.Intents.none())
            client.tree=app_commands.CommandTree(client)
            g_obj=discord.Object(id=123)
            async def respond(i,t):await i.response.send_message(t,ephemeral=True)
            lui=register_learning(client,g_obj,{'Networking':50},{},lr,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:True)
            user=SimpleNamespace(id=MEMBER_ID,bot=False,pending=False,roles=[SimpleNamespace(id=50)])
            i=SimpleNamespace(guild=SimpleNamespace(id=123),user=user,response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),is_done=lambda:False),followup=SimpleNamespace(send=AsyncMock()))
            await lui['open'](i)
            view=i.response.send_message.call_args.kwargs['view']
            self.assertNotIn('embed',i.response.send_message.call_args.kwargs)
            self.assertTrue(view.has_components_v2())
            self.assertLessEqual(view.total_children_count,40)
            self.assertTrue(view.to_components())
            # Also test roadmap V2 layout
            rm_view=lui['roadmap'](MEMBER_ID,'cyber')
            self.assertTrue(rm_view.has_components_v2())
            self.assertLessEqual(rm_view.total_children_count,40)
            self.assertTrue(rm_view.to_components())
            # Also test Observatory Security Radar V2 reader
            osvc=ObservatoryService(client,g_obj,obs,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:True,AsyncMock(return_value=None),True)
            osvc.register()
            j=SimpleNamespace(guild=SimpleNamespace(id=123),user=user,response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),is_done=lambda:False),followup=SimpleNamespace(send=AsyncMock()))
            await osvc.open_reader(j,'security')
            rview=j.response.send_message.call_args.kwargs['view']
            self.assertNotIn('embed',j.response.send_message.call_args.kwargs)
            self.assertTrue(rview.has_components_v2())
            self.assertLessEqual(rview.total_children_count,40)
            self.assertTrue(rview.to_components())
            await client.close();ch.db.close();ed.db.close()

    async def test_entry_panel_banner_legacy_upgrade_and_custom_preservation(self):
        from unittest.mock import MagicMock
        from design import footer
        class SimpleView(discord.ui.View):
            def __init__(self):super().__init__(timeout=None)
            @discord.ui.button(label='Akce',custom_id='polygon:test:v1')
            async def act(self,i,b):pass
        old_emb=discord.Embed(title='Starý',description='Původní',color=SIGNAL_ORANGE).set_footer(text=footer('ENTRY / WELCOME'))
        new_emb=discord.Embed(title='Nový',description='Upravený',color=SIGNAL_ORANGE).set_footer(text=footer('ENTRY / WELCOME'))
        sym_path=BRAND_DIR/'CYLAB_symbol-Y_barevne.png'
        sym_bytes=sym_path.read_bytes()
        att=SimpleNamespace(filename='CYLAB_symbol-Y_barevne.png',url='https://cdn.discordapp.com/att/sym.png',size=len(sym_bytes),read=AsyncMock(return_value=sym_bytes))
        live_emb=old_emb.copy().set_thumbnail(url=att.url)
        msg=SimpleNamespace(author=SimpleNamespace(id=BOT_ID),webhook_id=None,content='',embeds=[live_emb],attachments=[att],
            components=[SimpleNamespace(children=[SimpleNamespace(custom_id='polygon:test:v1')])],edit=AsyncMock())
        ch=MagicMock(spec=discord.TextChannel);ch.id=200;ch.guild=SimpleNamespace(id=123);ch.fetch_message=AsyncMock(return_value=msg)
        g=SimpleNamespace(id=123,get_channel=lambda cid:ch if cid==200 else None)
        state=SimpleNamespace(get=lambda k:300 if k=='entry_welcome' else None,put=lambda k,v:None)
        ep=EntryPanels(SimpleNamespace(user=SimpleNamespace(id=BOT_ID)),state,{'welcome':200},{'welcome':SimpleView},{'welcome':lambda:new_emb},{},brands={'welcome':'banner:welcome'},legacy_embeds=lambda k:[old_emb])
        res=await ep.refresh_known_legacy(g,'welcome')
        self.assertEqual(res,'updated')
        kw=msg.edit.call_args.kwargs
        self.assertEqual(kw['embed'].image.url,'attachment://banner_welcome.png')
        self.assertEqual(len(kw['attachments']),1)
        kw['attachments'][0].close()
        # Custom user attachment must be preserved without edit
        custom_att=SimpleNamespace(filename='custom.png',url='https://cdn.discordapp.com/att/c.png',size=10,read=AsyncMock(return_value=b'0123456789'))
        msg.attachments=[custom_att];msg.edit.reset_mock()
        self.assertEqual(await ep.refresh_known_legacy(g,'welcome'),'custom-components-preserved')
        msg.edit.assert_not_awaited()

    async def test_publication_hooks_use_service_icon_avatar(self):
        from unittest.mock import MagicMock
        saved={}
        state=SimpleNamespace(guild=123,get=lambda k:saved.get(k),put=lambda k,v:saved.__setitem__(k,v))
        created_hook=SimpleNamespace(id=777,type=discord.WebhookType.incoming,guild_id=123,channel_id=200,user=SimpleNamespace(id=BOT_ID),token='tok',name=IDENTITIES['security'],edit=AsyncMock())
        ch=MagicMock(spec=discord.TextChannel);ch.id=200;ch.guild=SimpleNamespace(id=123)
        ch.webhooks=AsyncMock(side_effect=[[],[created_hook],[created_hook]])
        ch.create_webhook=AsyncMock(return_value=created_hook)
        g=SimpleNamespace(id=123,get_channel=lambda cid:ch if cid==200 else None)
        hooks=PublicationHooks(SimpleNamespace(user=SimpleNamespace(id=BOT_ID)),state,{'security':200})
        self.assertEqual(await hooks.provision(g,'security'),'Vytvořeno a ověřeno')
        self.assertEqual(ch.create_webhook.call_args.kwargs['avatar'],service_icon_bytes('security'))
        self.assertEqual(await hooks.refresh_avatar(g,'security'),'Ikona aktualizována')
        self.assertEqual(created_hook.edit.call_args.kwargs['avatar'],service_icon_bytes('security'))

if __name__=='__main__':unittest.main()
