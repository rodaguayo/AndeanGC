"""The parsers that make sense of the raw provider workbooks.

Each is exercised on synthetic workbooks in the layout its provider produces — the
ANA portal for SENAMHI, the SNHI export for Argentina, the GLACIOCLIM text files for
Zongo — so these tests need no access to the real data.
"""

import pandas as pd
import pytest

from andeangc import data_homogenize


def write_workbook(path, meta_rows, data_rows):
    """Write a workbook in the ANA layout: metadata block, then a year x day grid.

    The metadata block occupies rows 0-12, the data header sits on row 13 and the
    rows follow — the offsets `extract_metadata` (nrows=15) and
    `extract_timeseries_data` (header=13) both assume.
    """
    grid = [[None, None] + [None] * 12 for _ in range(13)]
    for i, (key, value) in enumerate(meta_rows):
        grid[i][0], grid[i][1] = key, value
    header = ["Año", "Día"] + ["Ene", "Feb", "Mar", "Abr", "May", "Jun",
                               "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    pd.DataFrame(grid + [header] + data_rows).to_excel(path, index=False, header=False)
    return path


def test_extract_metadata_splits_the_combined_coordinate_string(tmp_path):
    """Lat, lon and altitude arrive as one '/'-joined string in a single cell."""
    path = write_workbook(
        tmp_path / "Estacion.xlsx",
        [("Estación", "PUENTE CARRETERA"),
         ("Operador", "SENAMHI"),
         ("Coordenadas geográficas", "Latitud: -7.726 / Longitud: -77.665 / Altitud(msnm): 1200")],
        [[2020, 1] + [1.0] * 12],
    )

    meta = data_homogenize.extract_metadata(path)

    assert meta["gauge_name"] == "PUENTE CARRETERA"
    assert meta["operator"] == "SENAMHI"
    assert meta["gauge_lat"] == "-7.726"
    assert meta["gauge_lon"] == "-77.665"
    assert meta["altitude"] == "1200"
    assert meta["file_path"] == "Estacion.xlsx"


def test_extract_metadata_reports_none_for_absent_fields(tmp_path):
    """A workbook without coordinates must parse, not raise."""
    path = write_workbook(tmp_path / "Estacion.xlsx",
                          [("Estación", "SIN COORDENADAS")],
                          [[2020, 1] + [1.0] * 12])

    meta = data_homogenize.extract_metadata(path)

    assert meta["gauge_name"] == "SIN COORDENADAS"
    assert meta["gauge_lat"] is None
    assert meta["gauge_lon"] is None


def test_extract_timeseries_drops_the_impossible_dates_of_the_rectangular_grid(tmp_path):
    """The grid is 31 rows x 12 columns, so it asserts 31 February exists.

    Day 31 is real in 7 months only. The other 5 cells hold values in the sheet
    and must be discarded rather than shifted onto a neighbouring date.
    """
    path = write_workbook(tmp_path / "Estacion.xlsx",
                          [("Estación", "GRID")],
                          [[2020, 31] + [5.0] * 12])

    series = data_homogenize.extract_timeseries_data(path, {"gauge_name": "GRID"})

    assert series.notna().sum() == 7
    kept = set(series.dropna().index.month)
    assert kept == {1, 3, 5, 7, 8, 10, 12}
    assert pd.Timestamp("2020-02-29") not in series.dropna().index


def test_extract_timeseries_reindexes_onto_a_gap_free_daily_range(tmp_path):
    """Missing days must be present as NaN, so downstream counts are honest."""
    path = write_workbook(tmp_path / "Estacion.xlsx",
                          [("Estación", "GAPS")],
                          [[2020, 1] + [2.0] + [None] * 11,
                           [2020, 2] + [None] * 11 + [3.0]])

    series = data_homogenize.extract_timeseries_data(path, {"gauge_name": "GAPS"})

    assert series.index.min() == pd.Timestamp("2020-01-01")
    assert series.index.max() == pd.Timestamp("2020-12-02")
    assert series.index.is_monotonic_increasing
    assert (series.index.to_series().diff().dropna() == pd.Timedelta(days=1)).all()
    assert series.notna().sum() == 2


def test_process_excel_files_skips_a_broken_workbook(tmp_path):
    """One malformed export must not lose the rest of the batch."""
    good = write_workbook(tmp_path / "good.xlsx", [("Estación", "GOOD")], [[2020, 1] + [1.0] * 12])
    bad = tmp_path / "bad.xlsx"
    bad.write_text("not an excel file")

    metadata, timeseries = data_homogenize.process_excel_files([good, bad])

    assert len(metadata) == 1
    assert metadata.iloc[0]["gauge_name"] == "GOOD"
    assert list(timeseries.columns) == ["GOOD"]


def test_process_excel_files_on_no_input_returns_empty_frames():
    metadata, timeseries = data_homogenize.process_excel_files([])

    assert metadata.empty
    assert timeseries.empty


def test_registry_ids_survive_a_renumbered_download(tmp_path):
    """The bug: ids came from DatosSerie(N).xlsx, so re-downloading renumbered gauges."""
    registry = tmp_path / "registry.csv"
    registry.write_text("gauge_name,gauge_id\nCondorcerro,P00000008\nOcona,P00000040\n")

    # Same stations, read back in a different order — ids must not move.
    assert data_homogenize.assign_gauge_ids(
        ["Ocona", "Condorcerro"], registry, "P", 8) == ["P00000040", "P00000008"]


def test_registry_assigns_the_lowest_free_id_and_records_it(tmp_path):
    registry = tmp_path / "registry.csv"
    registry.write_text("gauge_name,gauge_id\nCondorcerro,P00000002\n")

    got = data_homogenize.assign_gauge_ids(["Zulia", "Condorcerro", "Ancash"], registry, "P", 8)
    # New names are numbered in sorted order, skipping the taken 2, and persisted.
    assert got == ["P00000003", "P00000002", "P00000001"]
    assert registry.read_text().splitlines()[1:] == [
        "Ancash,P00000001", "Condorcerro,P00000002", "Zulia,P00000003"]


def test_missing_registry_raises_rather_than_renumbering(tmp_path):
    """The registry is not in git, so absent means lost — never a licence to reassign ids."""
    with pytest.raises(FileNotFoundError, match="renumber every Peruvian gauge"):
        data_homogenize.assign_gauge_ids(["A"], tmp_path / "gone.csv", "P", 8)


def test_bare_station_codes_become_gauge_ids():
    """The one spelling of the join key: prefix, zero-padded to a fixed width. Codes
    reach it as ints (the DGA parquet), as strings (a CSV header) and already at full
    width — all three must land on the same id."""
    assert data_homogenize.format_gauge_ids([101, "101"], "X", 8) == ["X00000101", "X00000101"]
    assert data_homogenize.format_gauge_ids([12345678], "X", 8) == ["X12345678"]
    assert data_homogenize.format_gauge_ids([7], "P", 8) == ["P00000007"]


def test_an_id_that_already_carries_a_prefix_is_re_keyed():
    """Sources reach the join in three states, and all three must land on the same id.
    Re-stamping with the same prefix is a no-op, so `pixi run pipeline` runs twice; with
    another prefix it re-keys, which is how PMET-obs's published series and the Argentine
    file nb01 has just written reach one id space in `update_pmet_data`."""
    assert data_homogenize.format_gauge_ids(["X00000101"], "X", 8) == ["X00000101"]
    assert data_homogenize.format_gauge_ids(["A00001807"], "M", 8) == ["M00001807"]
    assert data_homogenize.format_gauge_ids([1807, "1807", "A00001807"], "M", 8) == ["M00001807"] * 3


def test_the_bare_code_is_recovered_from_any_prefix():
    """The merge in nb03 joins on the institutional record, not on the gauge_id spelling:
    PMET-obs republishes DGA and RHN stations under their own codes, so C10432002 and
    M10432002 are one gauge. Per-source prefixes stopped those ids from colliding, which
    published 55 gauges twice in v11; the key that fixes it is built from this."""
    assert data_homogenize.strip_gauge_prefix(["C10432002", "M10432002"]) == ["10432002"] * 2
    assert data_homogenize.strip_gauge_prefix(["A00001805", "M00001805"]) == ["1805"] * 2
    assert data_homogenize.strip_gauge_prefix([1805, "1805"]) == ["1805", "1805"]


def test_stripping_a_prefix_never_merges_two_countries():
    """The code alone is not the key. Peruvian ids are registry numbers counting up from
    1, so they will reach the Argentine code range; only (country, code) stays unique."""
    assert data_homogenize.strip_gauge_prefix(["P00001805"]) == data_homogenize.strip_gauge_prefix(["A00001805"])


def test_a_code_that_arrived_as_a_decimal_raises():
    """`str(i).zfill(8)` would emit X001234.0 here — an id that joins to nothing."""
    with pytest.raises(ValueError):
        data_homogenize.format_gauge_ids(["1234.0"], "X", 8)


def test_a_provider_table_is_rekeyed_and_keeps_the_institutional_code():
    table = pd.DataFrame({"gauge_id": [1001001, 12345678], "gauge_name": ["A", "B"]})

    got = data_homogenize.stamp_gauge_ids(table, "X", 8)

    assert list(got.columns) == ["gauge_id", "gauge_id_source", "gauge_name"]
    assert list(got.gauge_id) == ["X01001001", "X12345678"]
    assert list(got.gauge_id_source) == [1001001, 12345678]


def test_stamping_an_already_stamped_table_is_a_no_op():
    """nb01 rewrites the CAMELS files under their own names, so `pixi run pipeline`
    stamps them again on the next run. Without gauge_id_source that raises."""
    table = pd.DataFrame({"gauge_id": [1001001], "gauge_name": ["A"]})

    once = data_homogenize.stamp_gauge_ids(table, "X", 8)
    twice = data_homogenize.stamp_gauge_ids(once, "X", 8)

    pd.testing.assert_frame_equal(once, twice)


def write_snhi_workbook(path, title, rows):
    """Write a workbook in the SNHI layout: a title row, then a two-column daily table.

    The title is the only place the station number appears; the table header sits on
    row 1, the offset `read_snhi_files` assumes.
    """
    frame = pd.DataFrame(rows, columns=["Fecha y Hora", "Caudal Medio Diario [m3/seg]"])
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame([[title, None]]).to_excel(writer, index=False, header=False, startrow=0)
        frame.to_excel(writer, index=False, startrow=1)
    return path


def test_snhi_station_number_comes_from_the_title_row(tmp_path):
    """The file name carries no code, so the title row is the only source of the id."""
    path = write_snhi_workbook(
        tmp_path / "Historicos-Estacion 1001.xlsx",
        "Datos Historicos - Estacion 1001 - Vinchina - Vinchina",
        [["01/09/2016 05:00", 0.23], ["02/09/2016 05:00", 0.18]])

    data = data_homogenize.read_snhi_files([path], "X", 8)

    assert list(data.columns) == ["X00001001"]
    assert data.index.name == "date"
    assert list(data.index) == [pd.Timestamp("2016-09-01"), pd.Timestamp("2016-09-02")]
    assert list(data["X00001001"]) == [0.23, 0.18]


def test_snhi_days_are_truncated_and_the_first_record_of_a_day_wins(tmp_path):
    """The export is timestamped, the dataset is daily: two records on one day is one row."""
    path = write_snhi_workbook(
        tmp_path / "Estacion.xlsx", "Estacion 7 - Rio - Lugar",
        [["01/09/2016 05:00", 1.0], ["01/09/2016 17:00", 99.0], ["02/09/2016 05:00", 2.0]])

    data = data_homogenize.read_snhi_files([path], "X", 8)

    assert list(data["X00000007"]) == [1.0, 2.0]


def test_snhi_unreadable_dates_and_flows_do_not_reach_the_frame(tmp_path):
    """A missing flow must be NaN on its date; a row with no usable date must be dropped."""
    path = write_snhi_workbook(
        tmp_path / "Estacion.xlsx", "Estacion 7 - Rio - Lugar",
        [["01/09/2016 05:00", "s/d"], ["sin fecha", 5.0], ["03/09/2016 05:00", 3.0]])

    data = data_homogenize.read_snhi_files([path], "X", 8)

    assert list(data.index) == [pd.Timestamp("2016-09-01"), pd.Timestamp("2016-09-03")]
    assert data["X00000007"].isna().sum() == 1


def test_snhi_workbook_without_a_station_number_is_skipped_not_guessed(tmp_path):
    """An unidentified workbook used to land in the frame as an "UNKNOWN" column, which
    a second one would then duplicate. Losing it loudly is the lesser evil."""
    named = write_snhi_workbook(tmp_path / "a.xlsx", "Estacion 12 - Rio - Lugar",
                                [["01/09/2016 05:00", 1.0]])
    unnamed = write_snhi_workbook(tmp_path / "b.xlsx", "Datos Historicos",
                                  [["01/09/2016 05:00", 2.0]])

    data = data_homogenize.read_snhi_files([named, unnamed], "X", 8)

    assert list(data.columns) == ["X00000012"]


def test_snhi_on_no_input_returns_an_empty_frame():
    assert data_homogenize.read_snhi_files([], "X", 8).empty


def write_glacioclim_file(path, rows):
    """Write a file in the GLACIOCLIM layout: tab-separated, one row per hour, discharge last.

    `rows` are (year, doy, hour, flow); the six meteorological columns between them and
    the discharge are filled with zeros, since the reader ignores them.
    """
    header = ["year", "DOY", "time(h)", "SWin(W/m²)", "T(°C)", "RH(%)", "U(m/s)",
              "Precip(mmwe/h)", "LWin(W/m²)", "LWout(W/m²)", "Q(m³/s)"]
    lines = [[year, doy + hour / 24, hour] + [0.0] * 7 + [flow] for year, doy, hour, flow in rows]
    pd.DataFrame(lines, columns=header).to_csv(path, sep="\t", index=False)
    return path


def full_day(year, doy, flow):
    return [(year, doy, hour, flow) for hour in range(24)]


def test_glacioclim_year_comes_from_the_file_name_not_the_year_column(tmp_path):
    """In some files the year column rolls over a day late; the day of year does not."""
    path = write_glacioclim_file(
        tmp_path / "2004_2005.txt",
        full_day(2004, 366, 1.0) + full_day(2004, 1, 2.0) + full_day(2005, 2, 3.0))

    data = data_homogenize.read_glacioclim_files([path], "X")

    assert list(data.columns) == ["X"]
    assert data.index.name == "date"
    assert list(data.index) == list(pd.date_range("2004-12-31", "2005-01-02"))
    assert list(data["X"]) == [1.0, 2.0, 3.0]


def test_glacioclim_day_missing_from_a_file_becomes_a_gap(tmp_path):
    path = write_glacioclim_file(
        tmp_path / "2012_2013.txt", full_day(2012, 365, 1.0) + full_day(2013, 1, 2.0))

    data = data_homogenize.read_glacioclim_files([path], "X")

    assert list(data.index) == list(pd.date_range("2012-12-30", "2013-01-01"))
    assert data["X"].isna().tolist() == [False, True, False]


def test_glacioclim_day_short_of_measured_hours_is_dropped(tmp_path):
    """-9999 marks a missing hour; a mean over the remaining ones would bias the day."""
    gappy = full_day(2005, 244, 1.0)
    gappy[12] = (2005, 244, 12, -9999)
    path = write_glacioclim_file(tmp_path / "2005_2006.txt", gappy + full_day(2005, 245, 2.0))

    data = data_homogenize.read_glacioclim_files([path], "X")

    assert data["X"].isna().tolist() == [True, False]


def test_glacioclim_on_no_input_returns_an_empty_frame():
    assert data_homogenize.read_glacioclim_files([], "X").empty


def test_only_short_gaps_inside_a_record_are_filled():
    """A 2-day gap is interpolated; a 3-day gap stays fully empty (not its first two days),
    and nothing is filled before the first or after the last observation."""
    nan = float("nan")
    data = pd.DataFrame({"g": [nan, 1.0, nan, nan, 4.0, nan, nan, nan, 8.0, nan, nan]})

    out = data_homogenize.fill_short_gaps(data, max_gap=2)["g"].tolist()

    assert out[1:5] == [1.0, 2.0, 3.0, 4.0]                       # 2-day gap filled linearly
    assert all(pd.isna(v) for v in out[5:8])                      # 3-day gap left alone
    assert pd.isna(out[0]) and pd.isna(out[9]) and pd.isna(out[10])  # no fill outside the record


def test_workbooks_of_one_station_are_combined_in_priority_order():
    """The preferred operator wins on overlap and the other workbook fills its gaps, whatever
    the file order; a longer record outranks a shorter one from the same kind of operator."""
    dates = pd.date_range("2020-01-01", periods=3)
    nan = float("nan")
    data = pd.concat([pd.Series([1.0, nan, nan], dates, name="A"),       # other operator, short
                      pd.Series([nan, 5.0, 6.0], dates, name="A"),       # preferred
                      pd.Series([9.0, 9.0, 9.0], dates, name="A"),       # other operator, longer
                      pd.Series([7.0, 7.0, 7.0], dates, name="B")], axis=1)
    metadata = pd.DataFrame({"gauge_name": ["A", "A", "A", "B"], "operator": ["x", "SENAMHI", "y", "SENAMHI"],
                             "gauge_lat": [1.0, 2.0, 3.0, 4.0], "days_with_data": [1, 2, 3, 3]})

    ranked, out = data_homogenize.combine_workbooks(metadata, data, metadata.operator.eq("SENAMHI"))

    assert out["A"].tolist() == [9.0, 5.0, 6.0]       # preferred wins; its gap filled by the longer record
    assert out["B"].tolist() == [7.0, 7.0, 7.0]
    assert ranked.groupby("gauge_name").gauge_lat.first()["A"] == 2.0   # metadata of the winner
