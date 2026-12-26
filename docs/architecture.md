# Dokumen Arsitektur & Pitch Proposal Produk Data (Phase 1)

**Mata Kuliah:** Analisis Big Data  
**Target Check-in:** Pertemuan 10 (Diumumkan Pertemuan 8, repositori dibagikan Pertemuan 9)  
**Nama Tim:** [Tuliskan Nama Tim]  
**Topik / Judul Produk Data:** Dashboard Audit Tarif dan Durasi Rute Taksi Kuning NYC (Januari 2026)

---

## 1. Problem Statement & Sasaran Pengguna (The Pitch)

### 1.1 Latar Belakang Masalah
Satu bulan operasional taksi kuning New York menghasilkan jutaan perjalanan. Pada rute yang sama (zona asal ke zona tujuan), tarif dan durasi bisa sangat berbeda tergantung jam dan jenis hari. Perbedaan ini tidak terlihat dari rata-rata bulanan dan sulit ditelusuri dengan spreadsheet karena kombinasi zona mencapai puluhan ribu pasangan. Data mentahnya juga mengandung baris tidak valid (tarif negatif, durasi nol atau negatif, jarak nol) yang perlu dibersihkan sebelum dibandingkan.

Dashboard interaktif dibutuhkan agar analis bisa memilih rute tertentu dan langsung melihat seberapa jauh perjalanan pada jam padat lebih lama atau lebih mahal dibanding jam lengang, lengkap dengan ukuran sampel agar perbandingannya bisa dipercaya.

Satu catatan penting yang lahir dari eksplorasi data ini: definisi "jam sibuk" yang kami pakai di awal, yaitu pagi 07:00–09:59 dan sore 16:00–19:59, **tidak didukung data**. Pukul 07:00 justru termasuk jam lancar, sedangkan jam termacet adalah 15:00 dan 11:00 yang semula tidak terhitung. Kemacetan Januari 2026 berbentuk satu blok panjang sepanjang jam kerja, bukan dua puncak. Karena itu produk ini memakai istilah **jam padat** dengan batas yang diturunkan dari data, dan hal itu dijelaskan di bagian 4.4.

### 1.2 Target Pengguna (Target Audience)
Analis operasional taksi, misalnya staf analitik di regulator transportasi kota atau perusahaan armada, yang perlu menentukan pasangan zona mana yang layak diperiksa lebih lanjut karena selisih tarif atau durasinya mencolok antara jam padat dan jam lengang.

### 1.3 Nilai Tambah & Wawasan Utama
Setelah menggunakan dashboard, pengguna dapat:
- Membandingkan median tarif dan median durasi suatu rute antara jam padat dan jam lengang, dipisah hari kerja dan akhir pekan.
- Menemukan rute dengan selisih median terbesar (calon rute yang perlu diaudit), hanya dari rute dengan jumlah perjalanan yang cukup.
- Melihat pola volume, tarif, dan durasi per jam sepanjang hari.
- Mengetahui berapa persen perjalanan yang ditandai tidak valid, sehingga kualitas data ikut terlihat.

**Skenario demo:** Pengguna memilih zona asal, zona tujuan, dan jenis hari. Dashboard menampilkan median tarif dan durasi untuk jam padat dan jam lengang pada rute tersebut, beserta jumlah perjalanan di tiap kelompok. Contoh nyata dari data: rute JFK Airport menuju Times Sq/Theatre District pada hari kerja bermedian 40,0 menit saat lengang dan 58,3 menit saat padat.

### 1.4 Pertanyaan Analitik yang Dijawab Dashboard
1. Berapa jumlah perjalanan valid pada rute yang dipilih selama Januari 2026?
2. Berapa median tarif dan durasi pada rute tersebut, dengan `fare_amount` sebagai metrik tarif utama?
3. Bagaimana jumlah perjalanan, median tarif, median durasi, dan median kecepatan berubah menurut jam penjemputan?
4. Pada rute yang sama, bagaimana median tarif dan durasi berbeda antara jam padat dan jam lengang?
5. Apakah perbedaan jam padat dan lengang berubah antara hari kerja dan akhir pekan?
6. Rute mana yang memiliki selisih median tarif atau durasi terbesar, setelah memenuhi jumlah sampel minimum pada kedua kelompok?
7. Berapa jumlah perjalanan valid dan tidak valid serta persentasenya?

### 1.5 Rencana Kueri dan Keluaran Analitik (Peran B)

| Analisis | Sumber agregat | Filter atau pengelompokan | Keluaran kueri |
|----------|-----------------|---------------------------|----------------|
| KPI Januari | `rute`, `kualitas` | Seluruh Januari 2026 | Jumlah perjalanan valid; median tarif/durasi yang tersedia pada grain data; jumlah dan persentase perjalanan tidak valid |
| Perbandingan satu rute | `rute` | Zona asal/tujuan dan jenis hari; bandingkan `is_jam_padat` benar/salah | Nama zona, jumlah perjalanan per kelompok, median tarif dan durasi, serta persentil untuk box plot |
| Peringkat rute | `rute` | Pasangan zona dan jenis hari; minimal 30 perjalanan pada tiap kelompok kepadatan | Jumlah sampel, median tarif/durasi per kelompok, selisih median bertanda dan absolut |
| Tren harian rute | `rute_harian` | Tanggal, pasangan zona, dan kelompok kepadatan | Tanggal, jumlah perjalanan, median tarif dan durasi per hari |
| Pola per jam | `jam` | Tanggal, jam penjemputan, jenis hari, dan kepadatan | Jumlah perjalanan, median tarif/durasi, dan median kecepatan |
| Kualitas data | `kualitas` | Seluruh baris, sebelum filter validitas | Jumlah total, valid, tidak valid, dan persentasenya |

Path setiap berkas diambil melalui `src.data.path_agregat(nama)`. Kueri membaca agregat yang sudah disiapkan, memakai `fare_amount` sebagai pilihan tarif utama, dan tidak membuat median baru dari nilai median kelompok. Dashboard tidak menyediakan slider rentang tanggal karena agregat rute berisi ringkasan Januari penuh dan median tidak dapat digabungkan dengan tepat antar tanggal.

**Catatan kontrak KPI:** `agg_rute` menyimpan median per rute, jenis hari, dan status kepadatan. Dari grain ini jumlah perjalanan valid Januari dapat dijumlahkan tepat, tetapi median tarif atau durasi untuk seluruh perjalanan Januari tidak dapat dihitung ulang secara tepat. Jangan memakai median dari kolom median sebagai KPI global. Jika KPI median global tetap diperlukan, pipeline perlu menyediakan agregat KPI khusus yang menghitung median langsung dari seluruh baris valid.

**Pengukuran waktu kueri (lokal):** Pengukuran dilakukan pada berkas agregat final dengan koneksi DuckDB in-memory. Setiap kueri dijalankan lima kali; angka di bawah adalah median waktu dinding termasuk konversi hasil ke Polars. Hasil bersifat indikatif untuk lingkungan lokal ini, bukan jaminan waktu di server deployment.

| Kueri | Parameter contoh | Baris hasil | Median waktu (ms) |
|-------|------------------|------------:|-----------------:|
| Ringkasan rute | Asal 161, tujuan 236 | 4 | 12.19 |
| Perbandingan jam rute | Asal 161, tujuan 236, hari kerja | 2 | 11.91 |
| Peringkat rute | Asal 161, tujuan 236 | 2 | 13.16 |
| Pola per jam | 15 Januari 2026 | 24 | 2.20 |
| Tren harian rute | Asal 161, tujuan 236 | 62 | 5.33 |
| Ringkasan kualitas | Seluruh Januari | 1 | 2.13 |

Pilihan zona (260 baris) dibaca terpisah untuk mengisi filter dashboard.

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
    D -->|scripts/aggregate_data.py| AG[data/aggregated/*.parquet<br/>5 tabel, ~8,7 MB<br/>median + persentil<br/>ikut ter-commit]
    AG --> E[DuckDB In-Process<br/>baca agregat, filter, peringkat]
    D -.->|tidak dipakai dashboard;<br/>hanya analisis sekali jalan| E
    E -->|Hasil ringkas Polars DataFrame| F[Streamlit Caching Layer<br/>@st.cache_data]
    F --> G[Sidebar Filter:<br/>zona asal/tujuan, jenis hari, metrik tarif]
    G --> H[Kartu KPI, grafik per jam Plotly,<br/>tabel rute berpaginasi]
    H --> I[Streamlit Community Cloud<br/>requirements.txt, app.py]
```

Urutan pemrosesan: Polars membersihkan data, lalu DuckDB membuat lima berkas agregat. Dashboard membaca berkas agregat melalui `src.data.path_agregat(nama)`. DuckDB menerapkan filter pada agregat dan Streamlit menyimpan hasil kueri ringkas di cache.

---

## 4. Rencana Pemrosesan Data & Strategi Caching

### 4.1 Peran DuckDB (SQL Engine)
- **Pembacaan data:** dashboard membaca `agg_rute`, `agg_rute_harian`, `agg_jam`, `agg_zona`, dan `agg_kualitas` sebagai Parquet melalui `path_agregat()` di `src/data.py`. Kueri tidak membaca data perjalanan mentah.
- **Operasi analitik di dashboard:**
  - Filter pasangan zona dan jenis hari pada `agg_rute`, lalu tampilkan nilai median dan persentil yang sudah dihitung pipeline.
  - Susun perbandingan jam padat dan lengang, serta peringkat rute dengan minimal 30 perjalanan valid per kelompok.
  - Baca tren per hari dari `agg_rute_harian` dan `agg_jam`, serta hitung KPI kualitas dari seluruh baris di `agg_kualitas`.
  - Urutkan dan batasi tabel hasil dengan `ORDER BY ... LIMIT`.
- Median dan persentil dibuat sekali oleh `scripts/aggregate_data.py`. Kueri dashboard tidak menghitung median baru dari median kelompok, dan tidak memerlukan join tabel zona karena nama zona serta borough sudah ada di agregat.

### 4.2 Peran Polars (Transformasi Data)
Dijalankan sekali oleh skrip persiapan (`scripts/prepare_data.py`) memakai LazyFrame + `sink_parquet`:
- Validasi dan casting tipe: timestamp, ID zona ke `Int16`, serta uang, jarak, dan durasi ke
  `Float32` untuk menghemat ruang (sudah diterapkan di kode; menghemat sekitar 14 MB).
- Filter waktu: hanya `tpep_pickup_datetime` antara 2026-01-01 00:00 dan 2026-01-31 23:59:59.
- Fitur turunan: `durasi_menit`, `kecepatan_mph`, `tarif_per_mil`, `jam_pickup`, `hari_minggu`, `jenis_hari` (hari kerja / akhir pekan), `is_jam_padat`.
- Kolom `is_valid` yang menandai baris tidak valid (lihat aturan di 4.4). Baris tidak valid tidak dihapus agar persentasenya bisa ditampilkan, tetapi dikecualikan dari perbandingan median.
- Menulis Parquet olahan yang hanya berisi kolom kerja.
- Di sisi dashboard, Polars juga dipakai untuk moving average per jam (`hitung_moving_average_polars`) dan deteksi pencilan IQR (`deteksi_anomali_iqr_polars`) pada hasil agregasi yang sudah kecil.

### 4.3 Strategi Optimasi Memori & Caching Streamlit
- Setiap fungsi kueri dibungkus `@st.cache_data`, dengan nilai filter (zona asal, zona tujuan, jenis hari, metrik tarif) dan revisi dataset sebagai argumen sehingga menjadi bagian dari kunci cache. Mengubah filter ke kombinasi yang pernah dipilih tidak memicu kueri ulang.
- Koneksi DuckDB dibuat sekali dengan `@st.cache_resource`.
- Yang disimpan di cache hanya hasil agregasi (puluhan sampai ribuan baris), bukan dataset 3,7 juta baris. Tidak ada data mentah di `st.session_state`.
- Tabel rincian memakai pagination (`LIMIT/OFFSET`) agar tidak mengirim ribuan baris ke browser.
- Waktu muat awal (cold start) diuji di Streamlit Community Cloud pada Phase 3; target di bawah 10 detik untuk tampilan pertama.

### 4.4 Aturan Pengolahan & Kualitas Data
- **Rentang tanggal:** berdasarkan waktu penjemputan, Januari 2026 saja.
- **Ditandai tidak valid** (`is_valid = false`) jika salah satu berlaku: durasi ≤ 0 menit atau > 180 menit, `trip_distance` ≤ 0 atau > 100 mil, `fare_amount` ≤ 0 atau `total_amount` ≤ 0 (data memang berisi nilai negatif, misalnya `fare_amount` minimum −2.555,2), atau zona tidak dikenal (ID 264/265). Ambang ini usulan awal dan dapat diubah setelah eksplorasi.
- **Jam padat (sudah final, diturunkan dari data):** hari kerja **08:00–19:59**, akhir pekan **11:00–20:59**. Aturan penentuannya: jam padat adalah jam yang kecepatan median perjalanannya berada di bawah median hari itu (hari kerja 9,08 mph, akhir pekan 10,22 mph). Kolomnya bernama `is_jam_padat`.

  Definisi ini menggantikan usulan awal "jam sibuk" pagi 07:00–09:59 dan sore 16:00–19:59, yang tidak lolos uji. Pukul 07:00 bergerak 10,51 mph sementara pukul 15:00 hanya 7,69 mph. Bahkan jendela surcharge resmi TLC (16:00–19:59) ketika dibandingkan dengan siang hari kerja (10:00–15:59) justru **0,87 menit lebih cepat** per rute, dengan hanya 28,5% rute yang lebih lama. Dibandingkan per rute pada ambang 30 perjalanan, definisi baru jauh lebih tajam: hari kerja +4,68 menit dengan 98,1% rute lebih lama, akhir pekan +3,46 menit dengan 98,8% rute lebih lama, berbanding +2,18 menit dan 84,6% pada definisi lama.

- **Metrik tarif utama (sudah final): `fare_amount`.** `total_amount` tersedia sebagai pilihan tetapi bukan angka utama, karena kolom `extra` pada data mentah melonjak dari sekitar 0,65 USD menjadi sekitar 2,4 USD persis pada 16:00–19:59 hari kerja akibat surcharge resmi TLC. Memakai `total_amount` membuat kesimpulan "jam padat lebih mahal" benar dengan sendirinya (93,8% rute, berbanding 53,5% dengan `fare_amount`).
- **Ukuran sampel:** jumlah perjalanan per kelompok selalu ditampilkan. Rute dengan kurang dari 30 perjalanan per kelompok tidak dimasukkan ke peringkat selisih.

### 4.5 Strategi Penyediaan Data untuk Deployment

Ini persoalan yang harus diputuskan sebelum Phase 3, bukan saat deployment:
`trips_clean.parquet` berukuran sekitar 93 MB dan diabaikan `.gitignore`, jadi
berkas itu **tidak ikut ter-push**. Streamlit Community Cloud hanya membaca
isi repo GitHub (begitu pula `Dockerfile` lokal hanya menjalankan `COPY . .`),
sehingga tanpa penanganan khusus aplikasi di Streamlit Community Cloud

**Keputusan: dua lapis data, dengan satu pintu akses.**

1. **Satu pintu akses (`src/data.py`).** Hanya modul ini yang tahu di mana data
   berada. `src/queries.py` dan `app.py` memanggil `path_agregat(nama)` atau
   `path_trips_penuh()`, dan tidak pernah menulis path data langsung. Kalau
   strategi penyimpanan berubah, yang berubah hanya satu berkas ini, bukan
   kueri dan UI.

2. **Lapis agregat ikut dibawa repo.** `scripts/aggregate_data.py` menghasilkan
   lima tabel di `data/aggregated/` dengan total sekitar **8,7 MB**, yaitu 9%
   dari berkas barisnya. Karena sekecil itu, berkas ini dikecualikan di
   `.gitignore` dan ikut ter-commit, sehingga Space tidak perlu mengunduh apa pun
   saat start dan cold start tidak menanggung ongkos unduhan. Ini penerapan
   langsung prinsip "data seukuran grafik": yang dikirim ke browser selalu hasil
   agregasi, tidak pernah 3,7 juta baris.

3. **Seluruh tampilan dashboard dilayani lapis agregat, termasuk box plot.**
   Box plot hanya membutuhkan lima angka, bukan jutaan baris, sehingga `agg_rute`
   menyimpan persentil 10, 25, 75, dan 90 untuk durasi dan tarif. Tambahan itu
   berharga 2,3 MB dan menghapus satu-satunya alasan membawa berkas 93 MB ke
   deployment. Akibatnya **tidak ada HuggingFace Dataset repo tambahan yang perlu dibuat,
   `Dockerfile` opsional lokal tidak perlu disentuh, dan tidak ada unduhan saat build maupun saat
   start**. `src/data.py` tetap menyediakan `path_trips_penuh()` beserta jalur
   unduh lewat `ABD_HF_DATA_REPO` dan `ABD_HF_DATA_REVISION`, tetapi itu untuk
   analisis sekali jalan di laptop, bukan untuk dashboard.

**Kenapa bukan cara lain.** Mengecilkan berkas barisnya tidak menyelesaikan
masalah: Float32 menurunkannya dari 107 MB ke 93 MB, membuang kolom turunan ke
69 MB, dan membuang nama zona ke 62 MB — masih terlalu besar untuk repo dan
mengorbankan kenyamanan kueri. Git LFS menambah ketergantungan dan melanggar
semangat aturan "jangan commit dataset". Menjalankan pembersihan saat build
deployment cloud membuat setiap rebuild mengunduh ulang 60 MB data mentah dan berisiko
kehabisan waktu build.

**Konsekuensi untuk rancangan tampilan.** Median tidak bisa dijumlahkan, jadi
dashboard tidak menyediakan slider rentang tanggal sembarang. KPI dan perbandingan
jam padat selalu mencakup seluruh Januari 2026 dan dibaca dari `agg_rute`, sedangkan
tren harian dibaca per hari dari `agg_rute_harian` dan `agg_jam`. Dengan begitu
tidak ada satu pun angka hampiran di dashboard, dan setiap angka bisa dipertanggungjawabkan
saat presentasi. Rinciannya di `data/README.md` bagian Lapis Agregat.

---

## 5. Rencana Tampilan Dashboard (Wireframe & Fitur UI)

```text
+-----------------------------------------------------------------------------------+
| [SIDEBAR: FILTER]            |  DASHBOARD AUDIT TARIF & DURASI RUTE TAKSI NYC     |
|                              |  Periode: Januari 2026                             |
| - Rentang Tanggal            +----------------------------------------------------+
| - Kategori Jam Sibuk         | [KPI 1]        [KPI 2]       [KPI 3]      [KPI 4]  |
|   (Sibuk / Lengang / Semua)  | Total Trip     Median Tarif  Median       Median   |
| - Zona Asal (PULocationID)   | Valid          (fare_amount) Durasi       Total    |
| - Zona Tujuan (DOLocationID) |                              (Menit)      Bayar    |
|                              +----------------------------------------------------+
| [Tombol: Terapkan Filter]    | [Tab 1: Audit Rute] [Tab 2: Jam Sibuk] [Tab 3: Data]|
| *(Dibungkus st.form)*        |                                                    |
|                              |  +----------------------------------------------+  |
|                              |  | Grafik Utama (Plotly Interactive Chart)      |  |
|                              |  | - Bar/Scatter Perbandingan Tarif vs Durasi   |  |
|                              |  | - Box Plot Distribusi Jam Sibuk vs Lengang   |  |
|                              |  +----------------------------------------------+  |
+-----------------------------------------------------------------------------------+

1. **Header & Key Metrics KPI:**
   - 4 Kartu metrik ringkasan (st.metric) di bagian atas: Total Perjalanan Valid, Median Tarif Argo (fare_amount), Median Durasi Perjalanan (menit), dan Median Total Pembayaran (total_amount) sebagai pembanding.
2. **Filter Interaktif (Sidebar):**
   - Kontrol filter terpusat di st.sidebar yang dibungkus dalam st.form (agar memicu satu kali rerun saat tombol ditekan): pemilih rentang tanggal (1–31 Januari 2026), filter kategori jam sibuk (hari kerja 07:00–10:00 & 16:00–20:00 vs lengang), serta filter zona asal (PULocationID) dan zona tujuan (DOLocationID).
3. **Panel Visualisasi Utama:**
   - **Tab 1 — Audit Tarif & Durasi per Rute:** Bar chart rute terpadat (minimal 30 perjalanan) dan scatter plot hubungan durasi terhadap median tarif untuk mendeteksi anomali tarif rute.
   - **Tab 2 — Perbandingan Jam Sibuk vs Lengang:** Box plot distribusi tarif dan durasi antara jam sibuk hari kerja dan jam lengang, disertai tren harian Januari 2026.
   - **Tab 3 — Tabel Data Detail:** Tampilan cuplikan ringkasan agregasi per rute (st.dataframe dengan LIMIT) beserta opsi unduh ringkasan CSV (st.download_button).

---

## 6. Pembagian Tugas & Tanggung Jawab Anggota Tim

| Anggota Tim | Tanggung Jawab Utama di Phase 1 - 4 |
|-------------|-------------------------------------|
| Bagus Romadon (Peran A) | Sumber dan skema di `data/README.md`, skrip unduh, validasi dan transformasi Polars (`scripts/prepare_data.py`), aturan kualitas data, pra-agregasi (`scripts/aggregate_data.py`), dan lapisan akses data (`src/data.py`) |
| Afzal Raditya Dharma (Peran B) | Kueri DuckDB di `src/queries.py`, strategi caching, filter sidebar, dan visualisasi Streamlit/Plotly |
| Muhammad Hilman Al Hazmi (Peran C) | `Dockerfile` (opsional lokal), `requirements.txt`/CI, pengujian integrasi, deployment dan uji cold start di Streamlit Community Cloud, video demo. |

Setiap anggota bekerja di branch masing-masing dan membuka pull request dari akun GitHub sendiri, lalu meninjau PR rekan, agar riwayat commit per individu terlihat.

**Tahapan:**
- **P10:** Check-in pitch, dataset, wireframe, arsitektur, dan peran (dokumen ini).
- **P11:** Pipeline Polars dan query engine DuckDB dengan caching.
- **P12:** Prototipe Streamlit live di Streamlit Community Cloud.
- **Minggu 14:** Aplikasi final, README final, video demo 3–5 menit, dan presentasi.
