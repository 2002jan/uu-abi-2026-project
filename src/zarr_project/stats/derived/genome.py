import xarray as xr

from zarr_project.stats.models import ContigParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request


@derived(requires=lambda p: {
    "contig": Request.of("contig_mean", p),
    "genome": Request.of("sample_mean")
})
def relative_coverage(contig: xr.DataArray, genome: xr.DataArray, params: ContigParams) -> xr.DataArray:
    rel = contig / genome.sel(sample=contig.sample)
    return rel.drop_vars("reference", errors="ignore").rename("relative_coverage")