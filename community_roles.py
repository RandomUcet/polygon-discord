"""Conservative self-role policy, independent of Discord transport."""
from dataclasses import dataclass

# Canonical 21-role compact self-role catalog for the physically reduced 39-role topology.
# Legacy pre-pruning self-roles remain in LEGACY_EXTRA_ALLOWED so existing members on
# unpruned guilds can still remove them cleanly without failing permission audits on pruned servers.
COMPACT_GROUPS={
 'affiliation':('Kdo jsem',('Student · SŠ','Student · VŠ','Educator','IT Professional','Enthusiast')),
 'security':('Bezpečnost a sítě',('Cybersecurity','Networking','Red Team','Blue Team','OSINT')),
 'engineering':('Systémy, vývoj a AI',('Linux','Software Development','DevOps & Cloud','Homelab','Hardware','Artificial Intelligence')),
 'notifications':('Oznámení',('Notify · Announcements','Notify · Security Alerts','Notify · Tech News','Notify · CTF & Challenges','Notify · Community Events')),
}
COMPACT_ALLOWED=frozenset(name for _,names in COMPACT_GROUPS.values() for name in names)
LEGACY_GROUPS={
 'affiliation':('Kdo jsem',('Student · SŠ','Student · VŠ','Educator','IT Professional','Researcher','Career Starter','Enthusiast')),
 'security':('Bezpečnost a sítě',('Cybersecurity','Networking','OSINT','DFIR','Red Team','Blue Team','Threat Intelligence','GRC & Compliance','Cryptography','Digital Privacy')),
 'engineering':('Systémy a vývoj',('Linux','Software Development','DevOps & Cloud','Virtualization','Homelab','Hardware','UI/UX Design','Web Development','Game Development','Data Engineering','System Administration','Telecommunications')),
 'science':('Data, věda a společnost',('Artificial Intelligence','Machine Learning','Robotics','Electronics & IoT','Data Science','Technology Law','Project Management','Technology Policy','Space Technology')),
 'notifications':('Odebíraná oznámení',('Notify · Announcements','Notify · Security Alerts','Notify · Tech News','Notify · CTF & Challenges','Notify · Workshops & Talks','Notify · Opportunities','Notify · Community Events','Notify · CzechCybertron','Notify · Open Source','Notify · Lab Updates','Notify · Surveys')),
}
GROUPS=COMPACT_GROUPS
LEGACY_ALLOWED=frozenset(name for _,names in LEGACY_GROUPS.values() for name in names)
LEGACY_EXTRA_ALLOWED=LEGACY_ALLOWED-COMPACT_ALLOWED
ALLOWED=COMPACT_ALLOWED
ALL_SELF_ROLES=LEGACY_ALLOWED
LABELS={
 'Educator':'Pedagog','IT Professional':'IT profesionál','Researcher':'Výzkumník','Career Starter':'Na začátku kariéry','Enthusiast':'Nadšenec',
 'Cybersecurity':'Kyberbezpečnost','Networking':'Počítačové sítě','Threat Intelligence':'Threat Intelligence','Digital Privacy':'Digitální soukromí',
 'Software Development':'Vývoj softwaru','Virtualization':'Virtualizace','Hardware':'Hardware','Web Development':'Webový vývoj','Game Development':'Vývoj her',
 'Data Engineering':'Datové inženýrství','System Administration':'Správa systémů','Telecommunications':'Telekomunikace','Artificial Intelligence':'Umělá inteligence',
 'Robotics':'Robotika','Electronics & IoT':'Elektronika a IoT','Technology Law':'Technologie a právo','Project Management':'Projektové řízení',
 'Technology Policy':'Technologická politika','Space Technology':'Vesmírné technologie',
 'Notify · Announcements':'Oznámení CYLAB','Notify · Security Alerts':'Bezpečnostní upozornění','Notify · Tech News':'Technologické novinky',
 'Notify · CTF & Challenges':'CTF a výzvy','Notify · Workshops & Talks':'Workshopy a přednášky','Notify · Opportunities':'Příležitosti',
 'Notify · Community Events':'Komunitní akce','Notify · CzechCybertron':'CzechCybertron','Notify · Open Source':'Open source',
 'Notify · Lab Updates':'Novinky z laboratoře','Notify · Surveys':'Ankety a zpětná vazba',
}
def label(key):return LABELS.get(key,key)
def mapped_roles(roles):
    """Fail closed on unknown roles, malformed IDs and collisions across all mapped roles."""
    ids=list(roles.values())
    if any(type(x) is not int or x<=0 for x in ids) or len(ids)!=len(set(ids)):
        raise ValueError('Mapa rolí není jednoznačná.')
    return {key:roles[key] for key in ALLOWED if key in roles}

@dataclass(frozen=True)
class RoleFacts:
    id:int
    position:int
    permissions:int
    managed:bool=False
    default:bool=False

def validate_change(key,role_map,target,bot_top,can_manage,overwrites):
    """Check either add or removal: even a deny overwrite can change access on removal."""
    allowed=mapped_roles(role_map)
    if key not in allowed or target.id!=allowed[key]:raise ValueError('Tato role není dostupná pro vlastní výběr.')
    if target.managed or target.default or target.permissions!=0:raise ValueError('Role už není čistě profilová. Kontaktuj správce.')
    if not can_manage or target.position<=0 or (target.position,-target.id)>=(bot_top.position,-bot_top.id):
        raise ValueError('Bot nemá oprávnění bezpečně upravit tuto roli.')
    if any(allow or deny for allow,deny in overwrites):
        raise ValueError('Role má kanálová oprávnění. Vlastní přiřazení je pozastaveno.')
