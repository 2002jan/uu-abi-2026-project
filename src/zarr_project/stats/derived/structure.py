import xarray as xr
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

from zarr_project.stats.models import PcaParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request


@derived(requires=lambda p: {
    "binned": Request.of("binned_depth", window=p.window, samples=p.samples, contigs=p.contigs),
    "genome": Request.of("sample_mean")
})
def pca(binned: xr.DataArray, genome: xr.DataArray, params: PcaParams):
    rel = binned / genome.sel(sample=binned.sample)
    X = StandardScaler().fit_transform(rel.transpose("sample", "region").values)
    n = min(params.n_components, *X.shape)
    model = PCA(n_components=n).fit(X)
    return xr.DataArray(
        model.transform(X),
        dims=("sample", "component"),
        coords={
            "sample": binned.sample,
            "component": [f"PC{i+1}" for i in range(n)],
            "explained": ("component", model.explained_variance_ratio_)
        },
        name="pca"
    )