"""Owner-approved migration of missing entry panels into mapped channels."""
import asyncio,logging
import discord
from design import footer,footer_matches,legacy_footer

LOG=logging.getLogger('polygon.panels')
NONE=discord.AllowedMentions.none()

class EntryPanels:
    CHANNEL_MAP={'ideas':'suggestions','knowledge':'archive'}
    def __init__(self,bot,state,channels,views,embeds,seeds,brands=None,legacy_embeds=None):
        self.bot,self.state,self.channels,self.views,self.embeds,self.seeds=bot,state,channels,views,embeds,seeds
        self.brands=brands or {};self.legacy_embeds=legacy_embeds or (lambda key:[])
    def target(self,g,key):
        cid=self.state.get('panel') if key=='desk' else self.channels.get(self.CHANNEL_MAP.get(key,key))
        ch=g.get_channel(cid)
        typ=discord.ForumChannel if key in self.seeds else discord.TextChannel
        return ch if isinstance(ch,typ) and ch.guild.id==g.id else None
    async def verify(self,g,key,mid):
        ch=self.target(g,key)
        if ch is None:return 'channel-unavailable'
        if key in self.seeds:
            thread=await self.bot.fetch_channel(mid)
            if not isinstance(thread,discord.Thread) or thread.guild.id!=g.id or thread.parent_id!=ch.id or thread.owner_id!=self.bot.user.id:return 'unmanaged-thread'
            if thread.archived or thread.locked:return 'archived-or-locked'
            m=await thread.fetch_message(thread.id)
            if m.content not in (self.seeds[key],self.seeds[key].replace('CYLAB','Polygon')):return 'unmanaged-message'
        else:
            m=await ch.fetch_message(mid)
            if m.content:return 'unmanaged-message'
        if m.author.id!=self.bot.user.id or m.webhook_id is not None or len(m.embeds)!=1 or not footer_matches(m.embeds[0].footer.text,'ENTRY / '+key.upper()):return 'unmanaged-message'
        if any(not getattr(row,'children',None) for row in m.components):return 'custom-components-preserved'
        ids=[getattr(c,'custom_id',None) for row in m.components for c in row.children]
        expected={c.custom_id for c in self.views[key]().children if getattr(c,'custom_id',None)}
        return 'already-current' if len(ids)==len(set(ids)) and set(ids)==expected else 'custom-components-preserved'
    async def refresh_known_legacy(self,g,key):
        """Explicit upgrade of only the exact prior generated entry message.
        Preserve custom copy, attachments, components and unmapped messages.
        """
        mid=self.state.get('entry_'+key)
        if not mid:return None
        if await self.verify(g,key,mid)!='already-current':return 'custom-components-preserved'
        ch=self.target(g,key)
        if key in self.seeds:
            thread=await self.bot.fetch_channel(mid)
            m=await thread.fetch_message(thread.id)
        else:m=await ch.fetch_message(mid)
        new=self.embeds[key]().set_footer(text=footer('ENTRY / '+key.upper()))
        # Only exact known previous copy, no custom media or content.
        def comparable(d):
            return {k:v for k,v in d.items() if k not in ('type','flags')}
        actual=comparable(m.embeds[0].to_dict())
        variant=self.brands.get(key)
        current_variant_ok=False
        if m.attachments:
            from design import brand_asset_spec
            if len(m.attachments)!=1:
                return 'custom-components-preserved'
            attachment=m.attachments[0]
            # Accept only exact byte-verified target brand asset or prior managed symbol thumbnail.
            candidates=[variant] if variant else []
            if 'symbol' not in candidates:candidates.append('symbol')
            matched_slot=None
            matched_target=False
            for cand in candidates:
                path,fname=brand_asset_spec(cand)
                if not path or attachment.filename!=fname or attachment.size!=path.stat().st_size:
                    continue
                slot='image' if cand.startswith('banner:') else 'thumbnail'
                media=actual.get(slot,{})
                if media.get('url')!=attachment.url:
                    continue
                if await asyncio.wait_for(attachment.read(),timeout=8)==path.read_bytes():
                    matched_slot=slot;matched_target=(cand==variant);break
            if not matched_slot:
                return 'custom-components-preserved'
            actual.pop(matched_slot,None)
            current_variant_ok=matched_target
        else:
            current_variant_ok=not variant
        seed_current_ok=(key not in self.seeds) or (m.content==self.seeds[key])
        if actual==comparable(new.to_dict()) and current_variant_ok and seed_current_ok:return 'already-current'
        known=[x.copy().set_footer(text=stamp('ENTRY / '+key.upper())) for x in [new,*self.legacy_embeds(key)] for stamp in (footer,legacy_footer)]
        if not any(actual==comparable(old.to_dict()) for old in known):
            return 'custom-components-preserved'
        attachments=[]
        if variant:
            from design import brand_attachment
            file,url=brand_attachment(variant)
            if file and url:
                if variant.startswith('banner:'):new.set_image(url=url)
                else:new.set_thumbnail(url=url)
                attachments.append(file)
        kwargs={'embed':new,'view':self.views[key](),'attachments':attachments,'allowed_mentions':NONE}
        if key in self.seeds:kwargs['content']=self.seeds[key]
        try:await m.edit(**kwargs)
        finally:
            for f in attachments:f.close()
        return 'updated' if await self.verify(g,key,mid)=='already-current' else 'unavailable'
    async def existing(self,g,key):
        mid=self.state.get('entry_'+key)
        if mid:
            try:return await asyncio.wait_for(self.verify(g,key,mid),timeout=15)
            except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError):return 'unavailable'
        if self.state.get('entry_pending_'+key):return 'entry-pending'
        return None
    async def publish(self,g,key):
        status=await self.existing(g,key)
        if status is not None:return status
        ch=self.target(g,key)
        if ch is None:return 'channel-unavailable'
        if key in self.seeds and getattr(ch.flags,'require_tag',False):return 'entry-tag-required'
        view=self.views[key]()
        e=self.embeds[key]().set_footer(text=footer('ENTRY / '+key.upper()))
        kw={'embed':e,'view':view,'allowed_mentions':NONE}
        bfile=None
        variant=self.brands.get(key)
        if variant:
            from design import brand_attachment
            bfile,burl=brand_attachment(variant)
            if bfile and burl:
                if variant.startswith('banner:'):e.set_image(url=burl)
                else:e.set_thumbnail(url=burl)
                kw['file']=bfile
        # Never resend an uncertain remote creation after a crash.
        self.state.put('entry_pending_'+key,ch.id)
        try:
            if key in self.seeds:
                result=await asyncio.wait_for(ch.create_thread(name=e.title,content=self.seeds[key],**kw),timeout=25)
                mid=result.thread.id
            else:
                result=await asyncio.wait_for(ch.send(**kw),timeout=25)
                mid=result.id
            self.state.put('entry_'+key,mid)
            status=await self.existing(g,key)
            return 'created' if status=='already-current' else status
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,OSError,AttributeError) as exc:
            LOG.warning('Entry panel %s requires verification: %s',key,type(exc).__name__)
            return 'entry-pending'
        finally:
            if bfile is not None:bfile.close()
    async def attach(self,g,key,mid):
        if self.state.get('entry_'+key) or not self.state.get('entry_pending_'+key):raise ValueError('Panel nemá rozpracovanou inicializaci.')
        if await asyncio.wait_for(self.verify(g,key,mid),timeout=15)!='already-current':raise ValueError('Identita zprávy nesouhlasí.')
        self.state.put('entry_'+key,mid)
        return 'already-current'
