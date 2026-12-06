import hvplot.pandas  # noqa: F401
import hvplot.xarray  # noqa: F401
import panel as pn
import param
import xarray as xr

from dashboard.pages import Page, Tab
from zarr_project.stats.derived.distribution import (
    breadth,
    median_depth,
)
from zarr_project.stats.models import HistogramParams
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class PerSamplePage(Page):
    title = "Per sample (QC)"
    order = 1


@PerSamplePage.tab(title="Mean")
class Mean(Tab):
    order = 1

    def requests(self) -> list[Request]:
        return [Request.of("sample_mean")]

    def view(self, res):
        avg_in = res["sample_mean"].sortby(res["sample_mean"])

        return (avg_in.hvplot.barh(
            x="sample",
            y="sample_mean",
            title="Avg depth per sample",
            xlabel="Sample",
            ylabel="Avg depth",
            height=800,
            responsive=True,
        ).opts(
            tools=["hover"],
            default_tools=[]
        ) * avg_in.hvplot.labels(
            x="sample",
            y="sample_mean",
            text="sample_mean",
            hover=False,
            text_align="right",
            text_color="white",
            responsive=True,
        )).opts(shared_axes=False)

@PerSamplePage.tab(title="Median")
class Median(Tab):
    order = 2

    def requests(self) -> list[Request]:
        return [Request.of("median_depth")]

    def view(self, res):
        med_in = res["median_depth"].sort_values(by=["depth"])

        return (med_in.hvplot.barh(
            x="sample",
            y="depth",
            title="Median depth per sample",
            xlabel="Sample",
            ylabel="Median depth",
            height=800,
            responsive=True,
        ).opts(
            tools=["hover"],
            default_tools=[]
        ) * med_in.hvplot.labels(
            x="sample",
            y="depth",
            text="depth",
            hover=False,
            text_align="right",
            text_color="white",
            responsive=True,
        )).opts(shared_axes=False)


@PerSamplePage.tab(title="Breadth of Coverage")
class BreadthOfCoverage(Tab):
    order = 3
    depth = param.Selector(default=1, objects=[1, 2, 5, 10, 20])
    max_x = param.Integer(default=20, bounds=(2, 100))
    samples = param.ListSelector(default=[])

    def requests(self) -> list[Request]:
        return [Request.of("breadth")]

    def _selected(self, res):
        return res["breadth"].sel(sample=self.samples) if self.samples else res["breadth"]

    @param.depends("state.data", watch=True, on_init=True)
    def _samples(self):
        self.param.samples.objects = [] if self.state.data is None else self.state.data.sample.values.tolist()
        self.samples = []

    def line(self, res):
        boc = self._selected(res).sel(depth_value=slice(1, self.max_x))

        return boc.hvplot.line(
            x="depth_value",
            by="sample",
            responsive=True,
            height=600,
            xlabel="Minimum depth (x)",
            ylabel="Fraction of genome covered",
            title="Breadth of coverage",
            hover_cols=["sample"],
            legend=False,
        ).opts(
            tools=["hover"],
            default_tools=[]
        )

    def bar(self, res):
        boc = self._selected(res).sel(depth_value=self.depth)
        boc = boc.sortby(boc, ascending=True)

        height = max(30 * boc.sizes["sample"], 200)

        return (boc.hvplot.barh(
            x="sample",
            y="breadth",
            xlabel="Sample",
            ylabel="Fraction of genome covered",
            title=f"Breadth of coverage at ≥{self.depth}x",
            height=height,
            responsive=True,
        ).opts(
            tools=["hover"],
            default_tools=[]
        ) * boc.hvplot.labels(
            x="sample",
            y="breadth",
            text="breadth",
            hover=False,
            text_align="right",
            text_color="white",
            responsive=True,
        )).opts(shared_axes=False)

    def __panel__(self):
        return pn.Column(
            pn.ui.MultiChoice.from_param(self.param.samples, label="Filter by samples"),
            pn.layout.Divider(),
            pn.ui.IntSlider.from_param(self.param.max_x, label="Depth range"),
            self.bound(self.line, "samples", "max_x"),
            pn.layout.Divider(),
            pn.ui.RadioButtonGroup.from_param(self.param.depth, label="Select depth (x)"),
            self.bound(self.bar, "samples", "depth"),         # the bound _render → view(res)
        )