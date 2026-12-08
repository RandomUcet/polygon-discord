"""Durable, expiring reservations for the Education Team's private review queue."""
import time
from core import snowflake

LEASE_SECONDS=1800

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS challenge_review_claims(
        attempt INTEGER PRIMARY KEY REFERENCES attempts(id),
        reviewer TEXT NOT NULL, expires INTEGER NOT NULL)""")
    db.commit()

def active(db,aid,now=None):
    now=int(time.time()) if now is None else now
    r=db.execute('SELECT reviewer,expires FROM challenge_review_claims WHERE attempt=? AND expires>?',(aid,now)).fetchone()
    return dict(r) if r else None

def claim(store,aid,reviewer,now=None):
    reviewer=str(snowflake(reviewer));now=int(time.time()) if now is None else now
    db=store.db
    try:
        db.execute('BEGIN IMMEDIATE')
        a=store.attempt(aid)
        if a['status']!='pending' or a['member']==reviewer:raise ValueError('Převzít lze pouze cizí čekající řešení.')
        r=active(db,aid,now)
        if r and r['reviewer']!=reviewer:raise ValueError('Řešení právě posuzuje jiný hodnotitel.')
        db.execute("""INSERT INTO challenge_review_claims VALUES(?,?,?)
          ON CONFLICT(attempt) DO UPDATE SET reviewer=excluded.reviewer,expires=excluded.expires""",(aid,reviewer,now+LEASE_SECONDS))
        db.commit()
        return now+LEASE_SECONDS
    except Exception:db.rollback();raise

def release(store,aid,reviewer):
    reviewer=str(snowflake(reviewer))
    with store.db:
        return bool(store.db.execute('DELETE FROM challenge_review_claims WHERE attempt=? AND reviewer=?',(aid,reviewer)).rowcount)

def ensure_available(db,aid,reviewer,now=None):
    r=active(db,aid,now)
    if r and r['reviewer']!=reviewer:raise ValueError('Řešení právě posuzuje jiný hodnotitel. Počkej na uvolnění rezervace.')

def queue(store,reviewer,mode='available',page=1,now=None):
    reviewer=str(snowflake(reviewer));now=int(time.time()) if now is None else now
    if mode not in ('available','mine','all') or not 1<=page<=100:raise ValueError('Neplatný filtr.')
    where="a.status='pending' AND a.member<>?"
    args=[now,reviewer]
    if mode=='available':where+=' AND r.reviewer IS NULL'
    if mode=='mine':where+=' AND r.reviewer=?';args.append(reviewer)
    base=""" FROM attempts a JOIN challenges c ON c.id=a.challenge
       LEFT JOIN challenge_review_claims r ON r.attempt=a.id AND r.expires>?
       WHERE """
    total=store.db.execute('SELECT COUNT(*)'+base+where,args).fetchone()[0]
    rows=[dict(r) for r in store.db.execute('SELECT a.id,a.created,c.title,c.level,r.reviewer AS assigned,r.expires'+base+where+' ORDER BY a.created,a.id LIMIT 10 OFFSET ?',args+[(page-1)*10])]
    return rows,total
