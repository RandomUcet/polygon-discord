"""Prevent two bot processes sharing the same local state on macOS/Linux."""
from pathlib import Path
import os
from contextlib import contextmanager

@contextmanager
def exclusive_runtime(data_dir):
    root=Path(data_dir)
    root.mkdir(parents=True,exist_ok=True)
    fd=os.open(root/'.runtime.lock',os.O_RDWR|os.O_CREAT,0o600)
    acquired=False
    try:
        if os.name=='nt':
            import msvcrt
            if os.fstat(fd).st_size==0: os.write(fd,b'0')
            os.lseek(fd,0,os.SEEK_SET)
            try: msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
            except OSError as exc: raise RuntimeError('Polygon již používá tento stav. Zastav druhý proces.') from exc
        else:
            import fcntl
            try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as exc: raise RuntimeError('Polygon již používá tento stav. Zastav druhý proces.') from exc
        acquired=True
        yield
    finally:
        if acquired:
            if os.name=='nt':
                os.lseek(fd,0,os.SEEK_SET);msvcrt.locking(fd,msvcrt.LK_UNLCK,1)
            else: fcntl.flock(fd,fcntl.LOCK_UN)
        os.close(fd)
