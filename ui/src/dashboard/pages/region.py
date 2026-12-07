import holoviews as hv
import hvplot.xarray  # noqa:F401
import panel as pn
import param

from dashboard.filters import RegionFilter
from dashboard.pages import Page, Tab
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class RegionPage(RegionFilter, Page):
    title = "Region"
    order = 4

    def header(self):
        def error(*_):
            e = self.region_error()
            return pn.pane.Alert(e, alert_type="danger") if e else None

        return pn.bind(error, self.param.region, self.state.param.data)


class RegionTab(Tab):
    relative = param.Boolean(default=True, label="Divide by each sample's genome mean")

    def requests(self) -> list[Request]:
        if self.page.region_error():
            return []
        return [
            Request.of("region_depth", region=self.page.region),
            Request.of("sample_mean")
        ]

    def _render(self, *args, view=None):
        if self.page.region_error():
            return None

        return super()._render(*args, view=view)

    def depth(self, res: Results):
        d = res[self.requests()[0]]
        if self.relative:
            d = (d / res["sample_mean"].sel(sample=d.sample)).drop_vars("reference", errors="ignore")

        return self.state.with_groups(self.state.show(d)).rename("depth")

    def subtitle(self, res: Results) -> str:
        a = res[self.requests()[0]].attrs
        span = f"{a['contig']}:{a['start']:,}-{a['end']:,}"
        return span + ("" if a['bin'] == 1 else f" (mean of {a['bin']:,} bp bins)")

    def line(self, da, **kw):
        return da.hvplot.line(x="pos", responsive=True, height=500, **kw)

    @property
    def ylabel(self):
        return "Depth / genome mean" if self.relative else "Depth"


@RegionPage.tab(title="By group")
class ByGroup(RegionTab):
    order = 1

    def view(self, res: Results):
        mean = self.depth(res).groupby("group").mean("sample")
        colors = self.state.colors()
        lines = [self.line(mean.sel(group=g), label=g, color=colors.get(g, "grey")) for g in mean.group.values]
        return hv.Overlay(lines).opts(
            legend_position="right",
            ylabel=self.ylabel,
            xlabel="Position",
            title=f"Mean per group, {self.subtitle(res)}"
        )


@RegionPage.tab(title="Samples")
class Samples(RegionTab):
    order = 2
    n = param.Integer(default=5, bounds=(1, 20), label="Highlight N samples")
    rank = param.Selector(default="lowest", objects=["lowest", "highest"], label="Ranked by mean depth")

    def view(self, res: Results):
        d = self.depth(res)
        means = d.mean("pos").to_series().sort_values(ascending=self.rank == "lowest")
        top = list(means.index[: self.n])
        colors = self.state.colors()
        group_of = dict(zip(d.sample.values.tolist(), d.group.values.tolist()))

        background = [self.line(d.sel(sample=s), color="lightgrey", line_width=1)
                      for s in d.sample.values if s not in top]
        highlight = [self.line(d.sel(sample=s), label=s, line_width=2, color=colors.get(group_of[s], "black"))
                     for s in top]
        plot = hv.Overlay(background + highlight).opts(
            legend_position="right", ylabel=self.ylabel, xlabel="Position",
            title=f"{self.rank.capitalize()} {self.n} samples, {self.subtitle(res)}")

        table = means.rename("mean").reset_index()
        table["group"] = table["sample"].map(group_of)
        table["highlighted"] = table["sample"].isin(top)
        return pn.Column(plot, pn.widgets.Tabulator(table[["sample", "group", "mean", "highlighted"]],
                                                    show_index=False, pagination="local", page_size=10,
                                                    sizing_mode="stretch_width"))
