# Benchmark: zarr-project vs d4tools, mosdepth and samtools

Times the same questions with every tool, checks that the answers agree, and reports wall time,
CPU time, peak memory (all processes of a run together), bytes read and storage size.

| question | zarr-project | d4tools (D4) | mosdepth (BAM) | samtools (BAM) |
|---|---|---|---|---|
| `mean` per sample | `sample_mean` | `stat -s mean` | `-n` (summary) | `coverage` |
| `hist` depth histogram | `sample_histogram` | `stat -s hist` | same run as `mean` | – |
| `windows` 200 kb | `binned_depth` | `stat -r windows.bed` | `--by 200000` | `bedcov` |
| `genes` | `feature_coverage` | `stat -r genes.bed` | `--by genes.bed` | `bedcov` |
| `regions` many 10 kb lookups | `pbzarr.region` | `stat -s sum -r` | – | `depth -a -b` |
| `subset` few samples, one contig | `--samples --contigs` | those files | `-c` | `bedcov` |
| `overview` mean + hist + windows | `batch` | – | same run as `windows` | – |
| `convert` D4 → store | `pbzarr.import_d4` | – | – | – |
| `bam_to_d4` | – | – | `--d4` | – |

zarr-project runs with both schedulers (`-threads`, `-processes`). Per-file tools run one process
per sample, `cores` at a time (mosdepth: `cores / 4` at a time with 4 threads each).

## Read filters

The D4 files were made with `mosdepth -Q 10 -x` (found by matching three BAMs position by position).
`samtools depth -a -Q 10 -J` gives identical depth. `samtools coverage` can't count deletions, so its
mean is ~0.5 % lower: reported as an explained difference.

**Known D4 issue:** mosdepth's D4 output (0.3.14 too) sometimes stores a deep position as 127
(e.g. true depth 929). That is ~0.0007 % of all depth, but a short high-depth scaffold's mean can
move by ~1. The store and d4tools (both read the D4 files) have it; the BAM tools don't.
`bench.check` labels these differences when the store is lower in every differing row.

## Running

```sh
mkdir -p logs
sbatch bench/bench.sbatch monkeyflower      # prep, 5 interleaved repeats, check, report
sbatch bench/bench.sbatch leptidea          # no BAMs: store + D4 only
```

Edit `bench/config.toml` first (paths, `cores`) and the `#SBATCH` lines. Steps one by one:

```sh
python -m bench.prep   --config bench/config.toml --dataset monkeyflower   # BED files, storage sizes
python -m bench.run    --config bench/config.toml --dataset monkeyflower --dry-run
python -m bench.run    --config bench/config.toml --dataset monkeyflower [--only mean windows] [--tools d4tools] [--repeat 1]
python -m bench.check  --config bench/config.toml --dataset monkeyflower   # agreement.csv
python -m bench.report --config bench/config.toml                          # report.md, summary.csv, *.png
```

Results go to `bench-results/`: `results.jsonl` (one line per run, appended), `storage.jsonl`,
`agreement.csv`, `summary.csv`, `report.md` and plots. Tool outputs of the last repeat are in
`bench-work/<dataset>/out/<question>/<tool>/`.

`config.local.toml` runs the same thing on a laptop with the tools in podman containers. Its
timings are not comparable: a containerised tool runs outside the measured process tree.

## Measurement notes

- Every zarr-project case reads the data: `run --no-cache`; `batch` gets an empty cache folder.
- Repeats are shuffled per round, so a slow period on the filesystem hits every tool. Repeat 0 is
  reported separately as *cold*.
- Memory is the peak of the summed PSS of all processes of a run, sampled every 0.2 s.
- `read_gb` counts every read() including pipes between worker processes (large with `processes`);
  `disk_read_gb` is what came from the storage layer (0 when the page cache already had it).
