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