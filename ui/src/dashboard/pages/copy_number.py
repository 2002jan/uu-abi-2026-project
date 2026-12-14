import holoviews as hv
import hvplot.pandas  # noqa: F401
import pandas as pd
import panel as pn
import param

from dashboard.filters import ContigFilter
from dashboard.pages import Page, Tab
from zarr_project.annotations import overlapping
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class CopyNumberPage(Page):
    title = "Copy number"
    order = 6

class CnvTab(Tab):
    threshold = param.Number(default=0.4, bounds=(0.1, 2.0), step=0.05, label="Call |log2 ratio| above")
    min_windows = param.Integer(default=3, bounds=(1, 50), label="Min windows")

    def _params(self):
        return dict(threshold=self.threshold, min_windows=self.min_windows)

@CopyNumberPage.tab(title="Segments")
class Segments(CnvTab):
    order = 1

    def requests(self) -> list[Request]:
        return [Request.of("cnv_segments", **self._params())]

    def view(self, res: Results):
        seg = self.state.show(res[self.requests()[0]])

        if seg.empty:
            return pn.pane.Markdown("No gained or lost segments with current settings")

        seg = seg.assign(
            group = self.state.grouping.of(seg["sample"]) if self.state.grouping else "",
            length_kb=(seg.end - seg.start) // 1000,
            region=[f"{c}:{s:,}-{e:,}" for c, s, e in zip(seg.contig, seg.start, seg.end)]
        )

        f = self.state.features()

        if f is not None:
            genes = f[f.type == "gene"]
            names = [overlapping(genes, c, s, e, types=("gene", ))["name"].tolist() for c, s, e in zip(seg.contig, seg.start, seg.end)]

            seg["genes"] = [len(n) for n in names]
            seg["gene_names"] = [", ".join(n[:5]) + (" ..." if len(n) > 5 else "") for n in names]

        per_group = seg.groupby(["contig", "start", "end", "type"]).size().rename("samples_with_it")
        seg = seg.join(per_group, on=["contig", "start", "end", "type"])

        note = pn.pane.Markdown(
            f"**{len(seg)} segments** in {seg['sample'].nunique()} samples. Ratio is against the median sample "
            f"(same sex on sex contigs). `copies` assumes a diploid genome. Copy `region` into the Region page to "
            f"inspect it."
        )

        cols = ["sample", "group", "type", "region", "length_kb", "windows", "mean_log2", "copies", "samples_with_it",
                *(["genes", "gene_names"] if f is not None else [])]

        return pn.Column(
            note,
            pn.widgets.Tabulator(
                seg[cols].sort_values(
                    ["windows", "mean_log2"],
                    ascending=False,
                    key=lambda s: s.abs() if s.name == "mean_log2" else s
                ),
                show_index = False,
                pagination="local",
                page_size=20,
                sizing_mode="stretch_width",
                header_filters=True
            )
        )

@CopyNumberPage.tab(title="Along a contig")
class AlongContig(ContigFilter, CnvTab):
    order = 2
    clip = param.Number(default=2.0, bounds=(0.5, 5.0), step=0.5, label="Color range +/- log2")

    def requests(self) -> list[Request]:
        return [Request.of("copy_ratio")]

    def options(self) -> list[str]:
        return ["contig", "clip"]

    def view(self, res: Results):
        r = self.state.show(res["copy_ratio"])
        r = r.isel(region=(r.region_contig == self.contig).values)

        order = sorted(r.sample.values.tolist(), key=lambda s: (self.state.grouping.of([s])[0] if self.state.grouping else "", s))

        df = pd.DataFrame({
            "Mb": (r.region_start.values[:, None] / 1e6).repeat(r.sizes["sample"], 1).ravel(),
            "sample": [str(s) for s in r.sample.values.tolist()] * r.sizes["region"],
            "log2_ratio": r.transpose("region", "sample").values.ravel()
        })

        return df.hvplot.heatmap(
            x="Mb",
            y="sample",
            C="log2_ratio",
            cmap="RdBu_r",
            clim=(-self.clip, self.clip),
            responsive=True,
            height=max(18 * len(order), 300),
            xlabel=f"{self.contig} (Mb)",
            title=f"Copy ratio on {self.contig} (red = gain, blue = loss, white = like median sample)"
        ).opts(tools=["hover"])

@CopyNumberPage.tab(title="Genes")
class Genes(Tab):
    order = 3
    feature = param.Selector(default="gene", objects=["gene", "exon"], label="Per")
    threshold = param.Number(default=0.4, bounds=(0.1, 2.0), step=0.05, label="Call |log2 ratio| above")
    z = param.Number(default=3.0, bounds=(1.0, 6.0), step=0.5, label="... and above z x sample noise")
    min_samples = param.Integer(default=1, bounds=(1, 100), label="Show if called in at least (samples)")

    def _params(self):
        a = self.state.annotation
        return dict(annotation=a.name if a else "", feature=self.feature, threshold=self.threshold, z=self.z)

    def requests(self) -> list[Request]:
        if self.state.annotation is None:
            return []

        return [
            Request.of("feature_cnv", **self._params()),
            Request.of("feature_copy_ratio", **self._params())
        ]

    def view(self, res: Results):
        if self.state.annotation is None:
            return pn.ui.Alert(object="Pick an **Annotation** in the sidebar", severity="info")

        calls_req, ratio_req = self.requests()
        ratio = self.state.show(res[ratio_req])
        calls = self.state.show(res[calls_req])

        if calls.empty:
            return pn.ui.Markdown("No gained or lost genes with the current settings")

        table = self._table(calls, ratio)
        table = table[table.samples_called >= self.min_samples]

        groups = [c for c in table.columns if c.startswith("med_")]
        cols = [
            "feature_id",
            *(["gene"] if self.feature == "exon" else []),
            "region",
            "length",
            "samples_called",
            "gains",
            "losses",
            "median_log2",
            *groups,
            "samples",
            "note"
        ]
        shown = table[cols].assign(note=table.note.str.slice(0, 60))

        widget = pn.widgets.Tabulator(
            shown,
            show_index=False,
            pagination="local",
            page_size=15,
            selectable=1,
            disabled=True,
            sizing_mode="stretch_width",
            header_filters=True,
            layout="fit_data_table",
            frozen_columns=["feature_id"]
        )

        detail = pn.bind(lambda sel: self._detail(ratio, calls, table, sel), widget.param.selection)

        what = "genes" if self.feature == "gene" else "exons"
        note = pn.pane.Markdown(
            f"**{len(table):,} {what}** called in at least {self.min_samples} sample(s), "
            f"out of {ratio.sizes['region']:,}. Columns `med_<group>` are the group's median log2 ratio: "
            "a whole group far from 0 is a difference between groups, not a one-off. "
            "Select a row to see every sample"
        )

        return pn.Column(note, widget, detail)

    def _table(self, calls: pd.DataFrame, ratio) -> pd.DataFrame:
        c = calls.assign(gains=calls.type == "gain", losses=calls.type == "loss")
        g = c.groupby("feature_id", sort=False)
        t = g[["gene", "note", "contig", "start", "end"]].first().join(
            g.agg(samples_called=("sample", "size"), gains=("gains", "sum"), losses=("losses", "sum"), median_log2=("log2", "median"))
        )

        first5 = c.groupby("feature_id", sort=False).head(5).groupby("feature_id", sort=False)["sample"].agg(", ".join)
        t["samples"] = first5 + (t.samples_called > 5).map({True: " ...", False: ""})
        t = t.reset_index()

        ids = [str(v) for v in ratio.feature_id.values.tolist()]
        t["row"] = pd.Index(ids).get_indexer(t.feature_id)

        if self.state.grouping:
            r = self.state.with_groups(ratio)
            med = r.groupby("group").median("sample").transpose("region", "group")

            for g, col in zip(med.group.values.tolist(), med.values.T):
                t[f"med_{g}"] = col[t.row].round(2)

        t.insert(4, "region", [f"{c}:{s:,}-{e:,}" for c, s, e in zip(t.contig, t.start, t.end)])
        t["length"] = t.end - t.start
        t = t.drop(columns=["contig", "start", "end"])

        return t.sort_values(["samples_called", "median_log2"], ascending=False, key=lambda s: s.abs() if s.name == "median_log2" else s)

    def _detail(self, ratio, calls, table, selection):
        if not selection:
            return None

        row = table.iloc[selection[0]]
        r = self.state.with_groups(ratio.isel(region=int(row.row)))

        df = pd.DataFrame({
            "sample": [str(s) for s in r.sample.values.tolist()],
            "group": [str(g) for g in r.group.values.tolist()] if "group" in r.coords else "",
            "log2": r.values,
        }).sort_values(["group", "sample"])

        called = set(calls.loc[calls.feature_id == row.feature_id, "sample"])
        df["called"] = df["sample"].isin(called).map({True: "called", False: ""})

        bars = df.hvplot.bar(
            x="sample",
            y="log2",
            c="group",
            cmap=self.state.colors(),
            rot=90,
            hover_cols=["called"],
            responsive=True,
            height=350,
            legend="right",
            title=f"{row.gene or row.feature_id}: log2 ratio per sample ({row.note})" if row.note else row.gene


        )

        lines = hv.HLine(0).opts(color="grey", line_width=1) \
                * hv.HLine(-1).opts(color="grey", line_dash="dashed", line_width=1) \
                * hv.HLine(0.58).opts(color="grey", line_dash="dashed", line_width=1)

        return (bars * lines).opts(responsive=True, height=350, tools=["hover"])
