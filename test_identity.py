import asyncio,sqlite3,tempfile,unittest,datetime
from pathlib import Path
from types import SimpleNamespace as S
from unittest.mock import AsyncMock
from identity import IdentityStore,IdentityService,ProfileCatalog,choose_presence,health_state,IDENTITIES,ORANGE,GRAPHITE,WHITE

class IdentityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row
        self.store=IdentityStore(self.db,1)
        self.bot=S(guilds=[S(id=1)],change_presence=AsyncMock(),fetch_guild=AsyncMock())
        self.service=IdentityService(self.bot,1,self.store,None)
    def tearDown(self):self.db.close()
    async def test_rotation_health_override_and_restore(self):
        await self.service.tick('Operational',21,3,now=0)
        self.assertIn('21',self.service.last.text)
        await self.service.tick('Operational',22,4,now=30)
        self.assertEqual(self.bot.change_presence.await_count,1)
        self.assertIn('21',self.service.last.text)
        await self.service.tick('Operational',21,3,now=300)
        self.assertEqual(self.service.last.kind,'listening')
        self.store.manual(9,'playing','Vlastní aktivita')
        await self.service.tick('Maintenance',21,3,now=330)
        self.assertEqual(self.service.last.health,'Maintenance')
        await self.service.tick('Degraded',21,3,now=360)
        self.assertEqual(self.service.last.health,'Degraded')
        await self.service.tick('Operational',21,3,now=390)
        self.assertEqual(self.service.last.text,'Vlastní aktivita')
        self.store.manual(9)
        await self.service.tick('Operational',21,3,now=420)
        self.assertEqual(self.service.last.kind,'watching')
        self.bot.fetch_guild.assert_not_awaited()
    async def test_multi_guild_no_statistics(self):
        self.bot.guilds.append(S(id=2))
        await self.service.tick('Operational',12345,98765,now=0)
        self.assertNotIn('12345',self.service.last.text)
        await self.service.tick('Operational',12345,98765,now=900)
        self.assertNotIn('98765',self.service.last.text)
        self.store.manual(9,'custom','Private guild text')
        await self.service.tick('Operational',12345,98765,now=930)
        self.assertNotIn('Private guild text',self.service.last.text)
    def test_health_and_brand(self):
        good={'x':{'state':'completed','last_success':1}}
        self.assertEqual(health_state(False,True,True,good,True),'Operational')
        self.assertEqual(health_state(False,True,True,{'x':{'state':'stale','last_success':1}},True),'Degraded')
        self.assertEqual(health_state(True,False,False,{},False),'Maintenance')
        self.assertEqual((ORANGE,GRAPHITE,WHITE),(0xE15C19,0x313131,0xFFFFFF))
        self.assertEqual(IDENTITIES['news'],'CYLAB | Directorate')
    def test_season_override_and_path_boundaries(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);png=b'\x89PNG\r\n\x1a\nexample'
            for name in ('CYLAB_avatar_1080.png','winter.png'):(root/name).write_bytes(png)
            cfg=root/'config.json';cfg.write_text(json.dumps({'guilds':{'1':{'seasons':{'winter':{'start':'12-01','end':'01-06','avatar':'winter.png'}}}}}))
            c=ProfileCatalog(root,cfg)
            self.assertEqual(c.desired(1,'auto',day=datetime.date(2026,12,25))[0],'winter')
            self.assertEqual(c.desired(1,'manual','standard',datetime.date(2026,12,25))[0],'standard')
            self.assertEqual(c.desired(1,'auto',day=datetime.date(2027,2,1))[0],'standard')
            with self.assertRaises(ValueError):c.png('../outside.png')
            cfg.unlink()
            with self.assertRaises(ValueError):c.desired(1,'auto')
    async def test_profile_only_self_member_and_no_duplicate_write(self):
        image=S(key='approved-hash')
        calls=[]
        async def edit(*,avatar,bio,reason):
            calls.append((avatar,bio,reason));return S(id=9,guild_avatar=image)
        member=S(id=9,bot=True,edit=edit,guild_avatar=image)
        guild=S(id=1,fetch_member=AsyncMock(return_value=member))
        self.bot.user=S(id=9)
        self.bot.fetch_guild.return_value=guild
        self.service.catalog=S(desired=lambda *args:('standard',{'avatar':b'png','bio':'CYLAB'},'fingerprint'))
        self.store.update(8,'profile_policy','manual',profile_mode='manual',profile_key='standard')
        await self.service.profile(self.store.policy())
        await self.service.profile(self.store.policy())
        self.assertEqual(len(calls),1)
        self.assertEqual(self.store.policy()['profile_fingerprint'],'fingerprint')
        self.assertEqual(guild.fetch_member.await_count,2)
        self.assertEqual(self.bot.fetch_guild.await_args.args,(1,))
    async def test_slow_profile_does_not_block_health_presence(self):
        started=asyncio.Event();release=asyncio.Event()
        async def profile(p):
            started.set();await release.wait()
        self.store.update(8,'profile_policy','manual',profile_mode='manual',profile_key='standard')
        self.service.profile=profile
        task=asyncio.create_task(self.service.sync_profile())
        await started.wait()
        try:
            await asyncio.wait_for(self.service.tick('Maintenance',0,0,now=0),timeout=1)
            self.assertEqual(self.service.last.health,'Maintenance')
        finally:
            release.set();await task
    def test_manual_policy_persists_and_audits(self):
        self.store.manual(9,'custom','CYLAB test')
        self.assertEqual(IdentityStore(self.db,1).policy()['activity_text'],'CYLAB test')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM identity_audit').fetchone()[0],1)
