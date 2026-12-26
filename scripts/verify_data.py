"""Verifikasi kontrak data lapis agregat (Peran A).

Angka kontrak data selama ini hanya tertulis di `data/README.md` dan
`docs/architecture.md`. Skrip ini memeriksanya langsung ke berkas Parquet,
supaya setiap kali `scripts/aggregate_data.py` dijalankan ulang kita tahu
apakah hasilnya masih cocok dengan yang didokumentasikan — dan supaya Peran B
dan C bisa yakin angka yang mereka pakai tidak diam-diam berubah.

Yang diperiksa:

1. Seluruh berkas agregat ada dan jumlah barisnya persis seperti kontrak.
2. Rekonsiliasi: `sum(n)` = 3.492.504 baris valid di tiap agregat, dan
   `sum(n_total)` = 3.724.882 serta `sum(n_valid)` = 3.492.504 di `agg_kualitas`.
3. Rentang tanggal tepat 1-31 Januari 2026, 31 hari tanpa bolong.
4. Aturan jam padat: hari kerja pukul 08-19, akhir pekan pukul 11-20.
5. Label `jenis_hari` cocok dengan hari ISO dari kolom `tanggal`.
6. Zona: tabel referensi TLC berisi 263 zona sah, dan semua zona yang dipakai
   agregat ada di dalamnya.
7. Kolom kunci tidak null dan `n` selalu positif.

Pemakaian (dari root repo):

    python scripts/verify_data.py
    python scripts/verify_data.py --diam     # hanya tampilkan yang gagal

Keluar dengan kode 1 kalau ada satu pun pemeriksaan gagal, jadi aman dipakai
di CI atau sebelum commit.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.data import (  # noqa: E402
    AGREGAT,
    TINGKAT_MEDIAN,
    ZONA_TIDAK_DIKENAL,
    path_agregat,
    path_zona,
)

# ---------------------------------------------------------------- kontrak ---

BARIS_VALID = 3_492_504
BARIS_TOTAL = 3_724_882

JUMLAH_BARIS = {
    "rute": 101_782,
    "rute_harian": 521_867,
    "jam": 744,
    "zona": 11_071,
    "kualitas": 31,
    "median_global": 103_357,
}

# Agregat yang hanya memuat baris valid, jadi sum(n) harus sama dengan
# BARIS_VALID. `kualitas` dikecualikan karena justru mencatat baris dibuang.
AGREGAT_VALID = ("rute", "rute_harian", "jam", "zona")

TANGGAL_AWAL = "2026-01-01"
TANGGAL_AKHIR = "2026-01-31"
JUMLAH_HARI = 31

JAM_PADAT = {
    "hari_kerja": tuple(range(8, 20)),
    "akhir_pekan": tuple(range(11, 21)),
}

ZONA_SAH = 263

# Kolom yang tidak boleh null di tiap agregat.
KOLOM_WAJIB = {
    "rute": ("pulocationid", "dolocationid", "jenis_hari", "is_jam_padat", "n"),
    "rute_harian": ("pulocationid", "dolocationid", "tanggal", "is_jam_padat", "n"),
    "jam": ("tanggal", "jam_pickup", "jenis_hari", "is_jam_padat", "n"),
    "zona": ("pulocationid", "jam_pickup", "jenis_hari", "n"),
    "kualitas": ("tanggal", "n_total", "n_valid"),
    "median_global": ("tingkat", "n"),
}


class Hasil:
    """Pengumpul hasil pemeriksaan sekaligus pencetaknya."""

    def __init__(self, diam: bool = False) -> None:
        self.diam = diam
        self.lolos = 0
        self.gagal: list[str] = []

    def cek(self, nama: str, benar: bool, rinci: str = "") -> bool:
        if benar:
            self.lolos += 1
            if not self.diam:
                print(f"  [ok]    {nama}" + (f" — {rinci}" if rinci else ""))
        else:
            self.gagal.append(nama)
            print(f"  [GAGAL] {nama}" + (f" — {rinci}" if rinci else ""))
        return benar

    def sama(self, nama: str, dapat: object, harap: object) -> bool:
        return self.cek(nama, dapat == harap, f"dapat {dapat!r}, seharusnya {harap!r}")


def _satu(con: duckdb.DuckDBPyConnection, sql: str, params: list[object]) -> object:
    baris = con.cursor().execute(sql, params).fetchone()
    return None if baris is None else baris[0]


# ------------------------------------------------------------ pemeriksaan ---


def cek_berkas_dan_jumlah(con: duckdb.DuckDBPyConnection, hasil: Hasil) -> None:
    print("\n1. Berkas agregat dan jumlah baris")
    for nama in sorted(AGREGAT):
        try:
            path = path_agregat(nama)
        except FileNotFoundError as exc:
            hasil.cek(f"agg_{nama} ada", False, str(exc).splitlines()[0])
            continue
        n = _satu(con, "SELECT count(*) FROM read_parquet(?)", [path])
        hasil.sama(f"agg_{nama} jumlah baris", n, JUMLAH_BARIS.get(nama))


def cek_rekonsiliasi(con: duckdb.DuckDBPyConnection, hasil: Hasil) -> None:
    print("\n2. Rekonsiliasi jumlah perjalanan")
    for nama in AGREGAT_VALID:
        n = _satu(con, "SELECT sum(n) FROM read_parquet(?)", [path_agregat(nama)])
        hasil.sama(f"agg_{nama} sum(n)", n, BARIS_VALID)

    path_kualitas = path_agregat("kualitas")
    hasil.sama(
        "agg_kualitas sum(n_total)",
        _satu(con, "SELECT sum(n_total) FROM read_parquet(?)", [path_kualitas]),
        BARIS_TOTAL,
    )
    hasil.sama(
        "agg_kualitas sum(n_valid)",
        _satu(con, "SELECT sum(n_valid) FROM read_parquet(?)", [path_kualitas]),
        BARIS_VALID,
    )
    hasil.cek(
        "agg_kualitas n_valid <= n_total tiap hari",
        _satu(
            con,
            "SELECT count(*) FROM read_parquet(?) WHERE n_valid > n_total",
            [path_kualitas],
        )
        == 0,
    )

    # Median global memakai GROUPING SETS: tiap tingkat harus meliput seluruh
    # baris valid, tidak boleh ada yang tercecer.
    path_median = path_agregat("median_global")
    for tingkat in TINGKAT_MEDIAN:
        n = _satu(
            con,
            "SELECT sum(n) FROM read_parquet(?) WHERE tingkat = ?",
            [path_median, tingkat],
        )
        hasil.sama(f"agg_median_global tingkat '{tingkat}' sum(n)", n, BARIS_VALID)

    hasil.cek(
        "agg_median_global tidak ada tingkat asing",
        _satu(
            con,
            "SELECT count(DISTINCT tingkat) FROM read_parquet(?) "
            f"WHERE tingkat NOT IN ({', '.join('?' * len(TINGKAT_MEDIAN))})",
            [path_median, *TINGKAT_MEDIAN],
        )
        == 0,
    )


def cek_rentang_tanggal(con: duckdb.DuckDBPyConnection, hasil: Hasil) -> None:
    print("\n3. Rentang tanggal")
    for nama in ("rute_harian", "jam", "kualitas"):
        path = path_agregat(nama)
        awal, akhir, hari = (
            con.cursor()
            .execute(
                "SELECT min(tanggal), max(tanggal), count(DISTINCT tanggal) "
                "FROM read_parquet(?)",
                [path],
            )
            .fetchone()
        )
        hasil.sama(f"agg_{nama} tanggal awal", str(awal), TANGGAL_AWAL)
        hasil.sama(f"agg_{nama} tanggal akhir", str(akhir), TANGGAL_AKHIR)
        hasil.sama(f"agg_{nama} jumlah hari", hari, JUMLAH_HARI)


def cek_jam_padat(con: duckdb.DuckDBPyConnection, hasil: Hasil) -> None:
    print("\n4. Aturan jam padat")
    # Hanya agg_jam yang memuat jam_pickup sekaligus is_jam_padat, jadi di
    # sanalah aturannya bisa diuji langsung.
    path_jam = path_agregat("jam")
    for jenis, jam_jam in JAM_PADAT.items():
        daftar = ", ".join("?" * len(jam_jam))
        salah = _satu(
            con,
            "SELECT count(*) FROM read_parquet(?) WHERE jenis_hari = ? "
            f"AND is_jam_padat <> (jam_pickup IN ({daftar}))",
            [path_jam, jenis, *jam_jam],
        )
        batas = f"{min(jam_jam):02d}-{max(jam_jam):02d}"
        hasil.cek(
            f"agg_jam {jenis} padat pukul {batas}",
            salah == 0,
            f"{salah} baris menyimpang",
        )

    for nama in ("rute", "jam", "zona"):
        asing = _satu(
            con,
            "SELECT count(*) FROM read_parquet(?) "
            "WHERE jenis_hari NOT IN ('hari_kerja', 'akhir_pekan')",
            [path_agregat(nama)],
        )
        hasil.cek(f"agg_{nama} jenis_hari hanya dua nilai", asing == 0)

    # Agregat lain tidak punya kolom jam, tapi pembagian padat/lengang-nya harus
    # menghasilkan jumlah perjalanan yang sama dengan agg_jam.
    acuan = dict(
        con.cursor()
        .execute(
            "SELECT is_jam_padat, sum(n) FROM read_parquet(?) GROUP BY 1",
            [path_jam],
        )
        .fetchall()
    )
    for nama in ("rute", "rute_harian"):
        banding = dict(
            con.cursor()
            .execute(
                "SELECT is_jam_padat, sum(n) FROM read_parquet(?) GROUP BY 1",
                [path_agregat(nama)],
            )
            .fetchall()
        )
        hasil.sama(f"agg_{nama} pembagian padat/lengang sama dengan agg_jam", banding, acuan)


def cek_jenis_hari(con: duckdb.DuckDBPyConnection, hasil: Hasil) -> None:
    print("\n5. Label jenis_hari cocok dengan hari ISO")
    # isodow(): 1 = Senin ... 7 = Minggu, sama dengan dt.weekday() Polars yang
    # dipakai scripts/prepare_data.py.
    salah = _satu(
        con,
        "SELECT count(*) FROM read_parquet(?) WHERE jenis_hari <> "
        "CASE WHEN isodow(tanggal) <= 5 THEN 'hari_kerja' ELSE 'akhir_pekan' END",
        [path_agregat("jam")],
    )
    hasil.cek("agg_jam jenis_hari sesuai tanggal", salah == 0, f"{salah} baris menyimpang")


def cek_zona(con: duckdb.DuckDBPyConnection, hasil: Hasil) -> None:
    print("\n6. Tabel referensi zona")
    try:
        csv = path_zona()
    except FileNotFoundError as exc:
        hasil.cek("taxi_zone_lookup.csv ada", False, str(exc).splitlines()[0])
        return

    tidak_dikenal = ", ".join("?" * len(ZONA_TIDAK_DIKENAL))
    sah = _satu(
        con,
        "SELECT count(*) FROM read_csv_auto(?) "
        f"WHERE LocationID NOT IN ({tidak_dikenal})",
        [csv, *ZONA_TIDAK_DIKENAL],
    )
    hasil.sama("jumlah zona sah di tabel TLC", sah, ZONA_SAH)

    ganda = _satu(
        con,
        "SELECT count(*) - count(DISTINCT LocationID) FROM read_csv_auto(?)",
        [csv],
    )
    hasil.cek("LocationID tidak ganda", ganda == 0)

    path_rute = path_agregat("rute")
    yatim = _satu(
        con,
        "SELECT count(*) FROM ("
        "  SELECT DISTINCT pulocationid AS z FROM read_parquet(?)"
        "  UNION SELECT DISTINCT dolocationid FROM read_parquet(?)"
        ") WHERE z NOT IN (SELECT LocationID FROM read_csv_auto(?))",
        [path_rute, path_rute, csv],
    )
    hasil.cek("semua zona agregat ada di tabel TLC", yatim == 0, f"{yatim} zona yatim")

    dipakai = _satu(
        con,
        "SELECT count(*) FROM ("
        "  SELECT DISTINCT pulocationid AS z FROM read_parquet(?)"
        "  UNION SELECT DISTINCT dolocationid FROM read_parquet(?)"
        ")",
        [path_rute, path_rute],
    )
    print(
        f"  [info]  zona terpakai di agg_rute: {dipakai} dari {ZONA_SAH} zona sah "
        "(sisanya memang tidak pernah muncul di Januari 2026)"
    )

    kotor = _satu(
        con,
        "SELECT count(*) FROM read_parquet(?) "
        f"WHERE pulocationid IN ({tidak_dikenal}) "
        f"OR dolocationid IN ({tidak_dikenal})",
        [path_rute, *ZONA_TIDAK_DIKENAL, *ZONA_TIDAK_DIKENAL],
    )
    hasil.cek("agg_rute bebas zona 264/265", kotor == 0)


def cek_kolom_wajib(con: duckdb.DuckDBPyConnection, hasil: Hasil) -> None:
    print("\n7. Kolom kunci tidak null dan n positif")
    for nama, kolom in KOLOM_WAJIB.items():
        path = path_agregat(nama)
        syarat = " OR ".join(f"{k} IS NULL" for k in kolom)
        null = _satu(con, f"SELECT count(*) FROM read_parquet(?) WHERE {syarat}", [path])
        hasil.cek(f"agg_{nama} tanpa null di kolom kunci", null == 0, f"{null} baris")

        kolom_n = "n_total" if nama == "kualitas" else "n"
        nol = _satu(
            con,
            f"SELECT count(*) FROM read_parquet(?) WHERE {kolom_n} <= 0",
            [path],
        )
        hasil.cek(f"agg_{nama} {kolom_n} selalu positif", nol == 0, f"{nol} baris")


# ------------------------------------------------------------------ utama ---


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--diam",
        action="store_true",
        help="hanya cetak pemeriksaan yang gagal",
    )
    args = parser.parse_args()

    hasil = Hasil(diam=args.diam)
    con = duckdb.connect()

    print("Verifikasi kontrak data — data/aggregated/")
    try:
        cek_berkas_dan_jumlah(con, hasil)
        if hasil.gagal:
            print("\nBerkas agregat belum lengkap atau jumlah barisnya beda.")
            print("Jalankan ulang: python scripts/aggregate_data.py")
        cek_rekonsiliasi(con, hasil)
        cek_rentang_tanggal(con, hasil)
        cek_jam_padat(con, hasil)
        cek_jenis_hari(con, hasil)
        cek_zona(con, hasil)
        cek_kolom_wajib(con, hasil)
    except FileNotFoundError as exc:
        print(f"\n[GAGAL] {exc}")
        return 1

    print(f"\nRingkasan: {hasil.lolos} lolos, {len(hasil.gagal)} gagal")
    if hasil.gagal:
        for nama in hasil.gagal:
            print(f"  - {nama}")
        return 1
    print("Kontrak data cocok dengan dokumentasi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
