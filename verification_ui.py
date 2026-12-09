"""CYLAB verification interaction transport; a code is anti-spam friction, not identity proof."""
import asyncio,logging
import discord
from verification import ChallengeBook

LOG=logging.getLogger('cylab.verification')
NONE=discord.AllowedMentions.none()

class VerificationUI:
    def __init__(self,guild_id,entry_channel_ids,*,enabled,grant,book=None,destinations=None):
        self.guild_id=guild_id;self.entry_channel_ids=frozenset(entry_channel_ids)
        self.enabled=enabled;self.grant=grant;self.book=book or ChallengeBook()
        self.destinations=dict(destinations or {})
    def eligible(self,i):
        return (i.guild is not None and i.guild.id==self.guild_id and i.channel_id in self.entry_channel_ids
                and not i.user.bot and not i.user.pending and not i.user.is_timed_out())
    async def reply(self,i,text):
        if i.response.is_done():await i.followup.send(text,ephemeral=True,allowed_mentions=NONE)
        else:await i.response.send_message(text,ephemeral=True,allowed_mentions=NONE)
    async def complete(self,i):
        links=discord.ui.View(timeout=180)
        for key,label in (('directory','Rozcestník CYLAB'),('general','Komunita')):
            cid=self.destinations.get(key)
            if cid:
                links.add_item(discord.ui.Button(label=label,url=f'https://discord.com/channels/{self.guild_id}/{cid}'))
        text='**Ověření dokončeno. Vítej v CYLAB!**\nKomunitní kanály jsou nyní dostupné. Zájmy a odběry si nastav přes `/role`.'
        if links.children:await i.followup.send(text,view=links,ephemeral=True,allowed_mentions=NONE)
        else:await self.reply(i,text)
    async def open(self,i):
        if not self.eligible(i) or not self.enabled():
            return await self.reply(i,'Ověření není nyní dostupné. Dokonči pravidla Discordu nebo kontaktuj podporu.')
        try:challenge=self.book.issue(self.guild_id,i.user.id)
        except ValueError as exc:return await self.reply(i,str(exc))
        modal=VerificationModal(self,i.user.id,challenge)
        await i.response.send_modal(modal)
    def view(self):
        service=self
        class Entry(discord.ui.View):
            def __init__(self):super().__init__(timeout=None)
            @discord.ui.button(label='Zahájit ověření',style=discord.ButtonStyle.primary,custom_id='cylab:verification:start:v1')
            async def begin(self,i,button):await service.open(i)
        return Entry()

class VerificationModal(discord.ui.Modal):
    def __init__(self,service,uid,challenge):
        super().__init__(title='CYLAB | Ověření přístupu',timeout=180)
        self.service,self.uid,self.challenge=service,uid,challenge
        self.answer=discord.ui.TextInput(label='Zadej kód '+challenge.code,min_length=6,max_length=6,required=True)
        self.ack=discord.ui.TextInput(label='Souhlasíš s pravidly? Napiš ANO',min_length=3,max_length=3,required=True)
        self.add_item(self.answer);self.add_item(self.ack)
    async def on_submit(self,i):
        s=self.service
        if i.user.id!=self.uid or not s.eligible(i) or not s.enabled():
            return await s.reply(i,'Tento formulář není dostupný.')
        try:s.book.consume(s.guild_id,self.uid,self.challenge.nonce,str(self.answer),str(self.ack).strip().upper()=='ANO')
        except ValueError as exc:return await s.reply(i,str(exc))
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            # Adapter must re-read membership, gate policy, native onboarding
            # and target role; perform only idempotent grant and verify readback.
            result=await asyncio.wait_for(s.grant(i),timeout=150)
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError,AttributeError,KeyError):
            LOG.warning('Verification grant not verified')
            return await s.reply(i,'Přístup se nepodařilo ověřit. Zkontroluj své role nebo kontaktuj podporu.')
        if result not in ('granted','already_verified'):
            return await s.reply(i,'Přístup zatím není ověřen. Kontaktuj podporu.')
        await s.complete(i)
