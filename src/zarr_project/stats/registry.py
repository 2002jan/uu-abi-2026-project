import inspect
from dataclasses import dataclass
from typing import Any, Callable, get_type_hints

import xarray as xr

from zarr_project.stats.models import NoParams

MetricFunc = Callable[[xr.Dataset, Any], xr.DataArray]

@dataclass(frozen=True)
class Metric:
    name: str
    func: MetricFunc
    version: int = 1
    params: type = NoParams

REGISTRY: dict[str, Metric] = {}

def metric(*, version: int = 1, name: str | None = None):
    def decorator(func: MetricFunc) -> MetricFunc:
        sig = inspect.signature(func)
        params = list(sig.parameters.values())

        if len(params) < 2:
            raise TypeError(
                f"Metric `{func.__name__}` must take at least 2 parameters"
            )

        second_param = params[1].name
        type_hint = get_type_hints(func)
        second_param_type = type_hint.get(second_param)

        if second_param_type is None:
            raise TypeError(
                f"The second parameter `{second_param}` in `{func.__name__}` must have a type annotation."
            )

        m = Metric(name=name or func.__name__, func=func, version=version, params=second_param_type)
        if m.name in REGISTRY:
            raise ValueError(f"metric {m.name!r} registered twice")

        REGISTRY[m.name] = m
        return func
    return decorator