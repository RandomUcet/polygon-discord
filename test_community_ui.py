"""Real discord.py UI callbacks against a simulated Discord guild (no network)."""
import unittest
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from community_ui import register

class TestMember(SimpleNamespace):
    @property
    def _roles(self):return [r.id for r in self.roles]

class CommunityUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.bot=SimpleNamespace(tree=self.tree,user=SimpleNamespace(id=900))
        self.guild_id=123
        self.gobj=discord.Object(id=self.guild_id)
        self.default=self.role(123,0)
        self.target=self.role(101,2)
        self.other=self.role(102,3)
        self.top=self.role(901,9,discord.Permissions(manage_roles=True).value)
        self.role_map={'Linux':101,'Networking':102,'Moderator':103,'Community':104}
        self.member=self.make_member(10,[self.default,self.other])
        self.me=self.make_member(900,[self.default,self.top],bot=True)
        async def change_add(role,**kwargs):self.member.roles.append(role)
        async def change_remove(role,**kwargs):self.member.roles=[r for r in self.member.roles if r.id!=role.id]
        self.member.add_roles.side_effect=change_add;self.member.remove_roles.side_effect=change_remove
        self.guild=SimpleNamespace(id=self.guild_id,
            fetch_member=AsyncMock(side_effect=lambda uid:self.me if uid==900 else self.member),
            fetch_roles=AsyncMock(return_value=[self.default,self.target,self.other,self.top]),
            fetch_channels=AsyncMock(return_value=[]))
        self.channels={}
        for cid in (200,201):
            c=MagicMock(spec=discord.TextChannel);c.id=cid;c.guild=self.guild;c.mention=f'<#{cid}>'
            c.permissions_for.return_value=discord.Permissions(view_channel=True);self.channels[cid]=c
        self.guild.get_channel=lambda cid:self.channels.get(cid)
        self.nav=AsyncMock()
        self.verified=True
        self.denied_members=set()
        async def respond(i,text):await i.response.send_message(text,ephemeral=True)
        self.view=register(self.bot,self.gobj,self.role_map,{'rules':200,'general':201},
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,
            lambda i:i.guild.id==self.guild_id,self.nav,member_verified=lambda g,m:self.verified and id(m) not in self.denied_members)

    async def asyncTearDown(self):
        await self.client.close()

    def role(self,rid,position,bits=0,managed=False):
        return SimpleNamespace(id=rid,position=position,permissions=discord.Permissions(bits),managed=managed)

    def make_member(self,uid,roles,bot=False,pending=False,timed=False):
        return TestMember(id=uid,roles=roles,bot=bot,pending=pending,
            is_timed_out=lambda:timed,add_roles=AsyncMock(),remove_roles=AsyncMock())

    def interaction(self,user=None,guild=None):
        return SimpleNamespace(guild=guild or self.guild,user=user or self.member,
            response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),defer=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()))

    async def command(self,name,i):
        await self.tree.get_command(name,guild=self.gobj).callback(i)

    def controls(self,v):
        return [x for x in v.walk_children() if isinstance(x,(discord.ui.Button,discord.ui.Select))]
    def payload(self,kwargs):
        self.assertNotIn('embed',kwargs)
        return str(kwargs['view'].to_components())
    async def confirm_view(self,i,category='engineering',key='Linux'):
        await self.command('role',i)
        v=i.response.send_message.call_args.kwargs['view']
        selector=self.controls(v)[0]
        selector._values=[category]
        await selector.callback(i)
        v=i.response.edit_message.call_args.kwargs['view']
        selector=self.controls(v)[0]
        selector._values=[key]
        await selector.callback(i)
        return i.response.edit_message.call_args.kwargs['view']

    async def test_persistent_welcome_and_guide(self):
        self.assertTrue(self.view().is_persistent())
        i=self.interaction()
        await self.command('zacni',i)
        args=i.response.send_message.call_args.kwargs
        self.assertTrue(args['ephemeral'])
        self.assertIsInstance(args['view'],discord.ui.LayoutView)
        self.assertIn('Zorientuj se',str(args['view'].to_components()))
        self.assertIn('<#200>',str(args['view'].to_components()))

    async def test_profile_only_voluntary_roles(self):
        i=self.interaction(user=self.make_member(10,[self.default,self.other,self.role(103,8),self.role(104,1)]))
        await self.command('profil',i)
        args=i.response.send_message.call_args.kwargs
        self.assertTrue(args['ephemeral'])
        data=self.payload(args)
        self.assertIn('Počítačové sítě',data)
        self.assertNotIn('Moderator',data)
        self.assertNotIn('Community',data)

    async def test_pending_timed_out_and_wrong_guild(self):
        for i in [self.interaction(user=self.make_member(10,[],pending=True)),
                  self.interaction(user=self.make_member(10,[],timed=True)),
                  self.interaction(guild=SimpleNamespace(id=999))]:
            await self.command('role',i)
            self.assertNotIn('view',i.response.send_message.call_args.kwargs)
        self.guild.fetch_roles.assert_not_awaited()

    async def test_only_mapped_categories_and_roles(self):
        i=self.interaction()
        await self.command('role',i)
        v=i.response.send_message.call_args.kwargs['view']
        self.assertEqual({o.value for o in self.controls(v)[0].options},{'security','engineering'})
        self.controls(v)[0]._values=['engineering']
        await self.controls(v)[0].callback(i)
        v=i.response.edit_message.call_args.kwargs['view']
        self.assertEqual([o.value for o in self.controls(v)[0].options],['Linux'])

    async def test_successful_add_preserves_other_roles(self):
        i=self.interaction()
        view=await self.confirm_view(i)
        self.member.add_roles.assert_not_awaited()
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_awaited_once_with(self.target,reason='CYLAB: dobrovolná profilová role',atomic=True)
        self.assertEqual({r.id for r in self.member.roles},{123,101,102})
        self.assertIn('Role byla přidána',self.payload(i.followup.send.call_args.kwargs))
        self.assertEqual(self.guild.fetch_member.await_count,3)

    async def test_successful_remove_only_selected(self):
        self.member.roles.append(self.target)
        i=self.interaction()
        view=await self.confirm_view(i)
        await self.controls(view)[0].callback(i)
        self.member.remove_roles.assert_awaited_once_with(self.target,reason='CYLAB: odebrání dobrovolné profilové role',atomic=True)
        self.assertEqual({r.id for r in self.member.roles},{123,102})

    async def test_permission_drift_after_selection(self):
        i=self.interaction()
        view=await self.confirm_view(i)
        self.target.permissions=discord.Permissions(administrator=True)
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_not_awaited()
        self.assertIn('není čistě profilová',self.payload(i.followup.send.call_args.kwargs))

    async def test_channel_deny_blocks_even_removal(self):
        self.member.roles.append(self.target)
        i=self.interaction()
        view=await self.confirm_view(i)
        subject=discord.Object(id=101)
        ow=discord.PermissionOverwrite(view_channel=False)
        self.guild.fetch_channels.return_value=[SimpleNamespace(id=200,guild=self.guild,overwrites={},_overwrites=[SimpleNamespace(id=101,allow=0,deny=ow.pair()[1].value,is_role=lambda:True)])]
        await self.controls(view)[0].callback(i)
        self.member.remove_roles.assert_not_awaited()
        self.assertIn('kanálová oprávnění',self.payload(i.followup.send.call_args.kwargs))

    async def test_missing_raw_channel_acl_blocks_write(self):
        i=self.interaction();view=await self.confirm_view(i)
        self.guild.fetch_channels.return_value=[SimpleNamespace(id=200,guild=self.guild,overwrites={})]
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_not_awaited()
        self.assertIn('nelze ověřit',self.payload(i.followup.send.call_args.kwargs))
    async def test_unknown_raw_bot_role_blocks_write(self):
        i=self.interaction();view=await self.confirm_view(i)
        self.me.roles.append(self.role(999,20))
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_not_awaited()
    async def test_lost_write_response_uses_readback_without_retry(self):
        i=self.interaction();view=await self.confirm_view(i)
        async def change_then_timeout(role,**kwargs):
            self.member.roles.append(role)
            raise asyncio.TimeoutError()
        self.member.add_roles.side_effect=change_then_timeout
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_awaited_once()
        self.assertIn('Role byla přidána',self.payload(i.followup.send.call_args.kwargs))
    async def test_wrong_readback_member_not_success(self):
        i=self.interaction();view=await self.confirm_view(i)
        wrong=self.make_member(11,[self.default,self.target])
        self.guild.fetch_member.side_effect=[self.member,self.me,wrong]
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_awaited_once()
        self.assertIn('nepotvrdil',self.payload(i.followup.send.call_args.kwargs))
    async def test_confirm_bound_to_original_user(self):
        i=self.interaction()
        view=await self.confirm_view(i)
        other=self.interaction(user=self.make_member(11,[]))
        await self.controls(view)[0].callback(other)
        self.guild.fetch_roles.assert_not_awaited()
        self.member.add_roles.assert_not_awaited()

    async def test_verification_gate_blocks_profile_and_roles_but_not_guide(self):
        self.verified=False
        for cmd in ('role','profil'):
            i=self.interaction();await self.command(cmd,i)
            self.assertNotIn('view',i.response.send_message.call_args.kwargs)
        i=self.interaction();await self.command('zacni',i)
        view=i.response.send_message.call_args.kwargs['view']
        self.assertIn('Ověření přístupu',str(view.to_components()))
        self.assertNotIn('Otevřít CYLAB',str(view.to_components()))
        self.assertNotIn('**/role**',str(view.to_components()))
    async def test_verification_revoked_after_role_preview(self):
        i=self.interaction();view=await self.confirm_view(i)
        self.verified=False
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_not_awaited()

    async def test_fresh_member_verification_loss_blocks_write(self):
        i=self.interaction();view=await self.confirm_view(i)
        fresh=self.make_member(10,[self.default,self.other])
        self.denied_members.add(id(fresh))
        self.guild.fetch_member.side_effect=lambda uid:self.me if uid==900 else fresh
        await self.controls(view)[0].callback(i)
        fresh.add_roles.assert_not_awaited()
        self.assertIn('není nyní dostupný',self.payload(i.followup.send.call_args.kwargs))

    async def test_pending_at_fresh_fetch(self):
        i=self.interaction(user=self.make_member(10,[self.default,self.other]))
        view=await self.confirm_view(i)
        self.member.pending=True
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_not_awaited()
        self.assertIn('není nyní dostupný',self.payload(i.followup.send.call_args.kwargs))

    async def test_repeat_confirmation_no_duplicate_change(self):
        i=self.interaction()
        view=await self.confirm_view(i)
        await self.controls(view)[0].callback(i)
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_awaited_once()

    async def test_idempotent_when_role_changed_elsewhere(self):
        i=self.interaction()
        view=await self.confirm_view(i)
        self.member.roles.append(self.target)
        await self.controls(view)[0].callback(i)
        self.member.add_roles.assert_not_awaited()
        self.assertIn('už je nastavena',self.payload(i.followup.send.call_args.kwargs))

    async def test_unavailable_category_rejected(self):
        i=self.interaction()
        await self.command('role',i)
        v=i.response.send_message.call_args.kwargs['view']
        self.controls(v)[0]._values=['notifications']
        await self.controls(v)[0].callback(i)
        i.response.edit_message.assert_not_awaited()
        self.guild.fetch_roles.assert_not_awaited()

    async def test_guide_hides_inaccessible_channels_and_uses_real_command_id(self):
        self.channels[200].permissions_for.return_value=discord.Permissions.none()
        self.bot.command_ids={'role':100000000000000001}
        i=self.interaction();await self.command('zacni',i)
        card=str(i.response.send_message.call_args.kwargs['view'].to_components())
        self.assertNotIn('<#200>',card);self.assertIn('<#201>',card)
        self.assertIn('</role:100000000000000001>',card)
    async def test_welcome_navigator_private_entry_and_pending_denial(self):
        button=next(b for b in self.view().children if b.custom_id=='polygon:community:navigator:v1')
        i=self.interaction();await button.callback(i);self.nav.assert_awaited_once_with(i)
        j=self.interaction(user=self.make_member(10,[],pending=True));await button.callback(j)
        self.nav.assert_awaited_once()
    async def test_guide_refresh_rechecks_gate_and_owner(self):
        i=self.interaction();await self.command('zacni',i)
        v=i.response.send_message.call_args.kwargs['view']
        refresh=next(x for x in v.walk_children() if isinstance(x,discord.ui.Button) and x.label=='Obnovit')
        j=self.interaction(user=self.make_member(11,[]));await refresh.callback(j)
        j.response.edit_message.assert_not_awaited()
        self.verified=False
        k=self.interaction();await refresh.callback(k)
        self.assertNotIn('Otevřít CYLAB',str(k.response.edit_message.call_args.kwargs['view'].to_components()))
    async def test_no_duplicate_expanded_role_catalog(self):
        i=self.interaction();await self.command('role',i)
        self.assertEqual(len(self.controls(i.response.send_message.call_args.kwargs['view'])),1)
    async def test_role_picker_back_and_cancel(self):
        i=self.interaction()
        await self.command('role',i)
        v=i.response.send_message.call_args.kwargs['view'];self.controls(v)[0]._values=['engineering']
        await self.controls(v)[0].callback(i)
        v=i.response.edit_message.call_args.kwargs['view']
        await self.controls(v)[1].callback(i)
        self.assertIn('Přizpůsob si CYLAB',self.payload(i.response.edit_message.call_args.kwargs))
        v=await self.confirm_view(i);await self.controls(v)[1].callback(i)
        self.assertIn('Přizpůsob si CYLAB',self.payload(i.response.edit_message.call_args.kwargs))
        self.member.add_roles.assert_not_awaited()
    async def test_role_success_returns_to_selection(self):
        i=self.interaction();v=await self.confirm_view(i)
        await self.controls(v)[0].callback(i)
        follow=i.followup.send.call_args.kwargs['view']
        await self.controls(follow)[0].callback(i)
        self.assertIn('Přizpůsob si CYLAB',self.payload(i.response.edit_message.call_args.kwargs))
    async def test_other_member_back_denied(self):
        i=self.interaction();await self.command('role',i)
        v=i.response.send_message.call_args.kwargs['view'];self.controls(v)[0]._values=['engineering'];await self.controls(v)[0].callback(i)
        v=i.response.edit_message.call_args.kwargs['view'];j=self.interaction(user=self.make_member(11,[]))
        await self.controls(v)[1].callback(j);j.response.edit_message.assert_not_awaited()
