"""Independent release acceptance for #57: actual read-only preflight and projection."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as S
from unittest.mock import AsyncMock, MagicMock

import discord
from desk import Desk
from desk_ui import ticket_acl
from moderation import Moderation
from audit_stream import AuditStream
from permission_audit_ui import audit
from preflight import ReadOnlyDesk, inspect
from production import blocking_findings
from recovery import digest

G = 100000000000000000
BOT, OWNER, USER, CASE, CAT = (G + i for i in range(10, 15))
MAPPED = {"Administrator": G+20, "Moderator": G+21,
          "Community Manager": G+22, "Directorate": G+23,
          "Infrastructure": G+24}


class DeskPreflightQA(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"cases.sqlite3"
        self.store = Desk(self.path)
        self.addCleanup(self.store.db.close)
        self.mod = Moderation(Path(self.tmp.name)/"moderation.sqlite3")
        self.addCleanup(self.mod.db.close)
        AuditStream(self.mod, self.store)
        self.store.save(CASE, "open")
        self.g = S(id=G, owner_id=OWNER,
                   default_role=discord.Object(id=G,type=discord.Role),
                   me=discord.Object(id=BOT,type=discord.Member))
        self.requester = discord.Object(id=USER,type=discord.Member)
        self.channel = MagicMock(spec=discord.TextChannel)
        self.channel.id=CASE
        self.channel.guild=self.g
        self.channel.category_id=CAT
        self.channel.topic=f"POLYGON-TICKET:v1:{USER}:support"
        self.channel.edit=AsyncMock()
        self.channel.delete=AsyncMock()
        self.g.fetch_channels=AsyncMock(return_value=[self.channel])
        permissions=discord.Permissions.all()
        permissions.administrator=False
        self.g.fetch_roles=AsyncMock(return_value=[
            S(id=G,position=0,permissions=discord.Permissions.none(),managed=False),
            *[S(id=rid,position=1,permissions=discord.Permissions.none(),managed=False)
              for rid in MAPPED.values()],
            S(id=G+30,position=10,permissions=permissions,managed=False)])
        self.g.fetch_member=AsyncMock(return_value=S(id=BOT,bot=True,_roles=[G+30]))
        self.client=S(user=S(id=BOT,bot=True),fetch_guild=AsyncMock(return_value=self.g))
        self.state={"cases":CAT}

    def acl(self,names,closed=False):
        self.channel.overwrites=ticket_acl(
            self.g,self.requester,[discord.Object(id=MAPPED[n],type=discord.Role)
                                  for n in names],closed)

    async def findings(self):
        before=digest(self.path)
        report=await inspect(self.client,G,MAPPED,{},self.state,ReadOnlyDesk(self.path))
        self.assertEqual(digest(self.path),before)
        self.channel.edit.assert_not_awaited()
        self.channel.delete.assert_not_awaited()
        return [r for r in blocking_findings(report) if r["object"]==str(CASE)]

    async def test_scope2_valid_in_live_and_readonly_projection(self):
        self.store.track(CASE,USER,"support",staff_scope=2)
        self.acl(("Administrator","Moderator","Community Manager","Directorate"))
        report=await audit(self.g,BOT,MAPPED,{},self.state,self.store)
        self.assertFalse([x for x in report["findings"] if x["object"]==str(CASE)])
        self.assertEqual(await self.findings(),[])

    async def test_legacy_scope_never_expands_audience(self):
        self.store.track(CASE,USER,"support")
        self.acl(("Administrator","Moderator"))
        self.assertEqual(await self.findings(),[])
        self.acl(("Administrator","Moderator","Community Manager"))
        self.assertTrue(await self.findings())

    async def test_invalid_scope_is_blocking_not_legacy_default(self):
        self.store.track(CASE,USER,"support")
        self.acl(("Administrator","Moderator"))
        with self.store.db:
            self.store.db.execute("UPDATE desk_cases SET staff_scope=99")
        try:
            result=await self.findings()
        except ValueError:
            return  # Rejecting invalid snapshot altogether is also fail-closed.
        self.assertTrue(result)

    def close_case(self):
        self.store.track(CASE,USER,"support",staff_scope=2)
        self.store.begin(CASE,USER,"close","Synthetic resolution")
        self.store.finish(CASE,True)
        self.acl(("Administrator","Moderator","Community Manager","Directorate"),True)

    async def test_confirmed_deletion_absent_is_not_blocking(self):
        self.close_case()
        self.store.delete_begin(CASE,OWNER,"Synthetic deletion",self.mod)
        self.store.delete_finish(CASE,OWNER,True)
        self.g.fetch_channels.return_value=[]
        self.assertEqual(await self.findings(),[])

    async def test_pending_deletion_or_unexplained_absence_remains_blocking(self):
        self.close_case()
        self.g.fetch_channels.return_value=[]
        self.assertTrue(await self.findings())
        self.store.delete_begin(CASE,OWNER,"Synthetic deletion",self.mod)
        self.assertTrue(await self.findings())

    async def test_confirmed_deletion_unexpected_presence_is_blocking(self):
        self.close_case()
        self.store.delete_begin(CASE,OWNER,"Synthetic deletion",self.mod)
        self.store.delete_finish(CASE,OWNER,True)
        self.assertTrue(await self.findings())

    async def test_inconsistent_deleted_phase_is_blocking(self):
        self.close_case()
        self.store.delete_begin(CASE,OWNER,"Synthetic deletion",self.mod)
        self.store.delete_finish(CASE,OWNER,True)
        with self.store.db:
            self.store.db.execute("UPDATE desk_cases SET phase='open'")
        self.g.fetch_channels.return_value=[]
        try:
            result=await self.findings()
        except ValueError:
            return
        self.assertTrue(result)
