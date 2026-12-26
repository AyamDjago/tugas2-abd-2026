"""Satu pintu akses data untuk dashboard.

Semua kode lain (kueri DuckDB di `src/queries.py`, UI di `app.py`) **wajib**
mengambil path file lewat modul ini dan tidak pernah menulis path data
langsung. Tujuannya supaya strategi penyimpanan data bisa berubah tanpa
menyentuh kueri atau UI.

Dua lapis data:

* **Lapis agregat** (`data/aggregated/*.parquet`, total sekitar 10 MB).
  Cukup untuk hampir seluruh tampilan dashboard: kartu KPI, grafik per jam,
  tabel rute, dan peta zona. File ini kecil, jadi ikut dibawa repo dan selalu
  tersedia di mana pun aplikasi dijalankan, termasuk di Streamlit Community
  Cloud. Dihasilkan oleh `scripts/aggregate_data.py`. Agregat `"median_global"`
  khusus memuat median TEPAT untuk seluruh Januari 2026, baik tingkat global
  maupun per rute, karena median per kelompok tidak bisa digabung menjadi
  median global.

* **Lapis baris mentah** (`data/processed/trips_clean.parquet`, sekitar 90 MB).
  Hanya dibutuhkan fitur yang memang perlu baris per perjalanan, misalnya box
  plot distribusi. File ini diabaikan `.gitignore`. Kalau tidak ada di disk,
  `path_trips_penuh()` mengunduhnya dari HuggingFace Dataset repo milik tim,
  asal variabel lingkungan di bawah sudah diisi.

* **Tabel referensi zona** (`data/raw/taxi_zone_lookup.csv`, 12 KB, ikut
  ter-commit). Daftar resmi 263 zona NYC plus dua kode bukan-zona (264 dan
  265). Pakai ini kalau pilihan zona di UI harus lengkap, bukan hanya 260 zona
  yang kebetulan muncul di agregat rute. Diakses lewat `path_zona()`.

Variabel lingkungan (opsional, hanya untuk lapis baris mentah):

* `ABD_HF_DATA_REPO`     — contoh `namatim/nyc-taxi-abd-2026`
* `ABD_HF_DATA_REVISION` — commit SHA yang dikunci; kosong berarti revisi terbaru

Pemakaian:

    from src.data import path_agregat, path_trips_penuh

    con.execute("SELECT * FROM read_parquet(?) WHERE jenis_hari = ?",
                [path_agregat("rute"), "hari_kerja"])
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

AGG_DIR = ROOT / "data" / "aggregated"
TRIPS_PENUH = ROOT / "data" / "processed" / "trips_clean.parquet"
ZONA_CSV = ROOT / "data" / "raw" / "taxi_zone_lookup.csv"

# LocationID 264 ("Unknown") dan 265 ("Outside of NYC") bukan zona sungguhan:
# baris yang memakainya ditandai tidak valid oleh scripts/prepare_data.py.
ZONA_TIDAK_DIKENAL: tuple[int, ...] = (264, 265)

HF_DATA_REPO = os.environ.get("ABD_HF_DATA_REPO", "").strip()
HF_DATA_REVISION = os.environ.get("ABD_HF_DATA_REVISION", "").strip() or None
HF_NAMA_BERKAS = "trips_clean.parquet"

# Nama agregat yang sah -> nama berkasnya. Daftar ini sekaligus menjadi kontrak
# dengan peran B: menambah agregat baru berarti menambah entri di sini dan di
# scripts/aggregate_data.py.
AGREGAT: dict[str, str] = {
    "rute": "agg_rute.parquet",
    "rute_harian": "agg_rute_harian.parquet",
    "jam": "agg_jam.parquet",
    "zona": "agg_zona.parquet",
    "kualitas": "agg_kualitas.parquet",
    "median_global": "agg_median_global.parquet",
}


# Nilai sah kolom `tingkat` di agregat "median_global". Dipakai peran B sebagai
# whitelist sebelum nilai dari widget/URL masuk ke kueri.
TINGKAT_MEDIAN: tuple[str, ...] = (
    "global",
    "global_jenis_hari",
    "global_jenis_hari_padat",
    "rute",
    "rute_jenis_hari",
)


def tingkat_median_sah(nama: str) -> str:
    """Kembalikan `nama` bila tingkat median dikenal, selain itu lempar KeyError."""
    if nama not in TINGKAT_MEDIAN:
        raise KeyError(
            f"tingkat '{nama}' tidak dikenal; yang tersedia: {list(TINGKAT_MEDIAN)}"
        )
    return nama


_PESAN_AGREGAT = (
    "Berkas agregat '{berkas}' tidak ada.\n"
    "Jalankan dari root repo:\n"
    "    python scripts/download_data.py\n"
    "    python scripts/prepare_data.py\n"
    "    python scripts/aggregate_data.py"
)

_PESAN_PENUH = (
    "Berkas baris mentah 'data/processed/trips_clean.parquet' tidak ada dan "
    "variabel lingkungan ABD_HF_DATA_REPO belum diisi, jadi tidak bisa diunduh.\n"
    "Pilihan:\n"
    "  1. Jalankan: python scripts/download_data.py lalu python scripts/prepare_data.py\n"
    "  2. Atau isi ABD_HF_DATA_REPO (dan sebaiknya ABD_HF_DATA_REVISION).\n"
    "Kalau tampilan ini sebenarnya bisa memakai lapis agregat, pakai "
    "path_agregat() saja supaya tidak bergantung pada berkas besar."
)


def daftar_agregat() -> list[str]:
    """Nama agregat yang bisa diminta ke path_agregat()."""
    return sorted(AGREGAT)


def agregat_tersedia() -> bool:
    """True bila seluruh berkas agregat sudah ada di disk."""
    return all((AGG_DIR / berkas).exists() for berkas in AGREGAT.values())


def path_zona() -> str:
    """Path tabel referensi zona TLC (`data/raw/taxi_zone_lookup.csv`).

    Berkas ini kecil (12 KB) dan ikut ter-commit, jadi selalu tersedia. Pakai
    ini kalau butuh **seluruh** 263 zona sah NYC — termasuk zona yang kebetulan
    tidak pernah muncul di data Januari 2026 — bukan hanya zona yang ada di
    agregat rute.

    Raises:
        FileNotFoundError: berkasnya belum diunduh.
    """
    if not ZONA_CSV.exists():
        raise FileNotFoundError(
            "Berkas 'data/raw/taxi_zone_lookup.csv' tidak ada.\n"
            "Jalankan dari root repo:\n"
            "    python scripts/download_data.py"
        )
    return str(ZONA_CSV)


def path_agregat(nama: str) -> str:
    """Path berkas agregat, sebagai str supaya langsung bisa dipakai DuckDB.

    Args:
        nama: salah satu dari daftar_agregat(), misal "rute" atau "jam".

    Raises:
        KeyError: nama agregat tidak dikenal.
        FileNotFoundError: berkasnya belum dibuat.
    """
    if nama not in AGREGAT:
        raise KeyError(
            f"agregat '{nama}' tidak dikenal; yang tersedia: {daftar_agregat()}"
        )
    path = AGG_DIR / AGREGAT[nama]
    if not path.exists():
        raise FileNotFoundError(_PESAN_AGREGAT.format(berkas=path.name))
    return str(path)


def path_trips_penuh(wajib_ada: bool = True) -> str:
    """Path berkas baris mentah; unduh dari HuggingFace bila belum ada.

    Pakai ini **hanya** untuk tampilan yang benar-benar butuh baris per
    perjalanan. Untuk agregasi, pakai path_agregat() supaya dashboard tetap
    ringan dan tidak bergantung pada berkas besar.

    Args:
        wajib_ada: bila False, kembalikan path apa adanya tanpa memaksa unduh.

    Raises:
        FileNotFoundError: berkas tidak ada dan tidak bisa diunduh.
    """
    if TRIPS_PENUH.exists():
        return str(TRIPS_PENUH)
    if not wajib_ada:
        return str(TRIPS_PENUH)
    if not HF_DATA_REPO:
        raise FileNotFoundError(_PESAN_PENUH)

    from huggingface_hub import hf_hub_download  # impor malas: opsional

    TRIPS_PENUH.parent.mkdir(parents=True, exist_ok=True)
    hasil = hf_hub_download(
        repo_id=HF_DATA_REPO,
        repo_type="dataset",
        filename=HF_NAMA_BERKAS,
        revision=HF_DATA_REVISION,
        local_dir=TRIPS_PENUH.parent,
    )
    return str(hasil)
