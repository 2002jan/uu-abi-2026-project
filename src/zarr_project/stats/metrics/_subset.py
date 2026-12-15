import numpy as np
import pandas as pd
import xarray as xr

from zarr_project.stats.models import Subset


def check_contigs(ds, contigs):
    if contigs is None:
        return

    unknown = set(contigs) - set(ds.contig_id.values.tolist())
    if unknown:
        raise ValueError(f"Unknown contigs(s): {', '.join(map(str, sorted(unknown, key=str)))}")

def apply_subset(ds: xr.Dataset, p: Subset) -> xr.Dataset:
    return ds.sel(sample=list(p.samples)) if p.samples is not None else ds

def contig_intervals(ds, contigs=None) -> pd.DataFrame:
    check_contigs(ds, contigs)
    df = pd.DataFrame({"contig": ds.contig_id.values, "start": 0, "end": ds.contig_length.values})
    return df[df.contig.isin(contigs)] if contigs is not None else df

def window_intervals(ds, window: int, contigs=None) -> pd.DataFrame:
    check_contigs(ds, contigs)
    parts = []
    for c, L in zip(ds.contig_id.values, ds.contig_length.values):
        if contigs is None or c in contigs:
            s = np.arange(0, int(L), window)
            parts.append(pd.DataFrame({"contig": c, "start": s, "end": np.minimum(s + window, int(L))}))
    return pd.concat(parts, ignore_index=True)