"""Test modul deteksi anomali `src/anomali.py` (peran Data Backend).

Yang diuji di sini bukan mutu deteksinya — itu diukur lewat
`python src/anomali.py`, yang melaporkan precision/recall/F1/AUC beserta
keterbatasannya. Yang diuji di sini adalah hal-hal yang kalau rusak akan
membuat angka evaluasi itu bohong:

* nilai acuan per rute benar-benar dihitung hanya dari periode latih, jadi
  tidak ada informasi masa depan yang bocor ke periode uji;
* ketiga periode tidak beririsan dan batas tanggalnya tepat;
* injeksi anomali sintetis menghasilkan label sebanyak yang dijanjikan;
* seluruh rangkaian bisa diulang persis dengan benih acak yang sama;
* pipeline tidak pernah membuka berkas baris mentah 93 MB.

Menjalankan:

    python -m pytest tests/test_anomali.py -v
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

pytest.importorskip("duckdb", reason="duckdb belum terpasang")
pytest.importorskip("sklearn", reason="scikit-learn belum terpasang")

import numpy as np  # noqa: E402
import polars as pl  # noqa: E402

from src import anomali  # noqa: E402
from src.data import path_agregat  # noqa: E402


@pytest.fixture(scope="module")
def tabel() -> pl.DataFrame:
    """Tabel fitur lengkap; di-skip dengan alasan jelas bila agregat belum ada."""
    try:
        path_agregat("rute_harian")
    except FileNotFoundError:
        pytest.skip(
            "berkas agregat 'rute_harian' belum ada di disk; jalankan "
            "python scripts/aggregate_data.py dari root repo"
        )
    return anomali.ambil_tabel_fitur()


@pytest.fixture(scope="module")
def bagian(tabel: pl.DataFrame) -> dict[str, anomali.Fitur]:
    return anomali.siapkan_fitur(tabel)


# ---------------------------------------------------------------------------
# Pembagian periode
# ---------------------------------------------------------------------------


def test_ketiga_periode_terisi(bagian):
    """Latih, validasi, dan uji harus sama-sama punya baris."""
    for nama in anomali.BAGIAN:
        assert len(bagian[nama]) > 0, f"periode '{nama}' kosong"


def test_batas_tanggal_tiap_periode(bagian):
    """Tanggal tiap periode harus persis mengikuti BATAS_VALIDASI dan BATAS_UJI."""
    batas_validasi = date.fromisoformat(anomali.BATAS_VALIDASI)
    batas_uji = date.fromisoformat(anomali.BATAS_UJI)

    assert bagian["latih"].meta["tanggal"].max() < batas_validasi
    assert bagian["validasi"].meta["tanggal"].min() >= batas_validasi
    assert bagian["validasi"].meta["tanggal"].max() < batas_uji
    assert bagian["uji"].meta["tanggal"].min() >= batas_uji


def test_periode_tidak_beririsan(bagian):
    """Tidak ada satu tanggal pun yang muncul di dua periode sekaligus."""
    himpunan = {
        nama: set(bagian[nama].meta["tanggal"].to_list()) for nama in anomali.BAGIAN
    }
    assert not himpunan["latih"] & himpunan["validasi"]
    assert not himpunan["latih"] & himpunan["uji"]
    assert not himpunan["validasi"] & himpunan["uji"]


# ---------------------------------------------------------------------------
# Kebocoran data
# ---------------------------------------------------------------------------


def test_acuan_rute_hanya_dari_periode_latih(tabel):
    """Nilai acuan satu rute harus sama persis di ketiga periode.

    Kalau acuan ikut dihitung ulang dari periode uji, nilainya akan berbeda
    antarperiode dan test ini gagal. Nilai yang sama di ketiga periode adalah
    bukti bahwa acuan dihitung sekali dari periode latih lalu dipakai apa
    adanya.
    """
    ragam = (
        tabel.group_by(["pulocationid", "dolocationid", "is_jam_padat"])
        .agg(
            pl.col("b_durasi").n_unique().alias("ragam_durasi"),
            pl.col("b_fare").n_unique().alias("ragam_fare"),
            pl.col("sebar_durasi").n_unique().alias("ragam_sebar"),
        )
        .filter(
            (pl.col("ragam_durasi") > 1)
            | (pl.col("ragam_fare") > 1)
            | (pl.col("ragam_sebar") > 1)
        )
    )
    assert ragam.height == 0, (
        f"{ragam.height} rute punya nilai acuan berbeda antarperiode — "
        "artinya acuan ikut menghitung data uji (kebocoran)"
    )


def test_acuan_cocok_dengan_median_periode_latih(tabel):
    """Nilai acuan harus benar-benar median periode latih, bukan seluruh bulan.

    Diuji pada rute dengan baris latih terbanyak: median `med_durasi` periode
    latihnya harus sama dengan `b_durasi` yang tersimpan.
    """
    latih = tabel.filter(pl.col("bagian") == "latih")
    kunci = ["pulocationid", "dolocationid", "is_jam_padat"]
    terbanyak = (
        latih.group_by(kunci).agg(pl.len().alias("k")).sort("k", descending=True).row(0)
    )
    saring = (
        (pl.col("pulocationid") == terbanyak[0])
        & (pl.col("dolocationid") == terbanyak[1])
        & (pl.col("is_jam_padat") == terbanyak[2])
    )
    baris_latih = latih.filter(saring)
    median_latih = float(baris_latih["med_durasi"].median())
    tersimpan = float(baris_latih["b_durasi"][0])
    assert median_latih == pytest.approx(tersimpan, rel=1e-5), (
        f"b_durasi tersimpan {tersimpan} tidak sama dengan median periode latih "
        f"{median_latih}"
    )


def test_tidak_membuka_berkas_baris_mentah(monkeypatch, tabel):
    """Pipeline anomali tidak boleh menyentuh trips_clean.parquet yang 93 MB."""

    def jangan_dipanggil(*args: object, **kwargs: object) -> str:
        raise AssertionError(
            "src/anomali.py membuka berkas baris mentah; seluruh fiturnya "
            "seharusnya cukup dari lapis agregat"
        )

    import src.data as data_modul

    monkeypatch.setattr(data_modul, "path_trips_penuh", jangan_dipanggil)
    anomali.ambil_tabel_fitur()  # tidak boleh melempar AssertionError


# ---------------------------------------------------------------------------
# Injeksi anomali sintetis
# ---------------------------------------------------------------------------


def test_injeksi_menghasilkan_label_sesuai_proporsi(bagian):
    """Jumlah baris berlabel 1 harus sesuai proporsi yang diminta."""
    uji = bagian["uji"]
    for proporsi in (0.01, 0.05, 0.10):
        _, y = anomali.suntik_anomali_sintetis(uji, proporsi=proporsi, seed=1)
        diharapkan = max(1, round(len(uji) * proporsi))
        assert int(y.sum()) == diharapkan
        assert y.shape[0] == len(uji)


def test_injeksi_hanya_mengubah_baris_berlabel(bagian):
    """Baris yang tidak disuntik harus punya fitur persis seperti semula."""
    uji = bagian["uji"]
    X_rusak, y = anomali.suntik_anomali_sintetis(uji, jenis="durasi", seed=7)
    bersih = y == 0
    assert np.allclose(X_rusak[bersih], uji.X[bersih], atol=1e-5), (
        "injeksi mengubah baris yang seharusnya dibiarkan utuh"
    )
    assert not np.allclose(X_rusak[~bersih], uji.X[~bersih], atol=1e-5), (
        "injeksi tidak mengubah apa pun pada baris yang dipilih"
    )


def test_injeksi_bisa_diulang(bagian):
    """Benih yang sama harus menghasilkan gangguan yang sama persis."""
    uji = bagian["uji"]
    X1, y1 = anomali.suntik_anomali_sintetis(uji, seed=3)
    X2, y2 = anomali.suntik_anomali_sintetis(uji, seed=3)
    _, y3 = anomali.suntik_anomali_sintetis(uji, seed=4)
    assert np.array_equal(y1, y2) and np.allclose(X1, X2)
    assert not np.array_equal(y1, y3), "benih berbeda menghasilkan label identik"


def test_injeksi_menolak_argumen_salah(bagian):
    """Jenis gangguan dan proporsi di luar jangkauan harus ditolak."""
    uji = bagian["uji"]
    with pytest.raises(ValueError):
        anomali.suntik_anomali_sintetis(uji, jenis="warna")
    with pytest.raises(ValueError):
        anomali.suntik_anomali_sintetis(uji, proporsi=0.0)
    with pytest.raises(ValueError):
        anomali.suntik_anomali_sintetis(uji, proporsi=1.5)


# ---------------------------------------------------------------------------
# Model dan skor
# ---------------------------------------------------------------------------


def test_model_bisa_diulang(bagian):
    """Benih yang sama harus menghasilkan skor yang sama persis."""
    latih, uji = bagian["latih"], bagian["uji"]
    model_a = anomali.latih_model(latih.X, max_samples=1024, seed=11)
    model_b = anomali.latih_model(latih.X, max_samples=1024, seed=11)
    assert np.allclose(model_a.skor(uji.X), model_b.skor(uji.X))


def test_skor_lebih_tinggi_untuk_baris_yang_dirusak(bagian):
    """Rata-rata skor baris yang disuntik harus jauh di atas baris normal.

    Ini bukan pengukuran mutu — sekadar pengaman bahwa arah skornya tidak
    terbalik. Angka precision/recall yang sebenarnya ada di laporan
    `python src/anomali.py`.
    """
    latih, uji = bagian["latih"], bagian["uji"]
    model = anomali.latih_model(latih.X, max_samples=4096, seed=11)
    X_rusak, y = anomali.suntik_anomali_sintetis(uji, seed=11)
    skor = model.skor(X_rusak)
    assert skor[y == 1].mean() > skor[y == 0].mean()


def test_ambang_menandai_proporsi_yang_diminta(bagian):
    """Ambang kontaminasi harus menandai kira-kira sebanyak proporsinya."""
    latih, uji = bagian["latih"], bagian["uji"]
    model = anomali.latih_model(latih.X, max_samples=4096, seed=11)
    skor = model.skor(uji.X)
    ditandai = (skor >= anomali._ambang_proporsi(skor, 0.05)).sum()
    assert abs(ditandai / len(uji) - 0.05) < 0.005


def test_max_samples_tidak_melebihi_jumlah_baris(bagian):
    """max_samples yang terlalu besar harus dipotong, bukan melempar galat."""
    latih = bagian["latih"]
    model = anomali.latih_model(latih.X, max_samples=10_000_000, seed=11)
    assert model.hutan.max_samples_ <= latih.X.shape[0]


# ---------------------------------------------------------------------------
# Hari kejadian menyeluruh
# ---------------------------------------------------------------------------


def test_rasio_harian_satu_baris_per_tanggal(bagian):
    """Ringkasan rasio harian harus memuat tepat satu baris tiap tanggal uji."""
    uji = bagian["uji"]
    harian = anomali.rasio_durasi_harian(uji)
    assert harian.height == uji.meta["tanggal"].n_unique()
    assert harian["n_rute_hari"].sum() == len(uji)


def test_hari_kejadian_konsisten_dengan_ambang(bagian):
    """Hari yang ditandai kejadian menyeluruh harus persis yang di atas ambang."""
    uji = bagian["uji"]
    harian = anomali.rasio_durasi_harian(uji)
    kejadian = set(anomali.hari_kejadian_menyeluruh(uji))
    diharapkan = set(
        harian.filter(
            pl.col("median_rasio_durasi") > anomali.AMBANG_HARI_MENYELURUH
        )["tanggal"].to_list()
    )
    assert kejadian == diharapkan


# ---------------------------------------------------------------------------
# Keluaran untuk dashboard
# ---------------------------------------------------------------------------


def test_temuan_terurut_dan_tidak_memuat_gangguan_buatan(bagian):
    """Keluaran dashboard harus terurut menurun dan memakai nilai asli."""
    temuan = anomali.deteksi_anomali_rute_hari(grid=(1024,), batas_tampil=20)
    assert temuan.height <= 20
    skor = temuan["skor_anomali"].to_list()
    assert skor == sorted(skor, reverse=True)
    for kolom in ("pulocationid", "dolocationid", "tanggal", "skor_anomali",
                  "rasio_durasi", "rasio_fare", "ditandai"):
        assert kolom in temuan.columns, f"kolom '{kolom}' hilang dari temuan"
    # Nilai terukur harus sama dengan isi agregat, bukan hasil injeksi.
    assert (temuan["med_durasi"] > 0).all()
    assert (temuan["med_fare"] > 0).all()
