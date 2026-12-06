import xarray as xr
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

from zarr_project.stats.models import PcaParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request


@derived(requires=lambda p: {"binned": Request.of("binned_depth", window=p.window, samples=p.samples, contigs=p.contigs)})
def pca(binned: xr.DataArray, params: PcaParams):
    X = StandardScaler().fit_transform(binned.transpose("sample", "region").values)
    model = PCA(n_components=params.n_components).fit(X)
    return xr.DataArray(
        model.transform(X),
        dims=("sample", "component"),
        coords={
            "sample": binned.sample,
            "explained": ("component", model.explained_variance_ratio_)
        }
    )