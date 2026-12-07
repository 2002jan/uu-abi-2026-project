import functools
from pathlib import Path

import pandas as pd

GFF_COLS = ["contig", "source", "type", "start", "end", "score", "strand", "phase", "attributes"]
KEEP = ("gene", "mRNA", "exon")
SUFFIXES = (".gff", ".gff3", ".gff.gz", ".gff3.gz")

def annotation_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.name.endswith(SUFFIXES))

def _attr(attrs: pd.Series, key: str) -> pd.Series:
    return attrs.str.extract(f"(?:^|;){key}=([^;]*)", expand=False)

@functools.lru_cache(maxsize=4)
def parse_gff(path: Path) -> pd.DataFrame:
    gff = pd.read_csv(
        path,
        sep="\t",
        comment="#",
        header=None,
        names=GFF_COLS,
        dtype={"contig": str},
        usecols=["contig", "type", "start", "end", "strand", "attributes"]
    )

    gff = gff[gff["type"].isin(KEEP)]
    a = gff["attributes"]

    df = pd.DataFrame({
        "contig": gff["contig"],
        "type": gff["type"],
        "start": gff["start"] - 1,
        "end": gff["end"],
        "strand": gff["strand"],
        "id": _attr(a, "ID"),
        "name": _attr(a, "Name"),
        "parent": _attr(a, "Parent"),
        "note": _attr(a, "Note"),
    })
    return df.sort_values(["contig", "start"]).reset_index(drop=True)

def overlapping(features: pd.DataFrame, contig: str, start: int, end: int, types=KEEP) -> pd.DataFrame:
    f = features
    return f[(f.contig == contig) & (f.start < end) & (f.end > start) & f.type.isin(types)]

def unknown_contigs(features: pd.DataFrame, contigs) -> pd.Series:
    missing = features[~features.contig.isin(set(contigs))]
    return missing.contig.value_counts()