import argparse
import json
import os
import platform
import random
import resource
import shutil
import socket
import subprocess
import sys
import threading
import time

import psutil

from bench.cases import QUESTIONS, SAME_RUN, Case, cases
from bench.common import PKG, REPO, Config


class TreeSampler(threading.Thread):

    def __init__(self, pid: int, every: float = 0.2):
        super().__init__(daemon=True)
        self.root, self.every = psutil.Process(pid), every
        self.peak_pss = self.peak_rss = 0
        self.read: dict[int, int] = {}  # all read() calls, pipes between worker processes included
        self.disk: dict[int, int] = {}  # what came from the storage layer (0 when the page cache has it)
        self.stop = threading.Event()

    def run(self):
        while not self.stop.is_set():
            try:
                procs = [self.root, *self.root.children(recursive=True)]
            except psutil.NoSuchProcess:
                break
            pss = rss = 0
            for p in procs:
                try:
                    with p.oneshot():
                        m = p.memory_full_info()
                        pss += m.pss
                        rss += m.rss
                        io = p.io_counters()
                        self.read[p.pid], self.disk[p.pid] = io.read_chars, io.read_bytes
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            self.peak_pss, self.peak_rss = max(self.peak_pss, pss), max(self.peak_rss, rss)
            self.stop.wait(self.every)

def measure(case: Case, cfg: Config, out, cmd_file) -> dict:
    cmd_file.write_text("\n".join(case.cmds) + "\n")
    env = {**os.environ, **case.env, "PYTHONPATH": f"{PKG}:{os.environ.get('PYTHONPATH', '')}"}
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.perf_counter()
    p = subprocess.Popen([sys.executable, "-m", "bench.pexec", "--jobs", str(case.jobs), str(cmd_file)],
                         cwd=REPO, env=env, stderr=subprocess.PIPE, text=True, start_new_session=True)
    sampler = TreeSampler(p.pid)
    sampler.start()
    _, err = p.communicate()
    wall = time.perf_counter() - t0
    sampler.stop.set()
    sampler.join()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    if p.returncode:
        print(err[-3000:], file=sys.stderr)
    return {
        "exit": p.returncode,
        "wall_s": round(wall, 3),
        "cpu_s": round((after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime), 3),
        "peak_pss_gb": round(sampler.peak_pss / 1e9, 3),
        "peak_rss_gb": round(sampler.peak_rss / 1e9, 3),
        "read_gb": round(sum(sampler.read.values()) / 1e9, 3),
        "disk_read_gb": round(sum(sampler.disk.values()) / 1e9, 3),
    }


def versions(cfg: Config) -> dict:
    out = {}
    for name, args in [("d4tools", "--version"), ("mosdepth", "--version"), ("samtools", "--version")]:
        try:
            r = subprocess.run(f"{cfg.tool(name)} {args}", shell=True, capture_output=True, text=True, timeout=120)
            out[name] = (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr).strip() else "?"
        except Exception as e:  # a missing tool is reported, its cases then fail visibly
            out[name] = f"unavailable: {e}"
    import pbzarr
    out["pbzarr"] = pbzarr.__version__ if hasattr(pbzarr, "__version__") else "?"
    return out

def machine() -> dict:
    cpu = next((line.split(":", 1)[1].strip() for line in open("/proc/cpuinfo") if line.startswith("model name")), platform.processor())
    git = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    return {"host": socket.gethostname(), "cpu": cpu, "cpus_visible": os.cpu_count(), "git": git,
            "slurm_job": os.environ.get("SLURM_JOB_ID", "")}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--only", nargs="+", choices=QUESTIONS, help="only these questions")
    ap.add_argument("--tools", nargs="+", help="only these tools (e.g. d4tools zarr-project-threads)")
    ap.add_argument("--repeat", type=int, help="overrides the config")
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run nothing")
    a = ap.parse_args(argv)

    cfg = Config.load(a.config)
    d = cfg.dataset(a.dataset)
    if not (cfg.work / d.name / "windows.bed").exists():
        raise SystemExit(f"run `python -m bench.prep --config {a.config} --dataset {d.name}` first")

    todo = [c for c in cases(cfg, d)
            if (not a.only or c.question in a.only) and (not a.tools or c.tool in a.tools)
            and (c.question, c.tool) not in SAME_RUN]
    if a.dry_run:
        for c in todo:
            print(f"# {c.name}  ({len(c.cmds)} commands, {c.jobs} at a time, env {c.env})\n{c.cmds[0]}")
        return

    repeat = a.repeat or int(cfg.raw["repeat"])
    cfg.results.mkdir(parents=True, exist_ok=True)
    common = {"dataset": d.name, "samples_total": len(d.samples), "cores": cfg.cores, **machine(), "versions": versions(cfg)}
    print(json.dumps(common, indent=1))
    rng = random.Random(cfg.raw["seed"])

    with open(cfg.results / "results.jsonl", "a") as log:
        for r in range(repeat):
            order = todo[:]
            rng.shuffle(order)   # interleaved, so a slow period on the filesystem hits every tool
            for i, c in enumerate(order, 1):
                out = c.out(cfg, d)
                shutil.rmtree(out, ignore_errors=True)
                out.mkdir(parents=True)
                m = measure(c, cfg, out, cfg.work / d.name / "out" / f"{c.question}.{c.tool}.cmds")
                rec = {"question": c.question, "tool": c.tool, "repeat": r, "cold": r == 0, "samples": len(c.samples),
                       "jobs": c.jobs, "time": time.strftime("%FT%T"), **m, **common}
                log.write(json.dumps(rec) + "\n")
                log.flush()
                flag = "" if m["exit"] == 0 else "  FAILED"
                print(f"[{r + 1}/{repeat} {i:>2}/{len(order)}] {c.name:<36} {m['wall_s']:9.1f}s  cpu {m['cpu_s']:9.1f}s  "
                      f"mem {m['peak_pss_gb']:6.2f} GB  read {m['read_gb']:7.1f} GB{flag}", flush=True)


if __name__ == "__main__":
    main()
