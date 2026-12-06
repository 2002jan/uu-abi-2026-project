from pathlib import Path

import param
import xarray as xr

from zarr_project.stats.results import Results


class AppState(param.Parameterized):
    path = param.ClassSelector(class_=Path, allow_None=True, default=None)
    data = param.ClassSelector(class_=xr.Dataset, allow_None=True, default=None)
