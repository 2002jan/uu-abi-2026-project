import pandas as pd
import xarray as xr

from zarr_project.stats.models import ContigParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request

CONTIG_WINDOW = 200_000

@derived(requires=lambda p: {
    "contig": Request.of("contig_mean", p),
    "genome": Request.of("sample_mean")
})
def relative_coverage(contig: xr.DataArray, genome: xr.DataArray, params: ContigParams) -> xr.DataArray:
    rel = contig / genome.sel(sample=contig.sample)
    return rel.drop_vars("reference", errors="ignore").rename("relative_coverage")

@derived(version=2, requires=lambda p: {
  "binned": Request.of("binned_depth", window=CONTIG_WINDOW, samples=p.samples, contigs=p.contigs)
})
def contig_mean(binned: xr.DataArray, params: ContigParams) -> xr.DataArray:
    length = (binned.region_end - binned.region_start).astype("float64")
    num = (binned * length).groupby("region_contig").sum()
    den = length.groupby("region_contig").sum()

    order = pd.unique(binned.region_contig.values)
    ends = binned.region_end.groupby("region_contig").max().sel(region_contig=order)
    out = (num / den).sel(region_contig=order).rename(region_contig="region").drop_vars("region")
    return out.assign_coords(
        region_contig=("region", order),
        region_start=("region", [0] * len(order)),
        region_end=("region", ends.values)
    ).transpose("region", "sample").rename("contig_mean")