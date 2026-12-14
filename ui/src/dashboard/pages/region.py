import holoviews as hv
import hvplot.xarray  # noqa:F401
import numpy as np
import pandas as pd
import panel as pn
import param
from bokeh.models.formatters import NumeralTickFormatter

from dashboard.filters import RegionFilter
from dashboard.pages import Page, Tab
from zarr_project.annotations import overlapping, unknown_contigs
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class RegionPage(RegionFilter, Page):
    title = "Region"
    order = 4

    def header(self):
        deps = (self.param.region, self.state.param.data)
        message = lambda *_: self.region_error() or "" # noqa: E731

        return pn.ui.Alert(
            object=pn.bind(message, *deps),
            severity="error",
            visible=pn.bind(lambda *a: bool(message(*a)), *deps)
        )


class RegionTab(Tab):
    relative = param.Boolean(default=True, label="Divide by each sample's genome mean")
    shade = param.Boolean(default=True, label="Shade genes / exons")

    def features(self, res: Results) -> pd.DataFrame | None:
        f = self.state.features()
        if f is None:
            return None

        a = res[self.requests()[0]].attrs
        return overlapping(f, a["contig"], a["start"], a["end"])

    def spans(self, res: Results) -> list:
        f = self.features(res) if self.shade else None
        if f is None or f.empty:
            return []

        genes = f[f.type == "gene"][["start", "end"]].to_numpy()
        exons = f[f.type == "exon"][["start", "end"]].drop_duplicates().to_numpy()

        return [
            hv.VSpans(genes).opts(color="#1f77b4", alpha=0.08, line_alpha=0),
            hv.VSpans(exons).opts(color="#1f77b4", alpha=0.2, line_alpha=0),
        ]

    def requests(self) -> list[Request]:
        if self.page.region_error():
            return []

        reqs = [
            Request.of("region_depth", region=self.page.region),
        ]

        if self.relative:
            reqs.append(Request.of("sample_mean"))

        return reqs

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
        return da.hvplot.line(x="pos", responsive=True, height=500, xformatter=NumeralTickFormatter(format="0,0"), **kw)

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
        return hv.Overlay(self.spans(res) + lines).opts(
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
        plot = hv.Overlay(self.spans(res) + background + highlight).opts(
            legend_position="right", ylabel=self.ylabel, xlabel="Position",
            title=f"{self.rank.capitalize()} {self.n} samples, {self.subtitle(res)}")

        table = means.rename("mean").reset_index()
        table["group"] = table["sample"].map(group_of)
        table["highlighted"] = table["sample"].isin(top)
        return pn.Column(plot, pn.widgets.Tabulator(table[["sample", "group", "mean", "highlighted"]],
                                                    show_index=False, pagination="local", page_size=10,
                                                    sizing_mode="stretch_width"))

@RegionPage.tab(title="Genes")
class Genes(RegionTab):
    order = 3

    def options(self) -> list[str]:
        return ["relative"]

    def view(self, res: Results):
        f = self.state.features()

        if f is None:
            return pn.ui.Alert(object="Pick an **Annotation** in the sidebar", severity="info")

        unknown = unknown_contigs(f, self.state.data.contig_id.values)
        note = None

        if len(unknown):
            top = ", ".join(f"{c} ({n})" for c, n in unknown.head(5).items())
            note = pn.ui.Alert(object=
               f"{unknown.sum():,} features are on {len(unknown)} contigs this dataset doesn't have "
               f"(e.g. {top}). they are never shown.",
               severity="warning"
            )

        feats = self.features(res)
        genes = feats[feats.type == "gene"].copy()

        if genes.empty:
            return pn.Column(note, pn.pane.Markdown(f"No genes in {self.subtitle(res)}."))

        exons = feats[feats.type == "exon"]
        mrna_gene = dict(zip(feats[feats.type == "mRNA"].id, feats[feats.type == "mRNA"].parent))
        genes["exons"] = genes.id.map(exons.parent.map(mrna_gene).value_counts()).fillna(0).astype(int)
        genes["length"] = genes.end - genes.start

        d = self.depth(res)
        mean = d.groupby("group").mean("sample") if "group" in d.coords else d.mean("sample").expand_dims(group=["all"])
        m = mean.transpose("pos", "group").values

        cs = np.vstack([np.zeros((1, m.shape[1])), np.nancumsum(m, axis=0)])
        pos = d.pos.values
        i0 = np.searchsorted(pos, genes.start.values, side="right") - 1
        i1 = np.searchsorted(pos, genes.end.values, side="left")
        i0 = np.clip(i0, 0, len(pos) - 1)
        i1 = np.maximum(i1, i0 + 1)
        means = (cs[i1] - cs[i0]) / (i1 - i0)[:, None]

        for j, g in enumerate(mean.group.values):
            genes[f"mean {g}"] = means[:, j].round(3)

        cols = ["id", "name", "start", "end", "length", "strand", "exons", "note"] + [c for c in genes if
                                                                                      c.startswith("mean ")]
        table = pn.widgets.Tabulator(genes[cols].rename(columns={"start": "start (0-based)"}), show_index=False,
                                     pagination="local", page_size=15, sizing_mode="stretch_width",
                                     header_filters=True)
        title = pn.pane.Markdown(f"**{len(genes)} genes** in {self.subtitle(res)}. "
                                 f"Mean is {self.ylabel.lower()}, from the plotted (binned) depth.")
        return pn.Column(note, title, table)