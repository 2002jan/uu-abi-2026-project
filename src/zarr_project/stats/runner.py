from typing import Iterable, List

import dask

from zarr_project.cache import CacheEntry
from zarr_project.data import load_dataset
from zarr_project.stats.request import Request


def compute_stats(path, requests: Iterable[Request], use_cache: bool = True):
    ds = load_dataset(path)

    missing: List[CacheEntry]
    results, missing = {}, []
    for r in requests:
        entry = CacheEntry(path, r)
        cached = entry.try_load_cache() if use_cache else None
        if cached is None:
            missing.append(entry)
        else:
            results[r.metric.name] = cached

    if missing:
        lazy = {m.request: m.request.metric.func(ds, m.request.params).rename(m.request.metric.name) for m in missing}
        (computed, ) = dask.compute(lazy)
        for m in missing:
            results[m.request.metric.name] = computed[m.request]
            if use_cache:
                m.save(computed[m.request])

    return ds, results