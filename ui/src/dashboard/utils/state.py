from pathlib import Path

import holoviews as hv
import pandas as pd
import param
import xarray as xr

from zarr_project.annotations import annotation_files, parse_gff
from zarr_project.groupings import Grouping, grouping_files, load_groupings
from zarr_project.paths import DATA_DIR


class AppState(param.Parameterized):
    """App-level filters. Every tab will re-render when any of them change"""
    FILTERS = ("path", "samples", "grouping", "groups", "annotation")

    path = param.ClassSelector(class_=Path, allow_None=True, default=None)
    data = param.ClassSelector(class_=xr.Dataset, allow_None=True, default=None)
    samples = param.ListSelector(default=[], objects=[], label="Samples")
    grouping = param.Selector(default=None, objects=[None], allow_None=True, label="Grouping")
    groups = param.ListSelector(default=[], objects=[], label="Groups")
    annotation = param.Selector(default=None, objects=[None], allow_None=True, label="Annotation")
    warnings = param.List(default=[], precedence=-1)

    def __init__(self, **params):
        super().__init__(**params)
        self.param.annotation.objects = {"None": None, **{p.name: p for p in annotation_files(DATA_DIR)}}

    def features(self) -> pd.DataFrame | None:
        return parse_gff(self.annotation) if self.annotation else None

    @param.depends("data", watch=True)
    def _on_data(self):
        names = self.all_samples
        groupings, warnings = ([Grouping.from_prefix(names)], []) if names else ([], [])
        for f in grouping_files(DATA_DIR) if names else []:
            gs, w = load_groupings(f, names)
            groupings += gs
            warnings += w

        previous = self.grouping.name if self.grouping else None
        self.param.grouping.objects = {g.name: g for g in groupings}
        keep = next((g for g in groupings if g.name == previous), groupings[0] if groupings else None)

        self.param.update(grouping=keep, warnings=warnings)
        self._on_grouping()

    @param.depends("grouping", watch=True)
    def _on_grouping(self):
        self.param.groups.objects = self.grouping.groups() if self.grouping else []
        self.groups = []
        self._on_groups()

    @param.depends("groups", watch=True)
    def _on_groups(self):
        options = self.grouping.samples_in(self.groups) if self.grouping and self.groups else self.all_samples
        self.param.samples.objects = options
        self.samples = [s for s in self.samples if s in options]

    @property
    def all_samples(self) -> list[str]:
        return [] if self.data is None else self.data.sample.values.tolist()

    def selected(self) -> list[str]:
        if self.samples:
            return list(self.samples)

        if self.grouping and self.groups:
            return self.grouping.samples_in(self.groups)

        return []

    def show(self, result: xr.DataArray | pd.DataFrame):
        sel = self.selected()

        if not sel:
            return result

        if isinstance(result, pd.DataFrame):
            return result[result["sample"].isin(sel)]

        return result.sel(sample=sel)

    def samples_param(self) -> tuple[str, ...] | None:
        sel = self.selected()

        if not sel or len(sel) == len(self.all_samples):
            return None

        return tuple(sel)

    def with_groups(self, da: xr.DataArray):
        if self.grouping is None:
            return da

        return da.assign_coords(group=("sample", self.grouping.of(da.sample.values)))

    def colors(self) -> dict[str, str]:
        groups = self.grouping.groups() if self.grouping else []
        pallette = hv.Cycle("Category20").values
        return {g: pallette[i % len(pallette)] for i, g in enumerate(groups)}
