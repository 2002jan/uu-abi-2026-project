import os
import resource

import sys

import time
import psutil
from dask.callbacks import Callback

_PROC = psutil.Process()
_peak_bytes = 0

def rss_gb() -> float:
    """Current resident memory of this process (Linux) """
    global _peak_bytes
    total = _PROC.memory_info().rss
    for child in _PROC.children(True):
        try:
            total += child.memory_info().rss
        except psutil.NoSuchProcess:
            pass
    _peak_bytes = max(_peak_bytes, total)
    return total / 1e9

def peak_rss_gb() -> float:
    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024 # KB on Linux
    return max(_peak_bytes, own) / 1e9

def _fmt(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"

class LogProgress(Callback):
    """Plain line progress callback - SLURM friendly"""

    def __init__(self, every: float = 30, out=sys.stderr):
        super().__init__()
        self.every, self.out = every, out

    def _start_state(self, dsk, state):
        self.total = sum(len(state[k]) for k in ("ready", "waiting", "running", "finished"))
        self.done = 0
        self.t0 = self.last = time.monotonic()
        self.printed = False
        self.sampled = self.t0

    def _posttask(self, key, result, dsk, state, worker_id):
        self.done += 1
        now = time.monotonic()
        if now - self.sampled >= 1:
            self.sampled = now
            rss_gb()
        if now - self.last >= self.every:
            self.last = now
            self._line()

    def _finish(self, dsk, state, errored):
        if self.printed or errored:
            self._line("failed" if errored else "done")

    def _line(self, status=""):
        self.printed = True
        elapsed = time.monotonic() - self.t0
        frac = self.done / max(self.total, 1)
        eta = _fmt(elapsed / frac - elapsed) if 0 < frac < 1 else "-"
        print(
            f"[{time.strftime('%H:%M:%S')}] {100 * frac:5.1f}% {self.done}/{self.total} tasks"
            f" elapsed {_fmt(elapsed)} eta {eta}"
            f" rss {rss_gb():.1f} GB (peak {peak_rss_gb():.1f}) {status}",
            file=self.out, flush=True
        )

def progress(quiet: bool = False, every: float = 30):
    import contextlib
    if quiet:
        return contextlib.nullcontext()
    if sys.stderr.isatty():
        from dask.diagnostics import ProgressBar
        return ProgressBar(out=sys.stderr)
    return LogProgress(every=every)