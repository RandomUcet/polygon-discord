"""Content and workflow rules, intentionally independent of Discord transport."""
from dataclasses import dataclass
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit

VERSION='3.1.6'
@dataclass(frozen=True)
class Service:
    title: str
    emoji: str
    summary: str
    examples: str
    prompt: str
    next_step: str
    color: int

SERVICES={
 'support':Service('Pomoc a dotazy','🛟','Potíže se serverem, rolemi nebo komunitními službami.','Nefungující role, přístup do kanálu, orientace na serveru.','Co se snažíš udělat? Co nefunguje? Co už jsi vyzkoušel/a?','Moderátor prověří problém nebo tě nasměruje k vhodné veřejné poradně.',0x313131),
 'safety':Service('Bezpečnost a moderace','🛡️','Neveřejné hlášení incidentu nebo porušení pravidel.','Obtěžování, spam, podvod, podezřelá zpráva, odvolání.','Co se stalo, kde a přibližně kdy? Přidej odkaz na zprávu, pokud je bezpečné jej sdílet.','Moderátor posoudí hlášení. Pokud se týká moderátora, můžeš kontaktovat vlastníka serveru přímo.',0xAB400D),
 'collab':Service('Spolupráce','🤝','Školy, odborníci, přednášející a společné projekty.','Workshop, meziškolní spolupráce, návrh partnerství, pomoc s projektem.','Představ svůj návrh, cíl, předpokládanou roli CYLAB a případný termín.','Moderátor předá návrh příslušnému týmu mimo ticket po dohodě s tebou.',0xE15C19),
 'lab':Service('Laboratoř a přístup','🧪','Žádost o laboratorní prostředí nebo pomoc s přístupem.','Izolované VM, výukový experiment, schválený projekt, technický problém s labem.','Popiš účel, očekávané prostředí, potřebné zdroje a přibližnou dobu využití.','Žádost posoudíme podle kapacity a bezpečnosti. Ticket sám o sobě neuděluje přístup.',0x313131),
}
STATUS={'open':'Čeká na převzetí','active':'V řešení','waiting':'Čeká na žadatele','review':'Předáno k posouzení'}
TRANSITIONS={'open':{'active'},'active':{'waiting','review','open'},'waiting':{'active','review','open'},'review':{'active','waiting','open'}}
EDITORIAL={
 'news':('Directorate','Oficiální oznámení komunity CYLAB, organizační změny a důležitá rozhodnutí.'),
 'brief':('Observatory','Technologické novinky z ověřených zdrojů s českým kontextem.'),
 'security':('Security Radar','Ověřené bezpečnostní informace, dopad a doporučené obranné kroky.'),
 'journal':('Lab Journal','Technický deník: co jsme postavili, ověřili nebo opravili.'),
 'events':('Events','Komunitní akce s termínem, kapacitou a podmínkami účasti.'),
 'labaccess':('Open Lab','Podmínky a dostupnost schválených laboratorních aktivit.'),
}

def valid_source(value):
    value=value.strip()
    if not value:return ''
    if len(value)>500 or any(c.isspace() or c in '<>\\' for c in value):raise ValueError('Zdroj musí být jeden platný HTTPS odkaz (max. 500 znaků).')
    try:
        u=urlsplit(value)
        if u.scheme!='https' or not u.hostname or u.username or u.password:raise ValueError()
    except ValueError:raise ValueError('Zdroj musí být veřejný HTTPS odkaz bez přihlašovacích údajů.') from None
    return value

class Cases:
    """Store workflow metadata only. No submitted subject, text or transcript."""
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.execute('CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, status TEXT NOT NULL, assignee TEXT, intro TEXT)')
        self.db.commit()
    def get(self,cid):
        row=self.db.execute('SELECT status,assignee,intro FROM cases WHERE id=?',(str(cid),)).fetchone()
        return dict(row) if row else {'status':'open','assignee':None,'intro':None}
    def save(self,cid,status,assignee=None,intro=None):
        if status not in STATUS or (status=='open')!=(assignee is None):raise ValueError('Neplatný stav případu.')
        self.db.execute('INSERT INTO cases VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,assignee=excluded.assignee,intro=COALESCE(excluded.intro,cases.intro)',(str(cid),status,str(assignee) if assignee else None,str(intro) if intro else None));self.db.commit()
    def remove(self,cid):
        self.db.execute('DELETE FROM cases WHERE id=?',(str(cid),));self.db.commit()
    def transition(self,cid,action,actor,override=False):
        cur=self.get(cid);state=cur['status'];assigned=cur['assignee'];actor=str(actor)
        if action=='claim':
            if assigned and assigned!=actor and not override:raise ValueError('Ticket už řeší jiný člen týmu. Převzetí vyžaduje vyšší kompetenci.')
            if assigned==actor:raise ValueError('Tento ticket už řešíš.')
            new,who='active',actor
        else:
            if not assigned:raise ValueError('Nejdřív ticket převezmi.')
            if assigned!=actor and not override:raise ValueError('Stav může změnit řešitel nebo administrátor.')
            new={'release':'open','waiting':'waiting','review':'review','active':'active'}.get(action)
            if new not in TRANSITIONS[state]:raise ValueError('Tato změna stavu není dostupná.')
            who=None if new=='open' else assigned
        return new,who
    def change(self,cid,action,actor,override=False):
        new,who=self.transition(cid,action,actor,override)
        self.save(cid,new,who);return self.get(cid)
