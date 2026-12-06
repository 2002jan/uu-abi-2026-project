import pbzarr

from zarr_project.stats.metrics._subset import (
    apply_subset,
    contig_intervals,
    window_intervals,
)
from zarr_project.stats.models import BinnedParams, ContigParams
from zarr_project.stats.registry import metric


@metric(version=1)
def contig_mean(ds, params: ContigParams):
    """Mean depth per contig and sample."""
    ds = apply_subset(ds, params)
    return pbzarr.reduce_regions(ds.depth, contig_intervals(ds, params.contigs), "mean")

@metric(version=1)
def binned_depth(ds, params: BinnedParams):
    """Mean depth in fixed windows (windows stop at contig ends)."""
    ds = apply_subset(ds, params)
    return pbzarr.reduce_regions(ds.depth, window_intervals(ds, params.window, params.contigs), "mean")