import pbzarr

from zarr_project.stats.metrics._subset import (
    apply_subset,
    window_intervals,
)
from zarr_project.stats.models import BinnedParams
from zarr_project.stats.registry import metric


@metric(version=1)
def binned_depth(ds, params: BinnedParams):
    """Mean depth in fixed windows (windows stop at contig ends)."""
    ds = apply_subset(ds, params)
    return pbzarr.reduce_regions(ds.depth, window_intervals(ds, params.window, params.contigs), "mean")