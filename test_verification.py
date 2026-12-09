import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
import discord
from verification import ChallengeBook
from verification_ui import VerificationUI

class ChallengeTests(unittest.TestCase):
    def setUp(self):
        self.t=0
        self.book=ChallengeBook(clock=lambda:self.t,ttl=30,window=60,limit=2,cooldown=5,capacity=2)
    def test_identity_guild_ack_and_one_time(self):
        ch=self.book.issue(1,2)
        for g,u in ((1,3),(2,2)):
            with self.assertRaises(ValueError):self.book.consume(g,u,ch.nonce,ch.code,True)
        self.assertTrue(self.book.consume(1,2,ch.nonce,ch.code.lower(),True))
        with self.assertRaises(ValueError):self.book.consume(1,2,ch.nonce,ch.code,True)
    def test_wrong_code_consumes_and_rate_limit(self):
        ch=self.book.issue(1,2)
        with self.assertRaises(ValueError):self.book.consume(1,2,ch.nonce,'!!!!!!',True)
        with self.assertRaises(ValueError):self.book.consume(1,2,ch.nonce,ch.code,True)
        with self.assertRaises(ValueError):self.book.issue(1,2)
        self.t=5;ch=self.book.issue(1,2)
        with self.assertRaises(ValueError):self.book.consume(1,2,ch.nonce,ch.code,False)
        self.t=10
        with self.assertRaises(ValueError):self.book.issue(1,2)
        self.t=61;self.book.issue(1,2)
    def test_reissue_invalidates_old_modal_and_expiry(self):
        old=self.book.issue(1,2);self.t=5;new=self.book.issue(1,2)
        with self.assertRaises(ValueError):self.book.consume(1,2,old.nonce,old.code,True)
        self.t=35
        with self.assertRaises(ValueError):self.book.consume(1,2,new.nonce,new.code,True)
    def test_capacity_fails_closed(self):
        self.book.issue(1,2);self.book.issue(1,3)
        with self.assertRaises(ValueError):self.book.issue(1,4)
        self.t=61;self.book.issue(1,4)

class VerificationUITests(unittest.IsolatedAsyncioTestCase):
    def interaction(self,uid=2,gid=1,channel=7,pending=False):
        r=SimpleNamespace(send_modal=AsyncMock(),send_message=AsyncMock(),defer=AsyncMock())
        r.is_done=lambda:bool(r.defer.await_count or r.send_message.await_count)
        return SimpleNamespace(guild=SimpleNamespace(id=gid),channel_id=channel,
            user=SimpleNamespace(id=uid,bot=False,pending=pending,is_timed_out=lambda:False),
            response=r,followup=SimpleNamespace(send=AsyncMock()))
    async def test_disabled_foreign_pending_and_outside_entry(self):
        grant=AsyncMock(return_value='granted')
        ui=VerificationUI(1,{7},enabled=lambda:False,grant=grant)
        i=self.interaction();await ui.open(i);i.response.send_modal.assert_not_awaited()
        ui.enabled=lambda:True
        for i in (self.interaction(gid=9),self.interaction(channel=8),self.interaction(pending=True)):
            await ui.open(i);i.response.send_modal.assert_not_awaited()
        grant.assert_not_awaited()
    async def test_modal_grants_once_and_rejects_other_user(self):
        grant=AsyncMock(return_value='granted');ui=VerificationUI(1,{7},enabled=lambda:True,grant=grant)
        i=self.interaction();await ui.open(i)
        modal=i.response.send_modal.call_args.args[0]
        modal.answer._value=modal.challenge.code;modal.ack._value='ANO'
        other=self.interaction(uid=3);await modal.on_submit(other);grant.assert_not_awaited()
        submit=self.interaction();await modal.on_submit(submit);grant.assert_awaited_once_with(submit)
        again=self.interaction();await modal.on_submit(again);grant.assert_awaited_once()
    async def test_uncertain_grant_is_not_reported_as_success(self):
        grant=AsyncMock(return_value='uncertain');ui=VerificationUI(1,{7},enabled=lambda:True,grant=grant)
        i=self.interaction();await ui.open(i);modal=i.response.send_modal.call_args.args[0]
        modal.answer._value=modal.challenge.code;modal.ack._value='ANO'
        submit=self.interaction();await modal.on_submit(submit)
        self.assertIn('není ověřen',submit.followup.send.call_args.args[0])
        await modal.on_submit(self.interaction());grant.assert_awaited_once()

    async def test_success_includes_direct_community_links(self):
        grant=AsyncMock(return_value='granted')
        ui=VerificationUI(1,{7},enabled=lambda:True,grant=grant,destinations={'directory':8,'general':9})
        i=self.interaction();await ui.open(i);modal=i.response.send_modal.call_args.args[0]
        modal.answer._value=modal.challenge.code;modal.ack._value='ANO'
        submit=self.interaction();await modal.on_submit(submit)
        view=submit.followup.send.call_args.kwargs['view']
        self.assertEqual([x.url for x in view.children],['https://discord.com/channels/1/8','https://discord.com/channels/1/9'])
        self.assertTrue(submit.followup.send.call_args.kwargs['ephemeral'])
