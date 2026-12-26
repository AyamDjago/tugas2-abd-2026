"""Kueri untuk lapis agregat dashboard audit taksi NYC."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional, Sequence

import duckdb
import polars as pl

JenisHari = Literal["hari_kerja", "akhir_pekan"]
MetrikTarif = Literal["fare_amount", "total_amount"]


def _execute_to_polars(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    params: Optional[Sequence[object]] = None,
) -> pl.DataFrame:
    """Jalankan kueri parametrik dan ubah hasilnya ke Polars."""
    cursor = con.cursor()
    bindings = list(params or [])
    if any(isinstance(value, str) and value.startswith("hf://") for value in bindings):
        from src.data import siapkan_duckdb

        # Cursor DuckDB dapat dipakai langsung tanpa melalui koneksi UI.
        try:
            cursor.execute("LOAD httpfs")
        except duckdb.Error:
            siapkan_duckdb(cursor)
    result = cursor.execute(sql, bindings)
    try:
        return result.pl()
    except AttributeError:
        try:
            return pl.from_arrow(result.arrow())
        except AttributeError:
            return pl.DataFrame(
                result.fetchall(),
                schema=[column[0] for column in result.description],
                orient="row",
            )


def _path_agregat(nama: str) -> str:
    """Ambil path agregat melalui satu pintu akses di ``src.data``."""
    from src.data import path_agregat

    return path_agregat(nama)


def _kolom_tarif(metrik_tarif: MetrikTarif) -> str:
    """Validasi pilihan tarif dan kembalikan kolom median agregatnya."""
    kolom = {
        "fare_amount": "med_fare",
        "total_amount": "med_total",
    }
    if metrik_tarif not in kolom:
        raise ValueError("metrik_tarif hanya dapat berupa fare_amount atau total_amount.")
    return kolom[metrik_tarif]


def _filter_rute(
    zona_asal: Optional[Sequence[int]] = None,
    zona_tujuan: Optional[Sequence[int]] = None,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    is_jam_padat: Optional[bool] = None,
    kolom_n: str = "n",
    min_perjalanan: Optional[int] = None,
) -> tuple[list[str], list[object]]:
    """Susun filter agregat rute; nama kolom dinamis berasal dari konstanta."""
    conditions: list[str] = []
    params: list[object] = []

    for column, values in (
        ("pulocationid", zona_asal),
        ("dolocationid", zona_tujuan),
        ("jenis_hari", jenis_hari),
    ):
        if values:
            if column == "jenis_hari" and not set(values).issubset(
                {"hari_kerja", "akhir_pekan"}
            ):
                raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")
            conditions.append(f"{column} IN ({', '.join('?' for _ in values)})")
            params.extend(values)

    if is_jam_padat is not None:
        conditions.append("is_jam_padat = ?")
        params.append(is_jam_padat)
    if min_perjalanan is not None:
        if min_perjalanan < 1:
            raise ValueError("min_perjalanan minimal 1.")
        conditions.append(f"{kolom_n} >= ?")
        params.append(min_perjalanan)
    return conditions, params


def query_rute_taksi(
    con: duckdb.DuckDBPyConnection,
    zona_asal: Optional[Sequence[int]] = None,
    zona_tujuan: Optional[Sequence[int]] = None,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    is_jam_padat: Optional[bool] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
    min_perjalanan: int = 1,
    limit: Optional[int] = None,
) -> pl.DataFrame:
    """Ambil ringkasan rute dari agregat tepat seluruh Januari.

    Satu baris agregat mewakili satu pasangan rute, jenis hari, dan status
    kepadatan. Median tidak digabung ulang dari kelompok-kelompok ini.
    """
    kolom_tarif = _kolom_tarif(metrik_tarif)
    if min_perjalanan < 1:
        raise ValueError("min_perjalanan minimal 1.")
    if limit is not None and limit < 1:
        raise ValueError("limit harus lebih besar dari 0.")

    conditions, params = _filter_rute(
        zona_asal, zona_tujuan, jenis_hari, is_jam_padat, min_perjalanan=min_perjalanan
    )
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    limit_sql = "LIMIT ?" if limit is not None else ""
    if limit is not None:
        params.append(limit)
    sql = f"""
        SELECT
            pulocationid AS zona_asal_id,
            pu_borough AS borough_asal,
            pu_zone AS zona_asal,
            dolocationid AS zona_tujuan_id,
            do_borough AS borough_tujuan,
            do_zone AS zona_tujuan,
            jenis_hari,
            is_jam_padat,
            n AS jumlah_perjalanan,
            {kolom_tarif} AS median_tarif,
            med_durasi AS median_durasi_menit,
            durasi_p10,
            durasi_p25,
            durasi_p75,
            durasi_p90,
            fare_p10,
            fare_p25,
            fare_p75,
            fare_p90
        FROM read_parquet(?)
        {where}
        ORDER BY jumlah_perjalanan DESC, zona_asal_id, zona_tujuan_id
        {limit_sql}
    """
    return _execute_to_polars(con, sql, [_path_agregat("rute"), *params])


def query_perbandingan_jam_rute(
    con: duckdb.DuckDBPyConnection,
    zona_asal: int,
    zona_tujuan: int,
    jenis_hari: JenisHari,
    metrik_tarif: MetrikTarif = "fare_amount",
) -> pl.DataFrame:
    """Bandingkan rute terpilih antara jam padat dan jam lengang.

    Nilai median, persentil, dan jumlah perjalanan diambil langsung dari
    ``agg_rute`` yang telah dihitung untuk seluruh Januari.
    """
    kolom_tarif = _kolom_tarif(metrik_tarif)
    if jenis_hari not in {"hari_kerja", "akhir_pekan"}:
        raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")
    sql = f"""
        SELECT
            pulocationid AS zona_asal_id,
            pu_zone AS zona_asal,
            dolocationid AS zona_tujuan_id,
            do_zone AS zona_tujuan,
            jenis_hari,
            is_jam_padat,
            CASE WHEN is_jam_padat THEN 'jam_padat' ELSE 'jam_lengang' END AS kelompok_jam,
            n AS jumlah_perjalanan,
            {kolom_tarif} AS median_tarif,
            med_durasi AS median_durasi_menit,
            durasi_p10,
            durasi_p25,
            durasi_p75,
            durasi_p90,
            fare_p10,
            fare_p25,
            fare_p75,
            fare_p90
        FROM read_parquet(?)
        WHERE pulocationid = ?
          AND dolocationid = ?
          AND jenis_hari = ?
        ORDER BY is_jam_padat DESC
    """
    return _execute_to_polars(
        con,
        sql,
        [_path_agregat("rute"), zona_asal, zona_tujuan, jenis_hari],
    )


def query_peringkat_selisih_rute(
    con: duckdb.DuckDBPyConnection,
    zona_asal: Optional[Sequence[int]] = None,
    zona_tujuan: Optional[Sequence[int]] = None,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
    min_per_kelompok: int = 30,
    limit: int = 100,
) -> pl.DataFrame:
    """Peringkat rute berdasarkan selisih absolut median tarif jam padat.

    Satu hasil dibuat per rute dan jenis hari. Setiap rute harus memenuhi
    jumlah minimum perjalanan di kedua kelompok kepadatan.
    """
    kolom_tarif = _kolom_tarif(metrik_tarif)
    if min_per_kelompok < 1:
        raise ValueError("min_per_kelompok minimal 1.")
    if limit < 1:
        raise ValueError("limit harus lebih besar dari 0.")
    conditions, params = _filter_rute(
        zona_asal=zona_asal,
        zona_tujuan=zona_tujuan,
        jenis_hari=jenis_hari,
    )
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.extend([min_per_kelompok, min_per_kelompok, limit])
    sql = f"""
        WITH rute AS (
            SELECT
                pulocationid,
                dolocationid,
                any_value(pu_borough) AS borough_asal,
                any_value(pu_zone) AS zona_asal,
                any_value(do_borough) AS borough_tujuan,
                any_value(do_zone) AS zona_tujuan,
                jenis_hari,
                max(n) FILTER (WHERE is_jam_padat) AS n_jam_padat,
                max(n) FILTER (WHERE NOT is_jam_padat) AS n_jam_lengang,
                max({kolom_tarif}) FILTER (WHERE is_jam_padat) AS tarif_jam_padat,
                max({kolom_tarif}) FILTER (WHERE NOT is_jam_padat) AS tarif_jam_lengang,
                max(med_durasi) FILTER (WHERE is_jam_padat) AS durasi_jam_padat,
                max(med_durasi) FILTER (WHERE NOT is_jam_padat) AS durasi_jam_lengang
            FROM read_parquet(?)
            {where}
            GROUP BY pulocationid, dolocationid, jenis_hari
        )
        SELECT
            pulocationid AS zona_asal_id,
            borough_asal,
            zona_asal,
            dolocationid AS zona_tujuan_id,
            borough_tujuan,
            zona_tujuan,
            jenis_hari,
            n_jam_padat,
            n_jam_lengang,
            tarif_jam_padat AS median_tarif_jam_padat,
            tarif_jam_lengang AS median_tarif_jam_lengang,
            durasi_jam_padat AS median_durasi_jam_padat,
            durasi_jam_lengang AS median_durasi_jam_lengang,
            tarif_jam_padat - tarif_jam_lengang AS selisih_median_tarif,
            abs(tarif_jam_padat - tarif_jam_lengang) AS selisih_absolut_tarif,
            durasi_jam_padat - durasi_jam_lengang AS selisih_median_durasi_menit
        FROM rute
        WHERE n_jam_padat >= ? AND n_jam_lengang >= ?
        ORDER BY selisih_absolut_tarif DESC, zona_asal_id, zona_tujuan_id
        LIMIT ?
    """
    return _execute_to_polars(con, sql, [_path_agregat("rute"), *params])


def query_daftar_zona(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Ambil seluruh zona TLC dari tabel referensi, termasuk yang tanpa perjalanan."""
    from src.data import ZONA_TIDAK_DIKENAL, path_zona

    sql = """
        SELECT DISTINCT
            "LocationID"::INTEGER AS zona_id,
            "Borough" AS borough,
            "Zone" AS zona
        FROM read_csv_auto(?, header = true)
        WHERE "LocationID"::INTEGER NOT IN (?, ?)
        ORDER BY borough, zona, zona_id
    """
    return _execute_to_polars(con, sql, [path_zona(), *ZONA_TIDAK_DIKENAL])


def query_agregasi_per_jam(
    con: duckdb.DuckDBPyConnection,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    tanggal: Optional[Sequence[date]] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
) -> pl.DataFrame:
    """Ambil statistik per tanggal dan jam dari agregat kecil ``agg_jam``."""
    kolom_tarif = _kolom_tarif(metrik_tarif)
    conditions: list[str] = []
    params: list[object] = []
    if jenis_hari:
        if not set(jenis_hari).issubset({"hari_kerja", "akhir_pekan"}):
            raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")
        conditions.append(f"jenis_hari IN ({', '.join('?' for _ in jenis_hari)})")
        params.extend(jenis_hari)
    if tanggal:
        conditions.append(f"tanggal IN ({', '.join('?' for _ in tanggal)})")
        params.extend(tanggal)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = f"""
        SELECT
            tanggal,
            jam_pickup,
            jenis_hari,
            is_jam_padat,
            n AS jumlah_perjalanan,
            med_durasi AS median_durasi_menit,
            {kolom_tarif} AS median_tarif,
            med_kecepatan AS median_kecepatan_mph
        FROM read_parquet(?)
        {where}
        ORDER BY tanggal, jam_pickup, jenis_hari
    """
    return _execute_to_polars(con, sql, [_path_agregat("jam"), *params])


def query_tren_harian_rute(
    con: duckdb.DuckDBPyConnection,
    zona_asal: int,
    zona_tujuan: int,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
) -> pl.DataFrame:
    """Ambil tren per hari untuk rute terpilih dari ``agg_rute_harian``."""
    kolom_tarif = "med_fare" if metrik_tarif == "fare_amount" else "med_total"
    if metrik_tarif not in {"fare_amount", "total_amount"}:
        raise ValueError("metrik_tarif hanya dapat berupa fare_amount atau total_amount.")
    conditions = ["pulocationid = ?", "dolocationid = ?"]
    params: list[object] = [zona_asal, zona_tujuan]
    if jenis_hari:
        if not set(jenis_hari).issubset({"hari_kerja", "akhir_pekan"}):
            raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")
        conditions.append(
            "CASE WHEN dayofweek(tanggal) IN (0, 6) "
            "THEN 'akhir_pekan' ELSE 'hari_kerja' END "
            f"IN ({', '.join('?' for _ in jenis_hari)})"
        )
        params.extend(jenis_hari)
    sql = f"""
        SELECT
            tanggal,
            pulocationid AS zona_asal_id,
            dolocationid AS zona_tujuan_id,
            is_jam_padat,
            n AS jumlah_perjalanan,
            med_durasi AS median_durasi_menit,
            {kolom_tarif} AS median_tarif
        FROM read_parquet(?)
        WHERE {' AND '.join(conditions)}
        ORDER BY tanggal, is_jam_padat DESC
    """
    return _execute_to_polars(con, sql, [_path_agregat("rute_harian"), *params])


def query_ringkasan_kualitas(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Hitung total Januari dan persentase perjalanan valid/tidak valid."""
    sql = """
        SELECT
            sum(n_total) AS jumlah_perjalanan,
            sum(n_valid) AS jumlah_valid,
            sum(n_total - n_valid) AS jumlah_tidak_valid,
            100.0 * sum(n_valid) / nullif(sum(n_total), 0) AS persen_valid,
            100.0 * sum(n_total - n_valid) / nullif(sum(n_total), 0) AS persen_tidak_valid
        FROM read_parquet(?)
    """
    return _execute_to_polars(con, sql, [_path_agregat("kualitas")])


def query_median_global(
    con: duckdb.DuckDBPyConnection,
    tingkat: str = "global",
    zona_asal: Optional[int] = None,
    zona_tujuan: Optional[int] = None,
    jenis_hari: Optional[JenisHari] = None,
    is_jam_padat: Optional[bool] = None,
) -> pl.DataFrame:
    """Ambil median sah dari agregat median global yang dihitung langsung.

    ``tingkat`` divalidasi oleh kontrak di ``src.data``. Filter dimensi tetap
    berparameter agar pilihan filter tidak dirangkai ke SQL.
    """
    from src.data import tingkat_median_sah

    tingkat = tingkat_median_sah(tingkat)
    if jenis_hari is not None and jenis_hari not in {"hari_kerja", "akhir_pekan"}:
        raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")

    conditions = ["tingkat = ?"]
    params: list[object] = [tingkat]
    for column, value in (
        ("pulocationid", zona_asal),
        ("dolocationid", zona_tujuan),
        ("jenis_hari", jenis_hari),
        ("is_jam_padat", is_jam_padat),
    ):
        if value is not None:
            conditions.append(f"{column} = ?")
            params.append(value)

    sql = f"""
        SELECT
            tingkat,
            pulocationid AS zona_asal_id,
            pu_borough AS borough_asal,
            pu_zone AS zona_asal,
            dolocationid AS zona_tujuan_id,
            do_borough AS borough_tujuan,
            do_zone AS zona_tujuan,
            jenis_hari,
            is_jam_padat,
            n AS jumlah_perjalanan,
            med_fare AS median_tarif,
            med_total AS median_total,
            med_durasi AS median_durasi_menit
        FROM read_parquet(?)
        WHERE {' AND '.join(conditions)}
    """
    return _execute_to_polars(
        con, sql, [_path_agregat("median_global"), *params]
    )


def hitung_moving_average_polars(
    df: pl.DataFrame,
    col_name: str = "med_fare",
    window_size: int = 7,
) -> pl.DataFrame:
    """Tambahkan rata-rata bergerak pada kolom agregat yang sudah diurutkan."""
    if window_size < 1:
        raise ValueError("window_size minimal 1.")
    return df.with_columns(
        pl.col(col_name)
        .cast(pl.Float64)
        .rolling_mean(window_size=window_size)
        .round(2)
        .alias(f"ma_{window_size}")
    )


def deteksi_anomali_iqr_polars(
    df: pl.DataFrame,
    col_name: str = "med_fare",
    multiplier: float = 1.5,
) -> pl.DataFrame:
    """Tandai pencilan IQR pada kolom hasil agregasi."""
    if multiplier < 0:
        raise ValueError("multiplier tidak boleh negatif.")
    q1 = df[col_name].quantile(0.25)
    q3 = df[col_name].quantile(0.75)
    iqr = q3 - q1
    lower_bound = q1 - (multiplier * iqr)
    upper_bound = q3 + (multiplier * iqr)
    return df.with_columns(
        ((pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)).alias(
            "is_outlier"
        )
    )
