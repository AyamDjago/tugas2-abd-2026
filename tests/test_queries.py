"""Pengujian kueri dengan data Parquet kecil yang terisolasi."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb
import polars as pl

from src import queries
from src.forecast import evaluasi_forecast


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = Path(self.temp.name) / "rute.parquet"
        pl.DataFrame({
            "pulocationid": [1, 1, 2],
            "dolocationid": [2, 2, 1],
            "pu_borough": ["A", "A", "B"],
            "pu_zone": ["Alpha", "Alpha", "Beta"],
            "do_borough": ["B", "B", "A"],
            "do_zone": ["Beta", "Beta", "Alpha"],
            "jenis_hari": ["hari_kerja"] * 3,
            "is_jam_padat": [True, False, True],
            "n": [50, 40, 10],
            "med_fare": [20.0, 15.0, 12.0],
            "med_total": [25.0, 19.0, 16.0],
            "med_durasi": [18.0, 12.0, 9.0],
            **{k: [1.0] * 3 for k in (
                "durasi_p10", "durasi_p25", "durasi_p75", "durasi_p90",
                "fare_p10", "fare_p25", "fare_p75", "fare_p90"
            )},
        }).write_parquet(path)
        self.patch = patch.object(queries, "_path_agregat", return_value=str(path))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.con = duckdb.connect()
        self.addCleanup(self.con.close)

    def test_filter_rute(self):
        hasil = queries.query_rute_taksi(self.con, zona_asal=[1], is_jam_padat=False)
        self.assertEqual(hasil["jumlah_perjalanan"].to_list(), [40])
        self.assertEqual(hasil["median_tarif"].to_list(), [15.0])

    def test_peringkat_selisih(self):
        hasil = queries.query_peringkat_selisih_rute(self.con)
        self.assertEqual(hasil.height, 1)
        self.assertEqual(hasil["selisih_median_tarif"].to_list(), [5.0])
        self.assertEqual(hasil["selisih_median_durasi_menit"].to_list(), [6.0])

    def test_filter_tidak_sah(self):
        with self.assertRaises(ValueError):
            queries.query_rute_taksi(self.con, jenis_hari=["tidak_sah"])
        with self.assertRaises(ValueError):
            queries.query_rute_taksi(self.con, limit=0)

    def test_daftar_zona_memakai_referensi(self):
        from src import data
        path = Path(self.temp.name) / "zona.csv"
        path.write_text(
            "LocationID,Borough,Zone\n"
            "1,Queens,Alpha\n2,Bronx,Beta\n264,Unknown,Unknown\n"
            "265,Unknown,Outside\n",
            encoding="utf-8",
        )
        with patch.object(data, "path_zona", return_value=str(path), create=True), \
             patch.object(data, "ZONA_TIDAK_DIKENAL", (264, 265), create=True):
            hasil = queries.query_daftar_zona(self.con)
        self.assertEqual(hasil["zona_id"].to_list(), [2, 1])
        self.assertEqual(set(hasil.columns), {"zona_id", "borough", "zona"})


class ForecastTests(unittest.TestCase):
    def test_pemisahan_waktu(self):
        from datetime import date, timedelta
        data = pl.DataFrame({
            "tanggal": [date(2026, 1, 1) + timedelta(days=i) for i in range(15)],
            "jam_pickup": [8] * 15,
            "jumlah": [100] * 8 + [200] * 7,
        })
        hasil, rmse = evaluasi_forecast(data)
        self.assertEqual(hasil.height, 7)
        self.assertLess(hasil["prediksi"].max(), 200)
        self.assertGreater(rmse, 0)
