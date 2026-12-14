import functools
import gzip
import io
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import pandas as pd

from zarr_project.paths import DATA_DIR

GFF_COLS = ["contig", "source", "type", "start", "end", "score", "strand", "phase", "attributes"]
GENE_TYPES = ("gene", "ncRNA_gene", "pseudogene")      # Ensembl / NCBI names for non-coding genes
KEEP = ("gene", "transcript", "exon")
SKIP = ("CDS", "five_prime_UTR", "three_prime_UTR", "start_codon", "stop_codon",   # the bulk of most files,
        "region", "chromosome", "cDNA_match", "match", "match_part")             # never a gene or transcript
SUFFIXES = (".gff", ".gff3", ".gff.gz", ".gff3.gz")

def annotation_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.name.endswith(SUFFIXES))

def _attr(attrs: pd.Series, key: str) -> pd.Series:
    value = attrs.str.extract(f"(?:^|;){key}=([^;]*)", expand=False)
    escaped = value.str.contains("%", regex=False, na=False)  # GFF3 escapes , ; = % as %2C %3B ...
    return value.mask(escaped, value[escaped].map(unquote))

def _gff_text(path: Path) -> io.StringIO:
    opener = gzip.open if path.name.endswith(".gz") else open
    with opener(path, "rt") as fh:
        text = fh.read()

    return io.StringIO(text.split("\n##FASTA", 1)[0])

@functools.lru_cache(maxsize=4)
def parse_gff(path: Path) -> pd.DataFrame:
    gff = pd.read_csv(
        _gff_text(path),
        sep="\t",
        header=None,
        names=GFF_COLS,
        dtype={"contig": str, "type": str, "attributes": str},
        usecols=["contig", "type", "start", "end", "strand", "attributes"]
    )

    gff = gff[gff["type"].notna() & ~gff["type"].isin(SKIP) & ~gff["contig"].str.startswith("#")]
    a = gff["attributes"].fillna("")
    ids = _attr(a, "ID")
    parent = _attr(a, "Parent").str.split(",").str[0]      # an exon shared by isoforms lists all of them

    is_gene = gff["type"].isin(GENE_TYPES)
    gene_ids = set(ids[is_gene].dropna())
    is_tx = parent.isin(gene_ids) & (gff["type"] != "exon")
    is_exon = gff["type"] == "exon"
    keep = is_gene | is_tx | is_exon

    df = pd.DataFrame({
        "contig": gff["contig"],
        "type": gff["type"].where(~is_gene, "gene").where(~is_tx, "transcript"),
        "start": gff["start"].astype(int) - 1,
        "end": gff["end"].astype(int),
        "strand": gff["strand"],
        "id": ids,
        "name": _attr(a, "Name"),
        "parent": parent,
        "note": _attr(a, "Note").fillna(_attr(a, "description")),
    })[keep]

    tx_gene = dict(zip(df.id[df.type == "transcript"], df.parent[df.type == "transcript"]))
    df["gene_id"] = df.id.where(df.type == "gene", df.parent)
    df.loc[df.type == "exon", "gene_id"] = df.parent[df.type == "exon"].map(tx_gene)

    return df.sort_values(["contig", "start"]).reset_index(drop=True)

def overlapping(features: pd.DataFrame, contig: str, start: int, end: int, types=KEEP) -> pd.DataFrame:
    f = features
    return f[(f.contig == contig) & (f.start < end) & (f.end > start) & f.type.isin(types)]

def overlapping_names(features: pd.DataFrame, regions: pd.DataFrame) -> list[list[str]]:
    found = {}
    distinct = regions[["contig", "start", "end"]].drop_duplicates()

    for c, rs in distinct.groupby("contig", sort=False):
        f = features[features.contig == c].sort_values("start", kind="stable")
        if f.empty:
            continue

        fs, fe, names = f.start.values, f.end.values, f.name.fillna(f.id).values
        lo = np.searchsorted(fs, rs.start.values - int((fe - fs).max()))
        hi = np.searchsorted(fs, rs.end.values)

        for s, e, a, b in zip(rs.start.values, rs.end.values, lo, hi):
            found[(c, s, e)] = names[a + np.flatnonzero(fe[a:b] > s)].tolist()

    return [found.get(k, []) for k in zip(regions.contig, regions.start, regions.end)]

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
        out = genes
    else:
        out = f[f.type == "exon"].drop_duplicates(["contig", "start", "end"])

    out = out.assign(
        id=out.id.fillna(out.contig + ":" + out.start.astype(str) + "-" + out.end.astype(str)),
        gene=out.gene_id.map(gene_name).fillna(""),
        note=out.gene_id.map(gene_note).fillna("")
    )

    return out[["contig", "start", "end", "id", "gene", "note"]].reset_index(drop=True)