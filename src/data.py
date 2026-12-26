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
  `path_trips_penuh()` mengunduhnya dari HuggingFace Dataset repo milik tim.

* **Tabel referensi zona** (`data/raw/taxi_zone_lookup.csv`, 12 KB, ikut
  ter-commit). Daftar resmi 263 zona NYC plus dua kode bukan-zona (264 dan
  265). Pakai ini kalau pilihan zona di UI harus lengkap, bukan hanya 260 zona
  yang kebetulan muncul di agregat rute. Diakses lewat `path_zona()`.

Dua cara membaca data yang sama:

* **Lokal** — path berkas di disk, dipakai saat pipeline sudah dijalankan.
* **`hf://`** — URL ke dataset HuggingFace tempat data olahan dipublikasikan
  (`scripts/publish_data.py` yang mengunggahnya). DuckDB bisa membaca URL ini
  langsung, jadi dashboard tetap jalan di mesin yang tidak punya berkasnya.
  Perlu ekstensi `httpfs`; panggil `siapkan_duckdb(con)` sekali per koneksi.

`path_agregat()` dan `path_zona()` memilih sendiri di antara keduanya menurut
`ABD_SUMBER_DATA`, jadi kueri di `src/queries.py` tidak perlu diubah: cukup
ganti variabel lingkungan. Kalau butuh salah satunya secara eksplisit, pakai
argumen `sumber=` atau fungsi `hf_path_*()`.

Variabel lingkungan (semuanya opsional):

* `ABD_SUMBER_DATA`      — `auto` (bawaan), `lokal`, atau `hf`.
                           `auto` = pakai berkas lokal kalau ada, selain itu
                           jatuh ke `hf://`.
* `ABD_HF_DATA_REPO`     — dataset repo, bawaan `bagusromadon/nyc-taxi-audit-2026`
* `ABD_HF_DATA_REVISION` — commit SHA yang dikunci; kosong berarti revisi terbaru

Pemakaian:

    from src.data import path_agregat, path_trips_penuh, siapkan_duckdb

    con = duckdb.connect()
    siapkan_duckdb(con)          # aman dipanggil walau sumbernya lokal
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

# Dataset HuggingFace tempat data olahan dipublikasikan. Isinya dibuat oleh
# scripts/publish_data.py dan susunan foldernya meniru folder data/ di repo,
# sehingga satu prefiks saja yang membedakan path lokal dan path hf://.
HF_REPO_BAWAAN = "bagusromadon/nyc-taxi-audit-2026"
HF_PREFIKS_AGREGAT = "aggregated"
HF_PREFIKS_BARIS = "processed"
HF_PREFIKS_ZONA = "raw"

HF_DATA_REPO = os.environ.get("ABD_HF_DATA_REPO", "").strip() or HF_REPO_BAWAAN
HF_DATA_REVISION = os.environ.get("ABD_HF_DATA_REVISION", "").strip() or None
HF_NAMA_BERKAS = "trips_clean.parquet"

# Sumber data yang dipilih path_agregat()/path_zona() bila tidak diberi tahu.
SUMBER_SAH: tuple[str, ...] = ("auto", "lokal", "hf")
SUMBER_BAWAAN = os.environ.get("ABD_SUMBER_DATA", "").strip().lower() or "auto"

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
    "ABD_HF_DATA_REPO dikosongkan, jadi tidak bisa diunduh.\n"
    "Pilihan:\n"
    "  1. Jalankan: python scripts/download_data.py lalu python scripts/prepare_data.py\n"
    "  2. Atau biarkan ABD_HF_DATA_REPO memakai nilai bawaannya.\n"
    "  3. Atau baca langsung lewat jaringan dengan hf_path_trips_penuh().\n"
    "Kalau tampilan ini sebenarnya bisa memakai lapis agregat, pakai "
    "path_agregat() saja supaya tidak bergantung pada berkas besar."
)


def hf_repo() -> str:
    """Dataset repo HuggingFace yang sedang dipakai."""
    return HF_DATA_REPO


def hf_revisi() -> str | None:
    """Revisi yang dikunci lewat ABD_HF_DATA_REVISION, atau None (revisi terbaru).

    Kunci revisi kalau angka di dashboard harus tetap sama walau dataset
    diunggah ulang: `set ABD_HF_DATA_REVISION=<commit sha>`.
    """
    return HF_DATA_REVISION


def _url_hf(path_dalam_repo: str) -> str:
    """Susun URL hf:// untuk satu berkas di dataset repo tim.

    Bentuknya `hf://datasets/<pemilik>/<nama>[@<revisi>]/<path>`. Bagian
    `@<revisi>` hanya muncul kalau revisinya dikunci.
    """
    if not HF_DATA_REPO:
        raise RuntimeError(
            "Dataset HuggingFace belum ditentukan; isi ABD_HF_DATA_REPO."
        )
    repo = HF_DATA_REPO if HF_DATA_REVISION is None else f"{HF_DATA_REPO}@{HF_DATA_REVISION}"
    return f"hf://datasets/{repo}/{path_dalam_repo}"


def hf_path_agregat(nama: str) -> str:
    """URL hf:// berkas agregat, misal hf_path_agregat("rute").

    Raises:
        KeyError: nama agregat tidak dikenal.
    """
    if nama not in AGREGAT:
        raise KeyError(
            f"agregat '{nama}' tidak dikenal; yang tersedia: {daftar_agregat()}"
        )
    return _url_hf(f"{HF_PREFIKS_AGREGAT}/{AGREGAT[nama]}")


def hf_path_zona() -> str:
    """URL hf:// tabel referensi zona TLC."""
    return _url_hf(f"{HF_PREFIKS_ZONA}/{ZONA_CSV.name}")


def hf_path_trips_penuh() -> str:
    """URL hf:// berkas baris mentah 93 MB.

    Dibaca langsung lewat jaringan, jadi hanya untuk kueri yang memang butuh
    baris per perjalanan. Untuk agregasi pakai hf_path_agregat().
    """
    return _url_hf(f"{HF_PREFIKS_BARIS}/{HF_NAMA_BERKAS}")


def _pilih_sumber(sumber: str | None, ada_lokal: bool) -> str:
    """Tentukan "lokal" atau "hf" dari argumen, variabel lingkungan, dan isi disk."""
    pilihan = (sumber or SUMBER_BAWAAN).strip().lower()
    if pilihan not in SUMBER_SAH:
        raise ValueError(
            f"sumber '{pilihan}' tidak dikenal; yang tersedia: {list(SUMBER_SAH)}"
        )
    if pilihan == "auto":
        return "lokal" if ada_lokal else "hf"
    return pilihan


def siapkan_duckdb(con) -> None:
    """Siapkan koneksi DuckDB supaya bisa membaca URL hf://.

    Aman dipanggil berkali-kali dan aman dipanggil walau sumber datanya lokal:
    kalau ekstensi `httpfs` tidak bisa dipasang (misalnya sedang offline),
    fungsi ini diam saja dan kueri lokal tetap jalan. Kueri `hf://` yang
    dijalankan setelahnya baru akan mengeluh sendiri.

    Perlu DuckDB 0.10.3 ke atas (dukungan `hf://` di `httpfs`); repo ini sudah
    mensyaratkan `duckdb>=1.1.0` di requirements.txt.
    """
    try:
        con.execute("INSTALL httpfs")
        con.execute("LOAD httpfs")
    except Exception:  # noqa: BLE001 - sengaja: sumber lokal tidak butuh httpfs
        pass


def daftar_agregat() -> list[str]:
    """Nama agregat yang bisa diminta ke path_agregat()."""
    return sorted(AGREGAT)


def agregat_tersedia() -> bool:
    """True bila seluruh berkas agregat sudah ada di disk."""
    return all((AGG_DIR / berkas).exists() for berkas in AGREGAT.values())


def path_zona(sumber: str | None = None) -> str:
    """Path atau URL tabel referensi zona TLC (`data/raw/taxi_zone_lookup.csv`).

    Berkas ini kecil (12 KB) dan ikut ter-commit, jadi selalu tersedia. Pakai
    ini kalau butuh **seluruh** 263 zona sah NYC — termasuk zona yang kebetulan
    tidak pernah muncul di data Januari 2026 — bukan hanya zona yang ada di
    agregat rute.

    Args:
        sumber: "lokal", "hf", atau "auto". Tanpa ini: ikut ABD_SUMBER_DATA.

    Raises:
        FileNotFoundError: berkasnya belum diunduh dan sumbernya lokal.
    """
    if _pilih_sumber(sumber, ZONA_CSV.exists()) == "hf":
        return hf_path_zona()
    if not ZONA_CSV.exists():
        raise FileNotFoundError(
            "Berkas 'data/raw/taxi_zone_lookup.csv' tidak ada.\n"
            "Jalankan dari root repo:\n"
            "    python scripts/download_data.py"
        )
    return str(ZONA_CSV)


def path_agregat(nama: str, sumber: str | None = None) -> str:
    """Path lokal atau URL hf:// berkas agregat, sebagai str untuk DuckDB.

    Args:
        nama: salah satu dari daftar_agregat(), misal "rute" atau "jam".
        sumber: "lokal", "hf", atau "auto". Tanpa ini: ikut ABD_SUMBER_DATA,
            yang bawaannya "auto" — berkas lokal kalau ada, selain itu hf://.

    Raises:
        KeyError: nama agregat tidak dikenal.
        FileNotFoundError: berkasnya belum dibuat dan sumbernya lokal.
    """
    if nama not in AGREGAT:
        raise KeyError(
            f"agregat '{nama}' tidak dikenal; yang tersedia: {daftar_agregat()}"
        )
    path = AGG_DIR / AGREGAT[nama]
    if _pilih_sumber(sumber, path.exists()) == "hf":
        return hf_path_agregat(nama)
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

    # Susunan folder di dataset HuggingFace meniru folder data/ di repo
    # (processed/, aggregated/, raw/), jadi local_dir cukup diarahkan ke
    # data/ dan berkasnya mendarat tepat di data/processed/.
    TRIPS_PENUH.parent.mkdir(parents=True, exist_ok=True)
    hasil = hf_hub_download(
        repo_id=HF_DATA_REPO,
        repo_type="dataset",
        filename=f"{HF_PREFIKS_BARIS}/{HF_NAMA_BERKAS}",
        revision=HF_DATA_REVISION,
        local_dir=ROOT / "data",
    )
    return str(hasil)
