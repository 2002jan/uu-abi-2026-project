import functools
from pathlib import Path

import pandas as pd

from zarr_project.paths import DATA_DIR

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

FEATURES = ("gene", "exon")

def annotation_path(name: str) -> Path:
    p = Path(name).expanduser()
    p = p if p.is_absolute() or p.exists() else DATA_DIR / name

    if not p.is_file():
        raise ValueError(f"annotation {name!r} not found (looked in {DATA_DIR})")

    return p

def feature_intervals(annotation: str, feature: str, contigs, only=None) -> pd.DataFrame:
    if feature not in FEATURES:
        raise ValueError(f"Feature must be one of {', '.join(FEATURES)} not {feature}")

    f = parse_gff(annotation_path(annotation))
    f = f[f.contig.isin(set(only or contigs))]

    genes = f[f.type == "gene"]
    gene_name = dict(zip(genes.id, genes.name.fillna(genes.id)))
    gene_note = dict(zip(genes.id, genes.note.fillna("")))

    if feature == "gene":
        out = genes.assign(gene_id=genes.id)
    else:
        mrna_gene = dict(zip(f.loc[f.type == "mRNA", "id"], f.loc[f.type == "mRNA", "parent"]))
        exons = f[f.type == "exon"].drop_duplicates(["contig", "start", "end"])
        out = exons.assign(gene_id=exons.parent.map(mrna_gene))

    out = out.assign(
        id = out.id.fillna(out.contig + ":" + out.start.astype(str)),
        gene=out.gene_id.map(gene_name).fillna(""),
        note=out.gene_id.map(gene_note).fillna("")
    )

    return out[["contig", "start", "end", "id", "gene", "note"]].reset_index(drop=True)