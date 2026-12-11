"""Canonical public Opportunities channel; cached navigation is advisory only."""
import discord


def opportunities_key(channels):
    # Presence, not truthiness: a broken mapped forum must never fall back.
    return 'opportunities' if 'opportunities' in channels else 'events'


def matches_opportunities_channel(channel, guild_id, channels):
    key = opportunities_key(channels)
    cid = channels.get(key)
    expected = discord.ForumChannel if key == 'opportunities' else discord.TextChannel
    return (type(cid) is int and cid > 0 and isinstance(channel, expected)
            and channel.id == cid and channel.guild.id == guild_id)


def opportunities_visible(guild, member, channels, visible):
    """Use a caller's filtered cached channels; actual catalogue access is fresh."""
    try:
        channel = visible.get(opportunities_key(channels))
        if not matches_opportunities_channel(channel, guild.id, channels):
            return False
        perms = channel.permissions_for(member)
        return bool(perms.view_channel and perms.read_message_history)
    except (AttributeError, TypeError, ValueError, KeyError):
        return False
