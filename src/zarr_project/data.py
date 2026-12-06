
import pbzarr
import xarray

from zarr_project.paths import DATA_DIR


def get_datasets():
    return sorted(p for p in DATA_DIR.glob("*.pbz") if p.is_dir())

def load_dataset(ds_path) -> xarray.Dataset:
    return pbzarr.open(ds_path)
