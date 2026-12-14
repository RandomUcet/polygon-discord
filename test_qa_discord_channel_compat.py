"""Cycle 7: independent Server Hub compatibility regression, entirely offline.

Exercise the real discord.py Guild.fetch_channels decoding boundary and
CYLAB preflight.inspect; mock only transport/other read-only REST responses.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as S
from unittest.mock import AsyncMock, patch

import discord
from permission_audit_ui import acl, audit
from preflight import ReadOnlyDesk, inspect
from production import blocking_findings
from verification_grant import GrantPolicy, check_channel_acl

G=100000000000000000
BOT, OWNER, EVENT, HUB, ROLE = (G+i for i in range(10,15))
VIEW=discord.Permissions(view_channel=True).value
SEND=discord.Permissions(send_messages=True).value


def channel(cid,kind,**changes):
    # Synthetic payload; not a dump of any actual guild response.
    return dict(id=str(cid),type=kind,guild_id=str(G),name="synthetic",
                position=0,parent_id=None,permission_overwrites=[],**changes)


class RestGuild(discord.Guild):
    def __init__(self,http):
        # Minimal real Guild for discord.py channel constructors. The only
        # transport call involved in channel decoding is the mocked HTTP read.
        self.id=G
        self.owner_id=OWNER
        self._state=S(http=http)
        self._channels={}
        perms=discord.Permissions.all()
        perms.administrator=False
        self.fetch_roles=AsyncMock(return_value=[
            S(id=G,position=0,permissions=discord.Permissions.none(),managed=False),
            S(id=ROLE,position=10,permissions=perms,managed=False)])
        self.fetch_member=AsyncMock(return_value=S(id=BOT,bot=True,_roles=[ROLE]))


class ServerHubPreflightQA(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"absent.sqlite3"
        self.http=S(get_all_guild_channels=AsyncMock(),
                    edit_channel=AsyncMock(),delete_channel=AsyncMock(),
                    edit_channel_permissions=AsyncMock())
        self.guild=RestGuild(self.http)
        self.client=S(user=S(id=BOT,bot=True),
                      fetch_guild=AsyncMock(return_value=self.guild))

    async def run_preflight(self,payload,mapped=None):
        self.http.get_all_guild_channels.return_value=payload
        with patch("preflight.audit",wraps=audit) as projected:
            try:
                report=await inspect(self.client,G,{},{"events":EVENT} if mapped is None else mapped,
                                     {},ReadOnlyDesk(self.db))
            finally:
                self.assertFalse(self.db.exists())
                self.http.edit_channel.assert_not_awaited()
                self.http.delete_channel.assert_not_awaited()
                self.http.edit_channel_permissions.assert_not_awaited()
        self.http.get_all_guild_channels.assert_awaited()
        snapshot=projected.await_args.args[0]
        return report,list(snapshot.channels)

    async def test_unmapped_hub_and_supported_text_reach_projection(self):
        report,inventory=await self.run_preflight([channel(HUB,20),channel(EVENT,0)])
        self.assertTrue(report["read_only"])
        self.assertEqual({c.id for c in inventory},{HUB,EVENT})
        by_id={c.id:c for c in inventory}
        self.assertIsInstance(by_id[EVENT],discord.TextChannel)
        self.assertEqual(by_id[HUB].guild.id,G)
        self.assertNotIsInstance(by_id[HUB],(discord.TextChannel,discord.ForumChannel,
                                           discord.VoiceChannel,discord.CategoryChannel))
        self.assertEqual(acl(by_id[HUB]),[])
        self.assertFalse([f for f in blocking_findings(report) if f["object"]=="events"])

    async def test_supported_channel_permission_findings_preserved(self):
        event=channel(EVENT,0)
        event["permission_overwrites"]=[dict(id=str(G),type=0,allow="0",deny=str(SEND))]
        report,_=await self.run_preflight([channel(HUB,20),event])
        self.assertTrue(any(f["object"]=="events" and "send_messages" in f["issues"]
                            for f in blocking_findings(report)))

    async def test_hub_cannot_satisfy_mapped_service(self):
        try:
            report,_=await self.run_preflight([channel(HUB,20),channel(EVENT,0)],{"events":HUB})
        except (discord.InvalidData,ValueError):
            return
        self.assertTrue(any(f["object"]=="events" for f in blocking_findings(report)))

    async def test_unexpected_type_still_fails_closed(self):
        with self.assertRaises((discord.InvalidData,ValueError)):
            await self.run_preflight([channel(EVENT,0),channel(HUB,250)])

    async def test_duplicate_identity_rejected(self):
        with self.assertRaises((discord.InvalidData,ValueError)):
            await self.run_preflight([channel(EVENT,0),channel(EVENT,20)])

    async def test_foreign_hub_identity_rejected(self):
        hub=channel(HUB,20)
        hub["guild_id"]=str(G+99)
        with self.assertRaises((discord.InvalidData,ValueError)):
            await self.run_preflight([channel(EVENT,0),hub])

    async def test_malformed_hub_acl_rejected(self):
        hub=channel(HUB,20)
        hub["permission_overwrites"]=[dict(id=str(G),type=0,allow=str(VIEW),deny=str(VIEW))]
        with self.assertRaises((discord.InvalidData,ValueError)):
            await self.run_preflight([channel(EVENT,0),hub])

    async def test_nonempty_hub_acl_rejected_under_narrow_contract(self):
        hub=channel(HUB,20)
        hub["permission_overwrites"]=[dict(id=str(G),type=0,allow="0",deny=str(VIEW))]
        with self.assertRaises((discord.InvalidData,ValueError)):
            await self.run_preflight([channel(EVENT,0),hub])

    async def test_missing_hub_acl_never_assumed_empty(self):
        hub=channel(HUB,20)
        del hub["permission_overwrites"]
        with self.assertRaises((discord.InvalidData,ValueError)):
            await self.run_preflight([channel(EVENT,0),hub])

    async def test_nested_hub_rejected_under_narrow_contract(self):
        hub=channel(HUB,20)
        hub["parent_id"]=str(G+99)
        with self.assertRaises((discord.InvalidData,ValueError)):
            await self.run_preflight([channel(EVENT,0),hub])

    async def policy_inventory(self):
        entry=channel(G+50,0)
        entry["permission_overwrites"]=[dict(id=str(ROLE),type=0,allow="0",deny=str(VIEW))]
        event=channel(EVENT,0)
        event["permission_overwrites"]=[dict(id=str(G),type=0,allow="0",deny=str(VIEW)),
                                        dict(id=str(ROLE),type=0,allow=str(VIEW),deny="0")]
        _,inventory=await self.run_preflight([entry,event,channel(HUB,20)])
        return inventory

    async def test_unmapped_hub_does_not_break_valid_verification_inventory(self):
        inventory=await self.policy_inventory()
        p=GrantPolicy(G,OWNER,ROLE,frozenset({G+50}),((G+50,0,VIEW),(EVENT,VIEW,0)))
        self.assertEqual(check_channel_acl(inventory,p),{G+50:(0,VIEW),EVENT:(VIEW,0)})

    async def test_hub_cannot_replace_approved_optional_channel(self):
        inventory=await self.policy_inventory()
        p=GrantPolicy(G,OWNER,ROLE,frozenset({G+50}),
                      ((G+50,0,VIEW),(EVENT,VIEW,0),(HUB,VIEW,0)),
                      optional_channels=frozenset({HUB}))
        with self.assertRaises(ValueError):
            check_channel_acl(inventory,p)

