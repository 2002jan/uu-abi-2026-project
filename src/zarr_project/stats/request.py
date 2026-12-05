from dataclasses import dataclass
from typing import Any

from zarr_project.stats.registry import REGISTRY, Metric


@dataclass(frozen=True)
class Request:
    metric: Metric
    params: Any = None

    @staticmethod
    def from_str(metric: str, params: Any = None) -> Request:
        m = REGISTRY[metric]

        if params is None:
            params = m.params()

        return Request(m, params)
