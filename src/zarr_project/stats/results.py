from typing import Any, Mapping

from zarr_project.stats.request import Request


class Results(Mapping):
    """Lookup by Request, or by name (+ params / keyword params)."""
    def __init__(self, data: dict[Request, Any]): self._data = dict(data)
    def __getitem__(self, key): return self._data[self._key(key)]
    def get(self, name, params=None, default=None, **kw):
        return self._data.get(self._key(name, params, **kw), default)
    def _key(self, k, params=None, **kw):
        return Request.of(k, params, **kw) if isinstance(k, str) else k
    def __iter__(self): return iter(self._data)
    def __len__(self): return len(self._data)