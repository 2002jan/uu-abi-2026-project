import os
from pathlib import Path

from zarr_project.env import ENV_PREFIX

REPO_ROOT = Path(__file__).resolve().parents[2]

def _dir(env_var: str, default: Path) -> Path:
    value = os.environ.get(env_var)
    if not value:
        return default
    p = Path(value).expanduser()
    return p if p.is_absolute() else (REPO_ROOT / p)

DATA_DIR = _dir(f"{ENV_PREFIX}_DATA", REPO_ROOT / "data")
CACHE_DIR = _dir(f"{ENV_PREFIX}_CACHE", REPO_ROOT / ".cache")