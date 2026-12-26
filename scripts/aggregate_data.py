"""Pra-agregasi data olahan menjadi tabel kecil siap tampil di data/aggregated/.

Pemakaian (dari root repo):
    python scripts/aggregate_data.py                        # buat semua agregat
    python scripts/aggregate_data.py --force                # tulis ulang walau sudah ada
    python scripts/aggregate_data.py --force --hanya median_global   # satu agregat saja

Masukan  : data/processed/trips_clean.parquet  (buat dengan scripts/prepare_data.py)
Keluaran : data/aggregated/agg_*.parquet       (total sekitar 10 MB)

Alasan keberadaan skrip ini adalah prinsip "data seukuran grafik": dashboard
tidak pernah perlu mengirim 3,7 juta baris ke Streamlit atau browser. Seluruh
tampilan di wireframe hanya butuh hasil agregasi, dan hasil agregasi itu ribuan
kali lebih kecil daripada data barisnya. Berkas sekecil ini bisa ikut dibawa
repo, sehingga aplikasi di Streamlit Community Cloud tidak perlu mengunduh
berkas besar saat start.

Seluruh kueri di sini berparameter (`?`), tidak ada penggabungan string, sesuai
aturan di slide kuliah.

Yang perlu diingat: **median tidak bisa dijumlahkan.** Median dari median per
hari bukan median suatu rentang tanggal. Karena itu `agg_rute` (tanpa dimensi
tanggal) adalah sumber angka yang benar untuk perbandingan jam padat, sedangkan
`agg_rute_harian` dipakai untuk tren harian, dan angkanya tepat per hari. Karena
itu dashboard tidak menyediakan slider rentang tanggal sembarang: setiap angka
yang tampil adalah hasil hitungan sebenarnya, bukan hampiran.

Untuk angka "seluruh Januari" (global maupun per rute) tersedia agregat
`median_global`, yang mediannya dihitung sekali jalan di atas baris mentah,
bukan digabung dari median kelompok.

Box plot pada Tab 2 juga dilayani dari sini lewat kolom persentil di `agg_rute`,
karena box plot hanya butuh lima angka, bukan jutaan baris. Dengan begitu
dashboard sama sekali tidak memerlukan berkas baris mentah yang 93 MB itu.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb
import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data import AGG_DIR, AGREGAT, TRIPS_PENUH  # noqa: E402

# Aturan ketidakvalidan, harus sama dengan scripts/prepare_data.py.
DURASI_MAKS_MENIT = 180.0
JARAK_MAKS_MIL = 100.0

# Satu entri per berkas agregat. Kunci harus ada di src.data.AGREGAT.
KUERI: dict[str, str] = {
    # Sumber angka utama perbandingan jam padat vs jam lengang per rute.
    "rute": """
        SELECT pulocationid, dolocationid,
               any_value(pu_borough) AS pu_borough, any_value(pu_zone) AS pu_zone,
               any_value(do_borough) AS do_borough, any_value(do_zone) AS do_zone,
               jenis_hari, is_jam_padat,
               count(*)                  AS n,
               median(durasi_menit)      AS med_durasi,
               median(fare_amount)       AS med_fare,
               median(total_amount)      AS med_total,
               median(trip_distance)     AS med_jarak,
               median(kecepatan_mph)     AS med_kecepatan,
               median(tarif_per_mil)     AS med_tarif_per_mil,
               -- Lima angka untuk box plot, sehingga Tab 2 tidak perlu baris mentah.
               quantile_cont(durasi_menit, 0.10) AS durasi_p10,
               quantile_cont(durasi_menit, 0.25) AS durasi_p25,
               quantile_cont(durasi_menit, 0.75) AS durasi_p75,
               quantile_cont(durasi_menit, 0.90) AS durasi_p90,
               quantile_cont(fare_amount, 0.10)  AS fare_p10,
               quantile_cont(fare_amount, 0.25)  AS fare_p25,
               quantile_cont(fare_amount, 0.75)  AS fare_p75,
               quantile_cont(fare_amount, 0.90)  AS fare_p90
        FROM read_parquet(?)
        WHERE is_valid
        GROUP BY pulocationid, dolocationid, jenis_hari, is_jam_padat
    """,
    # Untuk tren harian dan slider rentang tanggal (median hampiran, lihat docstring).
    "rute_harian": """
        SELECT pulocationid, dolocationid, tanggal, is_jam_padat,
               count(*)             AS n,
               median(durasi_menit) AS med_durasi,
               median(fare_amount)  AS med_fare,
               median(total_amount) AS med_total
        FROM read_parquet(?)
        WHERE is_valid
        GROUP BY pulocationid, dolocationid, tanggal, is_jam_padat
    """,
    # Grafik pola per jam. Sangat kecil, aman dipakai tanpa filter apa pun.
    "jam": """
        SELECT tanggal, jam_pickup, jenis_hari, is_jam_padat,
               count(*)              AS n,
               median(durasi_menit)  AS med_durasi,
               median(fare_amount)   AS med_fare,
               median(total_amount)  AS med_total,
               median(kecepatan_mph) AS med_kecepatan
        FROM read_parquet(?)
        WHERE is_valid
        GROUP BY tanggal, jam_pickup, jenis_hari, is_jam_padat
    """,
    # Peta zona dan ringkasan per zona penjemputan.
    "zona": """
        SELECT pulocationid,
               any_value(pu_borough) AS pu_borough, any_value(pu_zone) AS pu_zone,
               jam_pickup, jenis_hari,
               count(*)              AS n,
               median(durasi_menit)  AS med_durasi,
               median(fare_amount)   AS med_fare,
               median(kecepatan_mph) AS med_kecepatan
        FROM read_parquet(?)
        WHERE is_valid
        GROUP BY pulocationid, jam_pickup, jenis_hari
    """,
    # Median TEPAT untuk seluruh Januari, tingkat global dan tingkat rute.
    # Median tidak bisa dijumlahkan, jadi median seluruh Januari tidak mungkin
    # diturunkan dari agg_rute maupun agg_rute_harian; harus dihitung sekali
    # jalan di atas baris mentah seperti di bawah ini. Satu berkas memuat
    # beberapa tingkat agregasi sekaligus, dibedakan kolom `tingkat`:
    #   global                  -> 1 baris, seluruh perjalanan valid Januari 2026
    #   global_jenis_hari       -> hari_kerja vs akhir_pekan
    #   global_jenis_hari_padat -> jenis_hari x is_jam_padat (4 baris)
    #   rute                    -> 1 baris per rute, seluruh Januari
    #   rute_jenis_hari         -> rute x jenis_hari, seluruh Januari
    # Kolom dimensi yang tidak dipakai di satu tingkat bernilai NULL.
    "median_global": """
        SELECT CASE
                   WHEN pulocationid IS NULL AND jenis_hari IS NULL   THEN 'global'
                   WHEN pulocationid IS NULL AND is_jam_padat IS NULL THEN 'global_jenis_hari'
                   WHEN pulocationid IS NULL                          THEN 'global_jenis_hari_padat'
                   WHEN jenis_hari IS NULL                            THEN 'rute'
                   ELSE 'rute_jenis_hari'
               END AS tingkat,
               pulocationid, dolocationid,
               CASE WHEN pulocationid IS NULL THEN NULL ELSE any_value(pu_borough) END AS pu_borough,
               CASE WHEN pulocationid IS NULL THEN NULL ELSE any_value(pu_zone)    END AS pu_zone,
               CASE WHEN dolocationid IS NULL THEN NULL ELSE any_value(do_borough) END AS do_borough,
               CASE WHEN dolocationid IS NULL THEN NULL ELSE any_value(do_zone)    END AS do_zone,
               jenis_hari, is_jam_padat,
               count(*)              AS n,
               median(durasi_menit)  AS med_durasi,
               median(fare_amount)   AS med_fare,
               median(total_amount)  AS med_total,
               median(trip_distance) AS med_jarak,
               median(kecepatan_mph) AS med_kecepatan,
               median(tarif_per_mil) AS med_tarif_per_mil
        FROM read_parquet(?)
        WHERE is_valid
        GROUP BY GROUPING SETS (
            (),
            (jenis_hari),
            (jenis_hari, is_jam_padat),
            (pulocationid, dolocationid),
            (pulocationid, dolocationid, jenis_hari)
        )
    """,
    # Kartu KPI kualitas data. Ini satu-satunya agregat yang memakai SELURUH
    # baris, termasuk yang tidak valid, karena persentasenya dihitung dari situ.
    "kualitas": """
        SELECT tanggal,
               count(*)                                           AS n_total,
               count(*) FILTER (is_valid)                         AS n_valid,
               count(*) FILTER (durasi_menit <= 0)                AS n_durasi_nol,
               count(*) FILTER (durasi_menit > ?)                 AS n_durasi_panjang,
               count(*) FILTER (trip_distance <= 0)               AS n_jarak_nol,
               count(*) FILTER (trip_distance > ?)                AS n_jarak_jauh,
               count(*) FILTER (fare_amount <= 0 OR total_amount <= 0) AS n_uang_tidak_wajar,
               count(*) FILTER (pulocationid IN (264, 265)
                                OR dolocationid IN (264, 265))    AS n_zona_tidak_dikenal
        FROM read_parquet(?)
        GROUP BY tanggal
    """,
}

PARAMETER: dict[str, list] = {
    "kualitas": [DURASI_MAKS_MENIT, JARAK_MAKS_MIL],
}

URUT: dict[str, list[str]] = {
    "rute": ["pulocationid", "dolocationid", "jenis_hari", "is_jam_padat"],
    "rute_harian": ["pulocationid", "dolocationid", "tanggal", "is_jam_padat"],
    "jam": ["tanggal", "jam_pickup", "jenis_hari", "is_jam_padat"],
    "zona": ["pulocationid", "jam_pickup", "jenis_hari"],
    "kualitas": ["tanggal"],
    "median_global": ["tingkat", "pulocationid", "dolocationid", "jenis_hari",
                      "is_jam_padat"],
}


def buat_agregat(con: duckdb.DuckDBPyConnection, nama: str) -> tuple[int, int]:
    """Jalankan satu kueri agregasi dan tulis hasilnya. Kembalikan (baris, byte)."""
    sumber = str(TRIPS_PENUH)
    parameter = [*PARAMETER.get(nama, []), sumber]
    tabel = con.execute(KUERI[nama], parameter).arrow()

    df = pl.from_arrow(tabel).sort(URUT[nama])
    keluaran = AGG_DIR / AGREGAT[nama]
    df.write_parquet(keluaran, compression="zstd")
    return df.height, keluaran.stat().st_size


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true",
                        help="tulis ulang walau berkas agregat sudah ada")
    parser.add_argument("--hanya", nargs="+", metavar="NAMA",
                        choices=list(AGREGAT),
                        help="bangun hanya agregat tertentu, misal: --hanya "
                             "median_global (tanpa ini: semua agregat)")
    args = parser.parse_args()

    # Membangun ulang seluruh agregat menulis ulang berkas yang isinya tidak
    # berubah, sehingga git melihatnya sebagai perubahan. --hanya dipakai saat
    # menambah satu agregat baru supaya yang lain tidak ikut tersentuh.
    sasaran = args.hanya or list(AGREGAT)

    if not TRIPS_PENUH.exists():
        sys.exit(f"berkas olahan tidak ada: {TRIPS_PENUH.relative_to(ROOT)}\n"
                 f"jalankan dulu: python scripts/prepare_data.py")

    sudah_ada = [AGG_DIR / AGREGAT[nama] for nama in sasaran]
    if all(p.exists() for p in sudah_ada) and not args.force:
        print("[lewati] berkas agregat yang diminta sudah ada (pakai --force).")
        for p in sudah_ada:
            print(f"  {p.relative_to(ROOT)}  {p.stat().st_size:,} byte")
        return

    AGG_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()

    total = 0
    print(f"[agregasi] sumber {TRIPS_PENUH.relative_to(ROOT)}")
    for nama in sasaran:
        if nama not in KUERI:
            sys.exit(f"agregat '{nama}' terdaftar di src/data.py tapi tidak punya kueri")
        baris, byte = buat_agregat(con, nama)
        total += byte
        print(f"  {AGREGAT[nama]:<24} {baris:>9,} baris  {byte:>11,} byte")

    print(f"[ok] total {total:,} byte di {AGG_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
