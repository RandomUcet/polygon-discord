import tempfile,unittest,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
import discord
from discord import app_commands
from editorial import Editorial
from observatory import Observatory
from observatory_ui import ObservatoryService

class ObservatoryUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.ed=Editorial(Path(self.tmp.name)/'editorial.db')
        self.o=Observatory(self.ed)
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.uid=100000000000000001
        self.permissions={'brief'}
        self.gobj=discord.Object(id=123)
        async def target(i,key):return object() if key in self.permissions else None
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.svc=ObservatoryService(SimpleNamespace(tree=self.tree),self.gobj,self.o,
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,
            lambda i:i.guild.id==123,target,False)
        self.group=self.svc.register()
        now=int(time.time())
        self.o.ingest('github',[('github','a','Brief','https://github.blog/changelog/a/',now)])
        self.o.ingest('kev',[('kev','CVE-2027-1234','Security','https://www.cisa.gov/known-exploited-vulnerabilities-catalog',now)])
    async def asyncTearDown(self):
        self.ed.db.close();await self.client.close();self.tmp.cleanup()
    def interaction(self,uid=None,pending=False):
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock(),send_modal=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=SimpleNamespace(id=123),user=SimpleNamespace(id=uid or self.uid,bot=False,pending=pending,is_timed_out=lambda:False),response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    async def test_queue_service_boundary(self):
        i=self.interaction();await self.cmd('fronta',i)
        card=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('Brief',card);self.assertNotIn('Security',card)
    async def test_detail_and_dismiss_denied(self):
        i=self.interaction();await self.cmd('detail',i,2)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
        j=self.interaction();await self.cmd('odlozit',j,2,'Důvod')
        self.assertEqual(self.o.get(2)['status'],'pending')
    async def test_modal_permission_recheck(self):
        i=self.interaction();await self.cmd('detail',i,1)
        v=i.followup.send.call_args.kwargs['view']
        j=self.interaction();await v.children[0].callback(j)
        modal=j.response.send_modal.call_args.args[0]
        modal.heading._value='Český nadpis';modal.body._value='Vlastní shrnutí'
        self.permissions.clear()
        await modal.on_submit(self.interaction())
        self.assertEqual(self.o.get(1)['status'],'pending')
    async def test_modal_conversion(self):
        i=self.interaction();await self.cmd('detail',i,1)
        j=self.interaction();await i.followup.send.call_args.kwargs['view'].children[0].callback(j)
        modal=j.response.send_modal.call_args.args[0]
        modal.heading._value='Český nadpis';modal.body._value='Vlastní shrnutí'
        await modal.on_submit(self.interaction())
        self.assertEqual(self.o.get(1)['status'],'converted')
        self.assertEqual(self.ed.get(1)['status'],'pending')
    async def test_disabled_no_network(self):
        with patch('observatory_ui.bounded_fetch') as fetch:
            await self.svc.collect();fetch.assert_not_called()
    async def test_feed_failure_isolated(self):
        self.svc.enabled=True
        with patch('observatory_ui.bounded_fetch',side_effect=[RuntimeError('test'),b'<rss><channel/></rss>']):
            await self.svc.collect()
        self.assertEqual(self.o.health()['kev']['error'],'fetch-or-parse')
        self.assertIsNone(self.o.health()['github']['error'])

class PublicationDesignTests(unittest.TestCase):
    def row(self,service):
        from observatory import SOURCES
        feed=next(k for k,v in SOURCES.items() if v[1]==service)
        return {'feed':feed,'title':'Testovací zdroj','url':'https://example.org/article','published':1700000000,
                'summary':'Popis','severity':'unknown','category':None}
    def test_security_unknown_severity_and_source(self):
        from observatory_ui import format_auto_embed
        e=format_auto_embed(self.row('security'))
        self.assertEqual(e.author.name,'CYLAB | Security Radar')
        self.assertEqual(e.color.value,0xAB400D)
        fields={f.name:f.value for f in e.fields}
        self.assertEqual(fields['Závažnost podle zdroje'],'Neuvedeno zdrojem')
        self.assertIn('https://example.org/article',fields['Zdroj'])
        brief=format_auto_embed(self.row('brief'))
        self.assertNotIn('Kategorie',{f.name for f in brief.fields})
        self.assertEqual(brief.fields,[])
        self.assertIn('https://example.org/article',brief.description)
    def test_digest_no_empty_or_invented_count(self):
        from observatory_ui import format_daily_digest
        self.assertIsNone(format_daily_digest('2026-12-09',[]))
        e=format_daily_digest('2026-12-09',[self.row('brief')])
        self.assertIn('Položky: 1',e.footer.text)
        self.assertIn('https://example.org/article',e.description)
