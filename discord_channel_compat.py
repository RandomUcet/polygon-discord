"""Temporary, narrowly scoped discord.py 2.7.1 REST inventory compatibility.

Type 20 is observed but undocumented for bot operations. Preserve a standalone
ACL-empty object as read-only inventory, never as an ordinary Discord channel.
No unknown type is skipped. Do not infer missing ACL evidence. The upstream
fallback proposal Rapptz/discord.py#10553 is not a released dependency.
"""
from dataclasses import dataclass
import discord
from discord import guild as guild_module
from core import snowflake

SUPPORTED_VERSION='2.7.1'
_ORIGINAL_FETCH=discord.Guild.fetch_channels

@dataclass(frozen=True)
class ServerHubInventory:
    id:int
    guild:discord.Guild
    name:str
    category_id:None=None
    type:int=20
    _overwrites:tuple=()
    @property
    def overwrites(self):
        # The decoder requires an explicitly present empty ACL.
        return {}
    def permissions_for(self,member,/,**kwargs):
        return discord.Permissions.none()

def invalid():
    return discord.InvalidData('Unsupported or inconsistent guild channel inventory.')

async def fetch_channels_compat(guild):
    """One read, same native factory for supported types, strict opaque type 20."""
    data=await guild._state.http.get_all_guild_channels(guild.id)
    if not isinstance(data,list):raise invalid()
    result=[];seen=set()
    for row in data:
        if not isinstance(row,dict) or type(row.get('type')) is not int:
            raise invalid()
        try:
            cid=snowflake(row['id'])
            if cid<=0 or cid==guild.id or cid in seen:raise ValueError()
            if 'guild_id' in row and snowflake(row['guild_id'])!=guild.id:raise ValueError()
        except (ValueError,TypeError,KeyError):
            raise invalid() from None
        seen.add(cid)
        if row['type']==20:
            # Unknown effective permission/parent semantics are not supported.
            # Do not silently drop nonempty or missing overwrites.
            if row.get('parent_id') is not None or not isinstance(row.get('permission_overwrites'),list) or row['permission_overwrites'] or not isinstance(row.get('name'),str):
                raise invalid()
            channel=ServerHubInventory(cid,guild,row['name'])
        else:
            factory,_=guild_module._guild_channel_factory(row['type'])
            if factory is None:raise invalid()
            channel=factory(guild=guild,state=guild._state,data=row)
        result.append(channel)
    return result

def install_channel_compat():
    """Only override the reviewed 2.7.1 REST method, not gateway factories.

    Other versions keep their native implementation and existing failure modes.
    Repeated calls are harmless; an unrelated replacement is not overwritten.
    """
    if discord.__version__!=SUPPORTED_VERSION:return False
    current=discord.Guild.fetch_channels
    if current is fetch_channels_compat:return True
    if current is not _ORIGINAL_FETCH:raise RuntimeError('Unexpected Discord channel inventory adapter.')
    discord.Guild.fetch_channels=fetch_channels_compat
    return True
