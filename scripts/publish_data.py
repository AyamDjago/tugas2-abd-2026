"""Unggah data olahan ke HuggingFace Datasets (publikasi dataset Peran A).

Pemakaian (dari root repo):
    python scripts/publish_data.py --kering          # lihat rencana, tidak mengunggah
    python scripts/publish_data.py                   # unggah yang berubah saja
    python scripts/publish_data.py --hanya agregat   # satu kelompok berkas saja
    python scripts/publish_data.py --paksa           # unggah ulang walau sama

Masukan  : data/processed/trips_clean.parquet, data/aggregated/*.parquet,
           data/raw/taxi_zone_lookup.csv
Keluaran : satu commit di dataset repo HuggingFace, beserta kartu dataset
           (README.md) yang dibuat otomatis dari isi berkas yang diunggah.

Kenapa dua lapis ikut diunggah:

* Lapis **agregat** (sekitar 10 MB) adalah yang benar-benar dibaca dashboard
  lewat `hf://`. Kecil, jadi cepat dibaca ulang setiap kali aplikasi start.
* Lapis **baris mentah** (93 MB, 3,7 juta baris) diunggah sebagai bukti skala
  data dan supaya hasil olahan bisa diperiksa ulang orang lain. Berkas ini
  tidak pernah ikut ter-commit ke git (lihat .gitignore), jadi HuggingFace
  adalah satu-satunya tempat penyimpanannya.

TOKEN TIDAK PERNAH DITULIS DI MANA PUN DI REPO INI. Skrip memakai token yang
sudah tersimpan di mesin (`huggingface_hub.login()`) atau variabel lingkungan `HF_TOKEN`
di sesi terminal. Jangan menaruh token di berkas, di argumen perintah, atau di
pesan commit.

Skrip ini **idempoten**: isi berkas lokal dibandingkan dulu dengan isi yang
sudah ada di HuggingFace (sha256 untuk berkas LFS, sha1 blob git untuk berkas
teks). Berkas yang isinya identik tidak diunggah ulang, dan kalau tidak ada
satu pun yang berubah, tidak ada commit baru yang dibuat.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data import (  # noqa: E402
    AGG_DIR,
    AGREGAT,
    HF_PREFIKS_AGREGAT,
    HF_PREFIKS_BARIS,
    HF_PREFIKS_ZONA,
    HF_REPO_BAWAAN,
    TRIPS_PENUH,
    ZONA_CSV,
    hf_repo,
)

KARTU = "README.md"


@dataclass(frozen=True)
class Berkas:
    """Satu berkas yang akan diunggah."""

    lokal: Path
    jauh: str
    kelompok: str


def daftar_berkas() -> list[Berkas]:
    """Seluruh berkas yang ikut dipublikasikan, berurut dari kecil ke besar."""
    daftar = [
        Berkas(AGG_DIR / berkas, f"{HF_PREFIKS_AGREGAT}/{berkas}", "agregat")
        for berkas in AGREGAT.values()
    ]
    daftar.append(Berkas(ZONA_CSV, f"{HF_PREFIKS_ZONA}/{ZONA_CSV.name}", "zona"))
    daftar.append(
        Berkas(TRIPS_PENUH, f"{HF_PREFIKS_BARIS}/{TRIPS_PENUH.name}", "baris")
    )
    return daftar


def sha256_berkas(path: Path) -> str:
    """sha256 isi berkas, dibaca per blok supaya 93 MB tidak masuk memori sekaligus."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blok in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blok)
    return h.hexdigest()


def sha1_blob_git(path: Path) -> str:
    """sha1 blob git: sha1(b"blob <ukuran>\\0" + isi).

    Berkas kecil yang tidak masuk LFS (misalnya kartu dataset dan CSV zona)
    dilaporkan HuggingFace dengan oid blob git, bukan sha256.
    """
    ukuran = path.stat().st_size
    h = hashlib.sha1()
    h.update(f"blob {ukuran}\0".encode())
    with path.open("rb") as f:
        for blok in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blok)
    return h.hexdigest()


def sha1_blob_bytes(isi: bytes) -> str:
    """Versi sha1_blob_git() untuk isi yang masih di memori (kartu dataset)."""
    h = hashlib.sha1()
    h.update(f"blob {len(isi)}\0".encode())
    h.update(isi)
    return h.hexdigest()


def jumlah_baris_parquet(path: Path) -> int:
    """Jumlah baris parquet dari footer; tidak membaca datanya."""
    import pyarrow.parquet as pq  # impor malas: hanya dipakai saat membuat kartu

    return pq.ParquetFile(path).metadata.num_rows


def buat_kartu(repo: str, berkas: list[Berkas]) -> str:
    """Susun isi kartu dataset (README.md di HuggingFace).

    Blok YAML di atas menentukan apa yang dibuka Dataset Viewer. Tiap berkas
    diberi config sendiri karena skemanya berbeda-beda; tanpa itu viewer
    mencoba menyatukan semuanya dan gagal.
    """
    ada = [b for b in berkas if b.lokal.exists()]
    parquet = [b for b in ada if b.lokal.suffix == ".parquet"]

    baris_config = []
    for b in sorted(parquet, key=lambda b: b.jauh):
        nama_config = Path(b.jauh).stem
        baris_config.append(f"  - config_name: {nama_config}")
        baris_config.append("    data_files:")
        baris_config.append("      - split: train")
        baris_config.append(f"        path: {b.jauh}")

    baris_tabel = []
    for b in sorted(ada, key=lambda b: b.jauh):
        ukuran_mb = b.lokal.stat().st_size / 1_000_000
        if b.lokal.suffix == ".parquet":
            n = f"{jumlah_baris_parquet(b.lokal):,}".replace(",", ".")
        else:
            n = "-"
        baris_tabel.append(f"| `{b.jauh}` | {n} | {ukuran_mb:.1f} MB |")

    config_yaml = "\n".join(baris_config)
    tabel = "\n".join(baris_tabel)
    return f"""---
license: odc-by
language:
  - id
tags:
  - taxi
  - nyc
  - mobility
  - duckdb
size_categories:
  - 1M<n<10M
configs:
{config_yaml}
---

# Audit tarif & durasi rute taksi NYC — Januari 2026

Data olahan untuk tugas mata kuliah Analisis Big Data (Universitas Muhammadiyah
Malang). Dataset ini adalah **keluaran pipeline**, bukan data mentah: data
mentahnya ada di [`huyvu0510/nyc-taxi-trips-2026`](https://huggingface.co/datasets/huyvu0510/nyc-taxi-trips-2026)
dan tabel zona resmi berasal dari NYC TLC.

Pipeline yang menghasilkannya ada di repo kode tim, pada
`scripts/prepare_data.py` (pembersihan dengan Polars, streaming) dan
`scripts/aggregate_data.py` (pra-agregasi dengan DuckDB). Berkas di sini
diunggah ulang oleh `scripts/publish_data.py`.

## Isi

| Berkas | Baris | Ukuran |
| --- | ---: | ---: |
{tabel}

* `processed/trips_clean.parquet` — satu baris per perjalanan, hasil
  pembersihan: rentang jemput dipotong tepat 1–31 Januari 2026, kolom turunan
  `durasi_menit`, `jenis_hari`, `is_jam_padat`, `is_valid`. Baris di luar
  Januari dibuang; baris tidak wajar **ditandai** `is_valid = false`, tidak
  dibuang, supaya kualitas data tetap bisa dihitung.
* `aggregated/agg_*.parquet` — lapis agregat "seukuran grafik". Inilah yang
  dibaca dashboard; berkas 93 MB tidak pernah dibutuhkan untuk menampilkan
  grafik.
* `raw/taxi_zone_lookup.csv` — tabel referensi 263 zona sah NYC plus dua kode
  bukan-zona (264 `Unknown`, 265 `Outside of NYC`).

## Catatan penting

* **Median tidak bisa dijumlahkan.** Median dari median per hari bukan median
  suatu rentang tanggal. Untuk angka "seluruh Januari" pakai
  `aggregated/agg_median_global.parquet`, yang mediannya dihitung sekali jalan
  di atas baris mentah.
* **`fare_amount` dipakai sebagai metrik tarif utama**, bukan `total_amount`.
  Kolom `extra` melonjak jadi sekitar 2,25–2,41 USD persis pada jam 16–19
  karena aturan surcharge TLC, sehingga `total_amount` membuat hampir semua
  rute tampak "lebih mahal saat jam padat" karena aturan, bukan karena pasar.
* **`is_jam_padat` ditentukan dari data**, bukan dari jendela surcharge TLC:
  jam padat adalah jam yang kecepatan mediannya di bawah median hari itu, yaitu
  08:00–19:59 pada hari kerja dan 11:00–20:59 pada akhir pekan.

## Membaca langsung dengan DuckDB

```sql
INSTALL httpfs; LOAD httpfs;
SELECT * FROM read_parquet('hf://datasets/{repo}/{HF_PREFIKS_AGREGAT}/agg_rute.parquet') LIMIT 5;
```

Kunci ke satu revisi supaya angkanya tidak berubah di tengah jalan:

```sql
SELECT * FROM read_parquet('hf://datasets/{repo}@<revisi>/{HF_PREFIKS_AGREGAT}/agg_rute.parquet');
```
"""


def ambil_keadaan_jauh(api, repo: str) -> dict[str, tuple[str | None, str | None]]:
    """Peta path -> (sha256 LFS, oid blob git) untuk isi repo HuggingFace saat ini."""
    from huggingface_hub.utils import EntryNotFoundError, RepositoryNotFoundError

    try:
        pohon = api.list_repo_tree(
            repo_id=repo, repo_type="dataset", recursive=True, expand=True
        )
    except (RepositoryNotFoundError, EntryNotFoundError):
        return {}

    keadaan: dict[str, tuple[str | None, str | None]] = {}
    for entri in pohon:
        if getattr(entri, "tree_id", None) is not None:  # folder
            continue
        lfs = getattr(entri, "lfs", None)
        sha256 = getattr(lfs, "sha256", None) if lfs is not None else None
        keadaan[entri.path] = (sha256, getattr(entri, "blob_id", None))
    return keadaan


def sudah_sama(path_jauh: str, sidik_lokal: tuple[str, str],
               keadaan: dict[str, tuple[str | None, str | None]]) -> bool:
    """True bila berkas di HuggingFace isinya identik dengan berkas lokal."""
    if path_jauh not in keadaan:
        return False
    sha256_jauh, blob_jauh = keadaan[path_jauh]
    sha256_lokal, blob_lokal = sidik_lokal
    if sha256_jauh is not None:
        return sha256_jauh == sha256_lokal
    return blob_jauh == blob_lokal


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo", default=hf_repo() or HF_REPO_BAWAAN, metavar="PEMILIK/NAMA",
        help=f"dataset repo tujuan (bawaan: {HF_REPO_BAWAAN})")
    parser.add_argument(
        "--hanya", nargs="+", metavar="KELOMPOK",
        choices=["agregat", "baris", "zona", "kartu"],
        help="unggah hanya kelompok tertentu (tanpa ini: semuanya)")
    parser.add_argument(
        "--kering", action="store_true",
        help="tampilkan rencana saja, tidak mengunggah apa pun")
    parser.add_argument(
        "--paksa", action="store_true",
        help="unggah ulang walau isinya sudah sama di HuggingFace")
    parser.add_argument(
        "--buat-repo", action="store_true",
        help="buat dataset repo publik kalau belum ada")
    parser.add_argument(
        "--pesan", default=None, metavar="TEKS",
        help="pesan commit di HuggingFace")
    args = parser.parse_args()

    from huggingface_hub import CommitOperationAdd, HfApi
    from huggingface_hub.errors import HfHubHTTPError

    repo = args.repo
    kelompok = set(args.hanya) if args.hanya else {"agregat", "baris", "zona", "kartu"}

    semua = [b for b in daftar_berkas() if b.kelompok in kelompok]
    hilang = [b for b in semua if not b.lokal.exists()]
    if hilang:
        print("[galat] berkas berikut belum ada di disk:")
        for b in hilang:
            print(f"  {b.lokal.relative_to(ROOT)}")
        sys.exit(
            "Jalankan dulu dari root repo:\n"
            "    python scripts/download_data.py\n"
            "    python scripts/prepare_data.py\n"
            "    python scripts/aggregate_data.py"
        )

    api = HfApi()
    try:
        siapa = api.whoami()["name"]
    except Exception:
        sys.exit(
            "Belum ada token HuggingFace di mesin ini.\n"
            "Jalankan sekali:  python -c \"from huggingface_hub import login; login()\"\n"
            "atau isi variabel lingkungan HF_TOKEN di sesi terminal ini.\n"
            "JANGAN menulis token ke berkas mana pun di repo."
        )
    print(f"[hf] masuk sebagai {siapa}, tujuan dataset {repo}")

    if args.buat_repo and not args.kering:
        api.create_repo(repo_id=repo, repo_type="dataset", exist_ok=True)

    # Kartu dataset dibuat dari berkas yang ada di disk, bukan dari daftar yang
    # dipilih --hanya, supaya isinya tetap menggambarkan dataset seutuhnya.
    isi_kartu = buat_kartu(repo, daftar_berkas()).encode("utf-8")

    keadaan = ambil_keadaan_jauh(api, repo)
    if keadaan:
        print(f"[hf] isi sekarang: {len(keadaan)} berkas")
    else:
        print("[hf] repo masih kosong (atau belum ada)")

    operasi: list = []
    lewat: list[str] = []
    total_byte = 0

    for b in sorted(semua, key=lambda b: b.lokal.stat().st_size):
        sidik = (sha256_berkas(b.lokal), sha1_blob_git(b.lokal))
        if not args.paksa and sudah_sama(b.jauh, sidik, keadaan):
            lewat.append(b.jauh)
            continue
        operasi.append(
            CommitOperationAdd(path_in_repo=b.jauh, path_or_fileobj=str(b.lokal))
        )
        total_byte += b.lokal.stat().st_size

    if "kartu" in kelompok:
        sidik_kartu = ("", sha1_blob_bytes(isi_kartu))
        if args.paksa or not sudah_sama(KARTU, sidik_kartu, keadaan):
            operasi.append(
                CommitOperationAdd(path_in_repo=KARTU, path_or_fileobj=isi_kartu)
            )
            total_byte += len(isi_kartu)
        else:
            lewat.append(KARTU)

    for path_jauh in lewat:
        print(f"  [sama]  {path_jauh}")
    for op in operasi:
        ukuran = (
            Path(op.path_or_fileobj).stat().st_size
            if isinstance(op.path_or_fileobj, str)
            else len(op.path_or_fileobj)
        )
        print(f"  [unggah] {op.path_in_repo:<40} {ukuran:>12,} byte")

    if not operasi:
        print("[ok] tidak ada yang berubah, tidak ada commit baru.")
        try:
            print(f"     revisi sekarang: {api.repo_info(repo, repo_type='dataset').sha}")
        except HfHubHTTPError:
            pass
        return

    print(f"[rencana] {len(operasi)} berkas, {total_byte:,} byte")
    if args.kering:
        print("[kering] berhenti di sini, tidak ada yang diunggah.")
        return

    pesan = args.pesan or f"Unggah data olahan ({len(operasi)} berkas)"
    hasil = api.create_commit(
        repo_id=repo,
        repo_type="dataset",
        operations=operasi,
        commit_message=pesan,
    )
    revisi = hasil.oid
    print(f"[ok] commit {revisi}")
    print(f"     {hasil.commit_url}")
    print(f"     https://huggingface.co/datasets/{repo}")
    print()
    print("Kunci revisi ini di sesi lain (cmd.exe):")
    print(f"    set ABD_HF_DATA_REVISION={revisi}")
    print("Lalu kueri bisa membaca lewat hf:// dengan:")
    print("    set ABD_SUMBER_DATA=hf")


if __name__ == "__main__":
    main()
