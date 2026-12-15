import hashlib
import json
import shutil
import time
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

    def _key_data(self):
        return {
            "fingerprint": self._fingerprint(),
            "name": self.request.calc.name,
            "params": [asdict(self.request.params)],
            "version": self.request.calc.version
        }

    def _key(self):
        key_data = self._key_data()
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

        info = {**self._key_data(), "created": time.strftime("%Y-%m-%d %H:%M")}
        self.cache_path.with_suffix(".json").write_text(json.dumps(info, indent=1))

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

def _size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())

def list_cache(ds_path: Path) -> list[dict]:
    from zarr_project.stats.registry import CALCULATIONS

    fingerprint = hashlib.sha256((ds_path / "zarr.json").read_bytes()).hexdigest()
    rows = []

    for p in sorted((CACHE_DIR / ds_path.name).glob("*.zarr")):
        name = p.name.rsplit("_", 1)[0]
        info_file = p.with_suffix(".json")
        info = json.loads(info_file.read_text()) if info_file.exists() else {}
        calc = CALCULATIONS.get(name)

        if calc is None or calc.kind != "metric" or not calc.cache:
            status = "stale: no such cached metric"
        elif not info:
            status = "unknown"
        elif info["fingerprint"] != fingerprint:
            status = "stale: dataset changed"
        elif info["version"] != calc.version:
            status = f"stale: v{info['version']} < v{calc.version}"
        else:
            status = "ok"

        rows.append({
            "name": name,
            "path": p,
            "mb": _size(p) / 1e6,
            "status": status,
            "created": info.get("created", "?"),
            "params": (info.get("params") or [{}])[0]
        })

    return rows

def remove_entry(path: Path):
    shutil.rmtree(path)
    path.with_suffix(".json").unlink(missing_ok=True)