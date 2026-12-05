"""Olah dataset mentah NYC TLC menjadi data/processed/trips_clean.parquet.

Pemakaian (dari root repo):
    python scripts/prepare_data.py            # olah lalu cetak ringkasan
    python scripts/prepare_data.py --force    # tulis ulang walau file sudah ada

Masukan  : data/raw/my_data_zstd.parquet  (unduh dengan scripts/download_data.py)
           data/raw/taxi_zone_lookup.csv
Keluaran : data/processed/trips_clean.parquet  (Parquet ZSTD, urut menurut waktu jemput)

Satu baris keluaran = satu perjalanan. Skema keluaran dan aturan kualitas data
didokumentasikan di data/README.md bagian "Skema Data Olahan". Kalau aturan di
bawah berubah, ubah juga dokumen itu supaya kueri DuckDB (peran B) memakai
definisi yang sama.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
RAW_TRIPS = ROOT / "data" / "raw" / "my_data_zstd.parquet"
RAW_ZONES = ROOT / "data" / "raw" / "taxi_zone_lookup.csv"
OUT_DIR = ROOT / "data" / "processed"
OUT_PATH = OUT_DIR / "trips_clean.parquet"

# --- Aturan pembersihan & fitur (harus sama dengan data/README.md) ----------
AWAL_BULAN = "2026-01-01 00:00:00"
AKHIR_BULAN = "2026-02-01 00:00:00"  # eksklusif
DURASI_MAKS_MENIT = 180.0
JARAK_MAKS_MIL = 100.0
ZONA_TIDAK_DIKENAL = (264, 265)
# Jam padat ditentukan dari data, bukan dari asumsi jam berangkat kerja: jam yang
# kecepatan median perjalanannya di bawah median hari itu. Hasilnya satu blok
# panjang, bukan dua puncak pagi dan sore. Rinciannya di docs/architecture.md 4.4.
JAM_PADAT_HARI_KERJA = tuple(range(8, 20))    # 08:00-19:59, median hari 9,08 mph
JAM_PADAT_AKHIR_PEKAN = tuple(range(11, 21))  # 11:00-20:59, median hari 10,22 mph

# Urutan dan tipe kolom keluaran. Ini kontrak data untuk peran B dan C.
# Uang, jarak, dan durasi disimpan Float32 sesuai rencana di
# docs/architecture.md: presisinya jauh lebih dari cukup (nilai terbesar
# ribuan, dua angka di belakang koma) dan berkasnya ~14 MB lebih kecil.
SKEMA_KELUARAN: dict[str, pl.DataType] = {
    "tpep_pickup_datetime": pl.Datetime("us"),
    "tpep_dropoff_datetime": pl.Datetime("us"),
    "tanggal": pl.Date,
    "jam_pickup": pl.Int8,
    "hari_minggu": pl.Int8,
    "jenis_hari": pl.String,
    "is_jam_padat": pl.Boolean,
    "pulocationid": pl.Int16,
    "dolocationid": pl.Int16,
    "pu_borough": pl.String,
    "pu_zone": pl.String,
    "do_borough": pl.String,
    "do_zone": pl.String,
    "trip_distance": pl.Float32,
    "durasi_menit": pl.Float32,
    "kecepatan_mph": pl.Float32,
    "fare_amount": pl.Float32,
    "total_amount": pl.Float32,
    "tarif_per_mil": pl.Float32,
    "payment_type": pl.Int8,
    "is_valid": pl.Boolean,
}


def baca_zona() -> pl.LazyFrame:
    """taxi_zone_lookup.csv -> tabel id zona, borough, nama zona."""
    return (
        pl.scan_csv(RAW_ZONES)
        .select(
            pl.col("LocationID").cast(pl.Int16).alias("zona_id"),
            pl.col("Borough").cast(pl.String).alias("borough"),
            pl.col("Zone").cast(pl.String).alias("zona"),
        )
        .unique(subset="zona_id")
    )


def bangun_pipeline() -> pl.LazyFrame:
    zona = baca_zona()

    lf = pl.scan_parquet(RAW_TRIPS).filter(
        pl.col("tpep_pickup_datetime") >= pl.lit(AWAL_BULAN).str.to_datetime(),
        pl.col("tpep_pickup_datetime") < pl.lit(AKHIR_BULAN).str.to_datetime(),
    )

    # Fitur waktu dan turunan numerik.
    lf = lf.with_columns(
        pl.col("tpep_pickup_datetime").dt.date().alias("tanggal"),
        pl.col("tpep_pickup_datetime").dt.hour().cast(pl.Int8).alias("jam_pickup"),
        # dt.weekday(): 1 = Senin ... 7 = Minggu (ISO)
        pl.col("tpep_pickup_datetime").dt.weekday().cast(pl.Int8).alias("hari_minggu"),
        (
            (pl.col("tpep_dropoff_datetime") - pl.col("tpep_pickup_datetime"))
            .dt.total_seconds()
            / 60.0
        ).alias("durasi_menit"),
        pl.col("pulocationid").cast(pl.Int16),
        pl.col("dolocationid").cast(pl.Int16),
        pl.col("payment_type").cast(pl.Int8),
    ).with_columns(
        pl.when(pl.col("hari_minggu") <= 5)
        .then(pl.lit("hari_kerja"))
        .otherwise(pl.lit("akhir_pekan"))
        .alias("jenis_hari"),
        # Pembagian dijaga agar tidak menghasilkan inf: null bila penyebut <= 0.
        pl.when(pl.col("durasi_menit") > 0)
        .then(pl.col("trip_distance") / (pl.col("durasi_menit") / 60.0))
        .otherwise(None)
        .alias("kecepatan_mph"),
        pl.when(pl.col("trip_distance") > 0)
        .then(pl.col("fare_amount") / pl.col("trip_distance"))
        .otherwise(None)
        .alias("tarif_per_mil"),
    ).with_columns(
        pl.when(pl.col("jenis_hari") == "hari_kerja")
        .then(pl.col("jam_pickup").is_in(JAM_PADAT_HARI_KERJA))
        .otherwise(pl.col("jam_pickup").is_in(JAM_PADAT_AKHIR_PEKAN))
        .alias("is_jam_padat"),
        (
            (pl.col("durasi_menit") > 0)
            & (pl.col("durasi_menit") <= DURASI_MAKS_MENIT)
            & (pl.col("trip_distance") > 0)
            & (pl.col("trip_distance") <= JARAK_MAKS_MIL)
            & (pl.col("fare_amount") > 0)
            & (pl.col("total_amount") > 0)
            & ~pl.col("pulocationid").is_in(ZONA_TIDAK_DIKENAL)
            & ~pl.col("dolocationid").is_in(ZONA_TIDAK_DIKENAL)
        ).alias("is_valid"),
    )

    # Nama zona asal dan tujuan. Left join: zona tak dikenal tetap ada,
    # nama zonanya null, dan sudah ditandai is_valid = false di atas.
    lf = (
        lf.join(
            zona.select(
                pl.col("zona_id").alias("pulocationid"),
                pl.col("borough").alias("pu_borough"),
                pl.col("zona").alias("pu_zone"),
            ),
            on="pulocationid",
            how="left",
        )
        .join(
            zona.select(
                pl.col("zona_id").alias("dolocationid"),
                pl.col("borough").alias("do_borough"),
                pl.col("zona").alias("do_zone"),
            ),
            on="dolocationid",
            how="left",
        )
        .select(
            [pl.col(nama).cast(tipe) for nama, tipe in SKEMA_KELUARAN.items()]
        )
        .sort("tpep_pickup_datetime")
    )

    return lf


def ringkas(path: Path) -> None:
    """Cetak skema dan beberapa angka pemeriksaan dari file hasil."""
    lf = pl.scan_parquet(path)
    skema = lf.collect_schema()

    print(f"\n[info] keluaran : {path.relative_to(ROOT)}")
    print(f"[info] ukuran   : {path.stat().st_size:,} byte")
    print(f"[info] kolom    : {len(skema)}")

    angka = lf.select(
        pl.len().alias("baris"),
        pl.col("is_valid").sum().alias("valid"),
        pl.col("is_jam_padat").sum().alias("jam_padat"),
        pl.col("tpep_pickup_datetime").min().alias("jemput_awal"),
        pl.col("tpep_pickup_datetime").max().alias("jemput_akhir"),
        pl.col("pu_zone").null_count().alias("pu_zone_null"),
    ).collect().row(0, named=True)

    baris = angka["baris"]
    valid = angka["valid"]
    print(f"[info] baris    : {baris:,}")
    print(f"[info] valid    : {valid:,} ({valid / baris:.1%}) | "
          f"tidak valid {baris - valid:,} ({1 - valid / baris:.1%})")
    print(f"[info] jam padat: {angka['jam_padat']:,}")
    print(f"[info] rentang  : {angka['jemput_awal']} s.d. {angka['jemput_akhir']}")
    print(f"[info] pu_zone kosong: {angka['pu_zone_null']:,}")

    print("\n[skema] nama kolom | tipe")
    for nama, tipe in skema.items():
        print(f"  {nama:<24} {tipe}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true",
                        help="tulis ulang walau file keluaran sudah ada")
    args = parser.parse_args()

    for berkas in (RAW_TRIPS, RAW_ZONES):
        if not berkas.exists():
            sys.exit(f"berkas mentah tidak ada: {berkas.relative_to(ROOT)}\n"
                     f"jalankan dulu: python scripts/download_data.py")

    if OUT_PATH.exists() and not args.force:
        print(f"[lewati] {OUT_PATH.relative_to(ROOT)} sudah ada (pakai --force).")
        ringkas(OUT_PATH)
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lf = bangun_pipeline()

    print(f"[olah] {RAW_TRIPS.relative_to(ROOT)} -> {OUT_PATH.relative_to(ROOT)} ...")
    try:
        lf.sink_parquet(OUT_PATH, compression="zstd")
    except Exception as exc:  # streaming tidak tersedia untuk rencana ini
        print(f"[info] sink_parquet tidak bisa dipakai ({type(exc).__name__}), "
              f"beralih ke collect + write_parquet")
        lf.collect().write_parquet(OUT_PATH, compression="zstd")

    ringkas(OUT_PATH)


if __name__ == "__main__":
    main()
