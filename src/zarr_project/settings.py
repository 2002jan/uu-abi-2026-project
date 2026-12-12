import os

from zarr_project.env import ENV_PREFIX


def dask_threads() -> int | None:
    for var in [f"{ENV_PREFIX}_THREADS", "SLURM_CPUS_PER_TASK"]:
        value = os.environ.get(var)
        if not value:
            continue
        try:
            return int(value)
        except ValueError:
            raise ValueError(f"${var} must be an integer, got {value!r}") from None

    return None

def dask_scheduler() -> str:
    value = os.environ.get(f"{ENV_PREFIX}_SCHEDULER", "threads")
    if value not in ("threads", "processes"):
        raise ValueError(f"${ENV_PREFIX}_SCHEDULER must be 'threads' or 'processes', got {value!r}")
    return value