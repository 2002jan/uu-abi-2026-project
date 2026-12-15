import holoviews as hv
import hvplot.pandas  # noqa: F401
import numpy as np
import pandas as pd
import panel as pn

from dashboard.filters import ContigFilter
from dashboard.pages import Page, Tab
from zarr_project.stats.derived.sex import AUTOSOMAL, _log2, _table
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results

CLASS_COLORS = {AUTOSOMAL: "lightgrey", "X/Z-like": "#ff7f0e", "Y/W-like": "#2ca02c"}
HELP = ("**Heterogametic** samples have one copy of the X/Z (ZW females in birds and butterflies, "
        "XY males in mammals), so their coverage there is half: log2 ≈ −1.")


def no_sex_groups(calls: pd.DataFrame):
    if calls.heterogametic.any() and not calls.heterogametic.all():
        return None
    return pn.ui.Alert(
        objects="No sex chromosomes found: no contig has two coverage levels (one group near half of the other)",
        severity="info")


class SexPage(Page):
    title = "Sex chromosomes"
    order = 5


@SexPage.tab(title="Calls")
class Calls(Tab):
    order = 1

    def requests(self) -> list[Request]:
        return [Request.of("sex_calls"), Request.of("contig_mean")]

    def view(self, res: Results):
        calls = res["sex_calls"]

        if (alert := no_sex_groups(calls)) is not None:
            return alert

        contigs = calls.attrs["sex_contigs"]
        df, _ = _table(res["contig_mean"])
        autos = [c for c in df.index if c not in contigs]
        log2 = _log2(df, autos).loc[contigs].mean()

        t = calls.assign(log2_on_sex_contigs=log2.reindex(calls["sample"]).round(3).values)
        t["call"] = np.where(t.heterogametic, "heterogametic", "homogametic")
        t = t[t["sample"].isin(self.state.selected() or t["sample"])].sort_values("log2_on_sex_contigs")

        bars = t.hvplot.bar(
            x="sample",
            y="log2_on_sex_contigs",
            c="call",
            cmap={"heterogametic": "#d62728", "homogametic": "#1f77b4"},
            rot=90,
            responsive=True,
            height=400,
            ylabel="log2 coverage vs autosomes",
            title=f"Coverage on {', '.join(contigs)}"
        ).opts(tools=["hover"])

        lines = hv.HLine(0).opts(color="grey", line_dash="dashed") * hv.HLine(-1).opts(color="grey", line_dash="dotted")
        n_het = int(t.heterogametic.sum())

        return pn.Column(
            pn.pane.Markdown(f"{HELP}\n\nSex contigs: **{', '.join(contigs)}**, "
                             f"{n_het} heterogametic, {len(t) - n_het} homogametic."),
            (bars * lines).opts(responsive=True, height=400),
            pn.widgets.Tabulator(t[["sample", "call", "frac_low", "log2_on_sex_contigs"]], show_index=False,
                                 pagination="local", page_size=20, sizing_mode="stretch_width")
        )


@SexPage.tab(title="Contigs")
class Contigs(Tab):
    order = 2

    def requests(self) -> list[Request]:
        return [Request.of("sex_calls"), Request.of("sex_linked")]

    def view(self, res: Results):
        if (alert := no_sex_groups(res["sex_calls"])) is not None:
            return alert

        t = res["sex_linked"]

        scatter = t.hvplot.scatter(
            x="hom_log2",
            y="het_log2",
            c="class",
            cmap=CLASS_COLORS,
            hover_cols=["contig", "length", "p"],
            size=60,
            responsive=True,
            height=500,
            xlabel="homogametic median log2",
            ylabel="heterogametic median log2",
            title="Per-contig coverage of two groups (X/Z sit near (0, -1))"
        ).opts(tools=["hover"])

        diag = hv.Slope(1, 0).opts(color="grey", line_dash="dashed")

        return pn.Column(
            (scatter * diag).opts(responsive=True, height=500),
            pn.widgets.Tabulator(
                t.sort_values("p"),
                show_index=False,
                pagination="local",
                page_size=15,
                sizing_mode="stretch_width",
                header_filters=True
            )
        )


def longest_run(flags: pd.Series) -> int:
    runs = (flags != flags.shift()).cumsum()
    return int(flags.groupby(runs).sum().max()) if flags.any() else 0


@SexPage.tab(title="Along contigs")
class AlongContig(ContigFilter, Tab):
    order = 3

    def requests(self) -> list[Request]:
        return [Request.of("sex_calls"), Request.of("sex_windows")]

    def view(self, res: Results):
        if (alert := no_sex_groups(res["sex_calls"])) is not None:
            return alert

        w = res["sex_windows"]
        size = int((w.end - w.start).max())
        g = w.groupby("contig", sort=False)

        summary = pd.DataFrame({
            "windows": g.size(),
            "frac_X/Z": g["class"].apply(lambda c: (c == "X/Z-like").mean()).round(3),
            "longest_X/Z_run_Mb": g["class"].apply(lambda c: longest_run(c == "X/Z-like") * size / 1e6),
            "frac_Y/W": g["class"].apply(lambda c: (c == "Y/W-like").mean()).round(3),
        }).reset_index().sort_values("longest_X/Z_run_Mb", ascending=False)

        c = w[w.contig == self.contig].assign(Mb=lambda d: (d.start + d.end) / 2e6)
        lines = (
                c.hvplot.line(x="Mb", y="hom_log2", label="homogametic", color="#1f77b4", responsive=True, height=350)
                * c.hvplot.line(x="Mb", y="het_log2", label="heterogametic", color="#d62728", responsive=True, height=350)
                * hv.HLine(0).opts(color="grey", line_dash="dashed")
                * hv.HLine(-1).opts(color="grey", line_dash="dotted")
        ).opts(
            responsive=True,
            height=350,
            ylabel="median log2 coverage",
            xlabel=f"{self.contig} (Mb)",
            title=f"{self.contig}: {size // 1000} kb windows",
            legend_position="bottom_right"
        )

        return pn.Column(
            lines,
            pn.pane.Markdown("Contigs ranked by their longest X/Z-like stretch "
                             "(partly sex-linked contigs have a long run but a low fraction):"),
            pn.widgets.Tabulator(
                summary,
                show_index=False,
                pagination="local",
                page_size=10,
                sizing_mode="stretch_width"
            )
        )
