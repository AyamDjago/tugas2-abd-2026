# Dokumen Arsitektur & Pitch Proposal Produk Data (Phase 1)

**Mata Kuliah:** Analisis Big Data  
**Target Check-in:** Pertemuan 10 (Diumumkan Pertemuan 8, repositori dibagikan Pertemuan 9)  
**Nama Tim:** [Tuliskan Nama Tim]  
**Topik / Judul Produk Data:** Dashboard Audit Tarif dan Durasi Rute Taksi Kuning NYC (Januari 2026)  

---

## 1. Problem Statement & Sasaran Pengguna (The Pitch)

### 1.1 Latar Belakang Masalah
Satu bulan operasional taksi kuning New York menghasilkan jutaan perjalanan. Pada rute yang sama (zona asal ke zona tujuan), tarif dan durasi bisa sangat berbeda tergantung jam dan jenis hari. Perbedaan ini tidak terlihat dari rata-rata bulanan dan sulit ditelusuri dengan spreadsheet karena kombinasi zona mencapai puluhan ribu pasangan. Data mentahnya juga mengandung baris tidak valid (tarif negatif, durasi nol atau negatif, jarak nol) yang perlu dibersihkan sebelum dibandingkan.

Dashboard interaktif dibutuhkan agar analis bisa memilih rute tertentu dan langsung melihat apakah perjalanan pada jam sibuk benar-benar lebih lama atau lebih mahal dibanding jam lengang, lengkap dengan ukuran sampel agar perbandingannya bisa dipercaya.

### 1.2 Target Pengguna (Target Audience)
Analis operasional taksi, misalnya staf analitik di regulator transportasi kota atau perusahaan armada, yang perlu menentukan pasangan zona mana yang layak diperiksa lebih lanjut karena selisih tarif atau durasinya mencolok antara jam sibuk dan jam lengang.

### 1.3 Nilai Tambah & Wawasan Utama
Setelah menggunakan dashboard, pengguna dapat:
- Membandingkan median tarif dan median durasi suatu rute antara jam sibuk dan jam lengang, dipisah hari kerja dan akhir pekan.
- Menemukan rute dengan selisih median terbesar (calon rute yang perlu diaudit), hanya dari rute dengan jumlah perjalanan yang cukup.
- Melihat pola volume, tarif, dan durasi per jam sepanjang hari.
- Mengetahui berapa persen perjalanan yang ditandai tidak valid, sehingga kualitas data ikut terlihat.

**Skenario demo:** Pengguna memilih zona asal, zona tujuan, dan jenis hari. Dashboard menampilkan median tarif dan durasi untuk jam sibuk dan jam lengang pada rute tersebut, beserta jumlah perjalanan di tiap kelompok.

---

## 2. Sumber Dataset & Skala Data

| Parameter | Keterangan |
|-----------|------------|
| **Nama Dataset** | NYC TLC Yellow Taxi Trip Records, Januari 2026 (salinan Parquet ZSTD di Hugging Face: `huyvu0510/nyc-taxi-trips-2026`) |
| **Sumber Resmi** | Data asli: https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page — salinan yang dipakai: https://huggingface.co/datasets/huyvu0510/nyc-taxi-trips-2026 |
| **Format Awal** | Parquet (kompresi ZSTD), satu file `my_data_zstd.parquet` |
| **Ukuran Data** | 60,5 MB terkompresi, **3.724.889 baris**, 20 kolom (memenuhi syarat >1 juta baris) |
| **Dimensi Waktu / Temporal** | 1–31 Januari 2026, granularitas per perjalanan (timestamp mikrodetik). File berisi sedikit baris di luar Januari (31 Des 2025 dan 1 Feb 2026) yang akan dibuang |
| **Fitur / Kolom Kunci** | `tpep_pickup_datetime`, `tpep_dropoff_datetime`, `pulocationid`, `dolocationid`, `trip_distance`, `fare_amount`, `total_amount` (+ tabel referensi nama zona TLC) |

---

## 3. Diagram Arsitektur Data & Aliran Informasi

```mermaid
flowchart TD
    A[Hugging Face Dataset<br/>my_data_zstd.parquet<br/>3,72 juta baris] -->|scripts/download_data.py<br/>revisi di-pin| B[data/raw/]
    Z[Tabel zona TLC<br/>taxi_zone_lookup.csv] --> B
    B --> C[Polars LazyFrame<br/>validasi tipe, filter Januari,<br/>flag tidak valid, fitur jam & jenis hari]
    C -->|Parquet olahan, kolom terpilih| D[data/processed/trips_clean.parquet<br/>3,72 juta baris, ~93 MB<br/>diabaikan .gitignore]
    D -->|scripts/aggregate_data.py| AG[data/aggregated/*.parquet<br/>5 tabel, ~5,7 MB<br/>ikut ter-commit]
    AG --> E[DuckDB In-Process<br/>median, agregasi per rute/jam]
    D -.->|hanya untuk box plot / drill-down| E
    E -->|Hasil ringkas Polars DataFrame| F[Streamlit Caching Layer<br/>@st.cache_data]
    F --> G[Sidebar Filter:<br/>zona asal/tujuan, jenis hari, metrik tarif]
    G --> H[Kartu KPI, grafik per jam Plotly,<br/>tabel rute berpaginasi]
    H --> I[HuggingFace Spaces Live Web App<br/>Docker, port 8501]
```

Urutan pemrosesan: Polars dipakai sekali di tahap persiapan (offline / saat build) untuk membersihkan data dan menulis Parquet olahan. DuckDB kemudian membaca Parquet olahan itu setiap kali pengguna mengubah filter, dan Streamlit menyimpan hasil kuerinya di cache.

---

## 4. Rencana Pemrosesan Data & Strategi Caching

### 4.1 Peran DuckDB (SQL Engine)
- **Pembacaan data:** DuckDB membaca langsung `data/processed/trips_clean.parquet` dengan `read_parquet()` tanpa memuat seluruh file ke memori Python. Hanya kolom yang dipakai kueri yang dibaca (projection pushdown) dan filter zona/jenis hari didorong ke pemindaian (filter pushdown).
- **Operasi analitik berat yang didelegasikan ke DuckDB:**
  - `median()` / `quantile_cont()` tarif dan durasi per rute, dikelompokkan jam sibuk vs jam lengang dan hari kerja vs akhir pekan.
  - Agregasi per jam (0–23): jumlah perjalanan, median tarif, median durasi.
  - Peringkat rute dengan selisih median terbesar (`HAVING COUNT(*) >= n_minimum`), memakai `ORDER BY ... LIMIT` untuk tabel berpaginasi.
  - `JOIN` dengan tabel zona agar ID lokasi tampil sebagai nama zona dan borough.
- Fungsi di `src/queries.py` diadaptasi dari template (`query_agregasi_temporal`, `query_top_n`, dll.) dengan kolom taksi menggantikan `nilai_metrik` / `wilayah`.

### 4.2 Peran Polars (Transformasi Data)
Dijalankan sekali oleh skrip persiapan (`scripts/prepare_data.py`) memakai LazyFrame + `sink_parquet`:
- Validasi dan casting tipe: timestamp, ID zona ke `Int16`, serta uang, jarak, dan durasi ke
  `Float32` untuk menghemat ruang (sudah diterapkan di kode; menghemat sekitar 14 MB).
- Filter waktu: hanya `tpep_pickup_datetime` antara 2026-01-01 00:00 dan 2026-01-31 23:59:59.
- Fitur turunan: `durasi_menit`, `jam_pickup`, `hari_minggu`, `jenis_hari` (hari kerja / akhir pekan), `is_jam_sibuk`.
- Kolom `is_valid` yang menandai baris tidak valid (lihat aturan di 4.4). Baris tidak valid tidak dihapus agar persentasenya bisa ditampilkan, tetapi dikecualikan dari perbandingan median.
- Menulis Parquet olahan yang hanya berisi kolom kerja.
- Di sisi dashboard, Polars juga dipakai untuk moving average per jam (`hitung_moving_average_polars`) dan deteksi pencilan IQR (`deteksi_anomali_iqr_polars`) pada hasil agregasi yang sudah kecil.

### 4.3 Strategi Optimasi Memori & Caching Streamlit
- Setiap fungsi kueri dibungkus `@st.cache_data`, dengan nilai filter (zona asal, zona tujuan, jenis hari, metrik tarif) dan revisi dataset sebagai argumen sehingga menjadi bagian dari kunci cache. Mengubah filter ke kombinasi yang pernah dipilih tidak memicu kueri ulang.
- Koneksi DuckDB dibuat sekali dengan `@st.cache_resource`.
- Yang disimpan di cache hanya hasil agregasi (puluhan sampai ribuan baris), bukan dataset 3,7 juta baris. Tidak ada data mentah di `st.session_state`.
- Tabel rincian memakai pagination (`LIMIT/OFFSET`) agar tidak mengirim ribuan baris ke browser.
- Waktu muat awal (cold start) diuji di HF Spaces gratis pada Phase 3; target di bawah 10 detik untuk tampilan pertama.

### 4.4 Aturan Pengolahan & Kualitas Data
- **Rentang tanggal:** berdasarkan waktu penjemputan, Januari 2026 saja.
- **Ditandai tidak valid** (`is_valid = false`) jika salah satu berlaku: durasi ≤ 0 menit atau > 180 menit, `trip_distance` ≤ 0 atau > 100 mil, `fare_amount` ≤ 0 atau `total_amount` ≤ 0 (data memang berisi nilai negatif, misalnya `fare_amount` minimum −2.555,2), atau zona tidak dikenal (ID 264/265). Ambang ini usulan awal dan dapat diubah setelah eksplorasi.
- **Jam sibuk (usulan, perlu keputusan tim):** hari kerja pukul 07:00–09:59 dan 16:00–19:59. Akhir pekan tidak memiliki jam sibuk pada definisi ini, sehingga perbandingan akhir pekan dapat memakai siang (11:00–18:59) vs lainnya.
- **Ukuran sampel:** jumlah perjalanan per kelompok selalu ditampilkan. Rute dengan kurang dari 30 perjalanan per kelompok tidak dimasukkan ke peringkat selisih.

### 4.5 Strategi Penyediaan Data untuk Deployment

Ini persoalan yang harus diputuskan sebelum Phase 3, bukan saat deployment:
`trips_clean.parquet` berukuran sekitar 93 MB dan diabaikan `.gitignore`, jadi
berkas itu **tidak ikut ter-push**. `Dockerfile` hanya menyalin isi repo
(`COPY . .`), sehingga tanpa penanganan khusus aplikasi di HuggingFace Spaces
akan hidup tanpa data sama sekali.

**Keputusan: dua lapis data, dengan satu pintu akses.**

1. **Satu pintu akses (`src/data.py`).** Hanya modul ini yang tahu di mana data
   berada. `src/queries.py` dan `app.py` memanggil `path_agregat(nama)` atau
   `path_trips_penuh()`, dan tidak pernah menulis path data langsung. Kalau
   strategi penyimpanan berubah, yang berubah hanya satu berkas ini, bukan
   kueri dan UI.

2. **Lapis agregat ikut dibawa repo.** `scripts/aggregate_data.py` menghasilkan
   lima tabel di `data/aggregated/` dengan total sekitar **5,7 MB**, yaitu 6%
   dari berkas barisnya. Seluruh kartu KPI, grafik per jam, peta zona, dan tabel
   rute pada rencana tampilan di bagian 5 bisa dilayani dari sini. Karena
   sekecil itu, berkas ini dikecualikan di `.gitignore` dan ikut ter-commit,
   sehingga Space tidak perlu mengunduh apa pun saat start dan cold start tidak
   menanggung ongkos unduhan. Ini juga penerapan langsung prinsip "data seukuran
   grafik": yang dikirim ke browser selalu hasil agregasi, tidak pernah 3,7 juta
   baris.

3. **Lapis baris mentah menyusul bila perlu.** Hanya fitur yang benar-benar
   butuh baris per perjalanan, misalnya box plot distribusi di Tab 2, yang
   menyentuh `trips_clean.parquet`. Bila fitur itu jadi dipakai, berkasnya
   diunggah ke HuggingFace Dataset repo milik tim dan ditarik lewat
   `hf_hub_download` dengan revisi dikunci — mekanisme yang sama persis dengan
   `scripts/download_data.py`. `src/data.py` sudah menyiapkan jalurnya lewat
   variabel lingkungan `ABD_HF_DATA_REPO` dan `ABD_HF_DATA_REVISION`. Unduhan
   itu dilakukan **saat build image**, bukan saat startup, supaya tidak dibayar
   ulang setiap kali Space restart.

**Kenapa bukan cara lain.** Mengecilkan berkas barisnya tidak menyelesaikan
masalah: Float32 menurunkannya dari 107 MB ke 93 MB, membuang kolom turunan ke
69 MB, dan membuang nama zona ke 62 MB — masih terlalu besar untuk repo dan
mengorbankan kenyamanan kueri. Git LFS menambah ketergantungan dan melanggar
semangat aturan "jangan commit dataset". Menjalankan pembersihan saat build
Docker membuat setiap rebuild mengunduh ulang 60 MB data mentah dan berisiko
kehabisan waktu build.

**Batas yang diterima.** Median tidak bisa dijumlahkan, sehingga median pada
rentang tanggal sembarang yang dihitung dari `agg_rute_harian` bersifat
hampiran. Rinciannya ada di `data/README.md` bagian Lapis Agregat.

---

## 5. Rencana Tampilan Dashboard (Wireframe & Fitur UI)

Alur halaman: **Filter → kartu indikator → visual utama → tabel rincian**

1. **Header & Key Metrics KPI:**
   - 4 kartu metrik: jumlah perjalanan valid, median tarif, median durasi (menit), dan persentase baris tidak valid. Kartu tarif dan durasi menampilkan delta jam sibuk vs jam lengang.
2. **Filter Interaktif (Sidebar):**
   - Zona asal dan zona tujuan (selectbox dengan nama zona, opsi "Semua"), jenis hari (hari kerja / akhir pekan / semua), metrik tarif (`fare_amount` atau `total_amount`), dan slider rentang tanggal dalam Januari 2026.
3. **Panel Visualisasi Utama:**
   - **Tab 1 — Pola per Jam:** line chart jumlah perjalanan, median tarif, dan median durasi per jam (0–23), dengan area jam sibuk diberi warna latar dan moving average.
   - **Tab 2 — Perbandingan Rute:** bar chart berdampingan median tarif dan durasi jam sibuk vs jam lengang untuk rute terpilih, plus box plot distribusinya dan jumlah perjalanan per kelompok.
   - **Tab 3 — Peta Zona:** choropleth zona taksi NYC berdasarkan jumlah penjemputan atau median durasi (opsional, memakai shapefile/GeoJSON zona TLC).
   - **Tab 4 — Tabel Rincian Rute:** tabel berpaginasi berisi rute dengan selisih median terbesar (zona asal, zona tujuan, n jam sibuk, n jam lengang, median masing-masing, selisih), dengan tombol download ringkasan CSV.

```
+-------------------------------------------------------------+
| Sidebar        |  Audit Tarif & Durasi Rute Taksi NYC        |
| Zona asal  [v] |  [Perjalanan] [Median tarif] [Median durasi]|
| Zona tujuan[v] |  [% tidak valid]                            |
| Jenis hari [v] |---------------------------------------------|
| Metrik tarif   |  Tab: Pola per Jam | Perbandingan Rute |    |
|  (o) fare      |       Peta Zona | Tabel Rincian             |
|  ( ) total     |  [ grafik utama ]                           |
| Tanggal [==]   |  [ tabel rute berpaginasi ]                 |
+-------------------------------------------------------------+
```

---

## 6. Pembagian Tugas & Tanggung Jawab Anggota Tim

| Anggota Tim | Tanggung Jawab Utama di Phase 1 - 4 |
|-------------|-------------------------------------|
| Bagus Romadon (Peran A) | Sumber dan skema di `data/README.md`, skrip unduh, validasi dan transformasi Polars (`scripts/prepare_data.py`), aturan kualitas data, pra-agregasi (`scripts/aggregate_data.py`), dan lapisan akses data (`src/data.py`) |
| Afzal Raditya Dharma (Peran B) | Kueri DuckDB di `src/queries.py`, strategi caching, filter sidebar, dan visualisasi Streamlit/Plotly |
| Muhammad Hilman Al Hazmi (Peran C) | Dockerfile, pengujian integrasi, deployment dan uji cold start di HF Spaces, video demo. Jika tim hanya dua orang, tugas ini dibagi bersama |

Setiap anggota bekerja di branch masing-masing dan membuka pull request dari akun GitHub sendiri, lalu meninjau PR rekan, agar riwayat commit per individu terlihat.

**Tahapan:**
- **P10:** Check-in pitch, dataset, wireframe, arsitektur, dan peran (dokumen ini).
- **P11:** Pipeline Polars dan query engine DuckDB dengan caching.
- **P12:** Prototipe Streamlit live di Hugging Face Spaces (staging).
- **Minggu 14:** Aplikasi final, README final, video demo 3–5 menit, dan presentasi.
