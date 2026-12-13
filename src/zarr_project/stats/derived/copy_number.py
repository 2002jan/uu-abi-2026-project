import numpy as np
import pandas as pd
import xarray as xr

from zarr_project.stats.derived.sex import AUTOSOMAL
from zarr_project.stats.models import CnvParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request

EPS = 0.01
REF_MIN, REF_MAX = 0.3, 3.0

@derived(requires=lambda p : {
    "binned": Request.of("binned_depth", window=p.window),
    "calls": Request.of("sex_calls"),
    "linked": Request.of("sex_linked")
})
def copy_ratio(binned: xr.DataArray, calls: pd.DataFrame, linked: pd.DataFrame, params: CnvParams) -> xr.DataArray:
    x = binned.transpose("region", "sample").drop_vars("reference", errors="ignore")
    rel = x / x.median("region")
    ref = xr.ones_like(rel) * rel.median("sample")

    het = calls.loc[calls.heterogametic, "sample"].tolist()
    hom = calls.loc[~calls.heterogametic, "sample"].tolist()

    if het and hom:
        sex_contigs = linked.loc[linked["class"] != AUTOSOMAL, "contig"].tolist()
        on_sex = xr.DataArray(np.isin(x.region_contig.values, sex_contigs), dims="region")

        for group in (het, hom):
            group_ref = rel.sel(sample=group).median("sample")
            ref.loc[dict(sample=group)] = xr.where(on_sex, group_ref, ref.sel(sample=group))

    ratio = np.log2((rel + EPS) / (ref + EPS))
    length = x.region_end - x.region_start
    reliable = (ref >= REF_MIN) & (ref <= REF_MAX) & (length >= params.window / 2)
    return ratio.where(reliable).rename("copy_ratio")

@derived(requires=lambda p: {"ratio": Request.of("copy_ratio", p)})
def cnv_segments(ratio: xr.DataArray, params: CnvParams) -> pd.DataFrame:
    contig = np.array([str(c) for c in ratio.region_contig.values.tolist()], dtype=object)
    starts, ends = ratio.region_start.values, ratio.region_end.values
    rows = []

    for s in ratio.sample.values.tolist():
        r = ratio.sel(sample=s).values
        state = np.where(r > params.threshold, 1, np.where(r < -params.threshold, -1, 0))
        new_run = np.r_[True, (state[1:] != state[:-1]) | (contig[1:] != contig[:-1])]

        first = np.flatnonzero(new_run)
        last = np.r_[first[1:] - 1, len(r) - 1]
        n = last - first + 1

        for i in np.flatnonzero(state[first] != 0):
            mean = float(np.nanmean(r[first[i]: last[i] + 1]))

            if n[i] < params.min_windows and abs(mean) < params.focal:
                continue

            rows.append({
                "sample": str(s),
                "contig": contig[first[i]],
                "start": int(starts[first[i]]),
                "end": int(ends[last[i]]),
                "windows": int(n[i]),
                "type": "gain" if state[first[i]] > 0 else "loss",
                "mean_log2": round(mean, 3),
                "copies": round(2 * 2 ** mean, 1)
            })

    cols = ["sample", "contig", "start", "end", "windows", "type", "mean_log2", "copies"]
    return pd.DataFrame(rows, columns=cols)