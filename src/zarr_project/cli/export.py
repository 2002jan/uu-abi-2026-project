import sys
from pathlib import Path

import pandas as pd
import xarray as xr


def to_long(result: pd.DataFrame | xr.DataArray, name: str) -> pd.DataFrame:
    if isinstance(result, pd.DataFrame):
        return result

    result.drop_vars("reference", errors="ignore")
    df = result.rename(name).to_dataframe().reset_index()
    return df[[c for c in df.columns if c != name] + [name]] # Value column is last

def estimate_mb(lazy) -> float | None:
    if isinstance(lazy, xr.DataArray):
        return lazy.size * lazy.dtype.itemsize / 1e6

    return None

def write(result, name: str, out: Path | None):
    if out is None:
        to_long(result, name).to_csv(sys.stdout, sep="\t", index=False)
    elif out.suffix == ".csv":
        to_long(result, name).to_csv(out, sep=",", index=False)
    elif out.suffix == ".zarr":
        if not isinstance(result, xr.DataArray):
            raise SystemExit(".zarr is only supported for array results. Use .csv instead")
        result.rename(name).to_zarr(out, mode="w", consolidated=False)
    else:
        raise SystemExit(f"Unknown output format {out.suffix!r}: use .csv or .zarr")