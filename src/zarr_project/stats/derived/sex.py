import numpy as np
import pandas as pd
import xarray as xr
from scipy.stats import mannwhitneyu

from zarr_project.stats.derived.genome import CONTIG_WINDOW
from zarr_project.stats.models import SexParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request

PSEUDO = 0.01
AUTOSOMAL = "autosomal-like"

def _table(da: xr.DataArray) -> tuple[pd.DataFrame, pd.Series]:
    idx = pd.Index([str(c) for c in da.region_contig.values.tolist()], name="contig")
    samples = [str(s) for s in da.sample.values.tolist()]
    df = pd.DataFrame(da.transpose("region", "sample").values, index=idx, columns=samples)
    return df, pd.Series((da.region_end - da.region_start).values, index=idx, name="length")

def _log2(df: pd.DataFrame, baseline_rows) -> pd.DataFrame:
    baseline = df.loc[baseline_rows].median()
    return np.log2((df + PSEUDO) / baseline)

def _two_levels(log2: pd.DataFrame) -> pd.DataFrame:
    v = np.sort(log2.to_numpy(), axis=1)
    k = np.diff(v, axis=1).argmax(axis=1)
    rows = np.arange(len(v))

    return pd.DataFrame({
        "gap": v[rows, k + 1] - v[rows, k],
        "split": (v[rows, k] + v[rows, k + 1]) / 2,
        "n_low": k + 1,
        "low_med": [np.median(r[: i + 1]) for r, i in zip(v, k)],
        "high_med": [np.median(r[i + 1:]) for r, i in zip(v, k)]
    }, index=log2.index)

def _jaccard(a:set, b:set) -> float:
    return len(a & b) / len(a | b)

def detect(contig: xr.DataArray, p: SexParams):
    df, length = _table(contig)
    log2 = _log2(df, df.index)
    cand = _two_levels(log2)
    n = df.shape[1]

    ok = (cand.gap.between(p.gap_min, p.gap_max)
          & cand.n_low.between(1, n-1)
          & cand.low_med.between(p.low_min, p.low_max)
          & (cand.high_med > p.high_min)
          & (length >= p.min_length))

    cand = cand[ok]

    if cand.empty:
        return [], [], pd.Series(np.nan, index=df.columns)

    low = {c: set(log2.columns[log2.loc[c] < cand.loc[c, "split"]]) for c in cand.index}
    support = {c: [d for d in low if _jaccard(low[c], low[d]) >= p.agree] for c in low}
    core = max(support, key=lambda c: (len(support[c]), cand.loc[support[c], "gap"].sum()))
    contigs = support[core]
    frac = pd.Series({s: np.mean([s in low[c] for c in contigs]) for s in df.columns})

    return list(frac.index[frac > 0.5]), contigs, frac

@derived(requires=lambda p: {"contig": Request.of("contig_mean")})
def sex_calls(contig: xr.DataArray, params: SexParams) -> pd.DataFrame:
    het, contigs, frac = detect(contig, params)
    out = pd.DataFrame({
        "sample": frac.index,
        "frac_low": frac.round(3).values,
        "heterogametic": frac.index.isin(het)
    })
    out.attrs["sex_contigs"] = contigs
    return out

def _classify(het: pd.Series, hom: pd.Series, p: SexParams) -> pd.Series:
    cls = pd.Series(AUTOSOMAL, index=het.index)
    cls[(hom - het > p.hemi_diff) & (hom > p.high_min)] = "X/Z-like"
    cls[(hom < p.absent_max) & (het > hom + p.specific_diff)] = "Y/W-like"
    return cls

def _groups(calls: pd.DataFrame):
    het = calls.loc[calls.heterogametic, "sample"].tolist()
    hom = calls.loc[~calls.heterogametic, "sample"].tolist()
    return het, hom

@derived(requires=lambda p: {"contig": Request.of("contig_mean"), "calls": Request.of("sex_calls", p)})
def sex_linked(contig: xr.DataArray, calls: pd.DataFrame, params: SexParams) -> pd.DataFrame:
    df, length = _table(contig)
    het, hom = _groups(calls)
    autos = [c for c in df.index if c not in calls.attrs.get("sex_contigs", [])]
    log2 = _log2(df, autos)
    out = pd.DataFrame({"contig": df.index, "length": length.values}, index=df.index)

    if not het or not hom:
        out["class"] = "n/a (no sex groups)"
        return out.reset_index(drop=True)

    out["het_log2"] = log2[het].median(axis=1).round(3)
    out["hom_log2"] = log2[hom].median(axis=1).round(3)
    out["hom_minus_het"] = (out.hom_log2 - out.het_log2).round(3)
    out["p"] = [mannwhitneyu(log2.loc[c, hom], log2.loc[c, het]).pvalue for c in df.index]
    out["p_bonferroni"] = (out.p * len(out)).clip(upper=1)
    out["class"] = _classify(out.het_log2, out.hom_log2, params)
    return out.reset_index(drop=True)

@derived(requires=lambda p: {
    "binned": Request.of("binned_depth", window=CONTIG_WINDOW),
    "contig": Request.of("contig_mean"),
    "calls": Request.of("sex_calls", p)
})
def sex_windows(binned: xr.DataArray, contig: xr.DataArray, calls: pd.DataFrame, params: SexParams) -> pd.DataFrame:
    het, hom = _groups(calls)
    df, _ = _table(contig)

    baseline = df.drop(index=calls.attrs.get("sex_contigs", [])).median()
    win = pd.DataFrame(binned.transpose("region", "sample").values, columns=[str(s) for s in binned.sample.values.tolist()])

    log2 = np.log2((win + PSEUDO) / baseline)

    out = pd.DataFrame({
        "contig": [str(c) for c in binned.region_contig.values.tolist()],
        "start": binned.region_start.values,
        "end": binned.region_end.values
    })

    if not het or not hom:
        out["class"] = "n/a (no sex groups)"
        return out

    out["het_log2"] = log2[het].median(axis=1).values.round(3)
    out["hom_log2"] = log2[hom].median(axis=1).values.round(3)
    out["class"] = _classify(out.het_log2, out.hom_log2, params).values
    return out