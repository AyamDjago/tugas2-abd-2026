from datetime import date, datetime
from typing import Literal, Optional, Sequence
import duckdb
import polars as pl


GranularitasWaktu = Literal["hour", "day", "week", "month"]
MetrikTarif = Literal["fare_amount", "total_amount"]
JenisHari = Literal["hari_kerja", "akhir_pekan"]


def _execute_to_polars(
    con: duckdb.DuckDBPyConnection,
    sql: str,
    params: Optional[Sequence[object]] = None,
) -> pl.DataFrame:
    """Jalankan kueri dan ubah hasilnya ke Polars lintas versi DuckDB."""
    try:
        result = con.execute(sql, params or [])
        return result.pl()
    except AttributeError:
        result = con.execute(sql, params or [])
        try:
            return pl.from_arrow(result.arrow())
        except AttributeError:
            return pl.DataFrame(result.fetchall(), schema=[column[0] for column in result.description], orient="row")


def _filter_perjalanan(
    tanggal_mulai: Optional[date | datetime],
    tanggal_selesai: Optional[date | datetime],
    jam_mulai: Optional[int],
    jam_selesai: Optional[int],
    zona_asal: Optional[Sequence[int]],
    zona_tujuan: Optional[Sequence[int]],
    jenis_hari: Optional[Sequence[JenisHari]],
    hanya_valid: bool,
) -> tuple[str, list[object]]:
    """Bangun kondisi WHERE dengan parameter untuk semua nilai dari pemanggil."""
    conditions: list[str] = []
    params: list[object] = []

    if hanya_valid:
        conditions.append("is_valid")

    if tanggal_mulai is not None:
        conditions.append("tpep_pickup_datetime >= ?")
        params.append(tanggal_mulai)
    if tanggal_selesai is not None:
        conditions.append("tpep_pickup_datetime < ?")
        params.append(tanggal_selesai)
    if jam_mulai is not None and jam_selesai is not None:
        if not 0 <= jam_mulai <= 23 or not 0 <= jam_selesai <= 23:
            raise ValueError("Jam filter harus berada di antara 0 dan 23.")
        conditions.append(
            "(CASE WHEN ? <= ? "
            "THEN hour(tpep_pickup_datetime) >= ? AND hour(tpep_pickup_datetime) < ? "
            "ELSE hour(tpep_pickup_datetime) >= ? OR hour(tpep_pickup_datetime) < ? END)"
        )
        params.extend([jam_mulai, jam_selesai, jam_mulai, jam_selesai, jam_mulai, jam_selesai])
    elif jam_mulai is not None or jam_selesai is not None:
        raise ValueError("jam_mulai dan jam_selesai harus diisi bersama.")

    for column, values in (
        ("pulocationid", zona_asal),
        ("dolocationid", zona_tujuan),
    ):
        if values:
            conditions.append(f"{column} IN ({', '.join('?' for _ in values)})")
            params.extend(values)

    if jenis_hari:
        hari_valid = {"hari_kerja", "akhir_pekan"}
        if not set(jenis_hari).issubset(hari_valid):
            raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")
        conditions.append(f"jenis_hari IN ({', '.join('?' for _ in jenis_hari)})")
        params.extend(jenis_hari)

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    return where, params


def query_rute_taksi(
    con: duckdb.DuckDBPyConnection,
    tanggal_mulai: Optional[date | datetime] = None,
    tanggal_selesai: Optional[date | datetime] = None,
    jam_mulai: Optional[int] = None,
    jam_selesai: Optional[int] = None,
    zona_asal: Optional[Sequence[int]] = None,
    zona_tujuan: Optional[Sequence[int]] = None,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
    min_perjalanan: int = 1,
    limit: Optional[int] = None,
    hanya_valid: bool = True,
) -> pl.DataFrame:
    """Ringkas jumlah perjalanan dan median tarif/durasi pada tiap rute.

    Menggunakan kolom turunan dari data olahan: ``durasi_menit``, ``jenis_hari``
    dan ``is_valid``. Rentang tanggal memakai batas akhir eksklusif. Nilai metrik
    dipilih dari whitelist, dan semua nilai filter SQL diparameterkan.
    """
    if min_perjalanan < 1:
        raise ValueError("min_perjalanan minimal 1.")
    if limit is not None and limit < 1:
        raise ValueError("limit harus lebih besar dari 0.")
    if metrik_tarif not in {"fare_amount", "total_amount"}:
        raise ValueError("metrik_tarif hanya dapat berupa fare_amount atau total_amount.")
    if (jam_mulai is None) != (jam_selesai is None):
        raise ValueError("jam_mulai dan jam_selesai harus diisi bersama.")
    if jam_mulai is not None and (
        not 0 <= jam_mulai <= 23 or not 0 <= jam_selesai <= 23
    ):
        raise ValueError("Jam filter harus berada di antara 0 dan 23.")

    where, params = _filter_perjalanan(
        tanggal_mulai,
        tanggal_selesai,
        jam_mulai,
        jam_selesai,
        zona_asal,
        zona_tujuan,
        jenis_hari,
        hanya_valid,
    )
    having = "HAVING COUNT(*) >= ?"
    params.append(min_perjalanan)
    limit_sql = ""
    if limit is not None:
        limit_sql = "LIMIT ?"
        params.append(limit)

    sql = f"""
        SELECT
            pulocationid AS zona_asal,
            dolocationid AS zona_tujuan,
            COUNT(*) AS jumlah_perjalanan,
            MEDIAN({metrik_tarif}) AS median_tarif,
            MEDIAN(durasi_menit) AS median_durasi_menit
        FROM trips
        {where}
        GROUP BY pulocationid, dolocationid
        {having}
        ORDER BY jumlah_perjalanan DESC, zona_asal, zona_tujuan
        {limit_sql}
    """
    return _execute_to_polars(con, sql, params)


def query_perbandingan_jam_rute(
    con: duckdb.DuckDBPyConnection,
    zona_asal: int,
    zona_tujuan: int,
    tanggal_mulai: Optional[date | datetime] = None,
    tanggal_selesai: Optional[date | datetime] = None,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
    min_perjalanan: int = 30,
    hanya_valid: bool = True,
) -> pl.DataFrame:
    """Bandingkan ukuran sampel, median tarif dan durasi sibuk vs lengang.

    Mengembalikan satu baris untuk masing-masing kelompok yang memiliki jumlah
    perjalanan minimal ``min_perjalanan``. Jam sibuk berasal dari kolom boolean
    ``is_jam_sibuk`` yang ditetapkan oleh pipeline data.
    """
    if min_perjalanan < 1:
        raise ValueError("min_perjalanan minimal 1.")
    if metrik_tarif not in {"fare_amount", "total_amount"}:
        raise ValueError("metrik_tarif hanya dapat berupa fare_amount atau total_amount.")

    conditions = ["pulocationid = ?", "dolocationid = ?"]
    params: list[object] = [zona_asal, zona_tujuan]
    if hanya_valid:
        conditions.append("is_valid")
    if tanggal_mulai is not None:
        conditions.append("tpep_pickup_datetime >= ?")
        params.append(tanggal_mulai)
    if tanggal_selesai is not None:
        conditions.append("tpep_pickup_datetime < ?")
        params.append(tanggal_selesai)
    if jenis_hari:
        if not set(jenis_hari).issubset({"hari_kerja", "akhir_pekan"}):
            raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")
        conditions.append(f"jenis_hari IN ({', '.join('?' for _ in jenis_hari)})")
        params.extend(jenis_hari)
    params.append(min_perjalanan)

    sql = f"""
        SELECT
            CASE WHEN is_jam_sibuk THEN 'jam_sibuk' ELSE 'jam_lengang' END AS kelompok_jam,
            COUNT(*) AS jumlah_perjalanan,
            MEDIAN({metrik_tarif}) AS median_tarif,
            MEDIAN(durasi_menit) AS median_durasi_menit
        FROM trips
        WHERE {' AND '.join(conditions)}
        GROUP BY is_jam_sibuk
        HAVING COUNT(*) >= ?
        ORDER BY is_jam_sibuk DESC
    """
    return _execute_to_polars(con, sql, params)


def query_peringkat_selisih_rute(
    con: duckdb.DuckDBPyConnection,
    tanggal_mulai: Optional[date | datetime] = None,
    tanggal_selesai: Optional[date | datetime] = None,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
    min_per_kelompok: int = 30,
    limit: int = 100,
    hanya_valid: bool = True,
) -> pl.DataFrame:
    """Urutkan rute menurut selisih absolut median tarif sibuk vs lengang.

    Setiap rute harus memenuhi ukuran sampel minimum pada kedua kelompok jam.
    Hasil mencakup ukuran sampel, median tarif dan durasi untuk tiap kelompok,
    serta selisih bertanda dan absolutnya.
    """
    if min_per_kelompok < 1:
        raise ValueError("min_per_kelompok minimal 1.")
    if limit < 1:
        raise ValueError("limit harus lebih besar dari 0.")
    if metrik_tarif not in {"fare_amount", "total_amount"}:
        raise ValueError("metrik_tarif hanya dapat berupa fare_amount atau total_amount.")

    conditions = []
    params: list[object] = []
    if hanya_valid:
        conditions.append("is_valid")
    if tanggal_mulai is not None:
        conditions.append("tpep_pickup_datetime >= ?")
        params.append(tanggal_mulai)
    if tanggal_selesai is not None:
        conditions.append("tpep_pickup_datetime < ?")
        params.append(tanggal_selesai)
    if jenis_hari:
        if not set(jenis_hari).issubset({"hari_kerja", "akhir_pekan"}):
            raise ValueError("jenis_hari hanya menerima hari_kerja atau akhir_pekan.")
        conditions.append(f"jenis_hari IN ({', '.join('?' for _ in jenis_hari)})")
        params.extend(jenis_hari)
    params.extend([min_per_kelompok, min_per_kelompok, limit])
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    sql = f"""
        WITH per_rute AS (
            SELECT
                pulocationid AS zona_asal,
                dolocationid AS zona_tujuan,
                COUNT(*) FILTER (WHERE is_jam_sibuk) AS n_jam_sibuk,
                COUNT(*) FILTER (WHERE NOT is_jam_sibuk) AS n_jam_lengang,
                MEDIAN({metrik_tarif}) FILTER (WHERE is_jam_sibuk) AS median_tarif_sibuk,
                MEDIAN({metrik_tarif}) FILTER (WHERE NOT is_jam_sibuk) AS median_tarif_lengang,
                MEDIAN(durasi_menit) FILTER (WHERE is_jam_sibuk) AS median_durasi_sibuk,
                MEDIAN(durasi_menit) FILTER (WHERE NOT is_jam_sibuk) AS median_durasi_lengang
            FROM trips
            {where}
            GROUP BY pulocationid, dolocationid
        )
        SELECT *,
            median_tarif_sibuk - median_tarif_lengang AS selisih_median_tarif,
            ABS(median_tarif_sibuk - median_tarif_lengang) AS selisih_absolut_tarif,
            median_durasi_sibuk - median_durasi_lengang AS selisih_median_durasi_menit
        FROM per_rute
        WHERE n_jam_sibuk >= ? AND n_jam_lengang >= ?
        ORDER BY selisih_absolut_tarif DESC, zona_asal, zona_tujuan
        LIMIT ?
    """
    return _execute_to_polars(con, sql, params)


def query_agregasi_per_jam(
    con: duckdb.DuckDBPyConnection,
    tanggal_mulai: Optional[date | datetime] = None,
    tanggal_selesai: Optional[date | datetime] = None,
    zona_asal: Optional[Sequence[int]] = None,
    zona_tujuan: Optional[Sequence[int]] = None,
    jenis_hari: Optional[Sequence[JenisHari]] = None,
    metrik_tarif: MetrikTarif = "fare_amount",
    hanya_valid: bool = True,
) -> pl.DataFrame:
    """Agregasikan volume, median tarif dan durasi untuk jam 0 sampai 23."""
    if metrik_tarif not in {"fare_amount", "total_amount"}:
        raise ValueError("metrik_tarif hanya dapat berupa fare_amount atau total_amount.")
    where, params = _filter_perjalanan(
        tanggal_mulai,
        tanggal_selesai,
        None,
        None,
        zona_asal,
        zona_tujuan,
        jenis_hari,
        hanya_valid,
    )
    sql = f"""
        SELECT
            jam_pickup,
            COUNT(*) AS jumlah_perjalanan,
            MEDIAN({metrik_tarif}) AS median_tarif,
            MEDIAN(durasi_menit) AS median_durasi_menit
        FROM trips
        {where}
        GROUP BY jam_pickup
        ORDER BY jam_pickup
    """
    return _execute_to_polars(con, sql, params)


def query_ringkasan_wilayah(con: duckdb.DuckDBPyConnection, table_name: str = "transaksi") -> pl.DataFrame:
    """Melakukan agregasi metrik data berdasarkan wilayah menggunakan DuckDB in-process.

    Args:
        con: Koneksi database DuckDB aktif.
        table_name: Nama tabel atau path file Parquet.

    Returns:
        pl.DataFrame: DataFrame Polars berisi ringkasan agregasi per wilayah.
    """
    sql = f"""
        SELECT
            wilayah,
            COUNT(*) AS total_transaksi,
            ROUND(AVG(nilai_metrik), 2) AS rata_rata_metrik,
            ROUND(MIN(nilai_metrik), 2) AS nilai_minimum,
            ROUND(MAX(nilai_metrik), 2) AS nilai_maksimum,
            ROUND(SUM(nilai_metrik), 2) AS total_metrik
        FROM {table_name}
        GROUP BY wilayah
        ORDER BY total_transaksi DESC;
    """
    return _execute_to_polars(con, sql)


def query_agregasi_temporal(
    con: duckdb.DuckDBPyConnection,
    table_name: str = "transaksi",
    time_col: str = "tanggal",
    interval: str = "1 DAY"
) -> pl.DataFrame:
    """Melakukan windowing agregasi waktu menggunakan DuckDB.

    Args:
        con: Koneksi DuckDB aktif.
        table_name: Nama tabel atau file Parquet.
        time_col: Nama kolom bertipe tanggal/waktu.
        interval: Interval truncating waktu (misal '1 DAY', '1 MONTH').

    Returns:
        pl.DataFrame: Deret waktu hasil agregasi.
    """
    sql = f"""
        SELECT
            date_trunc('{interval.split()[-1].lower()}', {time_col}) AS periode_waktu,
            COUNT(*) AS volume,
            ROUND(AVG(nilai_metrik), 2) AS rata_nilai,
            ROUND(SUM(nilai_metrik), 2) AS total_nilai
        FROM {table_name}
        GROUP BY 1
        ORDER BY 1 ASC;
    """
    return _execute_to_polars(con, sql)


def query_distribusi_kategori(con: duckdb.DuckDBPyConnection, table_name: str = "transaksi") -> pl.DataFrame:
    """Menghitung sebaran frekuensi dan kontribusi persentase per kategori data."""
    sql = f"""
        WITH hitung_total AS (
            SELECT COUNT(*) AS grand_total FROM {table_name}
        )
        SELECT
            t.kategori,
            COUNT(*) AS jumlah_item,
            ROUND(COUNT(*) * 100.0 / h.grand_total, 2) AS persentase_kontribusi,
            ROUND(AVG(t.nilai_metrik), 2) AS rata_rata
        FROM {table_name} t, hitung_total h
        GROUP BY t.kategori, h.grand_total
        ORDER BY jumlah_item DESC;
    """
    return _execute_to_polars(con, sql)


def query_top_n(
    con: duckdb.DuckDBPyConnection,
    table_name: str = "transaksi",
    group_col: str = "wilayah",
    metric_col: str = "nilai_metrik",
    n: int = 10
) -> pl.DataFrame:
    """Mengambil Top-N grup berdasarkan jumlah agregat tertentu."""
    sql = f"""
        SELECT
            {group_col},
            COUNT(*) AS total_frekuensi,
            ROUND(SUM({metric_col}), 2) AS akumulasi_metrik
        FROM {table_name}
        GROUP BY {group_col}
        ORDER BY akumulasi_metrik DESC
        LIMIT {n};
    """
    return _execute_to_polars(con, sql)



def hitung_moving_average_polars(
    df: pl.DataFrame,
    col_name: str = "rata_nilai",
    window_size: int = 7
) -> pl.DataFrame:
    """Menghitung rata-rata bergerak (moving average) menggunakan Polars Expressions.

    Args:
        df: DataFrame input dengan kolom terurut.
        col_name: Nama kolom numerik target.
        window_size: Ukuran jendela geser (misal 7 hari).

    Returns:
        pl.DataFrame: DataFrame dengan kolom baru berisi nilai moving average.
    """
    return df.with_columns(
        pl.col(col_name)
        .rolling_mean(window_size=window_size)
        .round(2)
        .alias(f"ma_{window_size}d")
    )


def deteksi_anomali_iqr_polars(
    df: pl.DataFrame,
    col_name: str = "nilai_metrik",
    multiplier: float = 1.5
) -> pl.DataFrame:
    """Mendeteksi data pencilan (outlier) menggunakan metode Interquartile Range (IQR) di Polars.

    Args:
        df: DataFrame input.
        col_name: Nama kolom numerik.
        multiplier: Faktor pengali IQR (default 1.5).

    Returns:
        pl.DataFrame: DataFrame dengan kolom boolean 'is_outlier'.
    """
    q1 = df[col_name].quantile(0.25)
    q3 = df[col_name].quantile(0.75)
    iqr = q3 - q1
    lower_bound = q1 - (multiplier * iqr)
    upper_bound = q3 + (multiplier * iqr)

    return df.with_columns(
        ((pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)).alias("is_outlier")
    )
