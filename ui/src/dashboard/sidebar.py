
import panel as pn
import param

import zarr_project as zp
import zarr_project.data
from dashboard.utils.state import AppState
from zarr_project.data import load_dataset


class Sidebar(param.Parameterized):
    state = param.ClassSelector(class_=AppState, allow_None=False)

    def __init__(self, **params):
        super().__init__(**params)

        self._dataset_selector = pn.ui.RadioButtonGroup(label='Select dataset', value=None, options=self._get_datasets(), orientation="vertical")
        self._dataset_selector.param.watch(lambda e: self._set_dataset(e.new), "value")
        self._set_dataset(self._dataset_selector.value)

    def _set_dataset(self, path):
        self.state.param.update(path=path, data=load_dataset(path) if path else None)

    def _get_datasets(self):
        datasets = zp.data.get_datasets()
        datasets = {d.stem: d for d in datasets}

        return datasets

    @param.depends("state.warnings")
    def _warnings(self):
        if not self.state.warnings:
            return None
        return pn.ui.Alert(objects="\n".join(f"- {w}" for w in self.state.warnings), severity="warning")

    def __panel__(self):
        return pn.Column(
            self._dataset_selector,
            pn.layout.Divider(),
            pn.ui.Select.from_param(self.state.param.grouping, label="Grouping"),
            pn.ui.MultiChoice.from_param(self.state.param.groups, label="Groups", placeholder="All groups"),
            pn.ui.MultiChoice.from_param(self.state.param.samples, label="Samples", placeholder="All samples"),
            pn.ui.Select.from_param(self.state.param.annotation, label="Annotation"),
            self._warnings
        )
