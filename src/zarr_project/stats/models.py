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

@dataclass(frozen=True)
class SexParams:
    min_length: int = 1_000_000
    gap_min: float = 0.5
    gap_max: float = 2.0
    low_min: float = -1.5
    low_max: float = -0.5
    high_min: float = -0.4
    agree: float = 0.8
    hemi_diff: float = 0.6
    absent_max: float = -2.5
    specific_diff: float = 1.5

@dataclass(frozen=True)
class CnvParams:
    window: int = 200_000
    threshold: float = 0.4
    min_windows: int = 3
    focal: float = 2.0

@dataclass(frozen=True)
class FeatureCnvParams:
    annotation: str = field(default="", metadata={"cli": "annotation"})
    feature: str = "gene"
    threshold: float = 0.4
    z: float = 3.0
    min_length: int = 100