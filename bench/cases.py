import shlex
from dataclasses import dataclass, field
from pathlib import Path

from bench.common import Config, Dataset

QUESTIONS = ["mean", "hist", "windows", "genes", "regions", "subset", "overview", "convert", "bam_to_d4"]

# mosdepth answers several questions in one run, so it is timed once and reported under each
SAME_RUN = {("hist", "mosdepth"): "mean", ("overview", "mosdepth"): "windows"}

@dataclass
class Case:
    question: str
    tool: str
    cmds: list[str]
    jobs: int = 1
    env: dict = field(default_factory=dict)
    samples: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.question}/{self.tool}"

    def out(self, cfg: Config, d: Dataset) -> Path:
        return cfg.work / d.name / "out" / self.question / self.tool


def cases(cfg: Config, d: Dataset) -> list[Case]:
    q, f, cores = cfg.q, cfg.filters, cfg.cores
    w = cfg.work / d.name
    zp, py = cfg.tool("zarr_project"), cfg.tool("python")
    d4t, mos, st = cfg.tool("d4tools"), cfg.tool("mosdepth"), cfg.tool("samtools")
    store = shlex.quote(str(d.store))
    sub = d.subset(q["subset_samples"])
    W = q["window"]

    def outdir(question, tool):
        return shlex.quote(str(cfg.work / d.name / "out" / question / tool))

    found: list[Case] = []

    # zarr-project: one command, both schedulers

    for sched in ("threads", "processes"):
        t = f"zarr-project-{sched}"
        env = {"ZARR_PROJECT_SCHEDULER": sched, "ZARR_PROJECT_THREADS": str(cores)}
        run = f"{zp} run {{calc}} --no-cache --quiet --out {{out}}/result.csv"

        found += [
            Case("mean", t, [run.format(calc=f"sample_mean {store}", out=outdir("mean", t))], env=env),
            Case("hist", t, [run.format(calc=f"sample_histogram {store} --max-depth 1000", out=outdir("hist", t))], env=env),
            Case("windows", t, [run.format(calc=f"binned_depth {store} --window {W}", out=outdir("windows", t))], env=env),
            Case("subset", t, [run.format(calc=f"binned_depth {store} --window {W} --contigs {d.subset_contig} --samples {' '.join(sub)}", out=outdir("subset", t))], env=env, samples=sub),
            # batch has no --no-cache: it gets an empty cache folder instead (the runner empties it before every run)
            Case("overview", t, [
                    f"{zp} batch {store} sample_mean sample_histogram binned_depth --window {W} --max-depth 1000 "
                    f"--quiet --out-dir {outdir('overview', t)}"
                ],
                env={**env, "ZARR_PROJECT_CACHE": str(cfg.work / d.name / "out" / "overview" / t / "cache")}
            ),
        ]

        if d.annotation:
            found.append(Case("genes", t, [run.format(calc=f"feature_coverage {store} --annotation {d.annotation} --feature gene", out=outdir("genes", t))], env=env))

    found.append(Case("regions", "zarr-project", [f"{py} -m bench.region_lookup {store} {w}/regions.bed {w}/samples.txt "
                                                  f"{outdir('regions', 'zarr-project')}/result.tsv"])
    )

    if d.d4:
        found.append(Case("convert", "zarr-project",
                          [f"{py} -m bench.convert {w}/samples.txt {outdir('convert', 'zarr-project')} "
                           f"--threads {cores} " + " ".join(shlex.quote(str(d.d4[s])) for s in d.samples)]))

    # d4tools: one process per sample file
    if d.d4:
        def per(question, args, samples=None, suffix=".tsv"):
            samples = samples or d.samples
            o = outdir(question, "d4tools")
            return Case(question, "d4tools",
                        [f"{d4t} {args.format(d4=shlex.quote(str(d.d4[s])))} > {o}/{s}{suffix}" for s in samples],
                        jobs=cores, samples=samples)

        regions = " ".join(f"{c}:{s}-{e}" for c, s, e in (line.split("\t") for line in _lines(w / "regions.bed")))
        found += [
            per("mean", "stat -s mean {d4}"),
            per("hist", "stat -s hist {d4}"),
            per("windows", f"stat -s mean -r {w}/windows.bed {{d4}}"),
            per("subset", f"stat -s mean -r {w}/subset_windows.bed {{d4}}", sub),
            per("regions", f"view {{d4}} {regions}"),
        ]
        if d.annotation:
            found.append(per("genes", f"stat -s mean -r {w}/genes.bed {{d4}}"))

    # mosdepth and samtools: one process per BAM
    if d.bam:
        mj, mt = max(cores // 4, 1), 3  # 4 cores per mosdepth: its -t adds decompression threads

        def mosdepth(question, args, samples=None):
            samples = samples or d.samples
            o = outdir(question, "mosdepth")
            return Case(question, "mosdepth",
                        [f"{mos} -t {mt} {f['mosdepth']} {args} {o}/{s} {shlex.quote(str(d.bam[s]))}" for s in
                         samples],
                        jobs=mj, samples=samples)

        def samtools(question, args, samples=None, suffix=".tsv"):
            samples = samples or d.samples
            o = outdir(question, "samtools")
            return Case(question, "samtools",
                        [f"{st} {args.format(bam=shlex.quote(str(d.bam[s])))} > {o}/{s}{suffix}" for s in samples],
                        jobs=cores, samples=samples)

        found += [
            mosdepth("mean", "-n"),  # also writes the histogram (.dist.txt)
            mosdepth("windows", f"-n --by {W}"),  # also mean + histogram = the overview
            mosdepth("subset", f"-n -c {d.subset_contig} --by {W}", sub),
            mosdepth("bam_to_d4", "--d4"),
            samtools("mean", f"coverage {f['samtools_coverage']} {{bam}}"),
            samtools("windows", f"bedcov {f['samtools_bedcov']} {w}/windows.bed {{bam}}"),
            samtools("subset", f"bedcov {f['samtools_bedcov']} {w}/subset_windows.bed {{bam}}", sub),
            samtools("regions", f"depth -a {f['samtools_depth']} -b {w}/regions.bed {{bam}}"),
        ]
        if d.annotation:
            found += [mosdepth("genes", f"-n --by {w}/genes.bed"),
                      samtools("genes", f"bedcov {f['samtools_bedcov']} {w}/genes.bed {{bam}}")]

    for c in found:
        c.samples = c.samples or d.samples
    return found

def _lines(path: Path) -> list[str]:
    return [x for x in path.read_text().splitlines() if x.strip()]
