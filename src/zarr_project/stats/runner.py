from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import dask

from zarr_project.cache import CacheEntry
from zarr_project.data import load_dataset
from zarr_project.settings import dask_scheduler, dask_threads
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


@dataclass
class Plan:
    path: Path
    requested: list[Request]
    cached: list[CacheEntry]
    missing: list[Request]
    derived: list[Request]

def plan(path: Path, requests: Iterable[Request], use_cache: bool = True) -> Plan:
    requests = list(requests)
    cached = []
    missing = set()
    derived_requests: dict[Request, int] = {}

    queue = list(requests)
    derived_count = 1

    while len(queue) > 0:
        r = queue.pop()
        if r.calc.kind == "derived":
            derived_requests[r] = derived_count
            derived_count += 1

            if r.calc.requires is not None:
                for rr in r.calc.requires(r.params).values():
                    queue.append(rr)

            continue

        entry = CacheEntry(path, r)

        if use_cache and r.calc.cache and (entry.is_cached() or entry.is_superset_cached()):
            cached.append(entry)
        else:
            missing.add(r)

    return Plan(
        path,
        list(requests),
        cached,
        list(missing),
        sorted(derived_requests, key=lambda k: derived_requests.get(k, 0), reverse=True)
    )

def missing(path: Path, requests: Iterable[Request]):
    return plan(path, requests).missing

def load(p: Plan) -> Results:
    data = {}

    for c in p.cached:
        cached_data = c.try_load_cache()

        if cached_data is None:
            cached_data = c.try_load_superset()

        if cached_data is None:
            p.missing.append(c.request)
            continue

        data[c.request] = cached_data

    results = Results(data)

    return results

def execute(p: Plan, *, use_cache=True) -> Results:
    ds = load_dataset(p.path)
    results = dict(load(p))

    if p.missing:
        lazy = {r: r.calc.func(ds, r.params).rename(r.calc.name) for r in p.missing}

        n = dask_threads()
        cfg = {"scheduler": dask_scheduler(),  **({"num_workers": n} if n else {})}
        with dask.config.set(cfg):
            (computed, ) = dask.compute(lazy)

        for r, v in computed.items():
            results[r] = v
            if use_cache and r.calc.cache:
                CacheEntry(p.path, r).save(v)


    for d in p.derived:
        inputs = {arg: results[req] for arg, req in d.calc.requires(d.params).items()} if d.calc.requires is not None else {}
        results[d] = d.calc.func(**inputs, params=d.params)

    return Results({r: results[r] for r in p.requested})



def compute(path: Path, requests: Iterable[Request], use_cache: bool = True):
    return execute(plan(path, requests, use_cache), use_cache=use_cache)