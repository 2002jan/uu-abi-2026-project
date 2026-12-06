import hvplot.pandas  # noqa: F401
import panel as pn
import param

from dashboard.pages import Page, Tab
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class PopulationPage(Page):
    title = "Population"
    order = 3

@PopulationPage.tab(title="PCA")
class Pca(Tab):
    order = 1
    # Compute options
    window = param.Selector(default=200_000, objects=[100_000, 200_000, 1_000_000], label="Window (bp)")
    n_components = param.Integer(default=4, bounds=(2, 10), label="Components")
    # View options
    pc_x = param.Integer(default=1, bounds=(1, 10), label="X axis PC")
    pc_y = param.Integer(default=2, bounds=(1, 10), label="Y axis PC")

    def _request(self) -> Request:
        return Request.of("pca", window=self.window, n_components=self.n_components, samples=self.state.samples_param())

    def requests(self) -> list[Request]:
        return [self._request()]

    def view(self, res: Results):
        pcs = res[self._request()]

        if pcs.sizes["sample"] < 3:
            return pn.pane.Markdown("PCA needs at least 3 samples")

        n = pcs.sizes["component"]
        x, y = min(self.pc_x, n), min(self.pc_y, n)
        explained = pcs.explained.values * 100

        df = pcs.to_pandas().reset_index()
        df["group"] = self.state.grouping.of(df["sample"])
        return df.hvplot.scatter(
            x=f"PC{x}",
            y=f"PC{y}",
            c="group",
            cmap=self.state.colors(),
            hover_cols=["sample"],
            size=120,
            responsive=True,
            height=600,
            xlabel=f"PC{x} ({explained[x - 1]:.1f}%)",
            ylabel = f"PC{y} ({explained[y - 1]:.1f}%)",
            title=f"PCA of relative depth in {self.window // 1000} kb windows",
        ).opts(
            tools=["hover"],
            default_tools=[]
        )