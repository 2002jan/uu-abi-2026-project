import pbzarr

from zarr_project.stats.metrics._subset import (
    apply_subset,
    contig_intervals,
    window_intervals,
)
from zarr_project.stats.models import BinnedParams, ContigParams
from zarr_project.stats.registry import metric

READ_WINDOW = 1_000_000

@metric(version=1)
def contig_mean(ds, params: ContigParams):
    """Mean depth per contig and sample."""
    ds = apply_subset(ds, params)
    contigs = contig_intervals(ds, params.contigs).reset_index(drop=True)

    w = pbzarr.reduce_regions(ds.depth, window_intervals(ds, READ_WINDOW, params.contigs), "mean")

    length = (w.region_end - w.region_start).astype("float64")
    num = (w*length).groupby("region_contig").sum()
    den = length.groupby("region_contig").sum()
    out = (num / den).sel(region_contig=list(contigs.contig))

    out = out.rename(region_contig="region").drop_vars("region")

    return out.assign_coords(
        region_contig=("region", contigs.contig.values),
        region_start=("region", contigs.start.values),
        region_end=("region", contigs.end.values),
    ).transpose("region", "sample")

@metric(version=1)
def binned_depth(ds, params: BinnedParams):
    """Mean depth in fixed windows (windows stop at contig ends)."""
    ds = apply_subset(ds, params)
    return pbzarr.reduce_regions(ds.depth, window_intervals(ds, params.window, params.contigs), "mean")