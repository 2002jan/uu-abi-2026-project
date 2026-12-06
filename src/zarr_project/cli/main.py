import argparse
import contextlib
import sys
from pathlib import Path

from zarr_project.cli.export import estimate_mb, write
from zarr_project.cli.params import add_params_arguments, build_params
from zarr_project.data import load_dataset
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

    if args.out is None and calc.kind == "metric":
        mb = estimate_mb(calc.func(load_dataset(path), req.params))
        if mb is not None and mb > args.max_stdout_mb:
            raise SystemExit(f"Result is ~{mb:.0f} MB. Write it to a file with --out x.zarr (or raise --max-stdout-mb)")

    progress = contextlib.nullcontext()
    if not args.quiet and sys.stderr.isatty():
        from dask.diagnostics import ProgressBar
        progress = ProgressBar(out=sys.stderr)

    with progress:
        try:
            res = compute(path, [req], use_cache=not args.no_cache)
        except (ValueError, KeyError) as e:
            raise SystemExit(f"Error: {e}")

    write(res[req], calc.name, args.out)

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
        p.add_argument("--quiet", action="store_true", help="no progress bar")
        p.add_argument("--max-stdout-mb", type=float, default=50)

    args = parser.parse_args(argv)
    return {"list": cmd_list, "run": cmd_run}[args.cmd](args)