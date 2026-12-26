"""Forecast jumlah perjalanan per jam dengan pemisahan waktu Januari."""
from __future__ import annotations

from datetime import date, timedelta

import duckdb
import polars as pl

from src.data import path_agregat


def data_jam(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Baca jumlah perjalanan aktual per tanggal dan jam."""
    from src.queries import _execute_to_polars

    return _execute_to_polars(
        con,
        """
        SELECT tanggal, jam_pickup, sum(n)::BIGINT AS jumlah
        FROM read_parquet(?)
        GROUP BY tanggal, jam_pickup
        ORDER BY tanggal, jam_pickup
        """,
        [path_agregat("jam")],
    )


def evaluasi_forecast(df: pl.DataFrame, hari_uji: int = 7) -> tuple[pl.DataFrame, float]:
    """Prediksi memakai rata-rata jam dan hari dalam minggu dari data latih.

    Baris uji adalah hari terakhir hingga tanggal maksimum. Untuk kombinasi
    yang belum ada di data latih, gunakan rata-rata jam dari data latih.
    """
    if hari_uji < 1 or df.is_empty():
        raise ValueError("Data dan jumlah hari uji harus valid.")
    data = df.with_columns(pl.col("tanggal").cast(pl.Date))
    if data.select(pl.any_horizontal(pl.all().is_null()).any()).item():
        raise ValueError("Data tidak boleh mengandung null.")
    akhir: date = data["tanggal"].max()
    batas = akhir - timedelta(days=hari_uji - 1)
    data = data.with_columns(pl.col("tanggal").dt.weekday().alias("hari_minggu"))
    latih = data.filter(pl.col("tanggal") < batas)
    uji = data.filter(pl.col("tanggal") >= batas)
    if latih.is_empty() or uji.is_empty():
        raise ValueError("Data latih dan uji harus tersedia.")
    pola = latih.group_by("hari_minggu", "jam_pickup").agg(
        pl.col("jumlah").mean().alias("prediksi")
    )
    cadangan = latih.group_by("jam_pickup").agg(
        pl.col("jumlah").mean().alias("rata_jam")
    )
    hasil = (
        uji.join(pola, on=["hari_minggu", "jam_pickup"], how="left")
        .join(cadangan, on="jam_pickup", how="left")
        .with_columns(
            pl.coalesce("prediksi", "rata_jam", pl.lit(latih["jumlah"].mean()))
            .alias("prediksi")
        )
        .drop("rata_jam")
        .sort("tanggal", "jam_pickup")
    )
    rmse = hasil.select(
        ((pl.col("jumlah") - pl.col("prediksi")) ** 2).mean().sqrt()
    ).item()
    return hasil, float(rmse)


if __name__ == "__main__":
    with duckdb.connect() as connection:
        prediksi, skor = evaluasi_forecast(data_jam(connection))
    print(f"RMSE: {skor:.2f} perjalanan per jam")
    print(f"Jumlah baris uji: {prediksi.height}")
