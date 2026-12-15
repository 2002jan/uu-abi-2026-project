import xarray as xr


def by_contig(da: xr.DataArray):
    return (da.swap_dims(region="region_contig")
            .drop_vars(["region", "reference"], errors="ignore")
            .rename(region_contig="contig"))
