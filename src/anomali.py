"""Deteksi anomali rute-hari pada data taksi NYC Januari 2026.

Modul ini adalah bagian **analitik lanjutan** dari peran Data Backend. Yang
dideteksi bukan satu perjalanan ganjil, melainkan *rute-hari yang berperilaku
menyimpang*: kombinasi (zona jemput, zona antar, tanggal, jam padat/lengang)
yang median durasi atau median tarifnya jauh berbeda dari kebiasaan rute itu
sendiri. Kejadian nyata yang bentuknya seperti ini: jalan ditutup, kemacetan
tidak biasa, cuaca buruk, atau tarif yang salah tercatat.

Ringkasan metodologi
--------------------

1. **Sumber data: lapis agregat, bukan berkas 93 MB.** Seluruh fitur dihitung
   dari `data/aggregated/agg_rute_harian.parquet` (±4 MB, 521.867 baris) lewat
   satu kueri DuckDB berparameter. Berkas baris mentah
   `data/processed/trips_clean.parquet` tidak pernah dibuka. Penyaringan,
   penghitungan nilai acuan per rute, dan penurunan fitur semuanya dikerjakan
   di dalam mesin SQL; yang masuk ke memori Python hanya matriks `float32`
   beberapa puluh ribu baris kali delapan kolom — lihat
   `ringkas_pemakaian_memori`, yang mencetak angkanya apa adanya.

2. **Pembagian data menurut waktu, tiga bagian, bukan acak.** Pembagian acak
   akan bocor, karena nilai acuan per rute dihitung dari hari-hari di
   sekitarnya.

   =============  ==============  ==================================================
   Bagian         Tanggal         Dipakai untuk
   =============  ==============  ==================================================
   ``latih``      1–14 Januari    Nilai acuan per rute (median & MAD) **dan**
                                  pelatihan model.
   ``validasi``   15–21 Januari   Hanya memilih hiperparameter (`max_samples`).
   ``uji``        22–31 Januari   Satu-satunya sumber angka yang dilaporkan.
                                  Tidak pernah dilihat saat memilih model.
   =============  ==============  ==================================================

   Nilai acuan dihitung **hanya** dari periode latih lalu dipakai apa adanya
   untuk menilai dua periode berikutnya, jadi tidak ada informasi masa depan
   yang bocor ke penilaian.

3. **Model: Isolation Forest** (scikit-learn) di atas `RobustScaler`, dilatih
   tanpa label pada fitur periode latih. `max_samples` dipilih lewat periode
   validasi, bukan lewat periode uji. Sebagai pembanding dipakai aturan
   sederhana z-skor robust (median/MAD) yang sama sekali tidak dilatih —
   supaya terlihat apakah model benar-benar menambah nilai dibanding ambang
   biasa.

4. **Evaluasi.** Data ini **tidak punya label anomali sungguhan**, jadi F1 atau
   AUC tidak bisa dihitung langsung. Dua cara jujur yang dipakai:

   * `evaluasi_injeksi_sintetis` — sebagian baris periode uji sengaja dirusak
     dengan gangguan terukur (durasi atau tarif dikali faktor tertentu), lalu
     diukur seberapa baik model menemukan kembali baris yang dirusak itu:
     precision, recall, F1, ROC-AUC, dan average precision.
   * `evaluasi_stabilitas` — model dilatih dua kali pada dua jendela waktu yang
     berbeda, lalu kemiripan daftar temuannya diukur dengan indeks Jaccard dan
     korelasi peringkat. Ini menguji apakah temuan bisa diulang.

Keterbatasan (baca dulu sebelum mengutip angkanya)
--------------------------------------------------

* **Tidak ada label anomali sungguhan.** Tidak ada daftar resmi "hari rute X
  memang bermasalah". Semua angka evaluasi mengukur kemampuan menemukan
  gangguan **buatan** yang kami suntikkan sendiri, dengan bentuk gangguan yang
  kami tentukan sendiri. Angka itu **bukan** akurasi mendeteksi kejadian nyata
  dan tidak boleh dilaporkan seolah-olah begitu.
* **Precision yang dilaporkan adalah batas bawah.** Baris uji yang tidak kami
  rusak diperlakukan sebagai "normal", padahal sebagian darinya bisa jadi
  memang anomali nyata. Setiap temuan model pada baris itu dihitung salah,
  jadi precision sebenarnya kemungkinan lebih tinggi.
* **Tolok ukur sintetis menguntungkan pembanding z-skor.** Gangguan yang kami
  suntikkan adalah pergeseran pada besaran yang persis diukur oleh z-skor
  robust. Jadi kalau pembanding itu menang di satu skenario, itu lebih banyak
  bercerita soal bentuk gangguannya daripada soal mutu modelnya.
* **Gangguan sintetis lebih kentara daripada kenyataan.** Anomali nyata bisa
  jauh lebih halus, bertahap, atau mengenai banyak rute sekaligus sehingga
  justru terlihat seperti pola normal.
* **Median agregat, bukan perjalanan per perjalanan.** Satu perjalanan ganjil
  tidak akan terlihat. Itu pilihan sadar demi hemat memori, tapi artinya modul
  ini buta terhadap anomali tingkat perjalanan.
* **Januari 2026 saja.** Pola musiman dan hari libur tidak bisa dipisahkan dari
  anomali. 1 Januari adalah hari libur dan wajar kalau tampak menyimpang.
* **Rute yang jarang dilewati dibuang.** Syarat `n >= 10` perjalanan per
  rute-hari dan `>= 8` hari latih per rute menyisakan sekitar 2.400 dari
  39.427 rute. Anomali di rute sepi tidak akan pernah terdeteksi di sini.

Pemakaian
---------

    python src/anomali.py              # laporan evaluasi lengkap
    python src/anomali.py --ringkas    # hanya tabel metrik

Dari kode lain:

    from src.anomali import deteksi_anomali_rute_hari
    temuan = deteksi_anomali_rute_hari()   # polars.DataFrame temuan teratas
"""

from __future__ import annotations

import argparse
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import numpy as np
import polars as pl
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    average_precision_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import RobustScaler

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data import path_agregat  # noqa: E402

# ---------------------------------------------------------------------------
# Tetapan. Ubah lewat argumen fungsi / CLI, bukan dengan menyunting nilai ini.
# ---------------------------------------------------------------------------

#: Hari pertama periode validasi. Periode latih = 1 Januari s.d. tanggal ini.
BATAS_VALIDASI = "2026-01-15"

#: Hari pertama periode uji. Periode validasi = BATAS_VALIDASI s.d. tanggal ini.
BATAS_UJI = "2026-01-22"

#: Jumlah perjalanan minimal dalam satu rute-hari supaya mediannya dipercaya.
MIN_TRIP = 10

#: Jumlah hari latih minimal per rute supaya nilai acuannya dipercaya.
MIN_HARI_LATIH = 8

#: Perkiraan proporsi anomali yang diberikan ke Isolation Forest. Dipakai juga
#: sebagai ambang pembanding z-skor supaya kedua metode menandai sebanyak yang
#: sama dan precision-nya bisa dibandingkan dengan adil.
KONTAMINASI = 0.05

#: Proporsi baris yang dirusak saat injeksi sintetis.
PROPORSI_INJEKSI = 0.05

#: Benih acak tetap supaya hasil bisa diulang.
SEED = 42

#: Calon nilai `max_samples` yang dipilih lewat periode validasi.
GRID_MAX_SAMPLES: tuple[int, ...] = (256, 1024, 4096, 16384)

#: Benih yang dipakai saat memilih hiperparameter. Rata-rata beberapa benih dan
#: ketiga skenario dipakai supaya pilihan tidak ditentukan satu undian acak.
SEED_PEMILIHAN: tuple[int, ...] = (42, 43, 44, 45, 46)

#: Sebuah hari disebut "kejadian menyeluruh" bila median rasio durasi seluruh
#: rute pada hari itu melewati ambang ini. Ambang ditetapkan di muka, bukan
#: dicari-cari dari hasil: 1,25 berarti separuh rute hari itu 25% lebih lambat
#: daripada kebiasaan rutenya sendiri, yang sudah bukan ragam harian biasa.
AMBANG_HARI_MENYELURUH = 1.25

#: Nama kolom matriks fitur, urut sesuai kolomnya.
NAMA_FITUR: tuple[str, ...] = (
    "z_durasi",
    "z_fare",
    "log_rasio_durasi",
    "log_rasio_fare",
    "log_rasio_tarif_per_menit",
)

BAGIAN = ("latih", "validasi", "uji")


@dataclass
class Fitur:
    """Matriks fitur satu periode beserta keterangan barisnya.

    Attributes:
        X: matriks `float32` berukuran (jumlah baris, len(NAMA_FITUR)).
        meta: kolom pengenal tiap baris (rute, tanggal, nilai terukur, acuan).
    """

    X: np.ndarray
    meta: pl.DataFrame

    def __len__(self) -> int:
        return int(self.X.shape[0])


@dataclass
class HasilEvaluasi:
    """Metrik satu skenario evaluasi."""

    skenario: str
    metode: str
    subset: str
    n_baris: int
    n_anomali_disuntik: int
    precision: float
    recall: float
    f1: float
    roc_auc: float
    average_precision: float

    def baris_tabel(self) -> str:
        return (
            f"{self.skenario:<10} {self.metode:<18} {self.subset:<22} "
            f"{self.n_baris:>7} "
            f"{self.n_anomali_disuntik:>7} {self.precision:>9.3f} "
            f"{self.recall:>8.3f} {self.f1:>7.3f} {self.roc_auc:>8.3f} "
            f"{self.average_precision:>8.3f}"
        )


@dataclass
class LaporanAnomali:
    """Semua keluaran satu kali jalan."""

    jumlah_baris: dict[str, int] = field(default_factory=dict)
    jumlah_hari: dict[str, int] = field(default_factory=dict)
    n_rute_dipakai: int = 0
    max_samples_terpilih: int = 0
    pemilihan: list[tuple[int, float, float]] = field(default_factory=list)
    rasio_harian: pl.DataFrame | None = None
    hari_kejadian: list[object] = field(default_factory=list)
    evaluasi: list[HasilEvaluasi] = field(default_factory=list)
    stabilitas: dict[str, float] = field(default_factory=dict)
    temuan: pl.DataFrame | None = None
    memori: dict[str, float] = field(default_factory=dict)
    batas: tuple[str, str] = (BATAS_VALIDASI, BATAS_UJI)


# ---------------------------------------------------------------------------
# 1. Pengambilan fitur — seluruhnya di DuckDB
# ---------------------------------------------------------------------------

#: Satu kueri berparameter; tidak ada f-string di dalam SQL. Nilai acuan per
#: rute dihitung HANYA dari baris periode latih (klausa `WHERE bagian = 'latih'`
#: di CTE `pusat` dan `sebar`), lalu di-join ke seluruh baris supaya periode
#: validasi dan uji dinilai dengan acuan yang sama.
_SQL_FITUR = """
WITH dasar AS (
    SELECT
        pulocationid,
        dolocationid,
        tanggal,
        is_jam_padat,
        n,
        med_durasi,
        med_fare,
        CASE
            WHEN tanggal <  CAST(? AS DATE) THEN 'latih'
            WHEN tanggal <  CAST(? AS DATE) THEN 'validasi'
            ELSE 'uji'
        END AS bagian
    FROM read_parquet(?)
    WHERE n >= ?
      AND med_durasi > 0
      AND med_fare   > 0
),
pusat AS (
    SELECT
        pulocationid,
        dolocationid,
        is_jam_padat,
        count(*)           AS hari_latih,
        median(med_durasi) AS b_durasi,
        median(med_fare)   AS b_fare
    FROM dasar
    WHERE bagian = 'latih'
    GROUP BY 1, 2, 3
    HAVING count(*) >= ?
       AND median(med_durasi) > 0
       AND median(med_fare)   > 0
),
sebar AS (
    SELECT
        d.pulocationid,
        d.dolocationid,
        d.is_jam_padat,
        median(abs(d.med_durasi - p.b_durasi)) AS mad_durasi,
        median(abs(d.med_fare   - p.b_fare))   AS mad_fare
    FROM dasar AS d
    JOIN pusat AS p USING (pulocationid, dolocationid, is_jam_padat)
    WHERE d.bagian = 'latih'
    GROUP BY 1, 2, 3
)
SELECT
    d.bagian,
    d.pulocationid,
    d.dolocationid,
    d.tanggal,
    d.is_jam_padat,
    d.n,
    d.med_durasi,
    d.med_fare,
    p.b_durasi,
    p.b_fare,
    -- Peredam 0,5 menit / 0,5 USD menahan pembagian dengan MAD nol pada rute
    -- yang sangat seragam; tanpa peredam, satu rute datar bisa mendominasi.
    s.mad_durasi + 0.5 AS sebar_durasi,
    s.mad_fare   + 0.5 AS sebar_fare
FROM dasar AS d
JOIN pusat AS p USING (pulocationid, dolocationid, is_jam_padat)
JOIN sebar AS s USING (pulocationid, dolocationid, is_jam_padat)
ORDER BY d.tanggal, d.pulocationid, d.dolocationid, d.is_jam_padat
"""

_KOLOM_META = (
    "pulocationid",
    "dolocationid",
    "tanggal",
    "is_jam_padat",
    "n",
    "med_durasi",
    "med_fare",
    "b_durasi",
    "b_fare",
    "sebar_durasi",
    "sebar_fare",
)


def buka_koneksi() -> duckdb.DuckDBPyConnection:
    """Koneksi DuckDB dalam memori; tidak ada basis data persisten."""
    return duckdb.connect()


def _hasil_ke_polars(hasil: object) -> pl.DataFrame:
    """Ubah hasil kueri DuckDB ke Polars, apa pun versi duckdb-nya.

    DuckDB 1.x punya `.pl()`, DuckDB 2.x menggantinya dengan
    `.to_arrow_table()`. `fetchall()` ada di semua versi dan dipakai sebagai
    jaring terakhir.
    """
    for nama in ("pl", "to_arrow_table", "arrow"):
        metode = getattr(hasil, nama, None)
        if metode is None:
            continue
        with warnings.catch_warnings():
            # DuckDB 2.x memperingatkan bahwa keluaran Arrow dari hasil DB-API
            # menyalin baris sekali lagi. Di sini salinannya memang disengaja
            # dan ukurannya kecil, jadi peringatan itu tidak perlu muncul.
            warnings.simplefilter("ignore", UserWarning)
            keluaran = metode()
        if isinstance(keluaran, pl.DataFrame):
            return keluaran
        return pl.from_arrow(keluaran)
    return pl.DataFrame(
        hasil.fetchall(),  # type: ignore[attr-defined]
        schema=[kolom[0] for kolom in hasil.description],  # type: ignore[attr-defined]
        orient="row",
    )


def ambil_tabel_fitur(
    con: duckdb.DuckDBPyConnection | None = None,
    *,
    batas_validasi: str = BATAS_VALIDASI,
    batas_uji: str = BATAS_UJI,
    min_trip: int = MIN_TRIP,
    min_hari_latih: int = MIN_HARI_LATIH,
) -> pl.DataFrame:
    """Jalankan kueri fitur di DuckDB dan kembalikan hasilnya sebagai Polars.

    Semua nilai dikirim sebagai parameter `?`.

    Args:
        con: koneksi DuckDB yang sudah ada; dibuat dan ditutup sendiri bila None.
        batas_validasi: tanggal ISO hari pertama periode validasi.
        batas_uji: tanggal ISO hari pertama periode uji.
        min_trip: jumlah perjalanan minimal per rute-hari.
        min_hari_latih: jumlah hari latih minimal per rute.

    Returns:
        DataFrame berisi kolom `bagian`, kolom meta, dan kolom acuan.
    """
    sendiri = con is None
    con = con or buka_koneksi()
    try:
        # con.cursor() supaya pemanggil yang memakai koneksi bersama (misalnya
        # koneksi @st.cache_resource di dashboard) tidak saling menimpa hasil.
        kursor = con.cursor()
        tabel = _hasil_ke_polars(
            kursor.execute(
                _SQL_FITUR,
                [
                    batas_validasi,
                    batas_uji,
                    path_agregat("rute_harian"),
                    min_trip,
                    min_hari_latih,
                ],
            )
        )
    finally:
        if sendiri:
            con.close()
    return tabel


def _matriks_dari_nilai(
    med_durasi: np.ndarray,
    med_fare: np.ndarray,
    b_durasi: np.ndarray,
    b_fare: np.ndarray,
    sebar_durasi: np.ndarray,
    sebar_fare: np.ndarray,
) -> np.ndarray:
    """Susun matriks fitur dari nilai terukur dan nilai acuan rute.

    Dipakai dua kali: untuk data asli dan untuk data yang sudah disuntik
    anomali sintetis, supaya keduanya melewati rumus yang persis sama.
    """
    kecil = 1e-3
    tarif_per_menit = med_fare / np.maximum(med_durasi, kecil)
    acuan_tarif_per_menit = b_fare / np.maximum(b_durasi, kecil)
    X = np.column_stack(
        [
            (med_durasi - b_durasi) / sebar_durasi,
            (med_fare - b_fare) / sebar_fare,
            np.log(np.maximum(med_durasi / np.maximum(b_durasi, kecil), kecil)),
            np.log(np.maximum(med_fare / np.maximum(b_fare, kecil), kecil)),
            np.log(
                np.maximum(
                    tarif_per_menit / np.maximum(acuan_tarif_per_menit, kecil), kecil
                )
            ),
        ]
    )
    return np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)


def _kolom(tabel: pl.DataFrame, nama: str) -> np.ndarray:
    return tabel[nama].to_numpy().astype(np.float64)


def _fitur_dari_tabel(tabel: pl.DataFrame) -> Fitur:
    X = _matriks_dari_nilai(
        _kolom(tabel, "med_durasi"),
        _kolom(tabel, "med_fare"),
        _kolom(tabel, "b_durasi"),
        _kolom(tabel, "b_fare"),
        _kolom(tabel, "sebar_durasi"),
        _kolom(tabel, "sebar_fare"),
    )
    return Fitur(X=X, meta=tabel.select(list(_KOLOM_META)))


def siapkan_fitur(tabel: pl.DataFrame) -> dict[str, Fitur]:
    """Pecah tabel fitur menjadi tiga periode: latih, validasi, uji."""
    return {
        bagian: _fitur_dari_tabel(tabel.filter(pl.col("bagian") == bagian))
        for bagian in BAGIAN
    }


def ringkas_pemakaian_memori(bagian: dict[str, Fitur]) -> dict[str, float]:
    """Besaran memori yang benar-benar dipegang Python, dalam megabyte."""
    mb = 1024 * 1024
    hasil = {
        f"matriks_{nama}_mb": fitur.X.nbytes / mb for nama, fitur in bagian.items()
    }
    hasil["meta_total_mb"] = (
        sum(fitur.meta.estimated_size() for fitur in bagian.values()) / mb
    )
    hasil["berkas_agregat_mb"] = (
        Path(path_agregat("rute_harian")).stat().st_size / mb
    )
    return hasil


# ---------------------------------------------------------------------------
# 2. Model
# ---------------------------------------------------------------------------


@dataclass
class ModelAnomali:
    """Isolation Forest beserta penskala fiturnya."""

    penskala: RobustScaler
    hutan: IsolationForest
    max_samples: int

    def skor(self, X: np.ndarray) -> np.ndarray:
        """Skor anomali; makin besar makin menyimpang."""
        return -self.hutan.score_samples(self.penskala.transform(X))


def latih_model(
    X: np.ndarray,
    *,
    max_samples: int,
    kontaminasi: float = KONTAMINASI,
    seed: int = SEED,
    n_pohon: int = 300,
) -> ModelAnomali:
    """Latih Isolation Forest tanpa label pada fitur periode latih.

    `RobustScaler` dipasang lebih dulu karena fitur z-skor dan fitur log punya
    skala yang sangat berbeda; tanpa penskalaan, pemisahan acak Isolation
    Forest hampir selalu jatuh di kolom berskala besar.
    """
    penskala = RobustScaler().fit(X)
    hutan = IsolationForest(
        n_estimators=n_pohon,
        max_samples=min(max_samples, X.shape[0]),
        contamination=kontaminasi,
        random_state=seed,
        n_jobs=1,
    )
    hutan.fit(penskala.transform(X))
    return ModelAnomali(penskala=penskala, hutan=hutan, max_samples=max_samples)


def skor_z_robust(X: np.ndarray) -> np.ndarray:
    """Pembanding tanpa pelatihan: z-skor robust terbesar durasi atau tarif.

    Kolom 0 dan 1 matriks fitur memang sudah berupa z-skor robust terhadap
    acuan rute, jadi pembanding ini tidak perlu dilatih sama sekali.
    """
    return np.maximum(np.abs(X[:, 0]), np.abs(X[:, 1]))


def _ambang_proporsi(skor: np.ndarray, proporsi: float) -> float:
    """Ambang yang menandai tepat `proporsi` bagian skor tertinggi."""
    return float(np.quantile(skor, 1.0 - proporsi))


# ---------------------------------------------------------------------------
# 3. Injeksi anomali sintetis
# ---------------------------------------------------------------------------

#: Skenario gangguan: (nama skenario, kolom yang dirusak).
SKENARIO: tuple[tuple[str, str], ...] = (
    ("durasi", "durasi"),
    ("tarif", "tarif"),
    ("campuran", "campuran"),
)


def suntik_anomali_sintetis(
    fitur: Fitur,
    *,
    jenis: str = "campuran",
    proporsi: float = PROPORSI_INJEKSI,
    faktor_min: float = 1.5,
    faktor_maks: float = 3.0,
    seed: int = SEED,
) -> tuple[np.ndarray, np.ndarray]:
    """Rusak sebagian baris dengan gangguan terukur, lalu kembalikan labelnya.

    Gangguan dibuat di ruang nilai asli (median durasi / median tarif), bukan
    langsung di ruang fitur, lalu seluruh fitur dihitung ulang dari nilai acuan
    yang sama seperti pada pipeline biasa. Dengan begitu gangguan merambat ke
    semua fitur turunan persis seperti anomali sungguhan akan merambat.

    Separuh gangguan mengarah ke atas dan separuh ke bawah: anomali nyata bisa
    berupa perjalanan yang mustahil cepat atau mustahil murah, bukan hanya yang
    melonjak.

    Args:
        fitur: periode yang akan disuntik (biasanya periode uji).
        jenis: "durasi", "tarif", atau "campuran".
        proporsi: bagian baris yang dirusak.
        faktor_min, faktor_maks: rentang pengali gangguan.
        seed: benih acak.

    Returns:
        (X_dirusak, y) dengan `y` bernilai 1 pada baris yang dirusak.

    Catatan kejujuran: baris yang **tidak** dirusak diberi label 0 meskipun
    sebagiannya mungkin anomali nyata. Precision yang dihitung dari label ini
    adalah batas bawah, bukan nilai sebenarnya.
    """
    if jenis not in {"durasi", "tarif", "campuran"}:
        raise ValueError(
            f"jenis '{jenis}' tidak dikenal; pilih durasi, tarif, atau campuran"
        )
    if not 0 < proporsi < 1:
        raise ValueError("proporsi harus di antara 0 dan 1")

    rng = np.random.default_rng(seed)
    n = len(fitur)
    jumlah = max(1, int(round(n * proporsi)))
    indeks = rng.choice(n, size=jumlah, replace=False)

    med_durasi = _kolom(fitur.meta, "med_durasi").copy()
    med_fare = _kolom(fitur.meta, "med_fare").copy()

    faktor = rng.uniform(faktor_min, faktor_maks, size=jumlah)
    ke_atas = rng.integers(0, 2, size=jumlah).astype(bool)
    pengali = np.where(ke_atas, faktor, 1.0 / faktor)

    if jenis == "durasi":
        med_durasi[indeks] *= pengali
    elif jenis == "tarif":
        med_fare[indeks] *= pengali
    else:
        separuh = jumlah // 2
        med_durasi[indeks[:separuh]] *= pengali[:separuh]
        med_fare[indeks[separuh:]] *= pengali[separuh:]

    X = _matriks_dari_nilai(
        med_durasi,
        med_fare,
        _kolom(fitur.meta, "b_durasi"),
        _kolom(fitur.meta, "b_fare"),
        _kolom(fitur.meta, "sebar_durasi"),
        _kolom(fitur.meta, "sebar_fare"),
    )
    y = np.zeros(n, dtype=np.int8)
    y[indeks] = 1
    return X, y


# ---------------------------------------------------------------------------
# 4. Pemilihan hiperparameter lewat periode validasi
# ---------------------------------------------------------------------------


def _metrik(
    y: np.ndarray, skor: np.ndarray, proporsi_tanda: float
) -> tuple[float, float, float, float, float]:
    """(precision, recall, F1, ROC-AUC, average precision) pada satu ambang."""
    ambang = _ambang_proporsi(skor, proporsi_tanda)
    tebakan = (skor >= ambang).astype(np.int8)
    return (
        float(precision_score(y, tebakan, zero_division=0)),
        float(recall_score(y, tebakan, zero_division=0)),
        float(f1_score(y, tebakan, zero_division=0)),
        float(roc_auc_score(y, skor)),
        float(average_precision_score(y, skor)),
    )



def pilih_max_samples(
    latih: Fitur,
    validasi: Fitur,
    *,
    grid: tuple[int, ...] = GRID_MAX_SAMPLES,
    kontaminasi: float = KONTAMINASI,
    proporsi_injeksi: float = PROPORSI_INJEKSI,
    seed_pemilihan: tuple[int, ...] = SEED_PEMILIHAN,
    seed: int = SEED,
) -> tuple[int, list[tuple[int, float, float]]]:
    """Pilih `max_samples` memakai periode validasi, bukan periode uji.

    Untuk tiap calon nilai, model dilatih pada periode latih lalu dinilai pada
    periode validasi yang disuntik anomali sintetis. Penilaian diulang untuk
    setiap benih di `seed_pemilihan` dikali ketiga skenario gangguan, lalu
    dirata-ratakan, supaya pilihan tidak ditentukan satu undian acak.

    Kriteria yang ditetapkan di muka: **F1 rata-rata pada ambang kerja**
    (menandai `kontaminasi` bagian teratas), karena begitulah detektor ini
    nanti dipakai. Average precision dipakai hanya sebagai pemecah seri.

    Returns:
        (nilai terpilih, daftar (nilai, F1 rata-rata, AP rata-rata)).
    """
    nilai: list[tuple[int, float, float]] = []
    for max_samples in grid:
        model = latih_model(
            latih.X, max_samples=max_samples, kontaminasi=kontaminasi, seed=seed
        )
        kumpulan_f1: list[float] = []
        kumpulan_ap: list[float] = []
        for benih in seed_pemilihan:
            for _, jenis in SKENARIO:
                X_val, y_val = suntik_anomali_sintetis(
                    validasi, jenis=jenis, proporsi=proporsi_injeksi, seed=benih
                )
                _, _, f1, _, ap = _metrik(y_val, model.skor(X_val), kontaminasi)
                kumpulan_f1.append(f1)
                kumpulan_ap.append(ap)
        nilai.append(
            (max_samples, float(np.mean(kumpulan_f1)), float(np.mean(kumpulan_ap)))
        )
    terbaik = max(nilai, key=lambda baris: (baris[1], baris[2]))[0]
    return terbaik, nilai


# ---------------------------------------------------------------------------
# 5. Evaluasi
# ---------------------------------------------------------------------------


def rasio_durasi_harian(fitur: Fitur) -> pl.DataFrame:
    """Median rasio durasi seluruh rute per tanggal.

    Rasio di sini adalah median durasi rute-hari dibagi median durasi acuan
    rute itu sendiri. Kalau nilainya jauh di atas 1 untuk satu hari penuh,
    artinya bukan satu rute yang bermasalah melainkan seluruh kota melambat.
    """
    return (
        fitur.meta.select(
            pl.col("tanggal"),
            (pl.col("med_durasi") / pl.col("b_durasi")).alias("rasio_durasi"),
            pl.col("n"),
        )
        .group_by("tanggal")
        .agg(
            pl.col("rasio_durasi").median().alias("median_rasio_durasi"),
            pl.len().alias("n_rute_hari"),
        )
        .sort("tanggal")
    )


def hari_kejadian_menyeluruh(
    fitur: Fitur, *, ambang: float = AMBANG_HARI_MENYELURUH
) -> list[object]:
    """Tanggal yang terlihat seperti kejadian sekota, bukan anomali satu rute.

    Dipakai untuk memisahkan dua tingkat anomali yang sangat berbeda artinya:
    satu rute yang menyimpang sendirian, dan satu hari ketika hampir semua
    rute menyimpang bersama-sama (badai, salju, demonstrasi besar).

    Ambang `AMBANG_HARI_MENYELURUH` ditetapkan di muka, bukan dicocokkan ke
    hasil evaluasi.
    """
    harian = rasio_durasi_harian(fitur)
    return (
        harian.filter(pl.col("median_rasio_durasi") > ambang)["tanggal"].to_list()
    )


def evaluasi_injeksi_sintetis(
    model: ModelAnomali,
    uji: Fitur,
    *,
    kontaminasi: float = KONTAMINASI,
    proporsi_injeksi: float = PROPORSI_INJEKSI,
    seed: int = SEED,
) -> list[HasilEvaluasi]:
    """Ukur precision/recall/F1/AUC pada periode uji lewat injeksi sintetis.

    Model sudah dilatih pada periode latih yang tidak disuntik sama sekali.
    Untuk tiap skenario, Isolation Forest dan pembanding z-skor robust menandai
    jumlah baris yang sama (sebesar `kontaminasi`), sehingga precision-nya
    sebanding.

    Metrik dilaporkan dua kali bila periode uji memuat hari kejadian
    menyeluruh (lihat `hari_kejadian_menyeluruh`): sekali untuk seluruh periode
    uji, sekali tanpa hari-hari itu. Bukan untuk memilih angka yang paling
    bagus, melainkan karena keduanya menjawab pertanyaan berbeda. Angka
    "seluruh periode uji" tertekan justru karena detektornya menemukan anomali
    NYATA yang tidak ada di daftar label sintetis, dan setiap temuan nyata itu
    dihitung sebagai salah. Angka "tanpa hari kejadian" memperkirakan mutu
    detektor pada hari-hari biasa.

    Returns:
        Daftar `HasilEvaluasi` untuk tiap kombinasi skenario x metode x subset.
    """
    hari_kejadian = set(hari_kejadian_menyeluruh(uji))
    tanggal = uji.meta["tanggal"].to_list()
    tenang = np.array([hari not in hari_kejadian for hari in tanggal], dtype=bool)

    subset = [("seluruh periode uji", np.ones(len(uji), dtype=bool))]
    if hari_kejadian and tenang.any():
        subset.append(("tanpa hari kejadian", tenang))

    hasil: list[HasilEvaluasi] = []
    for nama, jenis in SKENARIO:
        X_rusak, y = suntik_anomali_sintetis(
            uji, jenis=jenis, proporsi=proporsi_injeksi, seed=seed
        )
        for metode, skor in (
            ("isolation_forest", model.skor(X_rusak)),
            ("z_robust", skor_z_robust(X_rusak)),
        ):
            for nama_subset, pilih in subset:
                p, r, f1, auc, ap = _metrik(y[pilih], skor[pilih], kontaminasi)
                hasil.append(
                    HasilEvaluasi(
                        skenario=nama,
                        metode=metode,
                        subset=nama_subset,
                        n_baris=int(pilih.sum()),
                        n_anomali_disuntik=int(y[pilih].sum()),
                        precision=p,
                        recall=r,
                        f1=f1,
                        roc_auc=auc,
                        average_precision=ap,
                    )
                )
    return hasil


def evaluasi_stabilitas(
    tabel: pl.DataFrame,
    *,
    pemisah: str = "2026-01-08",
    max_samples: int = 16384,
    kontaminasi: float = KONTAMINASI,
    seed: int = SEED,
) -> dict[str, float]:
    """Seberapa mirip temuan dua model yang dilatih pada jendela waktu berbeda.

    Periode latih dibelah dua (sebelum dan sejak `pemisah`). Satu model dilatih
    pada tiap belahan dengan benih acak berbeda, keduanya menilai periode uji
    yang sama, lalu himpunan baris yang ditandai dibandingkan dengan indeks
    Jaccard dan skornya dengan korelasi peringkat Spearman. Nilai tinggi
    berarti temuan tidak bergantung pada kebetulan jendela latih.

    Tidak ada label di sini, jadi ini mengukur *reliabilitas*, bukan akurasi.
    """
    batas = pl.lit(pemisah).str.to_date()
    latih_tabel = tabel.filter(pl.col("bagian") == "latih")
    jendela_a = latih_tabel.filter(pl.col("tanggal") < batas)
    jendela_b = latih_tabel.filter(pl.col("tanggal") >= batas)
    uji = _fitur_dari_tabel(tabel.filter(pl.col("bagian") == "uji"))

    model_a = latih_model(
        _fitur_dari_tabel(jendela_a).X,
        max_samples=max_samples,
        kontaminasi=kontaminasi,
        seed=seed,
    )
    model_b = latih_model(
        _fitur_dari_tabel(jendela_b).X,
        max_samples=max_samples,
        kontaminasi=kontaminasi,
        seed=seed + 1,
    )
    skor_a = model_a.skor(uji.X)
    skor_b = model_b.skor(uji.X)

    tanda_a = skor_a >= _ambang_proporsi(skor_a, kontaminasi)
    tanda_b = skor_b >= _ambang_proporsi(skor_b, kontaminasi)
    irisan = int(np.logical_and(tanda_a, tanda_b).sum())
    gabungan = int(np.logical_or(tanda_a, tanda_b).sum())

    peringkat_a = np.argsort(np.argsort(skor_a)).astype(np.float64)
    peringkat_b = np.argsort(np.argsort(skor_b)).astype(np.float64)

    return {
        "n_hari_jendela_a": float(jendela_a["tanggal"].n_unique()),
        "n_hari_jendela_b": float(jendela_b["tanggal"].n_unique()),
        "n_ditandai_a": float(tanda_a.sum()),
        "n_ditandai_b": float(tanda_b.sum()),
        "jaccard": irisan / gabungan if gabungan else 0.0,
        "spearman_peringkat": float(np.corrcoef(peringkat_a, peringkat_b)[0, 1]),
    }


# ---------------------------------------------------------------------------
# 6. Keluaran untuk dashboard
# ---------------------------------------------------------------------------


def _tabel_temuan(
    fitur: Fitur, skor: np.ndarray, ambang: float, batas_tampil: int
) -> pl.DataFrame:
    return (
        fitur.meta.with_columns(
            pl.Series("skor_anomali", skor),
            pl.Series("ditandai", skor >= ambang),
            (pl.col("med_durasi") / pl.col("b_durasi")).alias("rasio_durasi"),
            (pl.col("med_fare") / pl.col("b_fare")).alias("rasio_fare"),
        )
        .drop(["sebar_durasi", "sebar_fare"])
        .sort("skor_anomali", descending=True)
        .head(batas_tampil)
    )


def deteksi_anomali_rute_hari(
    con: duckdb.DuckDBPyConnection | None = None,
    *,
    batas_validasi: str = BATAS_VALIDASI,
    batas_uji: str = BATAS_UJI,
    min_trip: int = MIN_TRIP,
    min_hari_latih: int = MIN_HARI_LATIH,
    kontaminasi: float = KONTAMINASI,
    grid: tuple[int, ...] = GRID_MAX_SAMPLES,
    seed: int = SEED,
    batas_tampil: int = 50,
) -> pl.DataFrame:
    """Rute-hari paling menyimpang pada periode uji, siap ditampilkan.

    Model dilatih pada periode latih, hiperparameternya dipilih lewat periode
    validasi, lalu periode uji dinilai **tanpa gangguan buatan apa pun** —
    injeksi sintetis hanya dipakai untuk mengukur mutu model, tidak pernah
    masuk ke keluaran ini.

    Returns:
        DataFrame terurut dari yang paling menyimpang: rute, tanggal, nilai
        terukur, nilai acuan rute, rasio, skor anomali, dan penanda `ditandai`.
    """
    tabel = ambil_tabel_fitur(
        con,
        batas_validasi=batas_validasi,
        batas_uji=batas_uji,
        min_trip=min_trip,
        min_hari_latih=min_hari_latih,
    )
    bagian = siapkan_fitur(tabel)
    max_samples, _ = pilih_max_samples(
        bagian["latih"],
        bagian["validasi"],
        grid=grid,
        kontaminasi=kontaminasi,
        seed=seed,
    )
    model = latih_model(
        bagian["latih"].X,
        max_samples=max_samples,
        kontaminasi=kontaminasi,
        seed=seed,
    )
    skor = model.skor(bagian["uji"].X)
    ambang = _ambang_proporsi(skor, kontaminasi)
    return _tabel_temuan(bagian["uji"], skor, ambang, batas_tampil)


def jalankan_laporan(
    *,
    batas_validasi: str = BATAS_VALIDASI,
    batas_uji: str = BATAS_UJI,
    min_trip: int = MIN_TRIP,
    min_hari_latih: int = MIN_HARI_LATIH,
    kontaminasi: float = KONTAMINASI,
    proporsi_injeksi: float = PROPORSI_INJEKSI,
    seed: int = SEED,
) -> LaporanAnomali:
    """Jalankan seluruh rangkaian: fitur, pemilihan model, evaluasi, temuan."""
    tabel = ambil_tabel_fitur(
        batas_validasi=batas_validasi,
        batas_uji=batas_uji,
        min_trip=min_trip,
        min_hari_latih=min_hari_latih,
    )
    bagian = siapkan_fitur(tabel)
    max_samples, pemilihan = pilih_max_samples(
        bagian["latih"],
        bagian["validasi"],
        kontaminasi=kontaminasi,
        proporsi_injeksi=proporsi_injeksi,
        seed=seed,
    )
    model = latih_model(
        bagian["latih"].X,
        max_samples=max_samples,
        kontaminasi=kontaminasi,
        seed=seed,
    )
    skor_uji = model.skor(bagian["uji"].X)
    ambang = _ambang_proporsi(skor_uji, kontaminasi)

    return LaporanAnomali(
        jumlah_baris={nama: len(fitur) for nama, fitur in bagian.items()},
        jumlah_hari={
            nama: int(
                tabel.filter(pl.col("bagian") == nama)["tanggal"].n_unique()
            )
            for nama in BAGIAN
        },
        n_rute_dipakai=tabel.select(
            ["pulocationid", "dolocationid", "is_jam_padat"]
        ).unique().height,
        max_samples_terpilih=max_samples,
        pemilihan=pemilihan,
        evaluasi=evaluasi_injeksi_sintetis(
            model,
            bagian["uji"],
            kontaminasi=kontaminasi,
            proporsi_injeksi=proporsi_injeksi,
            seed=seed,
        ),
        stabilitas=evaluasi_stabilitas(
            tabel, max_samples=max_samples, kontaminasi=kontaminasi, seed=seed
        ),
        rasio_harian=rasio_durasi_harian(bagian["uji"]),
        hari_kejadian=hari_kejadian_menyeluruh(bagian["uji"]),
        temuan=_tabel_temuan(bagian["uji"], skor_uji, ambang, 15),
        memori=ringkas_pemakaian_memori(bagian),
        batas=(batas_validasi, batas_uji),
    )


KETERBATASAN = (
    "Tidak ada label anomali sungguhan di data ini. Angka precision/recall/F1/AUC",
    "di atas mengukur kemampuan menemukan gangguan BUATAN yang kami suntikkan",
    "sendiri, bukan kejadian nyata, dan tidak boleh dilaporkan sebagai akurasi",
    "mendeteksi kemacetan atau kecurangan sungguhan.",
    "Precision adalah batas bawah: baris yang tidak disuntik diperlakukan normal",
    "padahal sebagiannya mungkin memang anomali.",
    "Tolok ukur sintetis menguntungkan pembanding z-skor, karena gangguannya",
    "adalah pergeseran pada besaran yang persis diukur z-skor itu.",
    "Modul ini bekerja atas median per rute-hari, jadi buta terhadap anomali",
    "tingkat perjalanan. Syarat n>=10 dan >=8 hari latih juga membuang rute sepi.",
    "Data hanya Januari 2026, jadi hari libur (1 Januari) wajar tampak menyimpang.",
)


def cetak_laporan(laporan: LaporanAnomali, *, ringkas: bool = False) -> None:
    """Cetak laporan ke stdout sebagai tabel teks."""
    garis = "=" * 118
    batas_validasi, batas_uji = laporan.batas
    print(garis)
    print("DETEKSI ANOMALI RUTE-HARI — TAKSI NYC JANUARI 2026")
    print(garis)
    print("Sumber        : data/aggregated/agg_rute_harian.parquet (lapis agregat)")
    print(
        f"Latih         : < {batas_validasi}  "
        f"{laporan.jumlah_baris['latih']:>7,} baris / "
        f"{laporan.jumlah_hari['latih']} hari   (acuan rute + pelatihan)"
    )
    print(
        f"Validasi      : {batas_validasi} s.d. {batas_uji}  "
        f"{laporan.jumlah_baris['validasi']:>7,} baris / "
        f"{laporan.jumlah_hari['validasi']} hari   (pemilihan hiperparameter)"
    )
    print(
        f"Uji           : >= {batas_uji} "
        f"{laporan.jumlah_baris['uji']:>7,} baris / "
        f"{laporan.jumlah_hari['uji']} hari  (angka yang dilaporkan)"
    )
    print(f"Rute dipakai  : {laporan.n_rute_dipakai:,} kombinasi rute x jam padat")
    print(
        "Memori        : matriks latih {matriks_latih_mb:.2f} MB, validasi "
        "{matriks_validasi_mb:.2f} MB, uji {matriks_uji_mb:.2f} MB, "
        "meta {meta_total_mb:.2f} MB; berkas sumber "
        "{berkas_agregat_mb:.2f} MB".format(**laporan.memori)
    )
    print()
    print(
        "PEMILIHAN HIPERPARAMETER — rata-rata "
        f"{len(SEED_PEMILIHAN)} benih x {len(SKENARIO)} skenario di periode VALIDASI"
    )
    for nilai, f1, ap in laporan.pemilihan:
        tanda = " <- terpilih" if nilai == laporan.max_samples_terpilih else ""
        print(f"  max_samples={nilai:<6} F1={f1:.4f}  AP={ap:.4f}{tanda}")
    print()
    if laporan.rasio_harian is not None:
        print("RASIO DURASI HARIAN DI PERIODE UJI (median seluruh rute : acuan rute)")
        for baris in laporan.rasio_harian.iter_rows(named=True):
            tanda = (
                "  <- kejadian menyeluruh"
                if baris["tanggal"] in laporan.hari_kejadian
                else ""
            )
            print(
                f"  {baris['tanggal']}  rasio={baris['median_rasio_durasi']:.3f}  "
                f"n_rute_hari={baris['n_rute_hari']:>5}{tanda}"
            )
        print(
            f"  Ambang kejadian menyeluruh: {AMBANG_HARI_MENYELURUH} "
            "(ditetapkan di muka)"
        )
        print()
    print("EVALUASI DI PERIODE UJI — INJEKSI ANOMALI SINTETIS")
    print(
        f"{'skenario':<10} {'metode':<18} {'subset':<22} {'n_uji':>7} "
        f"{'n_anom':>7} {'precision':>9} {'recall':>8} {'F1':>7} "
        f"{'ROC_AUC':>8} {'AP':>8}"
    )
    print("-" * 118)
    for hasil in laporan.evaluasi:
        print(hasil.baris_tabel())
    print()
    print("EVALUASI — STABILITAS ANTAR JENDELA LATIH")
    for kunci, nilai in laporan.stabilitas.items():
        print(f"  {kunci:<22} {nilai:.4f}")
    print()
    if not ringkas and laporan.temuan is not None:
        print("RUTE-HARI PALING MENYIMPANG DI PERIODE UJI (tanpa gangguan buatan)")
        with pl.Config(tbl_cols=-1, tbl_width_chars=140, tbl_rows=20):
            print(laporan.temuan)
        print()
    print("KETERBATASAN")
    for baris in KETERBATASAN:
        print(f"  {baris}")


def main(argv: list[str] | None = None) -> int:
    pengurai = argparse.ArgumentParser(
        description="Deteksi anomali rute-hari taksi NYC Januari 2026."
    )
    pengurai.add_argument(
        "--ringkas", action="store_true", help="jangan cetak tabel temuan"
    )
    pengurai.add_argument("--batas-validasi", default=BATAS_VALIDASI)
    pengurai.add_argument("--batas-uji", default=BATAS_UJI)
    pengurai.add_argument("--min-trip", type=int, default=MIN_TRIP)
    pengurai.add_argument("--min-hari-latih", type=int, default=MIN_HARI_LATIH)
    pengurai.add_argument("--kontaminasi", type=float, default=KONTAMINASI)
    pengurai.add_argument("--proporsi-injeksi", type=float, default=PROPORSI_INJEKSI)
    pengurai.add_argument("--seed", type=int, default=SEED)
    argumen = pengurai.parse_args(argv)

    cetak_laporan(
        jalankan_laporan(
            batas_validasi=argumen.batas_validasi,
            batas_uji=argumen.batas_uji,
            min_trip=argumen.min_trip,
            min_hari_latih=argumen.min_hari_latih,
            kontaminasi=argumen.kontaminasi,
            proporsi_injeksi=argumen.proporsi_injeksi,
            seed=argumen.seed,
        ),
        ringkas=argumen.ringkas,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
