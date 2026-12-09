"""Short-lived, bounded CYLAB verification challenges.

No personal profile data or external identity claim. No Discord mutation here.
One event-loop owner; process restart invalidates all outstanding challenges.
"""
from dataclasses import dataclass
import hmac,secrets,time

@dataclass(frozen=True)
class Challenge:
    nonce:str
    code:str
    expires:float

@dataclass
class _Attempt:
    window_end:float
    issued:int=0
    active:Challenge|None=None
    next_issue:float=0

class ChallengeBook:
    def __init__(self,*,clock=time.monotonic,ttl=180,window=600,limit=4,cooldown=10,capacity=4096):
        if not (0<ttl<=window and limit>0 and cooldown>=0 and capacity>0):raise ValueError('Invalid verification limits.')
        self.clock,self.ttl,self.window,self.limit,self.cooldown,self.capacity=clock,ttl,window,limit,cooldown,capacity
        self._attempts={}
    def _prune(self,now):
        for key,row in list(self._attempts.items()):
            if now>=row.window_end and (row.active is None or now>=row.active.expires):
                del self._attempts[key]
    def issue(self,guild,user):
        key=(guild,user);now=self.clock();self._prune(now)
        row=self._attempts.get(key)
        if row is None:
            if len(self._attempts)>=self.capacity:raise ValueError('Ověření je dočasně vytížené. Zkus to později.')
            row=self._attempts[key]=_Attempt(now+self.window)
        elif now>=row.window_end:
            row.window_end=now+self.window;row.issued=0
        if row.issued>=self.limit or now<row.next_issue:
            raise ValueError('Příliš mnoho pokusů. Počkej a zkus ověření později.')
        code=''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
        challenge=Challenge(secrets.token_urlsafe(24),code,now+self.ttl)
        row.issued+=1;row.next_issue=now+self.cooldown;row.active=challenge
        return challenge
    def consume(self,guild,user,nonce,answer,ack):
        now=self.clock();row=self._attempts.get((guild,user))
        ch=row.active if row else None
        if ch is None or not isinstance(nonce,str) or not hmac.compare_digest(ch.nonce,nonce):
            raise ValueError('Tento formulář již není platný. Otevři nové ověření.')
        # Consume before validation: no replay, even after wrong answers or grant errors.
        row.active=None
        if now>=ch.expires:raise ValueError('Platnost ověření vypršela.')
        value=answer.strip().upper() if isinstance(answer,str) else ''
        if not value.isascii() or not hmac.compare_digest(value,ch.code):
            raise ValueError('Kód nesouhlasí. Zkus nové ověření.')
        if ack is not True:raise ValueError('Pro vstup je potřeba potvrdit pravidla.')
        return True
