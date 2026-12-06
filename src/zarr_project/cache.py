import hashlib
import json
import shutil
from dataclasses import asdict
from pathlib import Path

import xarray as xr

from zarr_project.paths import CACHE_DIR
from zarr_project.stats.models import Subset
from zarr_project.stats.request import Request

CACHE_VERSION = 1 # Used to invalidate old version's cache when the changes are not caught by other fingerprints

class CacheEntry:
    def __init__(self, path: Path, req: Request):
        self.ds_path = path
        self.request = req

        if not (self.ds_path / "zarr.json").exists():
            raise ValueError(f"{self.ds_path} is not a valid zarr path")

        self.key = self._key()
        self.cache_path = self._get_cache_path()

    def _fingerprint(self):
        return hashlib.sha256((self.ds_path / "zarr.json").read_bytes()).hexdigest()

    def _key(self):
        key_data = {
            "fingerprint": self._fingerprint(),
            "name": self.request.calc.name,
            "params": [asdict(self.request.params)],
            "version": self.request.calc.version
        }

        return hashlib.sha256(json.dumps(key_data, sort_keys=True).encode()).hexdigest()

    def _get_cache_path(self) -> Path:
        return CACHE_DIR / self.ds_path.name / f"{self.request.calc.name}_{self.key}.zarr"

    def is_cached(self) -> bool:
        return self.cache_path.exists()

    def is_superset_cached(self) -> bool:
        superset_entry = self.get_superset_entry()

        return superset_entry is not None and superset_entry.is_cached()

    def try_load_superset(self):
        superset = self.get_superset_entry()

        if superset is None or not isinstance(self.request.params, Subset):
            return None

        data = superset.try_load_cache()

        return _slice(data, self.request.params) if data is not None else None

    def try_load_cache(self):
        if not self.is_cached():
            return None

        return xr.open_zarr(self.cache_path, consolidated=False).load()[self.request.calc.name]

    def save(self, data: xr.DataArray):
        if self.cache_path.exists():
            return

        tmp = self.cache_path.with_suffix(".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        data.rename(self.request.calc.name).to_zarr(tmp, mode="w", consolidated=False)
        tmp.rename(self.cache_path)

    def get_superset_entry(self) -> CacheEntry | None:
        superset = self.request.superset()

        return CacheEntry(self.ds_path, superset) if superset is not None else None

def _slice(results: xr.DataArray, p: Subset):
    if p.samples is not None and 'sample' in results.dims:
        results = results.sel(sample=list(p.samples))
    if p.contigs is not None:
        if "region" in results.dims:
            unknown = set(p.contigs) - set(results.region_contig.values.tolist())
            if unknown:
                raise ValueError(f"Unknown contigs(s): {', '.join(map(str, sorted(unknown, key=str)))}")

            results = results.isel(region=results.region_contig.isin(list(p.contigs)).values)
        elif "contig" in results.dims:
            results = results.sel(contig=list(p.contigs))

    return results
