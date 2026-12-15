import argparse
import sys
import time
from pathlib import Path

from zarr_project.cli.export import estimate_mb, write
from zarr_project.cli.params import (
    add_params_arguments,
    add_union_arguments,
    build_params,
)
from zarr_project.cli.progress import peak_rss_gb, progress
from zarr_project.data import load_dataset
from zarr_project.estimate import Estimate
from zarr_project.paths import DATA_DIR
from zarr_project.stats import CALCULATIONS
from zarr_project.stats.request import Request
from zarr_project.stats.runner import compute


def resolve_dataset(name: str) -> Path:
    for p in (Path(name), DATA_DIR / name, DATA_DIR / f"{name}.pbz"):
        if (p / "zarr.json").exists():
            return p.resolve()

    raise SystemExit(f"Dataset {name!r} not found (in . and {DATA_DIR}")

def cmd_list(args):
    for name, c in sorted(CALCULATIONS.items()):
        params = ", ".join(c.params.__dataclass_fields__) or "-"
        first_line = c.doc.splitlines()[0] if c.doc else ""
        print(f"{name:<20} {c.kind:<8} {params:<40} {first_line}")

def cmd_run(args):
    calc = CALCULATIONS[args.calc]
    path = resolve_dataset(args.dataset)
    req = Request(calc, build_params(calc.params, args))

    if args.out is None and calc.kind == "metric" and not args.cache_only:
        mb = estimate_mb(calc.func(load_dataset(path), req.params))
        if mb is not None and mb > args.max_stdout_mb:
            raise SystemExit(f"Result is ~{mb:.0f} MB. Write it to a file with --out x.zarr (or raise --max-stdout-mb)")

    with progress(args.quiet):
        try:
            res = compute(path, [req], use_cache=not args.no_cache)
        except (ValueError, KeyError) as e:
            raise SystemExit(f"Error: {e}")

    if not args.cache_only:
        write(res[req], calc.name, args.out)

def _requests(args) -> list[Request]:
    unknown = [n for n in args.calcs if n not in CALCULATIONS]

    if unknown:
        raise SystemExit(f"Unknown calculation(s): {', '.join(unknown)} (see `zarr-project list`)")

    return [Request(CALCULATIONS[n], build_params(CALCULATIONS[n].params, args)) for n in args.calcs]

def _print_estimate(e: Estimate, file=sys.stdout):
    print(f"Threads {e.threads}, task {e.task_bytes / 1e6:.0f} MB", file=file)

    for s in e.scans:
        print(f"  scan ({s.kind:<7}) {s.bytes / 1e9:8.1f} GB {', '.join(s.names)}", file=file)

    if e.cached:
        print(f"  cached: {', '.join(sorted(set(e.cached)))}", file=file)

    if not e.scans:
        print("  nothing to compute", file=file)

    print(f"RAM ~{e.ram_gb:.1f} GB (reserve ~{max(4, e.ram_gb * 1.5):.0f} GB)", file=file)

    if e.seconds is not None:
        h = e.seconds / 3600
        took = f"{h:.1f} h" if h > 1 else f"{e.seconds / 60:.0f} min"

        print(
            f"time ~{took} at {e.read_gb_s:.2f} GB/s read (+/- 30%); "
            f"reserve {max(1, round(h * 1.5 + 0.5))}:00:00 time",
            file=file
        )

def cmd_batch(args):
    from zarr_project.estimate import estimate

    if not args.cache_only and args.out_dir is None:
        raise SystemExit("Choose --out-dir DIR (also caches) or --cache-only")

    path = resolve_dataset(args.dataset)
    reqs = _requests(args)

    try:
        _print_estimate(estimate(path, reqs), file=sys.stderr)
        t = time.monotonic()
        with progress(args.quiet, every=args.log_every):
            res = compute(path, reqs)
    except (ValueError, KeyError) as e:
        raise SystemExit(f"Error: {e}")

    print(f"finished in {(time.monotonic() - t) / 60:.1f} min, peak RAM {peak_rss_gb():.1f} GB", file=sys.stderr)

    for r in reqs:
        if r.calc.kind == "derived":
            print(f"  {r.calc.name}: derived, not cached (its inputs are)", file=sys.stderr)

        if args.out_dir is not None:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            out = args.out_dir / f"{r.calc.name}.{args.format}"
            write(res[r], r.calc.name, out)
            print(f"  wrote {out}", file=sys.stderr)

def cmd_estimate(args):
    from zarr_project.estimate import estimate, probe

    path = resolve_dataset(args.dataset)
    try:
        e = estimate(path, _requests(args), threads=args.threads, use_cache=not args.ignore_cache)
    except (ValueError, KeyError) as err:
        raise SystemExit(f"Error: {err}")

    if args.probe and e.scans:
        e = probe(path, e, n_tasks=args.probe_tasks)

    _print_estimate(e)

def cmd_info(args):
    from zarr_project.estimate import describe

    d = describe(resolve_dataset(args.dataset))
    print(f"path          {d['path']}")
    print(f"samples       {d['samples']}")
    print(f"positions     {d['positions']:,}")
    print(f"dtype         {d['dtype']}")
    print(f"dask task     {d['chunk']}  = {d['task_mb']:.0f} MB, {d['tasks']} tasks")
    print(f"uncompressed  {d['uncompressed_gb']:.1f} GB")
    print(f"contigs       {len(d['contigs'])}")

    for name, length in d["contigs"][: args.contigs]:
        print(f"  {name:<24} {length:>14,}")

    if len(d["contigs"]) > args.contigs:
        print(f"  ... ({len(d['contigs']) - args.contigs} more, --contigs N to show)")

def cmd_cache(args):
    from zarr_project.cache import list_cache, remove_entry

    rows = list_cache(resolve_dataset(args.dataset))

    if args.action == "ls":
        for r in rows:
            params = ", ".join(f"{k}={v}" for k, v in r["params"].items() if v is not None) or "-"
            print(f"{r['name']:<18} {r['mb']:>9.1f} MB  {r['created']:<16}  {r['status']:<20} {params}")

        print(f"{len(rows)} entries, {sum(r['mb'] for r in rows):.1f} MB")
        return

    if args.all:
        doomed = rows
    else:
        doomed = [r for r in rows if r["status"].startswith("stale") or (args.calc and r["name"] in args.calc)]

    for r in doomed:
        print(f"{'would remove' if args.dry_run else 'removed'} {r['path'].name}  ({r['status']})")

        if not args.dry_run:
            remove_entry(r["path"])

    print(f"{len(doomed)} entries, {sum(r['mb'] for r in doomed):.1f} MB")

def main(argv=None):
    parser = argparse.ArgumentParser(prog="zarr-project")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list calculations")

    run = sub.add_parser("run", help="run calculation")
    run_sub = run.add_subparsers(dest="calc", required=True, metavar="CALCULATION")

    for name, calc in sorted(CALCULATIONS.items()):
        p = run_sub.add_parser(name, help=calc.doc.splitlines()[0] if calc.doc else "")
        p.add_argument("dataset", help="name in the data folder, or a path")
        add_params_arguments(p, calc.params)
        p.add_argument("--out", type=Path, help=".csv or .zarr (default: TSV on stdout)")
        p.add_argument("--no-cache", action="store_true")
        p.add_argument("--quiet", action="store_true", help="no progress output")
        p.add_argument("--max-stdout-mb", type=float, default=50)
        p.add_argument("--cache-only", action="store_true", help="compute and cache, print nothing")

    all_params = {c.params for c in CALCULATIONS.values()}
    calc_names = ", ".join(sorted(CALCULATIONS))

    b = sub.add_parser("batch", help="several calculations in one pass over the data")
    b.add_argument("dataset")
    b.add_argument("calcs", nargs="+", metavar="CALCULATION", help=calc_names)
    add_union_arguments(b, all_params)
    b.add_argument("--out-dir", type=Path, help="write <calc>.<format> files here")
    b.add_argument("--format", choices=["csv", "zarr"], default="csv")
    b.add_argument("--cache-only", action="store_true", help="only fill the cache (for the dashboard)")
    b.add_argument("--quiet", action="store_true", help="no progress output")
    b.add_argument("--log-every", type=float, default=30, help="seconds between progress lines (non-terminal)")

    e = sub.add_parser("estimate", help="RAM (and with --probe, runtime) for some calculations")
    e.add_argument("dataset")
    e.add_argument("calcs", nargs="+", metavar="CALCULATION", help=calc_names)
    add_union_arguments(e, all_params)
    e.add_argument("--threads", type=int, help="default: $ZARR_PROJECT_THREADS / $SLURM_CPUS_PER_TASK / all cores")
    e.add_argument("--ignore-cache", action="store_true", help="estimate as if nothing was cached")
    e.add_argument("--probe", action="store_true", help="read a sample of the data to estimate the runtime")
    e.add_argument("--probe-tasks", type=int, help="chunks to read (default: 4 x threads)")

    i = sub.add_parser("info", help="dataset size, chunking and contigs")
    i.add_argument("dataset")
    i.add_argument("--contigs", type=int, default=10, help="contigs to list")

    c = sub.add_parser("cache", help="list or remove cached results")
    c.add_argument("action", choices=["ls", "rm"])
    c.add_argument("dataset")
    c.add_argument("--calc", nargs="+", help="rm: also these calculations (default: only stale entries)")
    c.add_argument("--all", action="store_true", help="rm: everything for this dataset")
    c.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(argv)
    commands = {
        "list": cmd_list,
        "run": cmd_run,
        "batch": cmd_batch,
        "estimate": cmd_estimate,
        "info": cmd_info,
        "cache": cmd_cache
    }

    return commands[args.cmd](args)