from dataclasses import dataclass, field


@dataclass(frozen=True)
class Subset:
    samples: tuple[str, ...] | None = None
    contigs: tuple[str, ...] | None = None

    def __post_init__(self):
        for f in ("samples", "contigs"):
            v = getattr(self, f)
            if v is not None:
                object.__setattr__(self, f, tuple(sorted(set(v))))

@dataclass(frozen=True)
class NoParams: ...

@dataclass(frozen=True)
class HistogramParams:
    max_depth: int = 1000

@dataclass(frozen=True)
class ContigParams(Subset): ...

@dataclass(frozen=True)
class BinnedParams(Subset):
    window: int = 100_000

@dataclass(frozen=True)
class FeatureParams(Subset):
    annotation: str = field(default="", metadata={"cli": "annotation"})
    feature: str = "gene"

@dataclass(frozen=True)
class RegionParams:
    region: str = ""
    max_points: int = 2_000

@dataclass(frozen=True)
class PcaParams(Subset):
    window: int = 200_000
    n_components: int = 2