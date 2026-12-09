"""Positive-only delivery reconciliation; no history scan or resend.

Supports versioned CYLAB/POLYGON editorial renders and historical service labels
so previously published messages remain verifiable after presentation upgrades.
"""
from experience import EDITORIAL

# Historical service names used in earlier receipt footers before CYLAB branding unification.
LEGACY_LABELS = {
    'news': ('Bulletin',),
    'brief': ('Polygon Brief', 'Brief'),
    'security': ('Security Radar',),
    'journal': ('Lab Journal',),
    'events': ('Polygon Events',),
    'labaccess': ('Open Lab',),
}


def receipt_footer(article):
    return f'CYLAB / {EDITORIAL[article["service"]][0]} / článek #{article["id"]} / revize {article["revision"]}'


def valid_receipt_footers(article):
    """Exact accepted receipt footers for the given article and revision."""
    service = article['service']
    labels = {EDITORIAL[service][0], *LEGACY_LABELS.get(service, ())}
    valid = set()
    for label in labels:
        valid.add(f'CYLAB / {label} / článek #{article["id"]} / revize {article["revision"]}')
        if article['revision'] == 1:
            # Historical deliveries used a unique article ID without a revision marker.
            valid.add(f'CYLAB / {label} / článek #{article["id"]}')
    valid |= {v.replace('CYLAB', 'POLYGON', 1) for v in valid}
    return valid


def _norm_author(name):
    return (name or '').replace('POLYGON', 'CYLAB').replace('Polygon', 'CYLAB')


def matches(message, article, expected, bot_id, guild_id, channel_id, message_id, webhook_id=None):
    if (
        message.id != message_id
        or message.channel.id != channel_id
        or not message.guild
        or message.guild.id != guild_id
        or message.author.id != (webhook_id if webhook_id is not None else bot_id)
        or message.webhook_id != webhook_id
        or message.content
        or message.attachments
        or message.components
        or len(message.embeds) != 1
        or message.created_at.timestamp() < article['created']
    ):
        return False
    actual = message.embeds[0]
    if actual.footer.text not in valid_receipt_footers(article):
        return False

    def fields(e):
        return [(f.name, f.value, f.inline) for f in e.fields]

    return (
        actual.title,
        actual.description,
        actual.color,
        _norm_author(actual.author.name),
        fields(actual),
    ) == (
        expected.title,
        expected.description,
        expected.color,
        _norm_author(expected.author.name),
        fields(expected),
    )


def matches_any(message, article, candidates, bot_id, guild_id, channel_id, message_id, webhook_id=None):
    """Check whether a remote message positively matches any supported render version."""
    return any(
        matches(message, article, expected, bot_id, guild_id, channel_id, message_id, webhook_id=webhook_id)
        for expected in candidates
    )
