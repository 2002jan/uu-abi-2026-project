import param
import pbzarr


class ContigFilter(param.Parameterized):
    contig = param.Selector(default=None, objects=[], allow_None=True)

    def stale(self) -> bool:
        data = self.state.data
        return data is not None and self.contig not in data.contig_id.values.tolist()

    @param.depends("state.data", watch=True, on_init=True)
    def _contigs(self):
        data = self.state.data
        names = [] if data is None else data.contig_id.values.tolist()
        self.param.contig.objects = names
        self.contig = names[0] if names else None

class RegionFilter(param.Parameterized):
    region = param.String(default="", label="Region (contig:start-end)")

    @param.depends("state.data", watch=True, on_init=True)
    def _default_region(self):
        data = self.state.data
        if data is not None and self.region_error() is not None:
            self.region = f"{data.contig_id.values[0]}:1,000,000-1,100,000"

    def region_error(self) -> str | None:
        data = self.state.data

        if data is None:
            return "No dataset selected."

        try:
            q = pbzarr.parse_region(self.region)
        except ValueError as e:
            return str(e)

        lengths = dict(zip(data.contig_id.values.tolist(), data.contig_length.values.tolist()))

        if q.contig not in lengths:
            return f"Unknown contig {q.contig!r}. Contigs: {', '.join(lengths)}"

        if q.start is not None and q.start >= lengths[q.contig]:
            return f"{q.contig} is only {lengths[q.contig]:,} bp long."

        return None