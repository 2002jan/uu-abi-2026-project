"""Summary tables and plots from results.jsonl, storage.jsonl and agreement.csv.

    python -m bench.report --config bench/config.toml      ->  <results>/report.md, summary.csv, *.png
"""
import argparse
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from bench.cases import QUESTIONS, SAME_RUN  # noqa: E402
from bench.common import Config  # noqa: E402

TOOLS = ["zarr-project-threads", "zarr-project-processes", "zarr-project", "d4tools", "mosdepth", "samtools"]
OURS = "zarr-project-threads"


def load(path):
    return pd.DataFrame([json.loads(x) for x in open(path)]) if path.exists() else pd.DataFrame()


def summarise(runs: pd.DataFrame) -> pd.DataFrame:
    ok = runs[runs.exit == 0]
    warm = ok[~ok.cold] if (~ok.cold).any() else ok          # with one repeat there are only cold runs
    g = warm.groupby(["dataset", "question", "tool"])
    s = pd.DataFrame({
        "runs": g.size(),
        "wall_s": g.wall_s.median(),
        "wall_q1": g.wall_s.quantile(0.25),
        "wall_q3": g.wall_s.quantile(0.75),
        "cpu_s": g.cpu_s.median(),
        "mem_gb": g.peak_pss_gb.median(),
        "read_gb": g.disk_read_gb.median() if "disk_read_gb" in warm else g.read_gb.median(),
    }).reset_index()
    cold = ok[ok.cold].groupby(["dataset", "question", "tool"]).wall_s.median().rename("cold_wall_s")
    s = s.merge(cold, on=["dataset", "question", "tool"], how="left")
    failed = runs[runs.exit != 0].groupby(["dataset", "question", "tool"]).size().rename("failed")
    s = s.merge(failed, on=["dataset", "question", "tool"], how="left").fillna({"failed": 0})

    # mosdepth answers several questions in one run: show that run under each of them
    extra = []
    for (question, tool), source in SAME_RUN.items():
        rows = s[(s.question == source) & (s.tool == tool)].assign(question=question, note=f"same run as {source}")
        extra.append(rows)
    s = pd.concat([s, *extra], ignore_index=True)

    ours = s[s.tool.isin([OURS, "zarr-project"])].set_index(["dataset", "question"]).wall_s
    s["x_vs_ours"] = [w / ours.get((d, q), float("nan")) for d, q, w in zip(s.dataset, s.question, s.wall_s)]
    s["question"] = pd.Categorical(s.question, QUESTIONS, ordered=True)
    s["tool"] = pd.Categorical(s.tool, TOOLS, ordered=True)
    return s.sort_values(["dataset", "question", "tool"])


def markdown(s: pd.DataFrame, storage: pd.DataFrame, agree: pd.DataFrame, runs: pd.DataFrame) -> str:
    out = ["# Benchmark results", ""]
    if len(runs):
        r = runs.iloc[-1]
        out += [f"Host `{r.host}`, {r.cpu}, {r.cores} cores per tool, git `{r.git}`. Versions: "
                + ", ".join(f"{k} {v}" for k, v in r.versions.items()) + ".", "",
                "Times are medians of the warm repeats (the first repeat of each case is reported as *cold*). "
                "`x vs ours` = the tool's time / zarr-project (threads): above 1 means we are faster.", ""]
    for ds, t in s.groupby("dataset", sort=False):
        out += [f"## {ds}", "", "| question | tool | runs | wall s (IQR) | cold s | CPU s | memory GB | read GB | x vs ours | note |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for r in t.itertuples():
            note = r.note if isinstance(getattr(r, "note", None), str) else ""
            if r.failed:
                note = (note + f" {int(r.failed)} failed").strip()
            out.append(f"| {r.question} | {r.tool} | {r.runs:.0f} | {r.wall_s:.1f} ({r.wall_q1:.1f}–{r.wall_q3:.1f}) | "
                       f"{r.cold_wall_s:.1f} | {r.cpu_s:.0f} | {r.mem_gb:.2f} | {r.read_gb:.1f} | {r.x_vs_ours:.2f} | {note} |")
        out.append("")
        st = storage[storage.dataset == ds].drop_duplicates(["format"], keep="last")
        if len(st):
            out += ["| format | samples | GB on disk | files |", "|---|---|---|---|"]
            out += [f"| {r.format} | {r.samples} | {r.disk_gb:.2f} | {r.files} |" for r in st.itertuples()]
            out.append("")
        ag = agree[agree.dataset == ds] if len(agree) else agree
        if len(ag):
            out += ["| question | tool vs ours | compared | max abs diff | beyond tolerance | missing | explanation |",
                    "|---|---|---|---|---|---|---|"]
            out += [f"| {r.question} | {r.tool} | {r.compared} | {r.max_abs_diff:.3g} | {r.beyond_tolerance} | "
                    f"{r.only_ours + r.only_theirs} | {r.explained if isinstance(r.explained, str) else ''} |"
                    for r in ag.itertuples()]
            out.append("")
    return "\n".join(out)


def plots(s: pd.DataFrame, storage: pd.DataFrame, folder):
    for ds, t in s.groupby("dataset", sort=False):
        t = t[t.question.isin(["mean", "hist", "windows", "genes", "regions", "subset", "overview"])]
        for metric, label, log in [("wall_s", "wall time (s, median)", True), ("mem_gb", "peak memory (GB)", False)]:
            p = t.pivot_table(index="question", columns="tool", values=metric, observed=True)
            ax = p.plot.bar(figsize=(10, 4.5), logy=log, rot=0, width=0.8)
            ax.set_ylabel(label)
            ax.set_title(f"{ds}: {label}")
            ax.legend(fontsize=8)
            plt.tight_layout()
            plt.savefig(folder / f"{ds}_{metric}.png", dpi=130)
            plt.close()
        st = storage[storage.dataset == ds].drop_duplicates(["format"], keep="last")
        if len(st):
            ax = st.plot.bar(x="format", y="disk_gb", legend=False, rot=0, figsize=(4.5, 3.5))
            ax.set_ylabel("GB on disk")
            ax.set_title(f"{ds}: storage")
            plt.tight_layout()
            plt.savefig(folder / f"{ds}_storage.png", dpi=130)
            plt.close()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    a = ap.parse_args(argv)
    cfg = Config.load(a.config)
    r = cfg.results
    runs = load(r / "results.jsonl")
    storage = load(r / "storage.jsonl")
    agree = pd.read_csv(r / "agreement.csv") if (r / "agreement.csv").exists() else pd.DataFrame()
    if runs.empty:
        raise SystemExit(f"no runs in {r / 'results.jsonl'}")
    s = summarise(runs)
    s.to_csv(r / "summary.csv", index=False)
    (r / "report.md").write_text(markdown(s, storage, agree, runs))
    plots(s, storage, r)
    print(f"wrote {r / 'report.md'}, {r / 'summary.csv'} and plots in {r}")


if __name__ == "__main__":
    main()
