import argparse
import shutil
from pathlib import Path

import pbzarr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("samples")
    ap.add_argument("out", type=Path)
    ap.add_argument("d4", nargs="+")
    ap.add_argument("--threads", type=int)
    a = ap.parse_args()

    names = Path(a.samples).read_text().split()
    dest = a.out / "store.pbz"

    shutil.rmtree(dest, ignore_errors=True)
    pbzarr.import_d4(dest, "depth", list(zip(a.d4, names, strict=True)), dim="sample", threads=a.threads)


if __name__ == "__main__":
    main()