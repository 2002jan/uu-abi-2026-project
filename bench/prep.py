import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from bench.common import Config, Dataset


def windows(contigs: dict[str, int], size: int) -> pd.DataFrame:
    rows = [(c, s, min(s + size, n)) for c, n in contigs.items() for s in range(0, n, size)]
    return pd.DataFrame(rows, columns=["contig", "start", "end"])

def random_regions(contigs: dict[str, int], n: int, length: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    names = [c for c, L in contigs.items() if L >= length]
    lengths = np.array([contigs[c] for c in names], dtype=float)
    picked = set()

    while len(picked) < n:
        c = names[rng.choice(len(names), p=lengths / lengths.sum())]

        start = int(rng.integers(0, contigs[c] - length + 1)) // length * length
        picked.add((c, start, start + length))

    order = {c: i for i, c in enumerate(contigs)}

    return pd.DataFrame(
        sorted(picked, key=lambda r: (order[r[0]], r[1])),
        columns=["contig", "start", "end"]
    )

def genes(d: Dataset) -> pd.DataFrame:
    from zarr_project.annotations import feature_intervals

    g = feature_intervals(d.annotation, "gene", list(d.contigs))
    order = {c: i for i, c in enumerate(d.contigs)}
    g = g.drop_duplicates(["contig", "start", "end"])

    return g.sort_values(["contig", "start"], key=lambda s: s.map(order) if s.name == "contig" else s)[["contig", "start", "end"]]

def write_bed(df: pd.DataFrame, path: Path):
    df.to_csv(path, sep="\t", header=False, index=False)

def du(paths: list[Path]) -> dict:
    apparent = disk = files = 0

    for p in paths:
        for f in ([p] if p.is_file() else (x for x in p.rglob("*") if x.is_file())):
            st = f.stat()
            apparent += st.st_size
            disk += st.st_blocks * 512
            files += 1

    return {
        "apparent_gb": apparent / 1e9,
        "disk_gb": disk / 1e9,
        "files": files
    }

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--dataset", required=True)
    a = ap.parse_args(argv)

    cfg = Config.load(a.config)
    d = cfg.dataset(a.dataset)
    q = cfg.q

    out = cfg.work / d.name
    out.mkdir(parents=True, exist_ok=True)

    cfg.results.mkdir(parents=True, exist_ok=True)

    sub = d.subset(q["subset_samples"])

    write_bed(windows(d.contigs, q["window"]), out / "windows.bed")
    write_bed(windows({d.subset_contig: d.contigs[d.subset_contig]}, q["window"]), out / "subset_windows.bed")
    write_bed(random_regions(d.contigs, q["regions"], q["region_length"], cfg.raw["seed"]), out / "regions.bed")

    (out / "samples.txt").write_text("\n".join(d.samples) + "\n")
    (out / "subset_samples.txt").write_text("\n".join(sub) + "\n")

    if d.annotation:
        write_bed(genes(d), out / "genes.bed")

    # Every tool reads the BAM index, better to fail here than inside a job
    for s, b in d.bam.items():
        if not (Path(str(b) + ".bai").exists() or b.with_suffix(".bai").exists()):
            raise SystemExit(f"{s}: no index next to {b}")

    sizes = {"store": du([d.store])}

    if d.d4:
        sizes["d4"] = du(list(d.d4.values()))

    if d.bam:
        sizes["bam"] = du([p for b in d.bam.values() for p in (b, Path(str(b) + ".bai"), b.with_suffix(".bai")) if p.exists()])

    with open(cfg.results / "storage.jsonl", "a") as f:
        for fmt, v in sizes.items():
            f.write(json.dumps({
                "dataset": d.name,
                "format": fmt,
                "samples": len(d.samples),
                **v
            }) + "\n")

    print(f"{d.name}: {len(d.samples)} samples, {len(d.contigs)} contigs, subset {sub} on {d.subset_contig}")

    for fmt, v in sizes.items():
        print(f"  {fmt:<6} {v['apparent_gb']:8.2f} GB apparent  {v['disk_gb']:8.2f} GB on disk  {v['files']:>7} files")

    print(f"  inputs in {out}")


if __name__ == "__main__":
    main()
