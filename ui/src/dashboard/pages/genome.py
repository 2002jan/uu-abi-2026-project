import hvplot.pandas  # noqa: F401
import hvplot.xarray  # noqa: F401
import panel as pn
import param

from dashboard.filters import ContigFilter
from dashboard.pages import Page, Tab
from dashboard.plots import by_contig
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class GenomePage(Page):
    title = "Genome"
    order = 2


@GenomePage.tab(title="Per contig")
class PerContig(Tab):
    order = 1

    def requests(self) -> list[Request]:
        return [Request.of("contig_mean")]

    def view(self, res: Results):
        da = by_contig(self.state.show(res["contig_mean"]))
        df = da.to_dataframe().reset_index()

        return df.hvplot.box(
            y="contig_mean",
            by="contig",
            ylabel="Mean depth",
            title="Mean depth per contig (one point per sample)",
            rot=90,
            responsive=True,
            height=500
        )

@GenomePage.tab(title="Relative coverage")
class RelativeCoverage(Tab):
    order = 2
    spread = param.Number(default=0.5, bounds=(0.1, 1.0), step=0.1, label="Color range +/- around 1")

    def requests(self) -> list[Request]:
        return [Request.of("relative_coverage")]

    def view(self, res: Results):
        da = by_contig(self.state.show(res["relative_coverage"]))
        order = sorted(da.sample.values, key=lambda s: (self.state.grouping.of([s])[0], s))
        df = da.sel(sample=order).to_dataframe().reset_index()

        return df.hvplot.heatmap(
            x="contig",
            y="sample",
            C="relative_coverage",
            cmap="RdBu_r",
            clim=(1 - self.spread, 1 + self.spread),
            responsive=True,
            height=max(20 * len(order), 300),
            title="Contig depth / genome-wide depth",
            rot=90,
        )

@GenomePage.tab(title="Single contig")
class SingleContig(ContigFilter, Tab):
    order = 3

    def requests(self) -> list[Request]:
        if self.contig is None:
            return []

        return [Request.of("contig_mean", contigs=(self.contig,), samples=self.state.samples_param())]

    def view(self, res: Results):
        if self.contig is None:
            return pn.pane.Markdown("Select a contig.")

        da = by_contig(res[self.requests()[0]])
        da = self.state.with_groups(da).squeeze("contig")
        da = da.sortby(da)

        height = max(30 * da.sizes["sample"], 200)

        return da.hvplot.barh(
            x="sample",
            y="contig_mean",
            c="group",
            title=f"Mean depth on {self.contig}",
            responsive=True,
            height=height,
            cmap=self.state.colors()
        ).opts(
            tools=["hover"],
            default_tools=[]
        )
