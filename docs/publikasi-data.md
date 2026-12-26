# Publikasi data olahan ke HuggingFace Datasets

Dokumen Peran A (Data Backend). Isinya: kenapa data olahan dipublikasikan, apa
yang diunggah, cara menjalankan skripnya, dan cara kueri membacanya lewat
`hf://`.

Dataset: **https://huggingface.co/datasets/bagusromadon/nyc-taxi-audit-2026**
(publik, tidak perlu token untuk dibaca).

## Kenapa

Repo git bukan tempat berkas besar. `data/processed/trips_clean.parquet` 93 MB
sengaja diabaikan `.gitignore`, jadi sebelum ini satu-satunya cara teman
sekelompok (atau dosen) mendapatkannya adalah menjalankan ulang seluruh
pipeline di laptop masing-masing: unduh data mentah 60 MB, bersihkan, agregasi.
Dengan dataset HuggingFace, hasil olahannya punya alamat tetap yang bisa
dibaca langsung tanpa mengunduh apa pun lebih dulu.

Dua lapis diunggah dengan alasan berbeda:

| Lapis | Ukuran | Kenapa diunggah |
| --- | ---: | --- |
| `processed/trips_clean.parquet` | 93 MB | bukti skala data dan supaya hasil olahan bisa diperiksa ulang; tidak pernah dibutuhkan dashboard |
| `aggregated/agg_*.parquet` | 10,2 MB | inilah yang dibaca dashboard lewat `hf://` |
| `raw/taxi_zone_lookup.csv` | 12 KB | daftar 263 zona sah supaya pilihan zona di UI lengkap |

Susunan folder di HuggingFace sengaja meniru folder `data/` di repo, sehingga
satu prefiks saja yang membedakan path lokal dan URL `hf://`.

## Mengunggah

Token **tidak pernah ditulis di berkas mana pun di repo ini**. Login sekali di
mesin sendiri, tokennya tersimpan di luar repo:

```
python -c "from huggingface_hub import login; login()"
```

(Kalau perintah `hf` ada di PATH, `hf auth login` juga bisa. Cek tokennya sudah
terbaca dengan `python -c "from huggingface_hub import whoami; print(whoami()['name'])"`.)

Lalu, dari root repo:

```
python scripts/publish_data.py --kering
python scripts/publish_data.py
```

`--kering` menampilkan rencana tanpa mengunggah apa pun. Jalankan itu dulu
setiap kali, supaya kelihatan berkas mana yang akan tersentuh.

Pilihan lain:

| Perintah | Gunanya |
| --- | --- |
| `--hanya agregat` | unggah lapis agregat saja (`baris`, `zona`, `kartu` juga bisa) |
| `--paksa` | unggah ulang walau isinya sudah sama |
| `--buat-repo` | buat dataset repo kalau belum ada |
| `--repo PEMILIK/NAMA` | kirim ke dataset lain |
| `--pesan "teks"` | pesan commit di HuggingFace |

Skrip ini **idempoten**. Sebelum mengunggah, isi berkas lokal dibandingkan
dengan isi yang sudah ada di HuggingFace: sha256 untuk berkas yang disimpan
sebagai LFS, sha1 blob git untuk berkas teks. Berkas yang identik dilewati, dan
kalau tidak ada satu pun yang berubah tidak ada commit baru yang dibuat. Jadi
aman dijalankan berulang kali.

Skrip juga menyusun **kartu dataset** (`README.md` di HuggingFace) dari isi
berkas yang ada: tabel jumlah baris dan ukuran, catatan metodologi, dan blok
YAML `configs` yang memberi tiap parquet config sendiri supaya Dataset Viewer
bisa membukanya (tanpa itu viewer mencoba menyatukan skema yang berbeda-beda
dan gagal).

## Membaca lewat `hf://`

### Syarat

* **DuckDB 0.10.3 ke atas.** Dukungan `hf://` masuk di versi itu sebagai bagian
  ekstensi `httpfs`. `requirements.txt` repo ini sudah mensyaratkan
  `duckdb>=1.1.0`, jadi syarat ini terpenuhi.
* **Ekstensi `httpfs` harus terpasang dan dimuat.** DuckDB bisa memasangnya
  sendiri saat pertama kali dibutuhkan, tapi itu perlu koneksi ke
  `extensions.duckdb.org`. Di mesin yang jaringannya dibatasi, pemasangan
  otomatis ini gagal dan kueri `hf://` ikut gagal — sedangkan kueri ke berkas
  lokal tetap jalan.
* **Tidak perlu token** selama datasetnya publik.

Panggil sekali per koneksi:

```python
from src.data import siapkan_duckdb

con = duckdb.connect()
siapkan_duckdb(con)      # INSTALL httpfs; LOAD httpfs
```

`siapkan_duckdb()` sengaja tidak melempar error kalau `httpfs` gagal dipasang,
supaya pemakaian dengan berkas lokal tidak ikut mati hanya karena mesinnya
offline. Kalau sumbernya memang `hf`, kueri berikutnya yang akan mengeluh.

### Fungsi yang tersedia di `src/data.py`

| Fungsi | Hasil |
| --- | --- |
| `path_agregat(nama)` | path lokal **atau** URL `hf://`, mengikuti `ABD_SUMBER_DATA` |
| `path_agregat(nama, sumber="hf")` | selalu URL `hf://` |
| `path_zona(sumber=None)` | sama, untuk tabel zona |
| `hf_path_agregat(nama)` | URL `hf://` agregat, tanpa melihat variabel lingkungan |
| `hf_path_zona()` | URL `hf://` tabel zona |
| `hf_path_trips_penuh()` | URL `hf://` berkas 93 MB |
| `hf_repo()`, `hf_revisi()` | dataset dan revisi yang sedang dipakai |
| `siapkan_duckdb(con)` | pasang + muat `httpfs` |

Kueri di `src/queries.py` **tidak perlu diubah** untuk pindah sumber: fungsinya
sudah memanggil `path_agregat()`, dan `path_agregat()` sendiri yang memilih.
Yang perlu ditambahkan di sana hanya satu baris `siapkan_duckdb(con)` setelah
koneksi dibuat, supaya `httpfs` siap.

### Variabel lingkungan

| Variabel | Nilai | Bawaan |
| --- | --- | --- |
| `ABD_SUMBER_DATA` | `auto`, `lokal`, `hf` | `auto` |
| `ABD_HF_DATA_REPO` | `pemilik/nama` | `bagusromadon/nyc-taxi-audit-2026` |
| `ABD_HF_DATA_REVISION` | commit SHA | kosong = revisi terbaru |

`auto` berarti: pakai berkas lokal kalau ada di disk, selain itu jatuh ke
`hf://`. Jadi di laptop yang pipeline-nya sudah dijalankan, tidak ada yang
berubah dan tidak ada lalu lintas jaringan; di mesin yang berkasnya tidak ada —
termasuk Streamlit Community Cloud kalau agregatnya suatu saat tidak ikut
ter-commit — dashboard tetap jalan.

Di `cmd.exe`:

```
set ABD_SUMBER_DATA=hf
set ABD_HF_DATA_REVISION=<commit sha dari publish_data.py>
streamlit run app.py
```

### Mengunci revisi

Tanpa `ABD_HF_DATA_REVISION`, kueri membaca revisi terbaru dataset: angka di
dashboard bisa berubah diam-diam kalau datanya diunggah ulang. Dengan revisi
dikunci, URL-nya menjadi

```
hf://datasets/bagusromadon/nyc-taxi-audit-2026@<sha>/aggregated/agg_rute.parquet
```

dan hasilnya tetap sama selamanya. `scripts/publish_data.py` mencetak SHA
commit-nya setiap selesai mengunggah. Kunci revisi sebelum merekam video, biar
angka yang ditunjukkan tidak berubah di tengah jalan.

## Memeriksa cepat

Satu baris untuk memastikan `hf://` benar-benar bisa dibaca dari mesin ini:

```
python -c "import duckdb; con=duckdb.connect(); con.execute('INSTALL httpfs; LOAD httpfs'); print(con.execute(\"select count(*) from read_parquet('hf://datasets/bagusromadon/nyc-taxi-audit-2026/aggregated/agg_jam.parquet')\").fetchall())"
```

Jawaban yang benar: `[(744,)]`.
