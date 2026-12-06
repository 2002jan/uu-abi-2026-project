import numpy as np
import pandas as pd
import pbzarr

from zarr_project.stats.models import RegionParams
from zarr_project.stats.registry import metric


@metric(version=1, cache=False, auto=True)
def region_depth(ds, params: RegionParams):
    """Depth in a region; regions longer than max_points are averaged into max_points bins."""
    q = pbzarr.parse_region(params.region)                    # "LG3" → start=end=None
    length_of = dict(zip(ds.contig_id.values, ds.contig_length.values))

    if q.contig not in length_of:
        raise ValueError(f"unknown contig {q.contig!r}")

    start = q.start or 0
    end = q.end if q.end is not None else int(length_of[q.contig])
    if end - start <= params.max_points:
        return pbzarr.region(ds.depth, f"{q.contig}:{start}-{end}")
    step = -(-(end - start) // params.max_points)
    s = np.arange(start, end, step)
    iv = pd.DataFrame({"contig": q.contig, "start": s, "end": np.minimum(s + step, end)})
    return pbzarr.reduce_regions(ds.depth, iv, "mean")