from pathlib import Path

import pandas as pd
import param
import xarray as xr


class AppState(param.Parameterized):
    """App-level filters. Every tab will re-render when any of them change"""
    FILTERS = ("path", "samples", "grouping", "groups", "annotation")

    path = param.ClassSelector(class_=Path, allow_None=True, default=None)
    data = param.ClassSelector(class_=xr.Dataset, allow_None=True, default=None)
    samples = param.ListSelector(default=[], objects=[], label="Samples")
    grouping = param.Selector(default=None, objects=[None], allow_None=True)
    groups = param.ListSelector(default=[], objects=[])
    annotation = param.Selector(default=None, objects=[None], allow_None=True)

    @param.depends("data", watch=True)
    def _reset_samples(self):
        names = [] if self.data is None else self.data.sample.values.tolist()
        self.param.samples.objects = names
        self.samples = []

    @property
    def all_samples(self) -> list[str]:
        return list(self.param.samples.objects)

    def show(self, result: xr.DataArray | pd.DataFrame):
        if not self.samples:
            return result

        if isinstance(result, pd.DataFrame):
            return result[result["sample"].isin(self.samples)]

        return result.sel(sample=self.samples)

    def samples_param(self) -> tuple[str, ...] | None:
        if not self.samples or len(self.samples) == len(self.all_samples):
            return None

        return tuple(self.samples)
