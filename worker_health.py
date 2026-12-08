"""In-memory health of worker cycles, not a promise of service or delivery success."""
import asyncio,logging,time
from dataclasses import dataclass

LOG=logging.getLogger('polygon.workers')
@dataclass
class Cycle:
    enabled:bool
    interval:int
    started:int|None=None
    completed:int|None=None
    success:int|None=None
    outcome:str='pending'
    failures:int=0
    last_error:str|None=None

class WorkerHealth:
    def __init__(self,clock=time.time):
        self.clock=clock;self.cycles={}
    def add(self,name,interval,enabled=True):
        if name in self.cycles or interval<1:raise ValueError('Invalid worker registration')
        self.cycles[name]=Cycle(enabled,interval)
    async def run(self,name,operation):
        c=self.cycles[name]
        if not c.enabled or c.outcome=='running':return
        c.started=int(self.clock());c.outcome='running'
        try:
            await operation()
        except asyncio.CancelledError:
            c.outcome='interrupted';c.last_error='CancelledError';raise
        except Exception as exc:
            c.outcome='failed';c.failures+=1;c.last_error=type(exc).__name__
            LOG.warning('Worker %s cycle failed: %s',name,type(exc).__name__)
        else:
            c.outcome='completed';c.success=int(self.clock());c.failures=0;c.last_error=None
        finally:c.completed=int(self.clock())
    def report(self,running):
        now=int(self.clock());out={}
        for name,c in self.cycles.items():
            state=c.outcome
            if not c.enabled:state='disabled'
            elif not running.get(name,False):state='stopped'
            elif c.started is not None and (now<c.started or now-c.started>max(120,c.interval*3)):state='stale'
            out[name]={'state':state,'last_started':c.started,'last_completed':c.completed,
                       'last_success':c.success,'consecutive_failures':c.failures,'last_error':c.last_error}
        return out

async def stop_workers(workers):
    """Cancel and await loop tasks before the caller closes SQLite connections."""
    current=asyncio.current_task()
    pending=[]
    for worker in workers:
        task=worker.get_task()
        if task is None or task.done() or task is current:continue
        worker.cancel();pending.append(task)
    if pending:await asyncio.gather(*pending,return_exceptions=True)
