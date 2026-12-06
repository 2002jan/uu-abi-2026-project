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

