"""Test jalur hf:// dan pemilihan sumber data di src/data.py.

Test di sini sengaja tidak menyentuh jaringan sama sekali: yang diuji adalah
bentuk URL dan aturan pemilihan sumber, bukan isi dataset di HuggingFace.
Karena `src.data` membaca variabel lingkungan saat diimpor, modulnya dimuat
ulang di dalam tiap test yang mengubah variabel lingkungan.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import src.data as data_modul  # noqa: E402


def muat_ulang(monkeypatch, **env):
    """Impor ulang src.data dengan variabel lingkungan tertentu."""
    for nama in ("ABD_SUMBER_DATA", "ABD_HF_DATA_REPO", "ABD_HF_DATA_REVISION"):
        monkeypatch.delenv(nama, raising=False)
    for nama, nilai in env.items():
        monkeypatch.setenv(nama, nilai)
    return importlib.reload(data_modul)


@pytest.fixture(autouse=True)
def _kembalikan_modul():
    """Pastikan modul kembali ke keadaan semula setelah tiap test."""
    yield
    importlib.reload(data_modul)


def test_url_hf_tanpa_revisi(monkeypatch):
    d = muat_ulang(monkeypatch)
    assert d.hf_path_agregat("rute") == (
        "hf://datasets/bagusromadon/nyc-taxi-audit-2026/aggregated/agg_rute.parquet"
    )
    assert d.hf_revisi() is None


def test_url_hf_dengan_revisi_dikunci(monkeypatch):
    d = muat_ulang(monkeypatch, ABD_HF_DATA_REVISION="abc123")
    # Revisi masuk sebagai @sha di belakang nama dataset, bukan di belakang path.
    assert d.hf_path_agregat("jam") == (
        "hf://datasets/bagusromadon/nyc-taxi-audit-2026@abc123/aggregated/agg_jam.parquet"
    )
    assert d.hf_revisi() == "abc123"


def test_repo_bisa_diganti_lewat_env(monkeypatch):
    d = muat_ulang(monkeypatch, ABD_HF_DATA_REPO="orang/lain")
    assert d.hf_path_zona() == "hf://datasets/orang/lain/raw/taxi_zone_lookup.csv"


def test_semua_agregat_punya_url_hf(monkeypatch):
    d = muat_ulang(monkeypatch)
    for nama in d.daftar_agregat():
        url = d.hf_path_agregat(nama)
        assert url.startswith("hf://datasets/")
        assert url.endswith(".parquet")


def test_agregat_tak_dikenal_ditolak(monkeypatch):
    d = muat_ulang(monkeypatch)
    with pytest.raises(KeyError):
        d.hf_path_agregat("tidak_ada")


def test_sumber_hf_memaksa_url(monkeypatch):
    d = muat_ulang(monkeypatch, ABD_SUMBER_DATA="hf")
    # Walau berkas lokalnya ada, sumber "hf" tetap mengembalikan URL.
    assert d.path_agregat("rute").startswith("hf://")
    assert d.path_zona().startswith("hf://")


def test_sumber_lokal_tidak_pernah_hf(monkeypatch):
    d = muat_ulang(monkeypatch, ABD_SUMBER_DATA="lokal")
    if not (d.AGG_DIR / d.AGREGAT["rute"]).exists():
        pytest.skip("agregat belum dibuat di mesin ini")
    assert not d.path_agregat("rute").startswith("hf://")


def test_auto_pakai_lokal_kalau_berkasnya_ada(monkeypatch):
    d = muat_ulang(monkeypatch)
    if not (d.AGG_DIR / d.AGREGAT["rute"]).exists():
        pytest.skip("agregat belum dibuat di mesin ini")
    assert d.path_agregat("rute") == str(d.AGG_DIR / d.AGREGAT["rute"])


def test_auto_jatuh_ke_hf_kalau_berkasnya_tidak_ada(monkeypatch, tmp_path):
    d = muat_ulang(monkeypatch)
    monkeypatch.setattr(d, "AGG_DIR", tmp_path / "kosong")
    assert d.path_agregat("rute").startswith("hf://")


def test_sumber_ngawur_ditolak(monkeypatch):
    d = muat_ulang(monkeypatch)
    with pytest.raises(ValueError):
        d.path_agregat("rute", sumber="awan")


def test_siapkan_duckdb_tidak_meledak_tanpa_jaringan(monkeypatch):
    """siapkan_duckdb() harus diam saja kalau httpfs gagal dipasang."""
    d = muat_ulang(monkeypatch)

    class KoneksiGagal:
        def execute(self, sql):
            raise RuntimeError("tidak ada jaringan")

    d.siapkan_duckdb(KoneksiGagal())  # tidak boleh melempar


def test_siapkan_duckdb_memuat_httpfs(monkeypatch):
    d = muat_ulang(monkeypatch)
    dijalankan = []

    class KoneksiPalsu:
        def execute(self, sql):
            dijalankan.append(sql)

    d.siapkan_duckdb(KoneksiPalsu())
    assert dijalankan == ["INSTALL httpfs", "LOAD httpfs"]
