# filter_swot.py

Filter SWOT LakeSP water surface elevation (WSE) data.

Works with data from any source:
- **Hydrocron CSV exports** — time column `time_str`, fill value `-999999999999`
- **LakeSP parquet files** (e.g., from PO.DAAC or JPL archives) — time column `t_start`, fill value `-9999`

The module auto-detects the format. Requires only `pandas`, `numpy`, and `pyarrow`.

## Quick start

```bash
# Filter a Hydrocron CSV export
uv run src/utils/filter_swot.py my_lake.csv -o my_lake_filtered.csv

# Filter a LakeSP parquet file
uv run src/utils/filter_swot.py lakesp_prior.parquet -o filtered.parquet

# Or import in your own script
from filter_swot import filter_swot
import pandas as pd

df = pd.read_csv("my_lake.csv")       # or pd.read_parquet(...)
df_clean = filter_swot(df)
```

## The filters

Each threshold is configurable. The defaults below are designed for
WSE trend analysis in permafrost-region lakes.

| Parameter | Default | Column | What it does |
|---|---|---|---|
| `ice_clim_f` | `<= 2` (no filter) | `ice_clim_f` | Climatological ice flag. `0` = ice-free, `1` = ice-affected (partially frozen, may still be usable), `2` = ice-covered (unreliable). Set to `0` for ice-free only, `1` to include ice-affected. |
| `xovr_cal_q` | `<= 1` | `xovr_cal_q` | Crossover calibration quality. `0` = good, `1` = acceptable, `2+` = suspect. Set to `0` for highest-quality only. |
| `wse_u` | `< 0.1 m` | `wse_u` | WSE measurement uncertainty. Higher values indicate the height retrieval is less precise. |
| `wse_std` | `> 0, < 0.4 m` | `wse_std` | Within-lake WSE standard deviation. Large values suggest contamination from land, ice, or layover. `wse_std = 0` usually means only one pixel was observed. |
| `dark_frac` | `< 0.5` | `dark_frac` | Fraction of the lake classified as dark water. High values indicate the surface is not well-resolved (wind roughening, vegetation, thin ice). |
| `require_full_obs` | `False` | `partial_f` | If True, keep only fully-observed passes (`partial_f == 0`). Enable when using SWOT `area_total`, since partial observations underestimate lake area. Not needed for WSE-only analysis. |
| `wse` | `> 0` | `wse` | Drops fill values and missing data. |

### Optional Outlier removal

After quality filtering, a rolling-median outlier detector flags observations
that deviate more than `outlier_thresh` (default 2.0 m) from a local
median computed over `outlier_window` (default 5) consecutive observations.
Disable with `--no-outlier-removal` or `remove_outliers=False`.

## Adjusting thresholds

### Common adjustments
- **`ice_clim_f=0`** (stricter): Use for trend detection where ice-season
  observations add noise. This is the most impactful filter for Arctic lakes.
- **`ice_clim_f=1`** (default): Includes potentially ice-affected observations.
- **`ice_clim_f=2`**: Ignore ice climatology flag.
- **`require_full_obs`**: Default is False, set to True if using SWOT Area

### Other useful adjustments
- **`wse_std` and `dark_frac`**: These are the go-to adjustments to balance
accuracy vs. temporal frequency. Stricter (lower) thresholds will improve
accuracy at the expense of revisit frequency.

### Less common adjustments
- **`wse_u`**: Tighter uncertainty for lakes where you need precise
  absolute WSE values (e.g., storage change calculations).
- **`outlier_thresh`**: Increase for lakes with legitimate rapid WSE changes
  (e.g., reservoirs, flood-pulse lakes).
- **`xovr_cal_q`**: Pretty much never change this.
 
### How to adjust thresholds

### CLI

```bash
# Strict: ice-free only, tighter uncertainty
uv run src/utils/filter_swot.py lake.csv --ice-clim-f 0 --wse-u 0.05

# Lenient: include ice-covered, relax std dev
uv run src/utils/filter_swot.py lake.csv --ice-clim-f 2 --wse-std 0.6

# Skip outlier removal entirely
uv run src/utils/filter_swot.py lake.csv --no-outlier-removal
```

### Python

```python
from filter_swot import filter_swot

# Strict: ice-free only
df_strict = filter_swot(df, ice_clim_f=0)

# Lenient: relax wse_std for noisier lakes, skip outlier removal
df_lenient = filter_swot(df, wse_std=0.6, remove_outliers=False)

# Include ice-covered observations
df_all_ice = filter_swot(df, ice_clim_f=2)

# Using SWOT area: require fully-observed passes
df_area = filter_swot(df, require_full_obs=True)
```


## Input format

The module auto-detects the data source based on column names:

| Source | Time column | Fill value | Typical format |
|---|---|---|---|
| Hydrocron API | `time_str` | `-999999999999` | CSV |
| LakeSP parquet (PO.DAAC / JPL) | `t_start` | `-9999` | Parquet |

All other column names (`wse`, `wse_u`, `wse_std`, `ice_clim_f`, `xovr_cal_q`,
`dark_frac`) are the same across both sources. If `dark_frac` is not present
in your data, that filter is skipped automatically.

## SWOT flag reference

For full documentation of SWOT LakeSP quality flags, see the
[SWOT L2 HR LakeSP Product Description Document](https://podaac.jpl.nasa.gov/SWOT).
