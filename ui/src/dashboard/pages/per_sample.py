import hvplot.pandas  # noqa: F401
import hvplot.xarray  # noqa: F401
import panel as pn
import param

from dashboard.pages import Page, Tab
from zarr_project.stats.request import Request


class PerSamplePage(Page):
    title = "Per sample (QC)"
    order = 1


@PerSamplePage.tab(title="Mean")
class Mean(Tab):
    order = 1

    def requests(self) -> list[Request]:
        return [Request.of("sample_mean")]

    def view(self, res):
        avg = self.state.show(res["sample_mean"])
        avg = self.state.with_groups(avg)
        avg = avg.sortby(avg)

        height = max(30 * avg.sizes["sample"], 200)

        return (avg.hvplot.barh(
            ylim=(0, float(avg.max()) * 1.12),
            x="sample",
            y="sample_mean",
            c="group",
            title="Avg depth per sample",
            xlabel="Sample",
            ylabel="Avg depth",
            height=height,
            responsive=True,
            cmap=self.state.colors()
        ).opts(
            tools=["hover"],
            default_tools=[]
        ) * avg.hvplot.labels(
            x="sample",
            y="sample_mean",
            text="sample_mean",
            hover=False,
            text_align="left",
            xoffset=4,
            text_color="#777",
            responsive=True,
        )).opts(shared_axes=False)

@PerSamplePage.tab(title="Median")
class Median(Tab):
    order = 2

    def requests(self) -> list[Request]:
        return [Request.of("median_depth")]

    def view(self, res):
        med = self.state.show(res["median_depth"])
        med = med.assign(group=self.state.grouping.of(med["sample"]))
        med = med.sort_values(by=["depth", "group", "sample"])

        height = max(30 * len(med), 200)

        return (med.hvplot.barh(
            ylim=(0, med["depth"].max() * 1.12),
            x="sample",
            y="depth",
            c="group",
            title="Median depth per sample",
            xlabel="Sample",
            ylabel="Median depth",
            height=height,
            responsive=True,
            cmap=self.state.colors()
        ).opts(
            tools=["hover"],
            default_tools=[]
        ) * med.hvplot.labels(
            x="sample",
            y="depth",
            text="depth",
            hover=False,
            text_align="left",
            xoffset=4,
            text_color="#777",
            responsive=True,
        )).opts(shared_axes=False)


@PerSamplePage.tab(title="Breadth of Coverage")
class BreadthOfCoverage(Tab):
    order = 3
    depth = param.Selector(default=1, objects=[1, 2, 5, 10, 20])
    max_x = param.Integer(default=20, bounds=(2, 100))

    def requests(self) -> list[Request]:
        return [Request.of("breadth")]

    def line(self, res):
        boc = self.state.show(res["breadth"])
        boc = boc.sel(depth_value=slice(1, self.max_x))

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
        boc = self.state.show(res["breadth"]).sel(depth_value=self.depth)
        boc = self.state.with_groups(boc)
        boc = boc.sortby(boc, ascending=True)

        height = max(30 * boc.sizes["sample"], 200)

        return (boc.hvplot.barh(
            ylim=(0, float(boc.max()) * 1.12),
            x="sample",
            y="breadth",
            c="group",
            xlabel="Sample",
            ylabel="Fraction of genome covered",
            title=f"Breadth of coverage at ≥{self.depth}x",
            height=height,
            responsive=True,
            cmap=self.state.colors()
        ).opts(
            tools=["hover"],
            default_tools=[]
        ) * boc.hvplot.labels(
            x="sample",
            y="breadth",
            text="breadth",
            hover=False,
            text_align="left",
            xoffset=4,
            text_color="#777",
            responsive=True,
        )).opts(shared_axes=False)

    def __panel__(self):
        return pn.Column(
            pn.layout.Divider(),
            pn.ui.IntSlider.from_param(self.param.max_x, label="Depth range"),
            self.bound(self.line, "max_x"),
            pn.layout.Divider(),
            pn.ui.RadioButtonGroup.from_param(self.param.depth, label="Select depth (x)"),
            self.bound(self.bar, "depth"),         # the bound _render → view(res)
        )