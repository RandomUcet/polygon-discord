"""Shared discovery model. Navigation is advisory, never an authorization grant."""
from dataclasses import dataclass
from core import PUBLISH

@dataclass(frozen=True)
class Section:
    label:str
    description:str
    color:int
    icon:str

SECTIONS={
    'start':Section('Můj Polygon','První kroky, profil a komunitní prostor.',0xE6C57C,'🧭'),
    'learn':Section('Znalosti a výzvy','Uč se, sdílej zkušenosti a řeš praktické úlohy.',0x83B9AA,'📚'),
    'lab':Section('Projekty a laboratoř','Spolupracuj, experimentuj a objevuj infrastrukturu.',0x92B6DA,'🧪'),
    'community':Section('Komunita a akce','Návrhy, setkávání a dočasné hlasové místnosti.',0xC2AFE8,'🌐'),
    'support':Section('Pomoc a bezpečnost','Soukromá pomoc, stav žádosti a vlastní moderátorské případy.',0x83B9AA,'🛟'),
    'team':Section('Týmové služby','Pracovní nástroje dostupné podle tvých rolí.',0xE6C57C,'⚙️'),
}
BASE_PERMISSIONS=('manage_channels','view_channel','send_messages','read_message_history','embed_links','attach_files','connect','create_public_threads','create_private_threads','send_messages_in_threads')
CAPABILITIES={
    'Základní provoz':BASE_PERMISSIONS,
    'Dobrovolné role':('manage_roles',),
    'Moderátorské timeouty':('moderate_members',),
    'Dynamic Voice':('manage_channels','manage_roles','move_members','connect','view_channel'),
    'Redakční publikace':('view_channel','send_messages','embed_links','read_message_history'),
}

def capabilities(user_roles,owner,role_ids,visible,writable,installed,mutations,voice_active):
    def has(*names):
        return owner or bool(set(user_roles)&{role_ids[n] for n in names if n in role_ids})
    result={'start','support'}
    if visible&{'help','archive','challenges'}:result.add('learn')
    if visible&{'projects','development','journal','labaccess','cyris','cylab'}:result.add('lab')
    if visible&{'general','suggestions','events','opportunities'} or voice_active:result.add('community')
    team=set()
    if installed and mutations:
        if has('Administrator','Moderator'):team.add('moderation')
        if has('Administrator','Education Team'):
            if 'archive' in visible:team.add('knowledge')
            if 'challenges' in visible:team.add('challenges')
        if has('Administrator','Events Team','Community Manager') and 'events' in visible:team.add('events')
        if has('Administrator','Moderator','Community Manager') and 'suggestions' in visible:team.add('ideas')
        editorial={k for k,v in PUBLISH.items() if k in writable and has(*v[2])}
        if editorial:team.add('editorial')
        if editorial&{'brief','security'}:team.add('observatory')
        if owner or has('Administrator'):team.add('control')
    if team:result.add('team')
    return result,team

def missing_permissions(permissions):
    return {name:tuple(k for k in keys if not getattr(permissions,k,False)) for name,keys in CAPABILITIES.items()}
