import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import pandas as pd

UNASSIGNED = "unassigned"

@dataclass(frozen=True)
class Grouping:
    name: str
    labels: tuple[tuple[str, str], ...]

    @classmethod
    def from_prefix(cls, samples: Sequence[str], name: str = "population (prefix)"):
        return cls(name, tuple((s, re.split(r"[-_]", s)[0]) for s in samples))

    def mapping(self) -> dict[str, str]:
        return dict(self.labels)

    def groups(self) -> list[str]:
        return sorted(set(self.mapping().values()))

    def samples_in(self, groups: Sequence[str]) -> list[str]:
        wanted = set(groups)
        return [s for s, g in self.labels if g in wanted]

    def of(self, samples: Sequence[str]) -> list[str]:
        m = self.mapping()
        return [m.get(s, UNASSIGNED) for s in samples]

def load_groupings(path: Path, samples: Sequence[str]) -> tuple[list[Grouping], list[str]]:
    sep = "\t" if path.suffix == ".tsv" else ","
    try:
        df = pd.read_csv(path, sep=sep, dtype=str)
    except Exception as e:
        return [], [f"{path.name}: could not be read ({e})"]

    if "sample" not in df.columns:
        return [], [f"{path.name}: no 'sample' column (found: {', '.join(df.columns)})"]

    df = df.dropna(subset=["sample"]).drop_duplicates("sample")
    known, in_file = set(samples), set(df["sample"])
    warnings = []

    if missing := known - in_file:
        warnings.append(f"{path.name}: {len(missing)} dataset samples not in the file (shown as '{UNASSIGNED}')")

    if extra := in_file - known:
        warnings.append(f"{path.name}: {len(extra)} samples not in the dataset (ignored)")

    df = pd.DataFrame({"sample": list(samples)}).merge(df, on="sample", how="left")

    return [
        Grouping(
            f"{path.name}: {col}",
            tuple((s, g) for s, g in zip(df["sample"], df[col].fillna(UNASSIGNED)))
        ) for col in df.columns if col != "sample"
    ], warnings

def grouping_files(folder: Path) -> list[Path]:
    return sorted(p for ext in ("*.csv", "*.tsv") for p in folder.glob(ext) if p.is_file())