"""Uji inisialisasi cursor kueri untuk sumber HuggingFace."""
from unittest.mock import MagicMock, patch

import duckdb

from src.queries import _execute_to_polars


def test_kueri_lokal_tidak_memuat_httpfs():
    con = MagicMock()
    cursor = con.cursor.return_value
    cursor.execute.return_value.pl.return_value = "hasil"
    assert _execute_to_polars(con, "SELECT * FROM read_parquet(?)", ["lokal.parquet"]) == "hasil"
    cursor.execute.assert_called_once_with("SELECT * FROM read_parquet(?)", ["lokal.parquet"])


def test_kueri_hf_menyiapkan_cursor():
    con = MagicMock()
    cursor = con.cursor.return_value
    cursor.execute.side_effect = [
        duckdb.Error("httpfs belum dimuat"),
        MagicMock(pl=MagicMock(return_value="hasil")),
    ]
    url = "hf://datasets/tim/data/aggregated/agg_jam.parquet"
    with patch("src.data.siapkan_duckdb") as siapkan:
        assert _execute_to_polars(con, "SELECT * FROM read_parquet(?)", [url]) == "hasil"
    siapkan.assert_called_once_with(cursor)
