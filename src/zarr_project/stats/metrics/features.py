import pbzarr

from zarr_project.annotations import feature_intervals
from zarr_project.stats.metrics._subset import apply_subset
from zarr_project.stats.models import FeatureParams
from zarr_project.stats.registry import metric


@metric(version=2)
def feature_coverage(ds, params: FeatureParams):
    ds = apply_subset(ds, params)
    iv = feature_intervals(params.annotation, params.feature, ds.contig_id.values.tolist(), params.contigs)
    out = pbzarr.reduce_regions(ds.depth, iv[["contig", "start", "end"]], "mean")

    return out.assign_coords(
        feature_id=("region", iv["id"].to_numpy(dtype=str)),
        gene=("region", iv["gene"].to_numpy(dtype=str)),
        note=("region", iv["note"].to_numpy(dtype=str))
    ).rename("feature_coverage")