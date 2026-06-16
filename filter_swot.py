"""
Filter SWOT LakeSP water surface elevation (WSE) data.

Applies quality filters to SWOT LakeSP observations to remove
ice-contaminated, poorly calibrated, and high-uncertainty observations.

Works with data from any source:
  - Hydrocron CSV exports (time column: time_str, fill value: -999999999999)
  - LakeSP parquet files (time column: t_start, fill value: -9999)

Standalone usage:
    uv run src/utils/filter_swot.py input.csv -o filtered.csv
    uv run src/utils/filter_swot.py input.parquet -o filtered.parquet

As a library:
    from filter_swot import filter_swot
    df_clean = filter_swot(df)
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["pandas", "numpy", "pyarrow"]
# ///

import argparse
import numpy as np
import pandas as pd


# ── Default thresholds ────────────────────────────────────────────────
DEFAULTS = {
    "ice_clim_f": 2,      # max allowed ice flag (0=ice-free, 1=ice-affected, 2=ice-covered)
    "xovr_cal_q": 1,      # max allowed crossover cal quality (0=good, 1=acceptable, 2+=suspect)
    "wse_u": 0.1,         # max WSE uncertainty in metres
    "wse_std": 0.4,       # max within-lake WSE std dev in metres
    "dark_frac": 0.5,     # max dark water fraction
    "partial_f": False,   # if True, keep only fully-observed lakes (partial_f == 0)
    "start_date": "2023-07-21",  # SWOT science orbit start
    "end_date": None,     # no default end date
    "outlier_window": 5,  # rolling-median window size for outlier removal
    "outlier_thresh": 2.0, # max deviation from local median in metres
}


def filter_swot(
    df,
    ice_clim_f=DEFAULTS["ice_clim_f"],
    xovr_cal_q=DEFAULTS["xovr_cal_q"],
    wse_u=DEFAULTS["wse_u"],
    wse_std=DEFAULTS["wse_std"],
    dark_frac=DEFAULTS["dark_frac"],
    require_full_obs=DEFAULTS["partial_f"],
    start_date=DEFAULTS["start_date"],
    end_date=DEFAULTS["end_date"],
    outlier_window=DEFAULTS["outlier_window"],
    outlier_thresh=DEFAULTS["outlier_thresh"],
    remove_outliers=False,
):
    """
    Filter a SWOT LakeSP DataFrame.

    Parameters
    ----------
    df : pd.DataFrame
        Raw SWOT data with at minimum: wse, wse_u, wse_std, ice_clim_f,
        xovr_cal_q. Time column can be time_str (Hydrocron) or t_start
        (parquet). dark_frac is filtered if present.
    ice_clim_f : int
        Max allowed climatological ice flag value.
        0 = ice-free only, 1 = include ice-affected, 2 = include ice-covered.
    xovr_cal_q : int
        Max allowed crossover calibration quality flag value.
        0 = good only, 1 = include acceptable, 2 = include suspect.
    wse_u : float
        Max allowed WSE uncertainty (m).
    wse_std : float
        Max allowed within-lake WSE standard deviation (m).
    dark_frac : float
        Max allowed dark water fraction.
    require_full_obs : bool
        If True, keep only fully-observed passes (partial_f == 0). Use this
        when relying on SWOT area_total, since partial observations
        underestimate lake area. Default False.
    start_date : str or None
        Earliest date to keep (inclusive), as 'YYYY-MM-DD'. Default '2023-07-21'
        (SWOT science orbit start). Set to None to disable.
    end_date : str or None
        Latest date to keep (inclusive), as 'YYYY-MM-DD'. Default None (no limit).
    outlier_window : int
        Number of observations in the rolling-median outlier window.
    outlier_thresh : float
        Max allowed deviation (m) from the local rolling median.
    remove_outliers : bool
        Whether to apply rolling-median outlier removal (default False).

    Returns
    -------
    pd.DataFrame
        Filtered copy of the input, sorted by time.
    """
    out = df.copy()

    # ── Detect time column ────────────────────────────────────────────
    # Hydrocron exports use "time_str"; LakeSP parquet uses "t_start"
    time_col = None
    if "time_str" in out.columns:
        time_col = "time_str"
    elif "t_start" in out.columns:
        time_col = "t_start"

    if time_col is not None:
        out[time_col] = pd.to_datetime(out[time_col], format="ISO8601", errors="coerce")
        out = out.dropna(subset=[time_col]).sort_values(time_col)
        out = out.drop_duplicates(subset=[time_col], keep="last")

    # ── Date range filter ────────────────────────────────────────────
    if time_col is not None:
        if start_date is not None:
            out = out[out[time_col] >= pd.Timestamp(start_date)]
        if end_date is not None:
            out = out[out[time_col] <= pd.Timestamp(end_date)]

    # ── Replace SWOT fill values ──────────────────────────────────────
    # Hydrocron uses -999999999999; parquet uses -9999
    out = out.replace(-999999999999, np.nan)
    out["wse"] = out["wse"].replace(-9999, np.nan)

    # Coerce numeric columns (Hydrocron CSVs may load as strings)
    numeric_cols = ["wse", "wse_u", "wse_std", "ice_clim_f", "xovr_cal_q", "dark_frac"]
    for col in numeric_cols:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    # ── Quality filters ───────────────────────────────────────────────
    mask = (out["wse"] > 0) & (out["wse_std"] > 0)

    mask &= out["wse_u"] < wse_u
    mask &= out["wse_std"] < wse_std
    mask &= out["ice_clim_f"] <= ice_clim_f
    mask &= out["xovr_cal_q"] <= xovr_cal_q

    if "dark_frac" in out.columns:
        mask &= out["dark_frac"] < dark_frac

    if require_full_obs and "partial_f" in out.columns:
        mask &= out["partial_f"] == 0

    out = out[mask].reset_index(drop=True)

    # ── Outlier removal ───────────────────────────────────────────────
    if remove_outliers and len(out) >= 3:
        wse = out["wse"].values
        half = outlier_window // 2
        valid = np.ones(len(wse), dtype=bool)
        for i in range(len(wse)):
            start = max(0, i - half)
            end = min(len(wse), i + half + 1)
            local_med = np.median(wse[start:end])
            if abs(wse[i] - local_med) > outlier_thresh:
                valid[i] = False
        out = out[valid].reset_index(drop=True)

    return out


# ── SQL WHERE clause builder ──────────────────────────────────────────

def filter_swot_sql(
    prefix="p",
    time_col="t_start",
    ice_clim_f=DEFAULTS["ice_clim_f"],
    xovr_cal_q=DEFAULTS["xovr_cal_q"],
    wse_u=DEFAULTS["wse_u"],
    wse_std=DEFAULTS["wse_std"],
    start_date=DEFAULTS["start_date"],
    end_date=DEFAULTS["end_date"],
):
    """
    Build a SQL WHERE clause for filtering SWOT LakeSP parquet data.

    Returns a string of AND-joined conditions (no leading WHERE/AND).
    Use in DuckDB queries like: WHERE {filter_swot_sql()}

    Parameters
    ----------
    prefix : str
        Table alias (default 'p').
    time_col : str
        Name of the timestamp column (default 't_start').
    ice_clim_f, xovr_cal_q, wse_u, wse_std : same as filter_swot().
    start_date, end_date : str or None
        Date bounds as 'YYYY-MM-DD'.

    Returns
    -------
    str
        SQL fragment, e.g. "p.wse > 0 AND p.wse_std > 0 AND ..."
    """
    p = f"{prefix}." if prefix else ""
    clauses = [
        f"{p}wse > 0",
        f"{p}wse_std > 0",
        f"{p}wse_std < {wse_std}",
        f"{p}wse_u < {wse_u}",
        f"{p}ice_clim_f <= {ice_clim_f}",
        f"{p}xovr_cal_q <= {xovr_cal_q}",
    ]
    if start_date is not None:
        clauses.append(f"{p}{time_col} >= '{start_date}'")
    if end_date is not None:
        clauses.append(f"{p}{time_col} <= '{end_date}'")
    return "\n        AND ".join(clauses)


# ── CLI entry point ───────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Filter SWOT LakeSP CSV data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", help="Path to input file (.csv or .parquet)")
    parser.add_argument("-o", "--output", default=None,
                        help="Output path (default: <input>_filtered.<ext>)")
    parser.add_argument("--ice-clim-f", type=int, default=DEFAULTS["ice_clim_f"])
    parser.add_argument("--xovr-cal-q", type=int, default=DEFAULTS["xovr_cal_q"])
    parser.add_argument("--wse-u", type=float, default=DEFAULTS["wse_u"])
    parser.add_argument("--wse-std", type=float, default=DEFAULTS["wse_std"])
    parser.add_argument("--dark-frac", type=float, default=DEFAULTS["dark_frac"])
    parser.add_argument("--require-full-obs", action="store_true",
                        help="Keep only fully-observed passes (partial_f == 0). Use when analyzing SWOT area.")
    parser.add_argument("--start-date", type=str, default=DEFAULTS["start_date"],
                        help="Earliest date to keep, YYYY-MM-DD (default: 2023-07-21)")
    parser.add_argument("--end-date", type=str, default=DEFAULTS["end_date"],
                        help="Latest date to keep, YYYY-MM-DD (default: no limit)")
    parser.add_argument("--outlier-window", type=int, default=DEFAULTS["outlier_window"])
    parser.add_argument("--outlier-thresh", type=float, default=DEFAULTS["outlier_thresh"])
    parser.add_argument("--no-outlier-removal", action="store_true")

    args = parser.parse_args()

    input_path = args.input
    if input_path.endswith(".parquet"):
        df = pd.read_parquet(input_path)
    else:
        df = pd.read_csv(input_path)
    n_before = len(df)

    df_clean = filter_swot(
        df,
        ice_clim_f=args.ice_clim_f,
        xovr_cal_q=args.xovr_cal_q,
        wse_u=args.wse_u,
        wse_std=args.wse_std,
        dark_frac=args.dark_frac,
        require_full_obs=args.require_full_obs,
        start_date=args.start_date,
        end_date=args.end_date,
        outlier_window=args.outlier_window,
        outlier_thresh=args.outlier_thresh,
        remove_outliers=not args.no_outlier_removal,
    )

    if args.output:
        out_path = args.output
    elif input_path.endswith(".parquet"):
        out_path = input_path.replace(".parquet", "_filtered.parquet")
    else:
        out_path = input_path.replace(".csv", "_filtered.csv")

    if out_path.endswith(".parquet"):
        df_clean.to_parquet(out_path, index=False)
    else:
        df_clean.to_csv(out_path, index=False)
    print(f"{n_before} -> {len(df_clean)} observations ({n_before - len(df_clean)} removed)")
    print(f"Saved to {out_path}")


if __name__ == "__main__":
    main()
