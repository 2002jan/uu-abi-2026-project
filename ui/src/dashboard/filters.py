import param


class ContigFilter(param.Parameterized):
    contig = param.Selector(default=None, objects=[], allow_None=True)

    @param.depends("state.data", watch=True, on_init=True)
    def _contigs(self):
        data = self.state.data
        names = [] if data is None else data.contig_id.values.tolist()
        self.param.contig.objects = names
        self.contig = names[0] if names else None