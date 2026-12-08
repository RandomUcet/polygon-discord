"""Owner-approved publication of actual challenge assignments in the mapped forum."""
import asyncio,logging
import discord
from core import snowflake
from challenge_catalog import PACK,pack_items

LOG=logging.getLogger('polygon.learning.forum')
NONE=discord.AllowedMentions.none()
BUTTON='polygon:learning:forum:open:v1'
TAGS={'beginner':'Beginner','intermediate':'Intermediate','advanced':'Advanced'}

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS challenge_forum(
      challenge INTEGER PRIMARY KEY REFERENCES challenges(id), forum TEXT NOT NULL,
      thread TEXT UNIQUE, state TEXT NOT NULL CHECK(state IN ('pending','published')))""")
    db.commit()

class ChallengeForum:
    def __init__(self,bot,store,forum_id,card,view):
        self.bot,self.store,self.forum_id,self.card,self.view=bot,store,forum_id,card,view
    def target(self,g):
        c=g.get_channel(self.forum_id)
        if not isinstance(c,discord.ForumChannel) or c.guild.id!=g.id:raise ValueError('Fórum výzev není dostupné.')
        return c
    def ids(self,cid=None,pack=PACK):
        if cid is not None:
            r=self.store.get(cid)
            if r['status']!='open':raise ValueError('Publikovat lze pouze otevřenou schválenou výzvu.')
            return [cid]
        pack_items(pack)
        return [r[0] for r in self.store.db.execute("""SELECT c.id FROM challenge_catalog k
            JOIN challenges c ON c.id=k.challenge WHERE k.pack=? AND c.status='open' ORDER BY c.id""",(pack,))]
    def row(self,cid):
        return self.store.db.execute('SELECT * FROM challenge_forum WHERE challenge=?',(cid,)).fetchone()
    def mapped(self,thread_id):
        r=self.store.db.execute("SELECT challenge FROM challenge_forum WHERE thread=? AND state='published'",(str(thread_id),)).fetchone()
        return r[0] if r else None
    def marker(self,cid):
        return f'CYLAB · Výzva #{cid} · Řešení odevzdávej neveřejně pomocí tlačítka.'
    def post_embed(self,r):
        return self.card(r,False)
    async def verify(self,g,cid,thread_id):
        r=self.store.get(cid)
        if r['status']!='open':raise ValueError('Výzva již není otevřená.')
        ch=self.target(g)
        thread=await asyncio.wait_for(self.bot.fetch_channel(snowflake(thread_id)),timeout=15)
        if not isinstance(thread,discord.Thread) or thread.guild.id!=g.id or thread.parent_id!=ch.id or thread.owner_id!=self.bot.user.id:raise ValueError('Identita příspěvku nesouhlasí.')
        m=await asyncio.wait_for(thread.fetch_message(thread.id),timeout=15)
        if m.author.id!=self.bot.user.id or m.webhook_id is not None or m.content not in (self.marker(cid),self.marker(cid).replace('CYLAB','POLYGON',1)) or len(m.embeds)!=1:raise ValueError('Příspěvek není spravovanou výzvou.')
        actual=m.embeds[0];expected=self.post_embed(r)
        if (actual.title,actual.description,[(f.name,f.value,f.inline) for f in actual.fields])!=(expected.title,expected.description,[(f.name,f.value,f.inline) for f in expected.fields]):
            raise ValueError('Obsah příspěvku neodpovídá schválenému zadání.')
        ids=[getattr(c,'custom_id',None) for row in m.components for c in row.children]
        if ids!=[BUTTON]:raise ValueError('Ovládání příspěvku nesouhlasí.')
        return thread
    def tag(self,ch,level):
        matches=[t for t in ch.available_tags if t.name.casefold()==TAGS[level].casefold()]
        if len(matches)==1 and not matches[0].moderated:return matches
        if getattr(ch.flags,'require_tag',False):raise ValueError('Fórum vyžaduje jednoznačný štítek obtížnosti.')
        return []
    async def publish(self,g,cid):
        r=self.store.get(cid)
        if r['status']!='open':return 'closed'
        ch=self.target(g)
        old=self.row(cid)
        if old:
            if old['forum']!=str(ch.id):return 'mismatch'
            if old['state']=='pending':return 'pending'
            try:
                thread=await self.verify(g,cid,old['thread'])
                return 'archived' if thread.archived or thread.locked else 'existing'
            except (discord.HTTPException,ValueError,asyncio.TimeoutError):return 'mismatch'
        tags=self.tag(ch,r['level'])
        with self.store.db:
            self.store.db.execute("INSERT INTO challenge_forum VALUES(?,?,NULL,'pending')",(cid,str(ch.id)))
        try:
            result=await asyncio.wait_for(ch.create_thread(
                name=f"#{cid} · {r['title']}"[:100],content=self.marker(cid),
                embed=self.post_embed(r),view=self.view(),applied_tags=tags,allowed_mentions=NONE),timeout=25)
            tid=result.thread.id
            await self.verify(g,cid,tid)
            with self.store.db:
                self.store.db.execute("UPDATE challenge_forum SET thread=?,state='published' WHERE challenge=? AND state='pending'",(str(tid),cid))
            return 'created'
        except (discord.HTTPException,ValueError,asyncio.TimeoutError,AttributeError) as exc:
            LOG.warning('Challenge forum publication uncertain for challenge %s: %s',cid,type(exc).__name__)
            return 'pending'
    async def attach(self,g,cid,tid):
        row=self.row(cid)
        if not row or row['state']!='pending' or row['forum']!=str(self.target(g).id):raise ValueError('Výzva nemá rozpracovanou publikaci.')
        thread=await self.verify(g,cid,tid)
        with self.store.db:
            self.store.db.execute("UPDATE challenge_forum SET thread=?,state='published' WHERE challenge=? AND state='pending'",(str(thread.id),cid))
        return thread
