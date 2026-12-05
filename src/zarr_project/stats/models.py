from dataclasses import dataclass


@dataclass
class Params:
    max_depth: int = 1000

@dataclass(frozen=True)
class NoParams:
    pass

@dataclass(frozen=True)
class HistogramParams:
    max_depth: int = 1000