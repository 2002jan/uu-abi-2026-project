import numpy as np
import pandas as pd
import xarray as xr

from zarr_project.stats.derived.sex import AUTOSOMAL
from zarr_project.stats.models import CnvParams, FeatureCnvParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request

EPS = 0.01
REF_MIN, REF_MAX = 0.3, 3.0

def _reference(rel: xr.DataArray, calls: pd.DataFrame, linked: pd.DataFrame):
    ref = xr.ones_like(rel) * rel.median("sample")

    het = calls.loc[calls.heterogametic, "sample"].tolist()
    hom = calls.loc[~calls.heterogametic, "sample"].tolist()

    if het and hom:
        sex_contigs = linked.loc[linked["class"] != AUTOSOMAL, "contig"].tolist()
        on_sex = xr.DataArray(np.isin(rel.region_contig.values, sex_contigs), dims="region")

        for group in (het, hom):
            group_ref = rel.sel(sample=group).median("sample")
            ref.loc[dict(sample=group)] = xr.where(on_sex, group_ref, ref.sel(sample=group))

    return ref

@derived(requires=lambda p: {
    "binned": Request.of("binned_depth", window=p.window),
    "calls": Request.of("sex_calls"),
    "linked": Request.of("sex_linked")
})
def copy_ratio(binned: xr.DataArray, calls: pd.DataFrame, linked: pd.DataFrame, params: CnvParams) -> xr.DataArray:
    x = binned.transpose("region", "sample").drop_vars("reference", errors="ignore")
    rel = x / x.median("region")
    ref = _reference(rel, calls, linked)

    ratio = np.log2((rel + EPS) / (ref + EPS))
    length = x.region_end - x.region_start
    reliable = (ref >= REF_MIN) & (ref <= REF_MAX) & (length >= params.window / 2)
    return ratio.where(reliable).rename("copy_ratio")

@derived(requires=lambda p: {"ratio": Request.of("copy_ratio", p)})
def cnv_segments(ratio: xr.DataArray, params: CnvParams) -> pd.DataFrame:
    r_all = ratio.transpose("region", "sample").values
    contig = np.array([str(c) for c in ratio.region_contig.values.tolist()], dtype=object)
    starts, ends = ratio.region_start.values, ratio.region_end.values

    contig_change = np.r_[True, contig[1:] != contig[:-1]]
    parts = []

    for j, s in enumerate(str(x) for x in ratio.sample.values.tolist()):
        r = r_all[:, j]
        state = np.where(r > params.threshold, 1, np.where(r < -params.threshold, -1, 0))

        first = np.flatnonzero(contig_change | np.r_[True, state[1:] != state[:-1]])
        last = np.r_[first[1:] - 1, len(r) - 1]
        n = last - first + 1

        mean = np.add.reduceat(np.nan_to_num(r), first) / n
        keep = (state[first] != 0) & ((n >= params.min_windows) | (np.abs(mean) >= params.focal))
        f, e, m = first[keep], last[keep], mean[keep]

        parts.append(pd.DataFrame({
            "sample": s,
            "contig": contig[f],
            "start": starts[f].astype(int),
            "end": ends[e].astype(int),
            "windows": n[keep].astype(int),
            "type": np.where(state[f] > 0, "gain", "loss"),
            "mean_log2": m.round(3),
            "copies": (2 * 2 ** m).round(1),
        }))

    cols = ["sample", "contig", "start", "end", "windows", "type", "mean_log2", "copies"]
    return pd.concat(parts, ignore_index=True)[cols] if parts else pd.DataFrame(columns=cols)


@derived(requires=lambda p: {
    "cov": Request.of("feature_coverage", annotation=p.annotation, feature=p.feature),
    "calls": Request.of("sex_calls"),
    "linked": Request.of("sex_linked")
})
def feature_copy_ratio(cov: xr.DataArray, calls: pd.DataFrame, linked: pd.DataFrame, params: FeatureCnvParams) -> xr.DataArray:
    x = cov.transpose("region", "sample").drop_vars("reference", errors="ignore")
    rel = x / x.median("region")
    ref = _reference(rel, calls, linked)

    ratio = np.log2((rel + EPS) / (ref + EPS))
    length = x.region_end - x.region_start
    reliable = (ref >= REF_MIN) & (ref <= REF_MAX) & (length >= params.min_length)

    return ratio.where(reliable).rename("feature_copy_ratio")

@derived(requires=lambda p: {"ratio": Request.of("feature_copy_ratio", p)})
def feature_cnv(ratio: xr.DataArray, params: FeatureCnvParams) -> pd.DataFrame:
    r = ratio.transpose("region", "sample").values
    noise = 1.4826 * np.nanmedian(np.abs(r - np.nanmedian(r, axis=0)), axis=0)
    cutoff = np.maximum(params.threshold, params.z * noise)
    i, j = np.nonzero(np.abs(np.nan_to_num(r)) > cutoff)
    v = r[i, j]
    s = lambda name: np.array([str(x) for x in ratio[name].values.tolist()], dtype=object)[i] # noqa: E731

    out = pd.DataFrame({
        "sample": np.array([str(x) for x in ratio.sample.values.tolist()], dtype=object)[j],
        "feature_id": s("feature_id"),
        "gene": s("gene"),
        "note": s("note"),
        "contig": s("region_contig"),
        "start": ratio.region_start.values[i],
        "end": ratio.region_end.values[i],
        "type": np.where(v > 0, "gain", "loss"),
        "log2": v.round(3),
        "copies": (2 * 2.0 ** v).round(1),
        "cutoff": cutoff[j].round(2)
    })

    return out.sort_values(["contig", "start", "sample"]).reset_index(drop=True)