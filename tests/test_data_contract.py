"""Test kontrak data lapis agregat (peran Data Backend).

Yang diuji di sini adalah **janji** yang dipegang `src/queries.py`, `app.py`,
dan `src/anomali.py` tentang isi `data/aggregated/*.parquet`: jumlah baris,
angka rekonsiliasi, rentang tanggal, aturan jam padat, dan rentang kode zona.
Kalau salah satu berubah tanpa sengaja — misalnya karena `prepare_data.py`
atau `aggregate_data.py` disunting — test di sini yang gagal lebih dulu,
sebelum dashboard menampilkan angka yang salah.

Angka acuan di `KONTRAK` berasal dari `data/README.md` dan sudah diverifikasi
ulang lewat `scripts/verify_data.py`. Mengubah angka di sini berarti kontrak
datanya memang sengaja diubah, dan `data/README.md` harus ikut diperbarui.

Menjalankan:

    python -m pytest tests/ -v

Berkas agregat tidak ikut diunduh oleh siapa pun yang baru mengklon repo kalau
lapis agregat belum dibangun, jadi tiap test **di-skip dengan alasan jelas**
bila berkasnya tidak ada, bukan gagal. Bangun dulu dengan:

    python scripts/download_data.py
    python scripts/prepare_data.py
    python scripts/aggregate_data.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

duckdb = pytest.importorskip("duckdb", reason="duckdb belum terpasang")

from src.data import AGREGAT, path_agregat  # noqa: E402

# ---------------------------------------------------------------------------
# Angka kontrak. Satu sumber kebenaran untuk seluruh berkas ini.
# ---------------------------------------------------------------------------

#: Jumlah perjalanan yang lolos aturan validasi. Setiap agregat yang memuat
#: hanya baris valid harus menjumlahkan `n` tepat ke angka ini.
N_VALID = 3_492_504

#: Jumlah seluruh baris mentah Januari 2026 setelah baris di luar Januari
#: dibuang. Baris tidak valid ditandai, bukan dibuang, jadi angka ini lebih
#: besar daripada N_VALID.
N_TOTAL = 3_724_882

#: Jumlah baris tiap berkas agregat.
JUMLAH_BARIS = {
    "rute": 101_782,
    "rute_harian": 521_867,
    "jam": 744,
    "zona": 11_071,
    "kualitas": 31,
    "median_global": 103_357,
}

#: Agregat yang memuat kolom `n` berisi cacah perjalanan valid.
AGREGAT_VALID = ("rute", "rute_harian", "jam", "zona")

#: Lima tingkat GROUPING SETS di agregat median global.
TINGKAT_MEDIAN_GLOBAL = (
    "global",
    "global_jenis_hari",
    "global_jenis_hari_padat",
    "rute",
    "rute_jenis_hari",
)

#: Rentang tanggal data. Baris di luar rentang ini dibuang oleh prepare_data.
TANGGAL_AWAL = date(2026, 1, 1)
TANGGAL_AKHIR = date(2026, 1, 31)
JUMLAH_HARI = 31

#: Aturan jam padat, hasil keputusan tim 5 Desember: jam padat adalah jam yang
#: kecepatan mediannya di bawah median hari itu, bukan jendela surcharge TLC.
JAM_PADAT_HARI_KERJA = tuple(range(8, 20))    # 08:00-19:59
JAM_PADAT_AKHIR_PEKAN = tuple(range(11, 21))  # 11:00-20:59

#: Pembagian perjalanan valid antara jam padat dan jam lengang. Harus sama
#: persis di semua agregat yang punya kolom `is_jam_padat`.
PEMBAGIAN_PADAT = {False: 1_284_914, True: 2_207_590}

#: Kode zona TLC. 1-263 zona sah, 264 "Unknown" dan 265 "Outside of NYC"
#: ditandai tidak valid sehingga tidak boleh muncul di agregat mana pun.
ZONA_SAH_MIN = 1
ZONA_SAH_MAKS = 263
ZONA_TIDAK_DIKENAL = (264, 265)

#: Zona sah yang benar-benar muncul di data Januari 2026. Tiga zona sah tidak
#: pernah terpakai sebulan itu, jadi 260, bukan 263.
ZONA_TERPAKAI = 260


# ---------------------------------------------------------------------------
# Perkakas bersama
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def con():
    """Satu koneksi DuckDB dalam memori untuk seluruh berkas test ini."""
    koneksi = duckdb.connect()
    yield koneksi
    koneksi.close()


def agregat(nama: str) -> str:
    """Path berkas agregat, atau skip dengan alasan jelas bila belum dibangun."""
    try:
        return path_agregat(nama)
    except FileNotFoundError:
        pytest.skip(
            f"berkas agregat '{nama}' belum ada di disk; jalankan "
            "python scripts/aggregate_data.py dari root repo"
        )
    except KeyError as galat:  # pragma: no cover - hanya kalau AGREGAT diubah
        pytest.fail(f"nama agregat '{nama}' hilang dari src.data.AGREGAT: {galat}")


def satu(con, sql: str, params: list[object]) -> object:
    """Jalankan kueri berparameter dan kembalikan satu nilai pertama."""
    return con.cursor().execute(sql, params).fetchone()[0]


# ---------------------------------------------------------------------------
# 1. Kelengkapan dan ukuran
# ---------------------------------------------------------------------------


def test_daftar_agregat_lengkap():
    """`src.data.AGREGAT` harus memuat tepat keenam agregat yang dijanjikan."""
    assert set(AGREGAT) == set(JUMLAH_BARIS), (
        "daftar agregat di src/data.py tidak lagi cocok dengan kontrak data; "
        f"di src/data.py: {sorted(AGREGAT)}, di kontrak: {sorted(JUMLAH_BARIS)}"
    )


@pytest.mark.parametrize("nama", sorted(JUMLAH_BARIS))
def test_jumlah_baris_agregat(con, nama):
    """Tiap agregat harus punya jumlah baris persis seperti di data/README.md."""
    jumlah = satu(con, "SELECT count(*) FROM read_parquet(?)", [agregat(nama)])
    assert jumlah == JUMLAH_BARIS[nama], (
        f"agregat '{nama}' punya {jumlah:,} baris, seharusnya "
        f"{JUMLAH_BARIS[nama]:,}"
    )


# ---------------------------------------------------------------------------
# 2. Rekonsiliasi jumlah perjalanan
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nama", AGREGAT_VALID)
def test_rekonsiliasi_perjalanan_valid(con, nama):
    """sum(n) tiap agregat valid harus tepat 3.492.504.

    Ini pengaman terpenting: kalau satu agregat memotong atau menggandakan
    baris, angkanya langsung meleset di sini walaupun jumlah barisnya tetap.
    """
    total = satu(con, "SELECT sum(n) FROM read_parquet(?)", [agregat(nama)])
    assert total == N_VALID, (
        f"sum(n) agregat '{nama}' = {total:,}, seharusnya {N_VALID:,}"
    )


@pytest.mark.parametrize("tingkat", TINGKAT_MEDIAN_GLOBAL)
def test_rekonsiliasi_median_global_tiap_tingkat(con, tingkat):
    """Tiap tingkat GROUPING SETS harus menjumlahkan perjalanan yang sama."""
    total = satu(
        con,
        "SELECT sum(n) FROM read_parquet(?) WHERE tingkat = ?",
        [agregat("median_global"), tingkat],
    )
    assert total == N_VALID, (
        f"tingkat '{tingkat}' menjumlahkan {total:,} perjalanan, "
        f"seharusnya {N_VALID:,}"
    )


def test_rekonsiliasi_total_baris_mentah(con):
    """sum(n_total) = 3.724.882 dan n_valid tidak pernah melebihi n_total."""
    path = agregat("kualitas")
    total, valid = con.cursor().execute(
        "SELECT sum(n_total), sum(n_valid) FROM read_parquet(?)", [path]
    ).fetchone()
    assert total == N_TOTAL, f"sum(n_total) = {total:,}, seharusnya {N_TOTAL:,}"
    assert valid == N_VALID, f"sum(n_valid) = {valid:,}, seharusnya {N_VALID:,}"

    pelanggar = satu(
        con,
        "SELECT count(*) FROM read_parquet(?) WHERE n_valid > n_total",
        [path],
    )
    assert pelanggar == 0, (
        f"{pelanggar} hari punya n_valid lebih besar daripada n_total"
    )


def test_komponen_tidak_valid_tidak_melebihi_total(con):
    """Cacah tiap jenis pelanggaran tidak boleh melebihi jumlah baris harinya.

    Satu baris bisa melanggar beberapa aturan sekaligus, jadi jumlah komponen
    boleh lebih besar daripada (n_total - n_valid); yang tidak boleh adalah
    satu komponen saja melebihi n_total.
    """
    kolom = (
        "n_durasi_nol",
        "n_durasi_panjang",
        "n_jarak_nol",
        "n_jarak_jauh",
        "n_uang_tidak_wajar",
        "n_zona_tidak_dikenal",
    )
    path = agregat("kualitas")
    for nama in kolom:
        pelanggar = satu(
            con,
            f"SELECT count(*) FROM read_parquet(?) WHERE {nama} > n_total",
            [path],
        )
        assert pelanggar == 0, f"kolom {nama} melebihi n_total di {pelanggar} hari"


# ---------------------------------------------------------------------------
# 3. Rentang tanggal
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nama", ["rute_harian", "jam", "kualitas"])
def test_rentang_tanggal_januari_2026(con, nama):
    """Semua agregat bertanggal harus mencakup 1-31 Januari 2026, tanpa bolong."""
    awal, akhir, hari = con.cursor().execute(
        "SELECT min(tanggal), max(tanggal), count(DISTINCT tanggal) "
        "FROM read_parquet(?)",
        [agregat(nama)],
    ).fetchone()
    assert awal == TANGGAL_AWAL, f"agregat '{nama}' mulai {awal}, bukan {TANGGAL_AWAL}"
    assert akhir == TANGGAL_AKHIR, (
        f"agregat '{nama}' berakhir {akhir}, bukan {TANGGAL_AKHIR}"
    )
    assert hari == JUMLAH_HARI, (
        f"agregat '{nama}' hanya punya {hari} tanggal berbeda, bukan {JUMLAH_HARI}"
    )


# ---------------------------------------------------------------------------
# 4. Aturan jam padat
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "jenis_hari,jam_diharapkan",
    [
        ("hari_kerja", JAM_PADAT_HARI_KERJA),
        ("akhir_pekan", JAM_PADAT_AKHIR_PEKAN),
    ],
)
def test_aturan_jam_padat(con, jenis_hari, jam_diharapkan):
    """`is_jam_padat` harus persis mengikuti jendela yang diputuskan tim.

    Hari kerja 08:00-19:59, akhir pekan 11:00-20:59. Hanya `agg_jam` yang
    punya `jam_pickup` dan `jenis_hari` sekaligus, jadi aturannya hanya bisa
    diuji langsung di sini.
    """
    path = agregat("jam")
    jam_padat = [
        baris[0]
        for baris in con.cursor().execute(
            "SELECT DISTINCT jam_pickup FROM read_parquet(?) "
            "WHERE jenis_hari = ? AND is_jam_padat ORDER BY jam_pickup",
            [path, jenis_hari],
        ).fetchall()
    ]
    assert tuple(jam_padat) == jam_diharapkan, (
        f"jam padat {jenis_hari} = {jam_padat}, seharusnya {list(jam_diharapkan)}"
    )

    bocor = satu(
        con,
        "SELECT count(*) FROM read_parquet(?) "
        "WHERE jenis_hari = ? AND NOT is_jam_padat "
        "AND jam_pickup IN (SELECT DISTINCT jam_pickup FROM read_parquet(?) "
        "WHERE jenis_hari = ? AND is_jam_padat)",
        [path, jenis_hari, path, jenis_hari],
    )
    assert bocor == 0, (
        f"{bocor} baris {jenis_hari} menandai jam yang sama sebagai padat "
        "sekaligus lengang"
    )


def test_jenis_hari_cocok_dengan_hari_kalender(con):
    """`jenis_hari` harus mengikuti ISO: 1-5 hari kerja, 6-7 akhir pekan."""
    salah = satu(
        con,
        "SELECT count(*) FROM read_parquet(?) WHERE jenis_hari <> "
        "CASE WHEN isodow(tanggal) >= 6 THEN 'akhir_pekan' ELSE 'hari_kerja' END",
        [agregat("jam")],
    )
    assert salah == 0, f"{salah} baris punya jenis_hari yang tidak cocok tanggalnya"


@pytest.mark.parametrize("nama", ["rute", "rute_harian", "jam"])
def test_pembagian_padat_konsisten_antar_agregat(con, nama):
    """Pembagian perjalanan padat/lengang harus sama persis di semua agregat."""
    hasil = dict(
        con.cursor().execute(
            "SELECT is_jam_padat, sum(n) FROM read_parquet(?) GROUP BY 1",
            [agregat(nama)],
        ).fetchall()
    )
    assert hasil == PEMBAGIAN_PADAT, (
        f"pembagian padat agregat '{nama}' = {hasil}, "
        f"seharusnya {PEMBAGIAN_PADAT}"
    )


# ---------------------------------------------------------------------------
# 5. Zona
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nama,kolom",
    [
        ("rute", "pulocationid"),
        ("rute", "dolocationid"),
        ("rute_harian", "pulocationid"),
        ("rute_harian", "dolocationid"),
        ("zona", "pulocationid"),
    ],
)
def test_kode_zona_dalam_rentang_sah(con, nama, kolom):
    """Kode zona harus 1-263; 264 dan 265 bukan zona dan sudah dibuang."""
    luar = satu(
        con,
        f"SELECT count(*) FROM read_parquet(?) "
        f"WHERE {kolom} < ? OR {kolom} > ?",
        [agregat(nama), ZONA_SAH_MIN, ZONA_SAH_MAKS],
    )
    assert luar == 0, (
        f"{luar} baris agregat '{nama}' punya {kolom} di luar "
        f"{ZONA_SAH_MIN}-{ZONA_SAH_MAKS} (termasuk kode {ZONA_TIDAK_DIKENAL})"
    )


def test_jumlah_zona_terpakai(con):
    """Januari 2026 memakai 260 dari 263 zona sah, tidak lebih.

    Angka 260 ini yang membuat `query_daftar_zona` mengembalikan 260 pilihan
    kalau daftarnya diambil dari agregat rute, bukan dari tabel zona TLC.
    """
    path = agregat("rute")
    jumlah = satu(
        con,
        "SELECT count(DISTINCT zona) FROM ("
        "  SELECT pulocationid AS zona FROM read_parquet(?)"
        "  UNION SELECT dolocationid FROM read_parquet(?))",
        [path, path],
    )
    assert jumlah == ZONA_TERPAKAI, (
        f"agregat rute memuat {jumlah} zona berbeda, seharusnya {ZONA_TERPAKAI}"
    )


def test_nama_zona_konsisten_antar_agregat(con):
    """Satu kode zona harus selalu memetakan ke nama dan borough yang sama."""
    bentrok = satu(
        con,
        "SELECT count(*) FROM ("
        "  SELECT pulocationid FROM read_parquet(?)"
        "  GROUP BY pulocationid"
        "  HAVING count(DISTINCT pu_zone) > 1 OR count(DISTINCT pu_borough) > 1)",
        [agregat("rute")],
    )
    assert bentrok == 0, f"{bentrok} kode zona punya lebih dari satu nama/borough"


def test_tabel_zona_tlc_lengkap(con):
    """Tabel referensi zona TLC harus memuat 265 kode unik, kalau ikut repo.

    Berkas ini baru ikut ter-commit sejak branch zona; di-skip bila belum ada
    supaya test tetap hijau di riwayat yang lebih lama.
    """
    import src.data as data_modul

    path_zona = getattr(data_modul, "path_zona", None)
    if path_zona is None:
        pytest.skip("src.data.path_zona belum ada di revisi ini")
    try:
        path = path_zona()
    except FileNotFoundError:
        pytest.skip(
            "data/raw/taxi_zone_lookup.csv belum ada; jalankan "
            "python scripts/download_data.py"
        )

    jumlah, unik = con.cursor().execute(
        "SELECT count(*), count(DISTINCT LocationID) FROM read_csv_auto(?)", [path]
    ).fetchone()
    assert jumlah == 265, f"tabel zona punya {jumlah} baris, seharusnya 265"
    assert unik == 265, f"tabel zona punya {unik} LocationID unik, seharusnya 265"


# ---------------------------------------------------------------------------
# 6. Null dan nilai mustahil
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nama,kolom",
    [
        ("rute", ["pulocationid", "dolocationid", "jenis_hari", "n", "med_durasi"]),
        ("rute_harian", ["pulocationid", "dolocationid", "tanggal", "n"]),
        ("jam", ["tanggal", "jam_pickup", "jenis_hari", "n"]),
        ("zona", ["pulocationid", "jam_pickup", "n"]),
        ("kualitas", ["tanggal", "n_total", "n_valid"]),
    ],
)
def test_kolom_wajib_tidak_null(con, nama, kolom):
    """Kolom kunci dan cacah tidak boleh null di agregat mana pun."""
    path = agregat(nama)
    for satu_kolom in kolom:
        kosong = satu(
            con,
            f"SELECT count(*) FROM read_parquet(?) WHERE {satu_kolom} IS NULL",
            [path],
        )
        assert kosong == 0, f"{kosong} baris agregat '{nama}' punya {satu_kolom} null"


@pytest.mark.parametrize("nama", AGREGAT_VALID)
def test_cacah_selalu_positif(con, nama):
    """Tidak boleh ada kelompok dengan n nol atau negatif."""
    tidak_wajar = satu(
        con, "SELECT count(*) FROM read_parquet(?) WHERE n <= 0", [agregat(nama)]
    )
    assert tidak_wajar == 0, (
        f"{tidak_wajar} baris agregat '{nama}' punya n <= 0"
    )


def test_median_durasi_dan_tarif_masuk_akal(con):
    """Median durasi harus 0-180 menit dan median tarif positif.

    Ini batas yang dijanjikan aturan validasi di `prepare_data.py`: perjalanan
    lebih dari 180 menit atau bertarif tidak positif ditandai tidak valid,
    jadi mediannya tidak mungkin keluar dari rentang ini.
    """
    luar = satu(
        con,
        "SELECT count(*) FROM read_parquet(?) "
        "WHERE med_durasi <= 0 OR med_durasi > 180 OR med_fare <= 0",
        [agregat("rute")],
    )
    assert luar == 0, f"{luar} rute punya median durasi atau tarif di luar batas"
