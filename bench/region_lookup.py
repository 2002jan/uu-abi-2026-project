import sys

import numpy as np
import pandas as pd
import pbzarr

from zarr_project.data import load_dataset


def main():
    store, bed, samples, out = sys.argv[1:5]
    names = open(samples).read().split()
    depth = load_dataset(store).depth.sel(samples=names)
    regions = pd.read_csv(bed, sep="\t", header=None, names=["contig", "start", "end"])

    rows = []

    for c, s, e in regions.itertuples(index=False):
        sums = np.asarray(pbzarr.region(depth, f"{c}:{s}-{e}")).sum(axis=0, dtype=np.int64)
        rows += [(c, s, e, n, int(v)) for n, v in zip(names, sums)]

    pd.DataFrame(rows, colums=["contig", "start", "end", "sample", "sum"]).to_csv(out, sep="\t", index=False)


if __name__ == "__main__":
    main()