import glob
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
REPO = Path(os.environ.get("BENCH_REPO", PKG))

@dataclass
class Config:
    path: Path
    raw: dict

    @classmethod
    def load(cls, path: str | Path) -> Config:
        path =  Path(path)
        with open(path, "rb") as f:
            return cls(path, tomllib.load(f))

    def dir(self, key: str) -> Path:
        p = Path(self.raw[key])
        return p if p.is_absolute() else REPO / p

    @property
    def work(self) -> Path:
        return self.dir("work")

    @property
    def results(self) -> Path:
        return self.dir("results")

    @property
    def cores(self) -> int:
        return int(self.raw["cores"])

    @property
    def q(self) -> dict:
        return self.raw["questions"]

    @property
    def filters(self) -> dict:
        return self.raw["filters"]

    def tool(self, name: str) -> str:
        return self.raw["tools"][name].format(repo=REPO, work=self.work)

    def dataset(self, name: str) -> Dataset:
        return Dataset.open(name, self.raw["datasets"][name], self)


@dataclass
class Dataset:
    name: str
    store: Path
    samples: list[str]
    contigs: dict[str, int]
    d4: dict[str, Path] = field(default_factory=dict)
    bam: dict[str, Path] = field(default_factory=dict)
    annotation: str | None = None
    subset_contig: str = ""

    @classmethod
    def open(cls, name: str, raw: dict, cfg: Config):
        from zarr_project.data import load_dataset
        from zarr_project.paths import DATA_DIR

        store = Path(raw["store"])
        store = store if store.is_absolute() or store.exists() else DATA_DIR / (raw["store"] + ("" if raw["store"].endswith("pbz") else ".pbz"))

        ds = load_dataset(store)
        samples = [str(s) for s in ds.sample.values.tolist()]

        if raw.get("samples"):
            missing = set(raw["samples"]) - set(samples)

            if missing:
                raise SystemExit(f"{name}: samples not in the store: {sorted(missing)}")

            samples = list(raw["samples"])

        contigs = dict(zip([str(c) for c in ds.contig_id.values.tolist()], [int(x) for x in ds.contig_length.values.tolist()]))

        d = cls(name, store, samples, contigs, annotation=raw.get("annotation"))

        d.d4 = _files(raw.get("d4"), samples, name, "d4")
        d.bam = _files(raw.get("bam"), samples, name, "bam")
        d.subset_contig = raw.get("subset_contig", cfg.q.get("subset_contig")) or ""

        if d.subset_contig not in contigs:
            d.subset_contig = next(iter(contigs))

        return d

    def subset(self, n: int) -> list[str]:
        n = min(n, len(self.samples))
        step = len(self.samples) / n

        return [self.samples[int(i * step)] for i in range(n)]

def _files(pattern: str | None, samples: list[str], ds: str, kind: str) -> dict[str, Path]:
    if not pattern:
        return {}

    out, problems = {}, []

    for s in samples:
        p = pattern.format(sample=s)
        p = p if Path(p).is_absolute() else str(REPO / p)

        hits = sorted(glob.glob(p))

        if len(hits) != 1:
            problems.append(f"{s}: {len(hits)} files match {p}")
        else:
            out[s] = Path(hits[0])

    if problems:
        raise SystemExit(f"{ds} {kind}: every sample needs exactly one file\n " + "\n ".join(problems[:10]))

    return out