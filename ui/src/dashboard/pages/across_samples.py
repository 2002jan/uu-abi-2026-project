import hvplot.pandas  # noqa: F401
import hvplot.xarray  # noqa: F401

from dashboard.filters import ContigFilter
from dashboard.pages import Page, Tab
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class AcrossSamplesPage(ContigFilter, Page):
    title = "Across samples"
    order = 2

@AcrossSamplesPage.tab(title="Contig mean")
class ContigMean(Tab):
    def requests(self) -> list[Request]:
        return [Request.of("contig_mean", contigs=(self.page.contig, ), samples=self.state.samples_param())]

    def view(self, res: Results):
        da = res[self.requests()[0]].squeeze("region", drop=True)
        da = self.state.with_groups(da)

        height = max(30 * da.sizes["sample"], 200)

        return da.hvplot.barh(
            x="sample",
            y="contig_mean",
            c="group",
            title=f"Mean depth on {self.page.contig}",
            responsive=True,
            height=height,
            cmap=self.state.colors()
        ).opts(
            tools=["hover"],
            default_tools=[]
        )