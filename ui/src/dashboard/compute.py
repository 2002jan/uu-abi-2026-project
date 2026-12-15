import asyncio
from pathlib import Path
from typing import Iterable

import param

from zarr_project.stats import runner
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class ComputeService(param.Parameterized):
    version = param.Integer(default=0)
    busy = param.Boolean(default=False)

    def __init__(self, progress_factory=None, **params):
        super().__init__(**params)
        self._memo: dict[tuple[Path, Request], object] = {}
        self._lock = asyncio.Lock()
        self._progress = progress_factory

    def plan(self, path: Path, requests: Iterable[Request]) -> runner.Plan:
        return runner.plan(path, [r for r in requests if (path, r) not in self._memo])

    def missing(self, path: Path, requests: Iterable[Request]) -> list[Request]:
        return [r for r in self.plan(path, requests).missing if not r.calc.is_auto(r.params)]

    def available(self, path: Path, requests: Iterable[Request]) -> Results | None:
        requests = list(requests)
        p = self.plan(path, requests)
        if any(not r.calc.is_auto(r.params) for r in p.missing):
            return None

        if p.requested:
            for r, v in runner.execute(p).items():
                self._memo[(path, r)] = v

        return Results({r: self._memo[(path, r)] for r in requests})

    def _execute(self, p):
        if self._progress is None:
            return runner.execute(p)

        with self._progress():
            return runner.execute(p)

    async def run(self, path: Path, requests: Iterable[Request]):
        async with self._lock:
            p = self.plan(path, requests)

            if not p.requested:
                return

            self.busy = True
            try:
                res = await asyncio.to_thread(self._execute, p)
            finally:
                self.busy = False

            for r,v in res.items():
                self._memo[(path, r)] = v

            self.version += 1