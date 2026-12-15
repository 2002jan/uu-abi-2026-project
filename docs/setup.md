# Setup guide

This guide gets the project running on a fresh machine: installing **uv**, creating the Python
environment, placing the data, and the day-to-day uv commands you will need.

> **TL;DR**
> 1. Install uv (once per machine), following the [official installation guide](https://docs.astral.sh/uv/getting-started/installation/).
> ```sh
> git clone <repo-url> && cd <repo>                   # 2. get the code
> uv sync                                             # 3. create .venv with the exact pinned packages
> # 4. place your dataset(s) in data/ (see "Data" below)
> uv run jupyter lab                                  # 5. start working
> ```

---

## 1. What is uv and why do we use it?

[uv](https://docs.astral.sh/uv/) is a fast Python package and project manager. It replaces
`pip`, `venv`, `pip-tools` and `pyenv` with one tool. In this project uv:

* **installs the right Python** (3.14, pinned in `.python-version`), even if the system doesn't have it,
* **creates a virtual environment** in `.venv/` that is isolated from your system Python,
* **installs the exact same package versions for everyone**, recorded in `uv.lock`,
* **runs commands inside that environment** with `uv run …`, so you never need to "activate" anything.

The files involved:

| File | What it is | Edit by hand? | Committed? |
|---|---|---|---|
| `pyproject.toml` | project metadata and the **direct** dependencies, with minimum versions | rarely; use `uv add` / `uv remove` | yes |
| `uv.lock` | the **full resolved** dependency tree with exact versions and hashes | **never** | yes |
| `.python-version` | the Python version uv uses for this project | rarely | yes |
| `.venv/` | the actual environment, rebuilt from the two files above | never | **no** |

`pyproject.toml` says *what we need*, `uv.lock` says *exactly what we got*, and `.venv/` is
disposable. You can always delete it and rebuild it with `uv sync`.

---

## 2. Install uv (once per machine)

Follow the official **[uv installation guide](https://docs.astral.sh/uv/getting-started/installation/)**
for your operating system. It covers the standalone installer as well as package managers
(Homebrew, WinGet, pipx, …) and explains how to update uv later.

Restart the terminal, then check:

```sh
uv --version          # this project was set up with uv 0.13.x
```

---

## 3. Get the code and create the environment

```sh
git clone <repo-url>
cd <repo>
uv sync
```

`uv sync` does all of the following:

1. reads `.python-version` and finds Python 3.14. If it isn't installed, uv **downloads it
   automatically** into its own cache, without touching your system Python.
2. creates `.venv/` in the project root,
3. installs every package from `uv.lock`, **including the `dev` group** (JupyterLab, ipykernel),
4. installs this project's own package (`src/zarr_project`) in **editable mode**, so
   `import zarr_project` works everywhere and code changes take effect without reinstalling.

Useful variants:

```sh
uv sync --locked      # fail instead of updating uv.lock if it is out of date (good for CI / sanity checks)
uv sync --no-dev      # skip JupyterLab etc. (e.g. on a cluster where you only run scripts)
```

Check that it worked:

```sh
uv run python -c "import pbzarr, xarray, dask; print('ok')"
```

---

## 4. Data

All datasets live in the `data/` folder, which is **not in git**. Genomic datasets are typically
far too large for version control, so `data/` is git-ignored apart from a placeholder file
(`data/.gitkeep`) that keeps the folder in the repository. Each user places the datasets they work
with there manually.

```
data/
├── .gitkeep
├── <dataset>/              # e.g. a Zarr / PBZ store, BAM/BED files, …
└── <another-dataset>/
```

Copy a dataset in, or symlink it to avoid duplicating large files on the same machine:

```sh
cp -r /path/to/<dataset> data/
ln -s /path/to/<dataset> data/<dataset>
```

Anything the code generates (caches, intermediate results) also goes under `data/`, so it stays
out of git automatically.

---

## 5. Working in the project

### Running code: `uv run`

`uv run <command>` runs any command inside the project environment. It also checks first that
`.venv` matches `uv.lock` and syncs it if needed, so you never work in a stale environment.

```sh
uv run python script.py
uv run python -c "import xarray; print(xarray.__version__)"
uv run jupyter lab
```

You *can* activate the environment the classic way instead (`source .venv/bin/activate` on
Linux/macOS, `.venv\Scripts\activate` on Windows) and then use `python` / `jupyter` directly.
Just remember to `deactivate` afterwards.

### Jupyter

```sh
uv run jupyter lab
```

JupyterLab runs from the project environment, so the default **Python 3 (ipykernel)** kernel
already sees all packages. Notes:

* Put notebooks in `notebooks/`. **Notebooks are not committed for now**: `*.ipynb` is
  git-ignored, and only the empty `notebooks/` folder is tracked.
* Notebooks in `notebooks/` reach the data via a relative path, e.g. `"../data/<dataset>"`.
* To use code from `src/zarr_project/` in a notebook and pick up edits without restarting:

  ```python
  %load_ext autoreload
  %autoreload 2
  import zarr_project
  ```

* **Using an external Jupyter** (e.g. a system-wide install): register the environment as a
  named kernel once, then pick "zarr-project" in the kernel menu:

  ```sh
  uv run python -m ipykernel install --user --name zarr-project --display-name "zarr-project"
  ```

### IDEs

Point the IDE to the interpreter at **`.venv/bin/python`** (Windows: `.venv\Scripts\python.exe`).

* **VS Code:** *Python: Select Interpreter*, then pick `./.venv/bin/python`. For notebooks, choose
  the same interpreter as the kernel.
* **PyCharm:** *Settings → Project → Python Interpreter → Add → Existing*, then select
  `.venv/bin/python`. Recent PyCharm versions also detect uv projects automatically.

---

## 6. Managing dependencies

**Always use uv commands, not `pip install`.** pip changes `.venv` without updating
`pyproject.toml` / `uv.lock`, so your teammates won't get the package, and the next `uv sync`
removes it.

| Task | Command |
|---|---|
| add a package | `uv add numpy` |
| add with a version constraint | `uv add "pandas>=3.0"` |
| add a dev-only tool (not needed to run the analysis) | `uv add --dev ruff` |
| remove a package | `uv remove numpy` |
| see the dependency tree | `uv tree` (or `uv tree --depth 1`) |
| upgrade one package to the newest allowed version | `uv lock --upgrade-package xarray && uv sync` |
| upgrade everything | `uv lock --upgrade && uv sync` |
| try a tool once without adding it | `uv run --with seaborn python …` or `uvx ruff check .` |

`uv add` / `uv remove` update `pyproject.toml` **and** `uv.lock` **and** `.venv` in one step.

**Commit `pyproject.toml` and `uv.lock` together** whenever either changes. After pulling
changes that touch them, run `uv sync`. `uv run` also does this automatically.

> Declare what you import. If code imports a package directly (e.g. `numpy`, `pandas`, `zarr`),
> add it with `uv add` even if it is already installed as a dependency of something else.
> Otherwise a future upgrade of that other package could silently drop it.

---

## 7. Project layout

```
.
├── pyproject.toml        # project metadata + dependencies
├── uv.lock               # exact pinned versions (generated; commit it, don't edit it)
├── .python-version       # Python version for uv (3.14)
├── README.md
├── docs/                 # documentation (this file, notes, reports)
├── src/zarr_project/     # reusable project code (importable as `zarr_project`)
├── notebooks/            # Jupyter notebooks (local only; *.ipynb is git-ignored)
├── data/                 # input data + generated caches (git-ignored; see section 4)
└── .venv/                # virtual environment (generated by `uv sync`; git-ignored)
```

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `uv: command not found` after installing | restart the terminal; if it persists, see the [uv installation guide](https://docs.astral.sh/uv/getting-started/installation/) |
| `No interpreter found for Python 3.14` | `uv python install 3.14` (uv normally does this automatically; it can fail offline) |
| `The lockfile needs to be updated` with `--locked` | someone changed `pyproject.toml` without re-locking: run `uv lock`, then commit `uv.lock` |
| `ModuleNotFoundError` in Jupyter | the notebook uses the wrong kernel. Start Jupyter with `uv run jupyter lab`, or select the `.venv` / "zarr-project" kernel |
| something is weird with the environment | `rm -rf .venv && uv sync` rebuilds it from scratch (safe: `.venv` holds nothing of yours) |
| `FileNotFoundError` for a dataset | check it is in `data/` (section 4); notebooks use `../data/…`, scripts run from the repo root use `data/…` |
| computations run out of memory | fewer threads or processes (`export ZARR_PROJECT_THREADS=4`), or on a cluster ask for more `--mem` (section 9) |

---

## 9. Running on a cluster (SLURM)

For datasets too large for a laptop, run the CLI and the dashboard on a compute node and view the
dashboard in your laptop's browser through an SSH tunnel. Nothing else changes: same code, same
cache format, same commands.

### One-time setup

Clone the repo on a **shared filesystem** (project storage, not `/tmp` or node-local scratch), then:

```sh
uv sync
```

Tell the code where the data and the cache live (put these in `~/.bashrc` or your job scripts):

```sh
export ZARR_PROJECT_DATA=/proj/<project>/data        # folder with the *.pbz stores and grouping CSVs
export ZARR_PROJECT_CACHE=/proj/<project>/cache      # shared: CLI jobs and the dashboard reuse results
```

Relative paths are resolved from the repo root. Without these variables, `data/` and `.cache/` in
the repo are used.

### Threads or processes

Dask uses every core it can see by default, which can be more than your allocation. The code
reads the limit at compute time:

| Variable | When |
|---|---|
| `SLURM_CPUS_PER_TASK` | set by SLURM inside a job (`-c N`); used automatically |
| `ZARR_PROJECT_THREADS` | set it yourself to override, e.g. `export ZARR_PROJECT_THREADS=4`. With processes, it is the number of worker processes |
| `ZARR_PROJECT_SCHEDULER` | `threads` (default) or `processes` |

**Why processes:** zarr decodes every chunk on one shared I/O thread, so with threads the read
speed stops at about 0.5–0.65 GB/s, however many cores you ask for. Each worker process has its
own, so processes scale until the filesystem or the node is the limit.

Measured on the cluster (192 samples, 13.6 TB uncompressed):

| | Read speed | One-contig test |
|---|---|---|
| threads, 8 / 16 / 32 | 0.65 / 0.57 / 0.51–0.55 GB/s (probe) | 153 s (32 threads) |
| **processes, 16** | **1.6–4.0 GB/s** (full runs below) | **31 s** |
| processes, 32 | | 37 s, needs >16 GB |

**When to use which:**

- **Processes, 16 workers, one calculation per command:** batch jobs on big datasets.
- **Threads:** the dashboard, and batches where calculations share reads
  (`sample_mean sample_histogram` together). With processes, a chunk used by two calculations is
  copied between processes, which made a shared batch about 2× *slower* than two separate runs.
- More than 16 processes didn't help on our cluster (32 was slightly slower).

**Never run calculations on the login node.** Start a job first.

### Interactive: the dashboard on a compute node

1. Get a node (adjust account, partition, cores, memory and time to your cluster):
   ```sh
   salloc -A <account> -p <partition> -c 8 --mem=32G -t 04:00:00
   hostname                      # note the node name, e.g. r123
   ```
   On some clusters `salloc` gives you a shell on the login node. Then run the commands below with
   `srun --pty bash` first, or prefix them with `srun`.
2. Start the dashboard **without** `--show` (there is no browser on the node):
   ```sh
   uv run --package dashboard dashboard --port 5006
   ```
3. On your **laptop**, open a tunnel and browse to <http://localhost:5006/app>:
   ```sh
   ssh -N -L 5006:<node>:5006 <user>@<cluster-login-host>
   ```
   If port 5006 is taken (on the node or the laptop), pick another, e.g. `--port 5123` and
   `-L 5123:<node>:5123`, and open `http://localhost:5123/app`.

The dashboard stops when the job ends (`-t`). Results computed so far stay in the cache.

> **Security:** the dashboard has no login. The tunnel keeps it off the internet, but other users
> of the cluster can reach `<node>:5006` while it runs. If your cluster allows SSH to nodes where
> you have a job, the safer variant is to listen on the node's loopback only and hop through the
> login host:
> ```sh
> uv run --package dashboard dashboard --port 5006 --address 127.0.0.1     # on the node
> ssh -N -J <user>@<cluster-login-host> -L 5006:localhost:5006 <user>@<node>  # on the laptop
> ```

### Batch: fill the cache with the CLI

Long scans are best run as batch jobs. They write to the shared cache, so the dashboard shows the
results without pressing **Run**. Use `--cache-only` to only fill the cache, or `--out-dir DIR`
to also write `<calc>.csv` files.

Plan first (on a compute node, not the login node):

```sh
uv run zarr-project info big                          # size, chunks, contigs
uv run zarr-project estimate big sample_mean sample_histogram binned_depth --window 200000 \
    --ignore-cache --probe --threads 8                # RAM, and time on threads
```

The probe measures **threads** speed. Don't use it with `ZARR_PROJECT_SCHEDULER=processes`:
starting the workers dominates the short probe and it reports far too little. For processes, use
the measured runs below as a guide.

`precompute.sbatch`:

```sh
#!/bin/bash
#SBATCH -A <account>
#SBATCH -p <partition>
#SBATCH -J zp-precompute
#SBATCH -c 16
#SBATCH --mem=32G
#SBATCH -t 10:00:00
#SBATCH -o logs/%x_%j.out      # logs/ must exist before sbatch

set -euo pipefail

DS=big                                   # dataset name in $ZARR_PROJECT_DATA, or a path
cd /proj/<project>/uu-abi-2026-project

export ZARR_PROJECT_DATA=/proj/<project>/data
export ZARR_PROJECT_CACHE=/proj/<project>/cache
export ZARR_PROJECT_SCHEDULER=processes
export ZARR_PROJECT_THREADS=16

run() {
    echo "=== $(date '+%F %T') $*"
    uv run --no-sync zarr-project batch "$DS" "$@" --cache-only --log-every 120
}

# One calculation per command: with processes, sharing reads is slower than reading twice
run sample_mean
run sample_histogram
run binned_depth contig_mean --window 200000      # 200 kb = CONTIG_WINDOW and the PCA default

echo "=== $(date '+%F %T') all done"
```

```sh
uv sync && mkdir -p logs          # once, on the login node; --no-sync then skips it in the job
sbatch precompute.sbatch
tail -f logs/zp-precompute_<jobid>.out
seff <jobid>                      # afterwards: run time and real peak memory
```

Measured with this script (192 samples, 13.6 TB uncompressed, 16 processes):

| Command | Time | Read speed |
|---|---|---|
| `sample_mean` | 57 min | ~4.0 GB/s |
| `sample_histogram` | 68 min | ~3.3 GB/s |
| `binned_depth contig_mean --window 200000` | 140 min | ~1.6 GB/s |
| **total** | **4.4 h** | (about 16 h on threads) |

Notes:

- **Every command caches its result as soon as it finishes.** If the job hits its time limit,
  resubmit the same file: finished calculations then take seconds.
- **`contig_mean`, `pca` and `relative_coverage` are derived:** they are never cached themselves.
  The dashboard computes them instantly from the cached `binned_depth` (200 kb) and `sample_mean`.
  `zarr-project estimate big contig_mean pca relative_coverage` should say *nothing to compute*.
- **Progress:** in a job, `batch` prints a line every `--log-every` seconds with %, ETA and
  memory (`rss`, which includes the worker processes).
- **Cache housekeeping:** `zarr-project cache ls big` lists entries; `zarr-project cache rm big`
  removes stale ones (`--dry-run` first).
- **Benchmarking:** add `--no-cache` to `run`, or point `ZARR_PROJECT_CACHE` at an empty folder
  (see the Benchmarking section of `docs/mvp-plan.md`).

### Memory

Memory grows with the number of workers and the chunk size (`zarr-project info`), not with
genome length. Roughly 0.3 GB of Python per process, plus 2–3 chunks per worker:

| Setup (chunks ~0.1 GB) | Peak |
|---|---|
| 8 threads | ~3 GB |
| 16 processes | ~8–9 GB, fits `--mem=16G` |
| 32 processes | ~16–17 GB: **killed** at 16 GB (`BrokenProcessPool`), fine with 32 GB |

`BrokenProcessPool: A process in the process pool was terminated abruptly` means a worker was
killed, almost always for memory. Check with `sacct -j <jobid> -o JobID,State,MaxRSS` and raise
`--mem` or lower `ZARR_PROJECT_THREADS`. `estimate` doesn't yet count the per-process overhead,
so add about 0.3 GB × workers to its number when using processes.

---

## 10. Command cheat sheet

```sh
uv sync                       # create/update .venv from uv.lock
uv run <cmd>                  # run anything inside the environment
uv run jupyter lab            # start JupyterLab
uv add <pkg> / uv remove <pkg>
uv add --dev <pkg>            # dev-only dependency
uv lock --upgrade-package <pkg>
uv tree                       # what is installed and why
uv python list                # Python versions uv can see
uv self update                # update uv itself
```
