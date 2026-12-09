"""Offline practical exercises with deterministic, server-side answer checks.

No submitted code, network targets, arbitrary file access or execution.
Results are formative and do not award competitive challenge points.
"""
import ipaddress,re,secrets,time
from core import snowflake

DRILLS={
 'subnet':'IPv4 · adresní plán',
 'permissions':'Linux · oprávnění',
 'rpo':'Zálohy · čas obnovy',
 'log':'DFIR · počítání událostí',
 'binary':'Sítě · binární převod',
 'storage':'Infrastruktura · kapacita',
 'mask':'IPv4 · maska sítě',
 'validation':'Vývoj · hraniční hodnoty',
}

def exercise(kind,variant=None):
    if kind not in DRILLS:raise ValueError('Neznámá úloha.')
    n=secrets.randbelow(192) if variant is None else variant
    if type(n) is not int or not 0<=n<192:raise ValueError('Neplatná varianta.')
    if kind=='subnet':
        prefix=26+n%5;net=ipaddress.ip_network(f'192.0.2.{n}/{prefix}',strict=False)
        return (f'Host 192.0.2.{n}/{prefix}. Urči síťovou adresu, broadcast a počet běžně použitelných adres hostů.',
                ('Síťová adresa','Broadcast','Počet hostů'),(str(net.network_address),str(net.broadcast_address),str(net.num_addresses-2)),
                f'Blok má {net.num_addresses} adres; krajní dvě slouží jako síťová a broadcast adresa.')
    if kind=='permissions':
        u=4+n%4;g=n//4%8;o=n//32%4
        def letters(v):return ''.join(c if v&bit else '-' for c,bit in zip('rwx',(4,2,1)))
        return (f'Převeď oprávnění souboru -{letters(u)}{letters(g)}{letters(o)} na třímístné osmičkové číslo.',
                ('Číselný zápis',),(f'{u}{g}{o}',),'Čtení = 4, zápis = 2, spuštění = 1. Sečti každou trojici zvlášť.')
    if kind=='rpo':
        start=n%12;elapsed=1+n//12
        return (f'Poslední ověřená záloha byla v {start:02}:00. Incident nastal o {elapsed//2} h a {30*(elapsed%2)} min později. Kolik minut práce může být nutné obnovit ručně?',
                ('Minuty',),(str(elapsed*30),),'Čas od poslední použitelné zálohy určuje největší možnou ztrátu změn v tomto scénáři.')
    if kind=='log':
        count=4+n%5;events=['login_failed' if (n+i)%3!=0 else 'login_success' for i in range(count)]
        rows='\n'.join(f'09:{i:02} {v} account=lab-user' for i,v in enumerate(events))
        return ('Fiktivní lokální log (UTC):\n'+rows+'\nKolik neúspěšných a úspěšných přihlášení bylo zaznamenáno?',
                ('Neúspěšná','Úspěšná'),(str(events.count('login_failed')),str(events.count('login_success'))),'Počítej typ události, nikoli odhadovaný počet útočníků.')
    if kind=='binary':
        value=32+n
        return (f'Převeď desetinné číslo {value} do přesně osmibitového binárního zápisu.',
                ('8 bitů',),(f'{value:08b}',),'Váhy bitů zleva jsou 128, 64, 32, 16, 8, 4, 2, 1.')
    if kind=='storage':
        disks=3+n%6;size=2+n//6%7
        return (f'Pole RAID 1 tvoří {disks} stejně velkých plně zrcadlených disků po {size} TiB. Jaká je hrubá kapacita disků a využitelná kapacita bez režie?',
                ('Hrubá kapacita v TiB','Využitelná kapacita v TiB'),(str(disks*size),str(size)),'Při plném zrcadlení jsou všechny disky kopií stejných dat.')
    if kind=='mask':
        prefix=16+n%15
        return (f'Převeď prefix /{prefix} na desetinnou IPv4 masku.',
                ('Maska',),(str(ipaddress.IPv4Network(f'0.0.0.0/{prefix}').netmask),),'Maska má od nejvyššího bitu tolik jedniček, kolik určuje délka prefixu.')
    lo=1+n%20;hi=lo+10+n//20
    return (f'Funkce přijímá celá čísla od {lo} do {hi} včetně. Zapiš nejbližší neplatnou hodnotu pod rozsahem a nad rozsahem.',
            ('Pod rozsahem','Nad rozsahem'),(str(lo-1),str(hi+1)),'Při hraničním testování zkoušej krajní platné hodnoty i jejich bezprostřední sousedy.')

def compare(kind,variant,answers):
    _,labels,expected,explanation=exercise(kind,variant)
    if len(answers)!=len(expected):raise ValueError('Neúplná odpověď.')
    values=[]
    for a in answers:
        if not isinstance(a,str) or len(a)>40:raise ValueError('Neplatná odpověď.')
        values.append(a.strip())
    return [(label,a==e,e) for label,a,e in zip(labels,values,expected)],explanation

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS learning_drills(
       member TEXT NOT NULL,kind TEXT NOT NULL,completed INTEGER NOT NULL,
       attempts INTEGER NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(member,kind))""")
    db.commit()

def record(store,member,kind,variant,answers):
    member=str(snowflake(member))
    result,explanation=compare(kind,variant,answers)
    ok=all(r[1] for r in result)
    with store.db:
        store.db.execute("""INSERT INTO learning_drills VALUES(?,?,?,1,?)
          ON CONFLICT(member,kind) DO UPDATE SET completed=completed+excluded.completed,
          attempts=attempts+1,updated=excluded.updated""",(member,kind,int(ok),int(time.time())))
    return result,explanation

def progress(store,member):
    return {r['kind']:dict(r) for r in store.db.execute('SELECT kind,completed,attempts FROM learning_drills WHERE member=?',(str(snowflake(member)),))}
