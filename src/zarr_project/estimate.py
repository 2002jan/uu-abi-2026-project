"""Rough RAM / runtime estimates for a set of requests. Rules of thumb, calibrated on test dataset"""
import time
from dataclasses import dataclass, field
from pathlib import Path

import dask
import dask.array as da
import numpy as np

from zarr_project.data import load_dataset
from zarr_project.settings import dask_scheduler, dask_threads
from zarr_project.stats.models import Subset
from zarr_project.stats.request import Request
from zarr_project.stats.runner import plan

BASE_GB = 0.3
RAM_FACTOR = {"array": 3.0, "regions": 2.0}
TIME_FACTOR = {"array": 1.25, "regions": 1.5}

@dataclass
class Scan:
    kind: str
    names: list[str] = field(default_factory=list)
    bytes: float = 0

@dataclass
class Estimate:
    threads: int
    task_bytes: int
    scans: list[Scan]
    cached: list[str]
    output_bytes: float
    ram_gb: float
    read_gb_s: float | None = None
    seconds: float | None = None

def describe(path: Path) -> dict:
    ds = load_dataset(path)
    d = ds.depth.data
    item = d.dtype.itemsize
    return {
        "path": str(path),
        "samples": ds.sizes["sample"],
        "positions": ds.sizes["position"],
        "dtype": str(d.dtype),
        "chunk": d.chunksize,
        "tasks": d.npartitions,
        "task_mb": int(np.prod(d.chunksize)) * item / 1e6,
        "uncompressed_gb": d.nbytes / 1e9,
        "contigs": list(zip(ds.contig_id.values.tolist(), ds.contig_length.values.tolist()))
    }

def _bytes_read(ds, params) -> float:
    n_samples = ds.sizes["sample"]
    n_pos = ds.sizes["position"]
    if isinstance(params, Subset):
        if params.samples is not None:
            n_samples = len(params.samples)
        if params.contigs is not None:
            lengths = dict(zip(ds.contig_id.values.tolist(), ds.contig_length.values.tolist()))
            n_pos = sum(lengths[c] for c in params.contigs)

    return n_pos * n_samples * ds.depth.dtype.itemsize

def estimate(path: Path, requests: list[Request], threads: int | None = None, use_cache=True) -> Estimate:
    ds = load_dataset(path)
    threads = threads or dask_threads() or dask.system.CPU_COUNT
    p = plan(path, requests, use_cache)
    array_layer = ds.depth.data.name

    array = Scan("array")
    scans, out = [], 0.0

    for r in p.missing:
        lazy = r.calc.func(ds, r.params)
        out += lazy.nbytes

        if any(array_layer in name for name in lazy.data.__dask_graph__().layers):
            array.names.append(r.calc.name)
            array.bytes = ds.depth.nbytes

        else:
            scans.append(Scan("regions", [r.calc.name], _bytes_read(ds, r.params)))

    if array.names:
        scans.insert(0, array)

    task_bytes = int(np.prod(ds.depth.data.chunksize)) * ds.depth.dtype.itemsize
    factor = max((RAM_FACTOR[s.kind] for s in scans), default=0)
    workers = threads if dask_scheduler() == "processes" else 1
    ram = BASE_GB * workers + (threads * task_bytes * factor + out) / 1e9
    return Estimate(
        threads,
        task_bytes,
        scans,
        [c.request.calc.name for c in p.cached],
        out,
        ram
    )

def probe(path: Path, est: Estimate, n_tasks: int | None = None) -> Estimate:
    """Read a spread-out sample of chunks, measure GB/s, extrapolate to the scans."""
    d = load_dataset(path).depth.data
    n = min(n_tasks or 4 * est.threads, d.numblocks[0])
    idx = np.linspace(0, d.numblocks[0] - 1, n).round().astype(int)
    sample = da.concatenate([d.blocks[int(i), :] for i in np.unique(idx)], axis=0)

    with dask.config.set(num_workers=est.threads):
        t = time.monotonic()
        sample.sum(axis=0, dtype="int64").compute()
        elapsed = time.monotonic() - t

    est.read_gb_s = sample.nbytes / 1e9 / elapsed
    est.seconds = sum(s.bytes / 1e9 / est.read_gb_s * TIME_FACTOR[s.kind] for s in est.scans)
    return est