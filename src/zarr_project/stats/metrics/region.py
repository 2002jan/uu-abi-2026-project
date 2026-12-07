import numpy as np
import pandas as pd
import pbzarr

from zarr_project.stats.models import RegionParams
from zarr_project.stats.registry import metric

AUTO_MAX_BP = 2_000_000

def _span(p: RegionParams) -> int | None:
    try:
        q = pbzarr.parse_region(p.region)
    except ValueError:
        return None

    return None if q.start is None or q.end is None else q.end - q.start

@metric(version=1, cache=False, auto=lambda p: (_span(p) or AUTO_MAX_BP + 1) <= AUTO_MAX_BP)
def region_depth(ds, params: RegionParams):
    """Depth in a region; regions longer than max_points are averaged into max_points bins."""
    q = pbzarr.parse_region(params.region)                    # "LG3" → start=end=None
    length_of = dict(zip(ds.contig_id.values.tolist(), ds.contig_length.values.tolist()))

    if q.contig not in length_of:
        raise ValueError(f"unknown contig {q.contig!r}")

    start = q.start or 0
    end: int = min(q.end if q.end is not None else length_of[q.contig], length_of[q.contig])

    if end - start <= params.max_points:
        out = pbzarr.region(ds.depth, f"{q.contig}:{start}-{end}").swap_dims(position="pos")
        bin_bp = 1
    else:
        bin_bp = -(-(end - start) // params.max_points)
        s = np.arange(start, end, bin_bp)
        iv = pd.DataFrame({"contig": q.contig, "start": s, "end": np.minimum(s + bin_bp, end)})
        out = pbzarr.reduce_regions(ds.depth, iv, "mean")
        out = out.assign_coords(pos=("region", s)).swap_dims(region="pos")

    out = out.drop_vars(["position", "region", "region_contig", "region_start", "region_end", "reference"], errors="ignore")
    out.attrs.update(contig=q.contig, start=int(start), end=int(end), bin=int(bin_bp))
    return out.transpose("pos", "sample")