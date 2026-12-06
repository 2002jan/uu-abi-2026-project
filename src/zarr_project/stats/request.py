import dataclasses
from dataclasses import dataclass
from typing import Any

from zarr_project.stats.models import Subset
from zarr_project.stats.registry import Calculation, CALCULATIONS


@dataclass(frozen=True)
class Request:
    calc: Calculation
    params: Any = None

    def __post_init__(self):
        if self.params is None:
            object.__setattr__(self, "params", self.calc.params())
        elif not isinstance(self.params, self.calc.params):
            raise TypeError(f"{self.calc.name} expects {self.calc.params.__name__}")

    @classmethod
    def of(cls, name: str, params: Any | None = None, **kwargs):
        calc = CALCULATIONS[name]
        return cls(calc, params if params is not None else calc.params(**kwargs))

    def superset(self) -> Request | None:
        """Same request for all samples/contigs, if this one is a subset"""
        p = self.params
        if isinstance(p, Subset) and (p.samples is not None or p.contigs is not None):
            return Request(self.calc, dataclasses.replace(p, samples=None, contigs=None))
        return None