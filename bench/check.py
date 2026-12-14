"""Do the tools give the same answers? Reads the outputs of the last repeat, brings every tool's
output into one table per question and compares it with zarr-project's.

    python -m bench.check --config bench/config.toml --dataset monkeyflower
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from bench.cases import SAME_RUN
from bench.common import Config, Dataset

OURS = {"regions": "zarr-project"}           # everything else: zarr-project-threads
KEYS = {"mean": ["sample"], "hist": ["sample", "depth"], "windows": ["sample", "contig", "start", "end"],
        "regions": ["sample", "contig", "start", "end"]}
KEYS["subset"] = KEYS["genes"] = KEYS["windows"]
# mosdepth prints 2 decimals; its histogram is a cumulative fraction
TOLERANCE = {("hist", "mosdepth"): 0.006, "mosdepth": 0.006, "default": 1e-3}

# Differences we understand. D4_127: mosdepth's D4 writer (0.3.14 too) sometimes stores a deep position
# as 127 (e.g. 929 -> 127 next to a sharp drop in depth). ~0.0007% of all depth, but a short scaffold's
# mean can move by ~1. Everything read from the D4 files (store, d4tools) has it; the BAM tools don't,
# so there the store is always LOWER.
D4_127 = "BAM tools see depth the D4 files lost (D4 stores some deep positions as 127)"
KNOWN = {
    **{(q, t): D4_127 for q in ("windows", "genes", "subset", "regions", "mean", "hist") for t in ("mosdepth", "samtools")},
    ("mean", "samtools"): "samtools coverage can't count deletions (no -J), so its mean is ~0.5% lower",
}


def _files(folder: Path, pattern: str):
    return sorted(folder.glob(pattern))


def _sample(path: Path, suffix: str) -> str:
    return path.name.removesuffix(suffix)


# ---------- readers: (folder, dataset) -> DataFrame with KEYS[question] + "value" ----------

def zp_mean(o, d):
    df = pd.read_csv(o / "result.csv")
    return df.rename(columns={"sample_mean": "value"})[["sample", "value"]]


def zp_hist(o, d):
    df = pd.read_csv(o / "result.csv")
    return df.rename(columns={"depth_value": "depth", "sample_histogram": "value"})[["sample", "depth", "value"]]


def zp_windows(o, d):
    df = pd.read_csv(o / "result.csv")
    value = [c for c in df.columns if c in ("binned_depth", "feature_coverage")][0]
    df = df.rename(columns={"region_contig": "contig", "region_start": "start", "region_end": "end", value: "value"})
    return df[["sample", "contig", "start", "end", "value"]]


def zp_regions(o, d, regions=None):
    return pd.read_csv(o / "result.tsv", sep="\t").rename(columns={"sum": "value"})


def d4_mean(o, d):
    rows = []
    for f in _files(o, "*.tsv"):
        t = pd.read_csv(f, sep="\t", header=None, names=["contig", "start", "end", "mean"])
        rows.append((_sample(f, ".tsv"), (t["mean"] * (t.end - t.start)).sum() / sum(d.contigs.values())))
    return pd.DataFrame(rows, columns=["sample", "value"])


def d4_hist(o, d):
    parts = []
    for f in _files(o, "*.tsv"):
        t = pd.read_csv(f, sep="\t", header=None, names=["depth", "value"], dtype={"depth": str})
        t = t[t.depth != "<0"]
        t["depth"] = t.depth.str.replace(">", "", regex=False).astype(int)   # ">1000" is the tail bin
        parts.append(t.assign(sample=_sample(f, ".tsv")))
    return pd.concat(parts)[["sample", "depth", "value"]]


def d4_windows(o, d):
    parts = [pd.read_csv(f, sep="\t", header=None, names=["contig", "start", "end", "value"]).assign(sample=_sample(f, ".tsv"))
             for f in _files(o, "*.tsv")]
    return pd.concat(parts)


def _sum_by_region(df: pd.DataFrame, regions: pd.DataFrame, pos: str, weight=None) -> pd.DataFrame:
    """Assign rows (by `pos`) to the sorted, non-overlapping regions and sum value x weight."""
    out = []
    for c, r in regions.groupby("contig", sort=False):
        x = df[df.contig == c]
        i = np.searchsorted(r.start.values, x[pos].values, side="right") - 1
        ok = (i >= 0) & (x[pos].values < r.end.values[np.clip(i, 0, None)])
        v = (x.value.values * (x[weight].values if weight else 1))[ok]
        sums = np.bincount(i[ok], weights=v, minlength=len(r))
        out.append(r.assign(value=sums))
    return pd.concat(out)


def d4_regions(o, d, regions):
    parts = []
    for f in _files(o, "*.tsv"):
        t = pd.read_csv(f, sep="\t", header=None, names=["contig", "start", "end", "value"])
        t["len"] = t.end - t.start
        parts.append(_sum_by_region(t, regions, "start", "len").assign(sample=_sample(f, ".tsv")))
    return pd.concat(parts)


def mos_mean(o, d):
    rows = []
    for f in _files(o, "*.mosdepth.summary.txt"):
        t = pd.read_csv(f, sep="\t")
        t = t[(t.chrom != "total") & ~t.chrom.str.endswith("_region")]
        rows.append((_sample(f, ".mosdepth.summary.txt"), t.bases.sum() / sum(d.contigs.values())))   # exact, not the 2-decimal mean
    return pd.DataFrame(rows, columns=["sample", "value"])


def mos_hist(o, d):
    parts = []
    for f in _files(o, "*.mosdepth.global.dist.txt"):
        t = pd.read_csv(f, sep="\t", header=None, names=["contig", "depth", "value"])
        parts.append(t[t.contig == "total"].assign(sample=_sample(f, ".mosdepth.global.dist.txt")))
    return pd.concat(parts)[["sample", "depth", "value"]]


def mos_windows(o, d):
    parts = [pd.read_csv(f, sep="\t", header=None, usecols=[0, 1, 2, 3], names=["contig", "start", "end", "value"])
             .assign(sample=_sample(f, ".regions.bed.gz")) for f in _files(o, "*.regions.bed.gz")]
    return pd.concat(parts)


def st_mean(o, d):
    rows = []
    for f in _files(o, "*.tsv"):
        t = pd.read_csv(f, sep="\t")
        rows.append((_sample(f, ".tsv"), (t.meandepth * (t.endpos - t.startpos + 1)).sum() / sum(d.contigs.values())))
    return pd.DataFrame(rows, columns=["sample", "value"])


def st_windows(o, d):
    parts = []
    for f in _files(o, "*.tsv"):
        t = pd.read_csv(f, sep="\t", header=None, names=["contig", "start", "end", "sum"])
        parts.append(t.assign(value=t["sum"] / (t.end - t.start), sample=_sample(f, ".tsv")).drop(columns="sum"))
    return pd.concat(parts)


def st_regions(o, d, regions):
    parts = []
    for f in _files(o, "*.tsv"):
        t = pd.read_csv(f, sep="\t", header=None, names=["contig", "pos", "value"])
        t["pos"] -= 1                                                    # samtools positions are 1-based
        parts.append(_sum_by_region(t, regions, "pos").assign(sample=_sample(f, ".tsv")))
    return pd.concat(parts)


READERS = {
    ("mean", "zp"): zp_mean, ("hist", "zp"): zp_hist, ("windows", "zp"): zp_windows, ("subset", "zp"): zp_windows,
    ("genes", "zp"): zp_windows, ("regions", "zp"): zp_regions,
    ("mean", "d4tools"): d4_mean, ("hist", "d4tools"): d4_hist, ("windows", "d4tools"): d4_windows,
    ("subset", "d4tools"): d4_windows, ("genes", "d4tools"): d4_windows, ("regions", "d4tools"): d4_regions,
    ("mean", "mosdepth"): mos_mean, ("hist", "mosdepth"): mos_hist, ("windows", "mosdepth"): mos_windows,
    ("subset", "mosdepth"): mos_windows, ("genes", "mosdepth"): mos_windows,
    ("mean", "samtools"): st_mean, ("windows", "samtools"): st_windows, ("subset", "samtools"): st_windows,
    ("genes", "samtools"): st_windows, ("regions", "samtools"): st_regions,
}


def read(question: str, tool: str, cfg: Config, d: Dataset, regions: pd.DataFrame) -> pd.DataFrame | None:
    run_q = SAME_RUN.get((question, tool), question)            # mosdepth's histogram comes from its mean run
    o = cfg.work / d.name / "out" / run_q / tool
    fn = READERS.get((question, "zp" if tool.startswith("zarr-project") else tool))
    if fn is None or not o.exists() or not any(o.iterdir()):
        return None
    df = fn(o, d, regions) if question == "regions" else fn(o, d)
    df["sample"] = df["sample"].astype(str)
    return df


def _cumulative(h: pd.DataFrame) -> pd.DataFrame:
    """Counts per depth -> fraction of positions with depth >= d, like mosdepth's dist file."""
    h = h.sort_values(["sample", "depth"])
    total = h.groupby("sample").value.transform("sum")
    rev = h.iloc[::-1].groupby("sample").value.cumsum().iloc[::-1]
    return h.assign(value=rev / total)


def compare(ours: pd.DataFrame, theirs: pd.DataFrame, keys: list[str], tol: float) -> dict:
    m = ours.merge(theirs, on=keys, how="outer", suffixes=("_ours", "_theirs"), indicator=True)
    both = m[m._merge == "both"]
    diff = (both.value_ours - both.value_theirs).abs()
    scale = np.maximum(both.value_ours.abs(), 1.0)                 # absolute below 1, relative above
    bad = diff / scale > tol
    lower = (both.value_ours < both.value_theirs)[bad]
    return {"compared": len(both), "only_ours": int((m._merge == "left_only").sum()),
            "only_theirs": int((m._merge == "right_only").sum()), "max_abs_diff": float(diff.max()) if len(diff) else 0.0,
            "beyond_tolerance": int(bad.sum()), "ours_lower": int(lower.sum()), "tolerance": tol}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--dataset", required=True)
    a = ap.parse_args(argv)
    cfg = Config.load(a.config)
    d = cfg.dataset(a.dataset)
    regions = pd.read_csv(cfg.work / d.name / "regions.bed", sep="\t", header=None, names=["contig", "start", "end"])

    rows = []
    for question, keys in KEYS.items():
        ours = read(question, OURS.get(question, "zarr-project-threads"), cfg, d, regions)
        if ours is None:
            continue
        for tool in ["zarr-project-processes", "d4tools", "mosdepth", "samtools"]:
            theirs = read(question, tool, cfg, d, regions)
            if theirs is None:
                continue
            theirs = theirs[theirs["sample"].isin(set(ours["sample"]))]
            mine = ours[ours["sample"].isin(set(theirs["sample"]))]
            if question == "hist" and tool == "mosdepth":
                mine = _cumulative(mine)
                top = min(mine.depth.max(), theirs.depth.max())           # ours stops at the tail bin
                mine, theirs = mine[mine.depth <= top], theirs[theirs.depth <= top]
            if question == "hist" and tool != "mosdepth":
                cap = int(min(mine.depth.max(), theirs.depth.max()))   # the tail bin may be named differently
                mine = mine.assign(depth=mine.depth.clip(upper=cap)).groupby(["sample", "depth"], as_index=False).value.sum()
                theirs = theirs.assign(depth=theirs.depth.clip(upper=cap)).groupby(["sample", "depth"], as_index=False).value.sum()
            tol = TOLERANCE.get((question, tool), TOLERANCE.get(tool, TOLERANCE["default"]))
            r = {"dataset": d.name, "question": question, "tool": tool, **compare(mine, theirs, keys, tol)}
            known = KNOWN.get((question, tool), "")
            # the D4 explanation only holds if the store is lower in every differing row
            if r["beyond_tolerance"] and known == D4_127 and r["ours_lower"] != r["beyond_tolerance"]:
                known = ""
            r["explained"] = known if r["beyond_tolerance"] else ""
            rows.append(r)

    res = pd.DataFrame(rows)
    path = cfg.results / "agreement.csv"
    old = pd.read_csv(path) if path.exists() else pd.DataFrame()
    if len(old):
        old = old[old.dataset != d.name]
    pd.concat([old, res]).to_csv(path, index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(res.to_string(index=False))
    if res.empty:
        return
    unexplained = res[((res.beyond_tolerance > 0) & (res.explained == "")) | (res.only_ours > 0) | (res.only_theirs > 0)]
    for e in sorted(set(res.explained) - {""}):
        print(f"\nexplained: {e}")
    print("\nall differences are explained" if unexplained.empty else f"\nUNEXPLAINED DIFFERENCES in {len(unexplained)} comparisons, see above")


if __name__ == "__main__":
    main()
