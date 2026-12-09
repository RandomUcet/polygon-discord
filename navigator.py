"""Shared discovery model. Navigation is advisory, never an authorization grant."""
from dataclasses import dataclass
from core import MODERATION_STAFF,PUBLISH
from design import GOLD,TEAL,BLUE,VIOLET

@dataclass(frozen=True)
class Section:
    label:str
    description:str
    color:int
    icon:str

SECTIONS={
    'start':Section('Můj CYLAB','První kroky, profil a komunitní prostor.',GOLD,'🧭'),
    'learn':Section('Znalosti a výzvy','Uč se, sdílej zkušenosti a řeš praktické úlohy.',TEAL,'📚'),
    'lab':Section('Projekty a laboratoř','Spolupracuj, experimentuj a objevuj infrastrukturu.',BLUE,'🧪'),
    'community':Section('Komunita a akce','Návrhy, setkávání a dočasné hlasové místnosti.',VIOLET,'🌐'),
    'support':Section('Pomoc a bezpečnost','Soukromá pomoc, stav žádosti a vlastní moderátorské případy.',TEAL,'🛟'),
    'team':Section('Týmové služby','Pracovní nástroje dostupné podle tvých rolí.',GOLD,'⚙️'),
    'control':Section('Control Centre','Konfigurace, audit a stav provozu pro vlastníka.',BLUE,'🔑'),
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
    if visible&{'general','suggestions','events','opportunities','show','discussion','development'} or voice_active:result.add('community')
    team=set()
    if installed and mutations:
        if has(*MODERATION_STAFF):team.add('moderation')
        if has('Administrator','Education Team'):
            if 'archive' in visible:team.add('knowledge')
            if 'challenges' in visible:team.add('challenges')
        if has('Administrator','Events Team','Community Manager') and 'events' in visible:team.add('events')
        if has('Administrator','Moderator','Community Manager') and (visible&{'suggestions','general'}):team.add('ideas')
        editorial={k for k,v in PUBLISH.items() if k in writable and has(*v[2])}
        if editorial:team.add('editorial')
        if editorial&{'brief','security'}:team.add('observatory')
        if owner or has('Administrator'):team.add('control')
    if team-{'control'} or 'control' in team and not owner:result.add('team')
    if owner and 'control' in team:result.add('control')
    return result,team

def missing_permissions(permissions):
    return {name:tuple(k for k in keys if not getattr(permissions,k,False)) for name,keys in CAPABILITIES.items()}
