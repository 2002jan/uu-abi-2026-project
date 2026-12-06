
import param
import xarray as xr

from zarr_project.stats.results import Results


class AppState(param.Parameterized):
    data = param.ClassSelector(class_=xr.Dataset, allow_None=True, default=None)
    stats = param.ClassSelector(class_=Results, allow_None=True, default=None)
