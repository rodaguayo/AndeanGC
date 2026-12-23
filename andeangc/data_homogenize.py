"""Parse the raw exports into tidy frames (notebook 01).

Two providers ship one workbook per gauge, in two different layouts, and both parsers
here report and skip a workbook they cannot read rather than aborting the batch:

- SENAMHI, through the ANA portal: a metadata block in the first rows, then a year x day
  table with one column per month. The field labels vary between exports (accented or not,
  Spanish or English), so `extract_metadata` matches on substrings rather than fixed cell
  positions. `process_excel_files` is the entry point.
- SNHI: a two-column daily table under a title row that carries the station number.
  `read_snhi_files` is the entry point, and returns the batch already keyed by `gauge_id`.
- GLACIOCLIM (Zongo glacier, Bolivia): one tab-separated text file per hydrological year,
  hourly, for a single gauge. `read_glacioclim_files` averages it to daily flow.

`format_gauge_ids`, `stamp_gauge_ids` and `assign_gauge_ids` are the tail of
homogenisation and serve every source, including the two this module does not parse:
nb01 stamps CAMELS-CL with them so that all four sources reach the merge in nb03
already keyed by `gauge_id`.
"""

import re
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from tqdm import tqdm


def extract_metadata(file_path: Path) -> dict[str, str | int | None]:
    """Extract one gauge's metadata from an ANA Excel file.

    Returns the fields the pipeline needs (name, operator, lat/lon, altitude),
    with `None` for anything the workbook does not carry. Takes a `Path`: the
    file name is reported back in the result.
    """
    # Read the first few rows to get metadata
    df_meta = pd.read_excel(file_path, header=None, nrows=15)
    
    metadata = {}
    
    # Extract metadata from the structured format
    for _, row in df_meta.iterrows():
        if pd.notna(row.iloc[0]):
            key = str(row.iloc[0]).strip()
            
            # Check for value in column 1 or 2
            value = None
            if len(row) > 1 and pd.notna(row.iloc[1]):
                value = str(row.iloc[1]).strip()
            elif len(row) > 2 and pd.notna(row.iloc[2]):
                value = str(row.iloc[2]).strip()
            
            if value:
                metadata[key] = value
    
    # Try to extract specific fields with common variations
    station_name = None
    operator = None
    latitude = None
    longitude = None
    altitude = None
    
    # Look for station name
    for key, value in metadata.items():
        if 'estación' in key.lower() or 'estacion' in key.lower() or 'station' in key.lower():
            station_name = value
        elif 'operador' in key.lower() or 'operator' in key.lower():
            operator = value
        elif 'latitud' in key.lower() or 'latitude' in key.lower() or 'geográficas' in key.lower():
            # Parse coordinates from string like "Latitud: -7.726 / Longitud: -77.665 / Altitud(msnm): 1200"
            coord_parts = value.split('/')
            for part in coord_parts:
                part = part.strip()
                if 'latitud' in part.lower():
                    latitude = part.split(':')[1].strip()
                elif 'longitud' in part.lower():
                    longitude = part.split(':')[1].strip()
                elif 'altitud' in part.lower():
                    altitude = part.split(':')[1].strip()
    
    return {
        'file_path': file_path.name,
        'gauge_name': station_name,
        'operator': operator,
        'gauge_lat': latitude,
        'gauge_lon': longitude,
        'altitude': altitude,
    }
    
def extract_timeseries_data(file_path: Path, metadata: dict) -> pd.Series:
    """Unpivot the year x day x month table into a daily series.

    Named after the gauge in `metadata`, reindexed onto a gap-free daily range
    so missing days are NaN rather than absent. Impossible dates produced by
    the rectangular layout (31 February and friends) are dropped.
    """
    
    # Read the data starting from row 13 (header) with first 31 rows of data
    df = pd.read_excel(file_path, header=13)
    
    # Get year, day, and month columns
    year_col = df.columns[0]  # Año
    day_col = df.columns[1]   # Día
    month_cols = df.columns[2:14]  # Ene through Dic
    
    # Convert to long format
    dates = []
    values = []
    
    for _, row in df.iterrows():
        year = row[year_col]
        day = row[day_col]
        
        # Skip rows with missing year or day
        if pd.isna(year) or pd.isna(day):
            continue
            
        for month_idx, month_col in enumerate(month_cols):
            value = row[month_col]
            
            # Create date (month_idx + 1 because enumerate starts at 0)
            try:
                date = pd.to_datetime(f"{int(year)}-{month_idx + 1:02d}-{int(day):02d}")
                dates.append(date)
                # Use np.nan for missing values instead of skipping
                values.append(value if pd.notna(value) else np.nan)
            except (ValueError, TypeError):
                # Skip invalid dates
                continue
    
    # Create pandas Series with station name
    station_name = metadata.get('gauge_name', 'Unknown')
    series = pd.Series(values, index=dates, name=station_name)
    
    # Fill missing dates with np.nan
    if len(series) > 0:
        full_date_range = pd.date_range(start=series.index.min(), end=series.index.max(), freq='D')
        series = series.reindex(full_date_range, fill_value=np.nan)
    
    return series

def process_excel_files(file_paths: Sequence[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Process multiple Excel files and return metadata and timeseries DataFrames

    Parameters:
    file_paths (list): List of Excel file paths

    Returns:
    tuple: (metadata_df, timeseries_df)
        - metadata_df: one row per station, with a `days_with_data` count
        - timeseries_df: date index, one column per station

    A workbook that raises is reported and skipped, so a single malformed
    export does not lose the rest of the batch.
    """
    
    all_metadata = []
    all_timeseries = []
    
    for file_path in tqdm(file_paths, desc="Processing Excel files"):
        try:
            # Extract metadata
            metadata = extract_metadata(file_path)
            
            # Extract timeseries
            series = extract_timeseries_data(file_path, metadata)
            
            # Add number of days with data to metadata
            metadata['days_with_data'] = series.notna().sum()
            
            all_metadata.append(metadata)
            all_timeseries.append(series)
            
        except Exception as e:  # noqa: BLE001 - one malformed export must not lose the batch
            print(f"Error processing {file_path}: {e}")
            continue
    
    # Create metadata DataFrame
    metadata_df = pd.DataFrame(all_metadata)
    
    # Create timeseries DataFrame by concatenating all series
    if all_timeseries:
        timeseries_df = pd.concat(all_timeseries, axis=1)
        # Sort by date index
        timeseries_df = timeseries_df.sort_index()
    else:
        timeseries_df = pd.DataFrame()
    
    return metadata_df, timeseries_df

def read_snhi_files(file_paths: Sequence[Path], prefix: str, zfill: int) -> pd.DataFrame:
    """Read the SNHI daily-flow workbooks into one wide frame, keyed by `gauge_id`.

    Each export is a two-column table (timestamp, mean daily flow) under a title row
    that reads `Datos Historicos - Estacion 1001 - Vinchina - Vinchina`. That title is
    the only place the station number appears — the file name does not carry it — so a
    workbook whose title does not match is reported and skipped rather than landing in
    the frame under a placeholder id.

    Timestamps are truncated to the day and the first record of a repeated day wins,
    matching `process_excel_files`: one column per gauge, one row per date.
    """
    series = []

    for file_path in tqdm(file_paths, desc="Reading SNHI workbooks"):
        title = pd.read_excel(file_path, nrows=1).columns[0]
        match = re.search(r"Estacion (\d+)", title)
        if match is None:
            print(f"No station number in {Path(file_path).name}: skipped")
            continue
        gauge_id = format_gauge_ids([match.group(1)], prefix, zfill)[0]

        table = pd.read_excel(file_path, header=1)
        dates = pd.to_datetime(table["Fecha y Hora"], format="%d/%m/%Y %H:%M", errors="coerce").dt.normalize()
        flow = pd.to_numeric(table["Caudal Medio Diario [m3/seg]"], errors="coerce")

        gauge = pd.Series(flow.to_numpy(), index=pd.DatetimeIndex(dates), name=gauge_id)
        gauge = gauge[gauge.index.notna()]
        series.append(gauge[~gauge.index.duplicated(keep="first")])

    if not series:
        return pd.DataFrame()

    data = pd.concat(series, axis=1, sort=False).sort_index()
    data.index.name = "date"
    return data


def read_glacioclim_files(file_paths: Sequence[Path], gauge_id: str) -> pd.DataFrame:
    """Read the GLACIOCLIM hourly files of one gauge into a daily-flow frame.

    Each file covers one hydrological year, September to August, and is named after
    it (`1999_2000.txt`). Its year column is not reliable: in some files it rolls
    over to the new year a day late. So the year is taken from the file name and
    advanced where the day of year drops back, and the hour from the time column.
    A day absent from a file (31 December in two leap years) becomes a gap.

    Discharge is the last column, with -9999 for missing hours. A day's mean is kept
    only when all 24 hours were measured.
    """
    series = []

    for file_path in file_paths:
        table = pd.read_csv(file_path, sep="\t").dropna(how="all")
        doy = np.floor(table.iloc[:, 1].astype(float) + 1e-6).astype(int)
        year = int(Path(file_path).stem[:4]) + (doy.diff() < 0).cumsum()
        timestamps = (pd.to_datetime(year.astype(str), format="%Y")
                      + pd.to_timedelta(doy - 1, unit="D")
                      + pd.to_timedelta(table.iloc[:, 2].astype(int), unit="h"))

        flow = table.iloc[:, -1].astype(float)
        series.append(pd.Series(flow.mask(flow == -9999).to_numpy(), index=pd.DatetimeIndex(timestamps)))

    if not series:
        return pd.DataFrame()

    hourly = pd.concat(series).sort_index()
    hourly = hourly[~hourly.index.duplicated(keep="first")]
    daily = hourly.resample("D").agg(["mean", "count"])

    data = daily["mean"].where(daily["count"] == 24).to_frame(gauge_id)
    data.index.name = "date"
    return data


def format_gauge_ids(codes: Sequence[str | int], prefix: str, zfill: int) -> list[str]:
    """Give institutional station codes their Andean-GC gauge_id form.

    The published join key is the institutional station code behind a source prefix,
    zero-padded to a fixed width (`gauge_id_prefix_*` / `gauge_id_zfill` in
    config.yml). This is the only place that spelling exists, so a change to those
    keys reaches every source.

    Codes reach this in three states, and all three must land on the same id:

    - bare, as the providers ship them — the DGA parquet (ints), the CAMELS-CL
      header (strings);
    - already carrying this prefix, because nb01 rewrites several files under their
      own names and `pixi run pipeline` runs twice;
    - carrying *another* prefix — PMET-obs's published series are keyed with the
      prefix of the release they came from, and nb01 hands `update_pmet_data` an
      `SNHI_data.csv` it has just keyed for Argentina. Those get re-keyed here.

    So a leading run of letters is dropped and the numeric code restamped. What is
    left must be a bare integer: a code that arrived as `1234.0` still raises rather
    than becoming an id that joins to nothing.
    """
    return [f"{prefix}{int(code):0{zfill}d}" for code in strip_gauge_prefix(codes)]


def strip_gauge_prefix(codes: Sequence[str | int]) -> list[str]:
    """Recover the bare institutional station code behind an Andean-GC gauge_id.

    The inverse of the stamping `format_gauge_ids` does, and its other half: the
    regex that decides what counts as a prefix lives here, so the two cannot drift.
    Codes that never carried a prefix pass through unchanged, which is what lets a
    caller mix ids and raw provider codes in one list.

    nb03 needs this because the join key of the *merge* is not the gauge_id: PMET-obs
    republishes DGA and RHN stations under their own institutional codes, so the same
    gauge arrives twice under two source prefixes that no longer collide.
    """
    return [str(int(re.sub(r"^[A-Za-z]+", "", str(code).strip()))) for code in codes]


def stamp_gauge_ids(table: pd.DataFrame, prefix: str, zfill: int,
                    source_column: str = "gauge_id_source") -> pd.DataFrame:
    """Re-key a provider table by `gauge_id`, keeping the institutional code beside it.

    CAMELS-CL is distributed keyed by the bare DGA station code, and nb01 rewrites
    its metadata and basins in place under the provider's own filenames. Dropping
    the bare code would make that rewrite one-way: the institutional code the
    provider joins on would survive only inside the ids the pipeline derived from it.

    So the original key is kept as `gauge_id_source` and the prefixed key is built
    from it, first column. A re-run rebuilds `gauge_id` from that column and is a
    no-op, which is what lets `pixi run pipeline` run twice — and keeps the id
    following `gauge_id_prefix_*` when that key changes, rather than freezing the
    spelling of the run that first stamped the file.
    """
    table = table.copy()
    if source_column in table:
        table = table.drop(columns="gauge_id", errors="ignore")   # a re-run: rebuild from source
    else:
        table = table.rename(columns={"gauge_id": source_column})
    table.insert(0, "gauge_id", format_gauge_ids(table[source_column], prefix, zfill))
    return table


def assign_gauge_ids(
    names: Sequence[str],
    registry_path: Path,
    prefix: str,
    zfill: int,
) -> list[str]:
    """Map SENAMHI station names to their permanent gauge ids.

    The ANDREA export carries no station code — every file downloads as
    `DatosSerie(N).xlsx`, where `N` is the browser's collision counter — so the
    ids used to come from the filename and moved whenever the archive was
    re-downloaded (`Condorcerro` was `P00000008` in v10 and `P00000009` in v11).
    `gauge_id` is the join key of the published dataset, so it must not depend on
    how the files arrived.

    The registry is therefore the authority: a two-column CSV
    (`gauge_name,gauge_id`) at `data/resources/gauge_ids_peru.csv`. A name already
    in it keeps its id forever. A name that is not gets the lowest unused number,
    and the registry is rewritten so the addition is visible. New names are sorted
    before they are numbered, so the result does not depend on the order the
    workbooks were read.

    Renaming a station upstream reads as a new station here — that is deliberate.
    It surfaces as an added registry row rather than silently rewriting an id that
    a published version already used.

    A missing registry raises rather than starting a fresh one. The registry lives
    under `data/`, which is not in git, so "absent" means it was lost or not synced
    — not that ids need inventing. Renumbering 26 stations from scratch would
    produce a plausible-looking dataset that no longer joins against any published
    version, and nothing downstream would notice.
    """
    if not registry_path.exists():
        raise FileNotFoundError(
            f"gauge id registry not found: {registry_path}\n"
            "It is not in git (it lives under data/), so restore it from the data backup "
            "rather than letting the pipeline assign new ids — regenerating it would "
            "renumber every Peruvian gauge and break joins against published versions."
        )
    registry = pd.read_csv(registry_path, dtype=str)
    known = dict(zip(registry["gauge_name"], registry["gauge_id"], strict=True))

    new = sorted(set(names) - set(known))
    if new:
        used = {int(i.removeprefix(prefix)) for i in known.values()}
        candidate = 1
        numbers = []
        for _ in new:
            while candidate in used:
                candidate += 1
            numbers.append(candidate)
            used.add(candidate)
        known.update(zip(new, format_gauge_ids(numbers, prefix, zfill), strict=True))
        (
            pd.DataFrame(sorted(known.items()), columns=["gauge_name", "gauge_id"])
            .to_csv(registry_path, index=False)
        )
        print(f"gauge_id registry: added {len(new)} station(s): {', '.join(new)}")

    return [known[name] for name in names]


def fill_short_gaps(data: pd.DataFrame, max_gap: int) -> pd.DataFrame:
    """Linearly interpolate gaps of at most `max_gap` consecutive days, and nothing else (notebook 04).

    Meant for gauges that skip weekends. pandas' `interpolate(limit=n)` alone does
    not do this: it fills the first n days of *every* gap, however long, and carries the last
    value forward past the end of a record. Here a gap longer than `max_gap` stays fully
    empty, and only gaps with an observation on both sides are filled.
    """
    missing = data.isna()
    runs = missing.ne(missing.shift()).cumsum()
    gap_length = missing.apply(lambda col: col.groupby(runs[col.name]).transform("sum"))
    filled = data.interpolate(method="linear", limit_area="inside")
    return filled.where(~missing | (gap_length <= max_gap))


def combine_workbooks(metadata: pd.DataFrame, data: pd.DataFrame,
                      preferred: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Merge a station's several workbooks into one series, in an explicit priority (notebook 01).

    `metadata` and `data` are what `process_excel_files` returns: one row and one column per
    workbook, in the same order, columns named by station. Within a station the workbooks are
    ranked `preferred` first, then by `days_with_data` (longest first); the top one wins where
    they overlap and the others fill its gaps. Keeping only the first column instead left the
    choice to the filename sort, where `DatosSerie(10)` comes before `DatosSerie(8)`.

    Returns the metadata sorted by that rank, so that a later `groupby(...).first()` keeps the
    coordinates of the workbook whose values won, and one column per station.
    """
    ranked = (metadata.reset_index(drop=True)
              .assign(_position=range(len(metadata)), _preferred=preferred.to_numpy())
              .sort_values(["gauge_name", "_preferred", "days_with_data"], ascending=[True, False, False],
                           kind="stable"))

    combined = {}
    for name, rows in ranked.groupby("gauge_name", sort=False):
        series = [data.iloc[:, position] for position in rows["_position"]]
        merged = series[0]
        for other in series[1:]:
            merged = merged.combine_first(other)
        combined[name] = merged

    return ranked.drop(columns=["_position", "_preferred"]), pd.DataFrame(combined)
