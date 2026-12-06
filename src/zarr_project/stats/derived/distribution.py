import pandas as pd
import xarray as xr

from zarr_project.stats.models import HistogramParams
from zarr_project.stats.registry import derived
from zarr_project.stats.request import Request


@derived(requires=lambda p: {"hist": Request.of("sample_histogram", p)})
def median_depth(hist: xr.DataArray, params: HistogramParams) -> pd.DataFrame:
    cdf = hist.cumsum("depth_value")
    n = cdf.isel(depth_value=-1)
    lo = (cdf > (n - 1) // 2).argmax("depth_value")
    hi = (cdf > n // 2).argmax("depth_value")
    median = (lo + hi) / 2

    return median.to_dataframe(name="depth").reset_index()


@derived(requires=lambda p: {"hist": Request.of("sample_histogram", p)})
def breadth(hist: xr.DataArray, params: HistogramParams) -> xr.DataArray:
    data =  hist.isel(depth_value=slice(None, None, -1)).cumsum(dim="depth_value").isel(depth_value=slice(None, None, -1))
    sums = hist.sum("depth_value")
    return (data / sums).rename("breadth")
