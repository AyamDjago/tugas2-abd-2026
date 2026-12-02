"""Unduh dataset mentah Tugas 2 (NYC TLC Yellow Taxi, Januari 2026) ke data/raw/.

Pemakaian (dari root repo):
    python scripts/download_data.py            # unduh jika belum ada, lalu verifikasi
    python scripts/download_data.py --force    # paksa unduh ulang
    python scripts/download_data.py --no-zones # lewati tabel referensi zona TLC

Skrip ini:
1. Mengunduh `my_data_zstd.parquet` dari Hugging Face dengan revisi dikunci
   (hasil selalu sama walau pemilik dataset memperbarui repo-nya).
2. Tidak mengunduh ulang bila file sudah ada (kecuali --force).
3. Memverifikasi ukuran file, jumlah baris, dan skema kolom (nama + tipe)
   hanya dari metadata Parquet, tanpa memuat 3,7 juta baris ke memori.
4. Mengunduh `taxi_zone_lookup.csv` resmi NYC TLC untuk nama zona/borough.

Dependensi tambahan: `huggingface_hub` (tambahkan ke requirements.txt).
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

# --- Sumber data (dikunci) -------------------------------------------------
HF_REPO_ID = "huyvu0510/nyc-taxi-trips-2026"
HF_FILENAME = "my_data_zstd.parquet"
HF_REVISION = "574e71aedf6d3022ee009d6ebcfa0d6db5b3e1ee"  # commit 17 Nov 2026

ZONE_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
TRIPS_PATH = RAW_DIR / HF_FILENAME
ZONES_PATH = RAW_DIR / "taxi_zone_lookup.csv"

# --- Nilai yang diharapkan (dari metadata HF dataset viewer, revisi di atas) --
EXPECTED_ROWS = 3_724_889
EXPECTED_BYTES = 60_484_255
EXPECTED_SCHEMA: dict[str, pa.DataType] = {
    "vendorid": pa.int64(),
    "tpep_pickup_datetime": pa.timestamp("us"),
    "tpep_dropoff_datetime": pa.timestamp("us"),
    "passenger_count": pa.float64(),
    "trip_distance": pa.float64(),
    "ratecodeid": pa.float64(),
    "store_and_fwd_flag": pa.string(),
    "pulocationid": pa.int64(),
    "dolocationid": pa.int64(),
    "payment_type": pa.int64(),
    "fare_amount": pa.float64(),
    "extra": pa.float64(),
    "mta_tax": pa.float64(),
    "tip_amount": pa.float64(),
    "tolls_amount": pa.float64(),
    "improvement_surcharge": pa.float64(),
    "total_amount": pa.float64(),
    "congestion_surcharge": pa.float64(),
    "airport_fee": pa.float64(),
    "cbd_congestion_fee": pa.float64(),
}


def download_trips(force: bool) -> Path:
    if TRIPS_PATH.exists() and not force:
        print(f"[lewati] {TRIPS_PATH.relative_to(ROOT)} sudah ada.")
        return TRIPS_PATH

    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        sys.exit("huggingface_hub belum terpasang: pip install huggingface_hub")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[unduh] {HF_REPO_ID}/{HF_FILENAME} @ {HF_REVISION[:7]} ...")
    path = hf_hub_download(
        repo_id=HF_REPO_ID,
        repo_type="dataset",
        filename=HF_FILENAME,
        revision=HF_REVISION,
        local_dir=RAW_DIR,
        force_download=force,
    )
    return Path(path)


def download_zones(force: bool) -> None:
    if ZONES_PATH.exists() and not force:
        print(f"[lewati] {ZONES_PATH.relative_to(ROOT)} sudah ada.")
        return
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[unduh] {ZONE_URL}")
    try:
        urllib.request.urlretrieve(ZONE_URL, ZONES_PATH)
    except OSError as exc:  # jaringan gagal tidak boleh membatalkan data utama
        print(f"[peringatan] gagal mengunduh tabel zona: {exc}")
        print("            unduh manual dari https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page")
        return
    n_lines = sum(1 for _ in ZONES_PATH.open(encoding="utf-8")) - 1
    print(f"[ok] taxi_zone_lookup.csv: {n_lines} baris zona")


def verify_trips(path: Path) -> bool:
    """Cek ukuran, jumlah baris, dan skema dari metadata Parquet saja."""
    size = path.stat().st_size
    meta = pq.read_metadata(path)
    schema = pq.read_schema(path)
    actual = {f.name: f.type for f in schema}

    print(f"[info] file         : {path.relative_to(ROOT)}")
    print(f"[info] ukuran       : {size:,} byte ({size / 1_048_576:.1f} MiB)")
    print(f"[info] jumlah baris : {meta.num_rows:,}")
    print(f"[info] jumlah kolom : {meta.num_columns}  | row group: {meta.num_row_groups}")

    ok = True
    if size != EXPECTED_BYTES:
        print(f"[GAGAL] ukuran {size:,} != {EXPECTED_BYTES:,} byte")
        ok = False
    if meta.num_rows != EXPECTED_ROWS:
        print(f"[GAGAL] jumlah baris {meta.num_rows:,} != {EXPECTED_ROWS:,}")
        ok = False
    for name, dtype in EXPECTED_SCHEMA.items():
        if name not in actual:
            print(f"[GAGAL] kolom hilang: {name}")
            ok = False
        elif actual[name] != dtype:
            print(f"[GAGAL] tipe {name}: {actual[name]} != {dtype}")
            ok = False
    extra = sorted(set(actual) - set(EXPECTED_SCHEMA))
    if extra:
        print(f"[GAGAL] kolom tak terduga: {extra}")
        ok = False

    print("[ok] verifikasi lolos" if ok else "[GAGAL] verifikasi tidak lolos")
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="unduh ulang walau file sudah ada")
    parser.add_argument("--no-zones", action="store_true", help="jangan unduh taxi_zone_lookup.csv")
    args = parser.parse_args()

    path = download_trips(args.force)
    if not args.no_zones:
        download_zones(args.force)
    if not verify_trips(path):
        sys.exit(1)


if __name__ == "__main__":
    main()
