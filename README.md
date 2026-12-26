# Tugas 2: Data Product — Dashboard Analitik Interaktif

Template repositori tim untuk **Tugas 2** mata kuliah **Analisis Big Data** (S1 Teknik Informatika / Sistem Informasi).

---

## Informasi Umum

| Parameter | Keterangan |
|-----------|------------|
| **Tipe Tugas** | Kelompok (2–3 Mahasiswa) |
| **Diumumkan** | Pertemuan 8 (Phase 1); repositori dibagikan Pertemuan 9 |
| **Platform Pengumpulan** | GitHub (fork dari [`UMM-GURU/tugas2-abd-2026`](https://github.com/UMM-GURU/tugas2-abd-2026)) & Streamlit Community Cloud |
| **Bobot Penilaian** | 30% dari Nilai Akhir Mata Kuliah (Sub-CPMK 3 dan 4) |
| **Deadline Final** | Minggu 14 |

---

## Jenis Data

- Data **tabular** (CSV/Parquet), minimal >1 juta baris atau >500 MB, dengan kolom waktu dan kategori/wilayah.
- Data **teks** (ulasan, tweet, berita) boleh, asalkan tiap baris punya metadata (waktu, kategori/wilayah) dan dihitung per dokumen.
- Pemrosesan NLP (sentimen, topik, kata kunci) dilakukan **offline**; dashboard hanya membaca hasilnya dalam Parquet.
- Korpus teks murni tanpa metadata **tidak diterima**.

---

## Tahapan Milestone Pengerjaan (Incremental Milestones)

| Fase | Diberikan | Target Check-in | Deliverable Utama |
|------|:---------:|:---------------:|-------------------|
| **Phase 1: Pitch dan Architecture** | Pertemuan 8 | Pertemuan 10 | Pembentukan tim, fork repositori dan pengisian `identitas.md`, pengajuan proposal topik dan skema arsitektur data di `docs/architecture.md`. |
| **Phase 2: Data Pipeline dan Query Engine** | Pertemuan 10 | Pertemuan 11 | Integrasi DuckDB/Polars backend, skrip ekstraksi data dan caching efisien siap dihubungkan ke Streamlit. |
| **Phase 3: Streamlit UI dan Deploy** | Pertemuan 11 | Pertemuan 12 | Prototype dashboard live di Streamlit Community Cloud, CI hijau di GitHub Actions, pengujian interaktivitas widget dan chart Plotly. |
| **Final Release dan Presentasi** | Pertemuan 12 | Minggu 14 | Final deployment production, video presentasi 3–4 menit, penyelesaian laporan `README.md`. Tautan video dan dashboard di README paling lambat Minggu 14 (lihat **Video Presentasi**). Tidak ada presentasi di kelas. |

---

## Persiapan GitHub

### 1. Fork Repositori Tugas (oleh satu anggota)

Anggota yang berperan **Repo & Deploy Maintainer** melakukan fork repositori berikut ke akun GitHub-nya. Di repo milik akun pribadi, hanya pemilik yang bisa mengatur *Settings* (branch protection, GitHub Actions), jadi pemilik fork sebaiknya sekaligus Maintainer:

https://github.com/UMM-GURU/tugas2-abd-2026

1. Login ke GitHub dan buka repositori di atas.
2. Klik tombol **Fork** di pojok kanan atas.
3. Hasil fork akan berada di `https://github.com/USERNAME-MAINTAINER/tugas2-abd-2026`.

### 2. Tambahkan Anggota Lain sebagai Collaborator

Pada repositori hasil fork, buka **Settings → Collaborators → Add people**, lalu undang akun GitHub anggota lain. Setiap anggota wajib menerima undangan tersebut agar dapat melakukan push.

### 3. Clone Repositori

Setiap anggota melakukan clone repositori hasil fork milik ketua:

```bash
git clone https://github.com/USERNAME-MAINTAINER/tugas2-abd-2026.git
cd tugas2-abd-2026
```

### 4. Isi `identitas.md`

Isi nama, NIM, dan akun GitHub seluruh anggota pada file [`identitas.md`](identitas.md), lalu commit dan push sebagai commit pertama kelompok:

```bash
git add identitas.md
git commit -m "Isi identitas kelompok"
git push origin main
```

Kontribusi setiap anggota dinilai dari riwayat commit, jadi pastikan akun GitHub yang dicantumkan sama dengan akun yang digunakan untuk commit.

---

## Anggota Kelompok dan Peran

Identitas lengkap (nama, NIM, akun GitHub, peran) dicantumkan di [`identitas.md`](identitas.md). Setiap anggota memegang **satu peran**, dan peran itulah dasar nilai perorangan (lihat [Penilaian](#penilaian)).

| No | Nama | Peran / Kontribusi Utama |
|:--:|------|--------------------------|
| 1 | Bagus Romadon | Lead Architect / Data Pipeline |
| 2 | Afzal Raditya Dharma | Backend Query / DuckDB Engine |
| 3 | Muhammad Hilman Al Hazmi | Frontend Streamlit / Visualisasi |

Kelompok 2 orang: salah satu anggota merangkap **Repo & Deploy Maintainer**.

---

## Tautan Produk Data

- **Live Dashboard (Streamlit Community Cloud):** `https://audit-tarif-taksi-nyc-2026.streamlit.app/`
- **Dataset Olahan (HuggingFace Datasets):** `https://huggingface.co/datasets/bagusromadon/nyc-taxi-audit-2026`
- **Video Presentasi (3–4 Menit):** `https://youtu.be/[video_id]` atau Google Drive Link

---

## Prasyarat dan Menjalankan Dashboard Secara Lokal

### 1. Menjalankan Langsung dengan Python (Lokal)
```bash
pip install -r requirements.txt
streamlit run app.py
```
Akses dashboard di browser melalui: `http://localhost:8501`

### 2. Menjalankan di Lingkungan Docker (bukti reprodusibilitas)
```bash
docker build -t bigdata-dashboard .
docker run -p 8501:8501 bigdata-dashboard
```

---

## Deploy dan CI/CD

Langkah lengkap ada di **[`docs/tutorial_deploy.md`](docs/tutorial_deploy.md)**. Ringkasnya:

```text
branch fitur ──PR──▶ GitHub Actions (lint + test) ──lolos + review──▶ merge ke main ──▶ Streamlit Community Cloud deploy otomatis
                                                                                          │
                                         dataset olahan (Parquet) di HuggingFace Datasets ┘  dibaca lewat hf://
```

Streamlit Community Cloud **tidak memakai Docker**: environment dibangun dari `requirements.txt` (dan `packages.txt` untuk paket sistem). `Dockerfile` tetap dipertahankan untuk menjalankan dashboard secara lokal dan dinilai sebagai bukti reprodusibilitas.

---

## Struktur Folder Repositori

```text
.
├── .github/
│   ├── scripts/
│   │   └── bangunkan_app.py     # Membuka dashboard agar tidak tidur (dipakai jaga_app_aktif.yml)
│   └── workflows/
│       ├── lint_check.yml       # CI GitHub Actions: compile, lint, test
│       └── jaga_app_aktif.yml   # Cron setiap 6 jam: jaga dashboard Streamlit tetap aktif
├── data/
│   └── README.md                # Petunjuk pengunduhan dataset besar
├── docs/
│   ├── architecture.md          # Dokumen Pitch & Arsitektur Data Product (Phase 1)
│   └── tutorial_deploy.md       # Tutorial deploy & CI/CD (Phase 3)
├── src/
│   └── queries.py               # Modul kueri DuckDB dan transformasi Polars
├── tests/
│   └── test_queries.py          # Test otomatis (pytest), dijalankan CI
├── app.py                       # Skrip utama aplikasi Streamlit
├── Dockerfile                   # Container untuk menjalankan lokal (bukan untuk deploy)
├── identitas.md                 # Nama, NIM, akun GitHub, dan peran anggota
├── requirements.txt             # Daftar pustaka Python (juga dipakai Streamlit Community Cloud)
└── README.md                    # Laporan utama proyek tim
```

---

## Insight Utama

Tuliskan minimal 5 temuan yang didukung data dari dashboard (satu butir per temuan, sebutkan angka/grafiknya).

## 1. Permintaan anjlok 25–26 Januari, lalu kota melambat empat hari berturut-turut

**Sumber: `agg_rute_harian` (agregat per rute per tanggal).**

| Tanggal | Hari | Perjalanan | Median hari sejenis | Selisih |
|---|---|---:|---:|---:|
| 25 Jan | Minggu | 43.216 | 100.085 | **−56,8%** |
| 26 Jan | Senin | 62.370 | 91.780 | **−32,0%** |

Setelah permintaan pulih pada 27 Januari (112.063 perjalanan, −1,4% saja), durasi
perjalanan justru melonjak selama empat hari:

| Tanggal | Durasi (menit) | Selisih vs median bulan (16,53) |
|---|---:|---:|
| 27 Jan (Sel) | 20,09 | **+21,6%** |
| 28 Jan (Rab) | 20,64 | **+24,9%** |
| 29 Jan (Kam) | 20,56 | **+24,4%** |
| 30 Jan (Jum) | 19,26 | **+16,5%** |

Jendela yang sama ditandai mandiri oleh detektor anomali Isolation Forest di
`src/anomali.py` (lihat `docs/anomali.md`), yang dilatih hanya pada 1–14 Januari
sehingga tidak pernah "melihat" akhir bulan.

**Artinya bagi analis operasional:** pola dua tahap ini — permintaan hilang dulu,
lalu jaringan tersendat setelah permintaan kembali — adalah tanda gangguan
eksternal berskala kota (cuaca ekstrem atau penutupan jalan), bukan masalah
armada. Perencanaan kapasitas yang hanya memakai rata-rata bulanan akan
kehilangan empat hari dengan waktu tempuh 20–25% lebih lama, yaitu empat hari
ketika estimasi waktu tiba paling sering meleset dan keluhan penumpang memuncak.
Dua hari sepi di depannya adalah peringatan dini yang bisa dipakai sebagai
pemicu: armada perlu disiapkan untuk hari-hari lambat **sesudah** permintaan
kembali, bukan saat permintaan sedang jatuh.

---

## 2. Jam termacet hari kerja adalah tengah hari, bukan jam pulang kerja

**Sumber: `agg_jam` (agregat per tanggal × jam × jenis hari), disilang dengan `agg_zona`.**

Kecepatan median hari kerja, rata-rata tertimbang per jam:

| Jam | Kecepatan (mph) | Durasi (menit) |
|---|---:|---:|
| 11:00 | **7,65** | 15,21 |
| 15:00 | **7,62** | 15,09 |
| 17:00 | 7,83 | 13,78 |
| 18:00 | 8,18 | 12,93 |
| 19:00 | **8,88** | 12,77 |
| 05:00 | 15,40 | 13,55 |

Jam 15:00 dan 11:00 adalah titik terlambat; jam 19:00 — masih di dalam jendela
jam sibuk sore menurut aturan tarif — justru **16% lebih cepat** daripada jam
15:00. `agg_zona` dihitung dengan pengelompokan yang berbeda (per zona
penjemputan, bukan per tanggal) dan memberi level kecepatan yang berbeda
(8,31 mph pada 15:00; 9,91 pada 19:00) karena median tidak bisa dijumlahkan,
tetapi **urutannya sama**: 11:00 dan 15:00 terlambat, 19:00 tercepat.

**Artinya bagi analis operasional:** definisi "jam sibuk" yang dipakai untuk
penjadwalan sopir dan penetapan target tidak boleh disalin dari jendela
surcharge tarif. Beban kemacetan sebenarnya menumpuk di tengah hari. Karena itu
proyek ini mendefinisikan `is_jam_padat` dari data — jam yang kecepatan
mediannya di bawah median hari itu, yaitu **08:00–19:59 pada hari kerja dan
11:00–20:59 pada akhir pekan** — bukan dari jendela regulasi.

---

## 3. Kenaikan ongkos saat jam sibuk sepenuhnya berasal dari surcharge, bukan dari pasar

**Sumber: `agg_jam`, selisih `med_total` − `med_fare` per jam hari kerja.**

| Jam | Total − Fare (USD) |
|---|---:|
| 14:00 | 7,12 |
| 15:00 | 7,16 |
| **16:00** | **9,69** |
| 17:00 | 9,94 |
| 18:00 | 9,85 |
| 19:00 | 9,54 |
| **20:00** | **8,04** |

Selisih melompat **+2,53 USD** tepat pada pukul 16:00 dan jatuh kembali pada
20:00 — persis jendela surcharge kemacetan TLC pukul 16:00–19:59. Pada saat yang
sama tarif argo (`fare_amount`) justru **turun**, dari 15,60 USD pada 15:00 ke
13,65 USD pada 18:00.

**Artinya bagi analis operasional:** memakai `total_amount` untuk menjawab
"apakah jam sibuk lebih mahal?" berarti mengukur peraturan, bukan perilaku pasar
— jawabannya sudah ditentukan oleh surcharge sebelum data dilihat. Karena itu
dashboard ini memakai **`fare_amount` sebagai metrik tarif baku**;
`total_amount` tetap tersedia di sidebar, dengan catatan surcharge, untuk
pertanyaan "berapa yang benar-benar dibayar penumpang".

---

## 4. Median kota berkata jam padat lebih murah, padahal hampir setiap rute lebih mahal

**Sumber: `agg_median_global` (tingkat `global_jenis_hari_padat`) dan `agg_rute`.**

Median kota, hari kerja:

| | Jam lengang | Jam padat |
|---|---:|---:|
| Fare median | 17,00 USD | **14,90 USD** |
| Jarak median | 2,31 mil | **1,67 mil** |
| Durasi median | 13,17 mnt | 14,07 mnt |
| Tarif per mil | 6,70 USD | **8,26 USD** |

Tetapi ketika dibandingkan **per rute** — 4.302 rute yang punya ≥30 perjalanan di
jam padat *dan* ≥30 di jam lengang — **88,6% rute lebih mahal saat jam padat**,
91,6% lebih mahal pada `total_amount`, dan 98,9% lebih lama. Pada ambang ≥100
perjalanan per sisi (2.262 rute) angkanya 87,8% / 94,5% / 99,0%.

Penyebabnya paradoks Simpson: saat jam padat komposisi perjalanan bergeser ke
trip pendek (median jarak turun 28%), sehingga median kota ikut turun walaupun
setiap rute secara individual naik.

**Artinya bagi analis operasional:** KPI tingkat kota akan memberi jawaban yang
berlawanan dengan kenyataan di lapangan jika komposisi perjalanan berubah. Setiap
perbandingan tarif antar waktu harus dilakukan **pada rute yang sama**, bukan
pada agregat kota. Inilah alasan `agg_rute` memisahkan `is_jam_padat` sebagai
dimensi, bukan sekadar menyajikan satu angka per rute.

---

## 5. Tarif rata JFK memindahkan seluruh risiko kemacetan ke pengemudi

**Sumber: `agg_rute`, disaring `pu_zone = 'JFK Airport'` dan `do_borough = 'Manhattan'`.**

Dari 261 rute JFK → Manhattan (65.883 perjalanan), **99,92% perjalanan berada di
rute yang median tarif argonya tepat 70,00 USD** — tarif rata TLC.

| | Jam lengang | Jam padat | Selisih |
|---|---:|---:|---:|
| Durasi | 36,55 mnt | 51,53 mnt | **+14,98 mnt (+41,0%)** |
| Kecepatan | 30,48 mph | 21,61 mph | −29,1% |
| Fare | 70,00 USD | 70,01 USD | **+0,01 USD** |
| Total | 96,19 USD | 98,30 USD | +2,11 USD |

Rute terburuknya ekstrem: JFK → Downtown Brooklyn/MetroTech naik dari 34,8 menit
menjadi 61,8 menit (+77,5%) dengan tarif argo tetap di kisaran 70 USD.

**Artinya bagi analis operasional:** pada tarif rata, setiap menit kemacetan
adalah kerugian langsung pendapatan-per-jam pengemudi — 15 menit tambahan tanpa
satu sen tambahan pada argo. Ini menjelaskan mengapa penumpang bandara sulit
mendapat taksi pada jam padat, dan menunjukkan bahwa insentif, bukan imbauan,
yang dibutuhkan untuk menjaga ketersediaan di JFK sore hari. Angka ini juga
menjadi alasan pemantauan tarif rata harus dipisahkan dari rute berargo: keduanya
bereaksi berlawanan terhadap kemacetan.

---

## Temuan pendukung

### 6. Tujuh belas zona menanggung separuh penjemputan

**Sumber: `agg_zona`.** Dari 260 zona penjemputan aktif, **17 zona (6,5%)
menghasilkan 50% penjemputan**, 36 zona mencapai 80%, dan 53 zona mencapai 90%.
Zona teratas Upper East Side South (152.172 perjalanan, 4,36%), disusul Upper
East Side North (4,16%), Midtown Center (3,97%), dan JFK Airport (3,85%).
Artinya penempatan armada dan uji A/B kebijakan bisa difokuskan pada belasan
zona tanpa kehilangan representativitas — tetapi juga berarti satu gangguan di
Midtown memengaruhi sebagian besar bisnis sekaligus.

### 7. Perjalanan pendek jauh lebih mahal per mil

**Sumber: `agg_median_global` tingkat `rute`, rute dengan ≥30 perjalanan.**

| Kelompok jarak | Rute | Perjalanan | Tarif/mil | Fare median | Kecepatan |
|---|---:|---:|---:|---:|---:|
| < 1 mil | 423 | 726.898 | **11,90 USD** | 8,36 | 7,45 mph |
| 1–2 mil | 1.032 | 1.144.000 | 8,50 | 12,07 | 8,28 |
| 2–5 mil | 2.958 | 930.517 | 6,61 | 20,13 | 10,66 |
| 5–10 mil | 2.482 | 320.222 | 4,73 | 33,32 | 18,18 |
| ≥ 10 mil | 672 | 168.761 | **4,02 USD** | 62,64 | 24,04 |

Perjalanan di bawah satu mil berharga hampir **tiga kali lipat per mil**
dibanding perjalanan ≥10 mil, karena argo menghitung waktu dan perjalanan pendek
bergerak paling lambat (7,45 mph). Lebih dari 1,8 juta perjalanan — lebih dari
separuh data valid — berada di bawah 2 mil, jadi segmen inilah yang menentukan
persepsi harga sebagian besar penumpang.

### 8. Kualitas data: 6,24% baris ditandai tidak valid, didominasi jarak nol

**Sumber: `agg_kualitas`.** Dari 3.724.882 baris, 232.378 (6,24%) ditandai tidak
valid: 125.738 berjarak nol, 45.070 berdurasi nol, 41.591 bernilai uang tidak
wajar, 25.249 memakai zona tidak dikenal (264/265), 1.755 berdurasi > 180 menit,
dan 162 berjarak > 100 mil. Baris ini **ditandai, bukan dibuang**, sehingga
tingkat kecacatan bisa dipantau per hari. Bagi analis, jarak nol pada 3,4% baris
berarti setiap metrik berbasis jarak — termasuk tarif per mil — akan bias ke atas
jika penyaringan `is_valid` dilewatkan.

---

## Etika Data dan UU PDP

Jelaskan apakah dataset memuat data pribadi (UU No. 27 Tahun 2022 tentang Pelindungan Data Pribadi), risiko yang mungkin muncul dari dashboard, dan cara tim melindunginya (misalnya anonimisasi, agregasi per wilayah, tidak menampilkan baris individu).

### Apakah dataset memuat data pribadi?

Tidak secara langsung. Dataset TLC Yellow Taxi Januari 2026 berisi 20 kolom yang seluruhnya menggambarkan *perjalanan, bukan orang: waktu jemput dan antar, jarak, zona asal dan tujuan, jumlah penumpang, jenis pembayaran, serta rincian tarif. Tidak ada nama, nomor telepon, nomor kartu, nomor izin pengemudi, maupun nomor medali taksi. Lokasi pun tidak berupa koordinat GPS, melainkan **ID zona TLC* — 263 wilayah yang masing-masing mencakup beberapa blok kota.

Dengan kerangka UU No. 27 Tahun 2022, data ini *tidak memuat data pribadi yang dapat mengidentifikasi seseorang secara langsung. Namun UU PDP juga mencakup data yang dapat diidentifikasi **secara tidak langsung ketika dikombinasikan* dengan informasi lain, dan di situlah risikonya berada.

### Risiko yang mungkin muncul

1. *Identifikasi ulang lewat kombinasi.* Satu baris perjalanan dengan waktu jemput presisi detik, zona asal, dan zona tujuan bisa cukup untuk mengenali seseorang bila digabung dengan informasi luar, misalnya unggahan media sosial atau kesaksian orang yang tahu jadwal seseorang. Risiko ini paling besar pada rute langka di zona sepi pada jam sepi, karena di sana sebuah perjalanan nyaris unik.
2. *Penyingkapan lokasi sensitif.* Zona tertentu dapat mengisyaratkan kunjungan ke rumah sakit, tempat ibadah, atau fasilitas lain yang menyangkut data pribadi spesifik menurut Pasal 4 UU PDP.
3. *Penyalahgunaan terhadap pengemudi.* Analisis per rute dapat dipakai menilai kinerja perorangan jika digabung dengan data jadwal pihak lain, padahal dataset ini tidak memuat identitas pengemudi.

### Cara tim melindunginya

- *Dashboard tidak pernah menampilkan satu baris perjalanan.* Seluruh tampilan dibangun dari lapis agregat; angka terkecil yang bisa dilihat pengguna adalah ringkasan satu rute pada satu hari, bukan satu perjalanan.
- *Ambang jumlah minimum.* Perbandingan antar rute hanya menampilkan rute dengan jumlah perjalanan memadai (minimal 30 pada analisis utama), sehingga kelompok yang terlalu kecil untuk disamarkan tidak pernah muncul di layar.
- *Waktu dikasarkan.* Pada lapis agregat, waktu jemput presisi detik direduksi menjadi tanggal dan jam. Kombinasi "detik + zona" yang paling berisiko untuk identifikasi ulang karenanya tidak tersedia bagi pengguna dashboard.
- *Lokasi tetap pada tingkat zona.* Tidak ada koordinat titik di mana pun dalam pipeline maupun tampilan.
- *Zona tidak dikenal dibuang dari analisis.* Kode zona 264 dan 265 (lokasi tidak tercatat) ditandai tidak valid, sehingga tidak muncul sebagai kategori yang menyesatkan.
- *Data mentah tidak ikut ter-commit.* Berkas mentah hanya ada di mesin lokal masing-masing anggota; yang dipublikasikan di HuggingFace Datasets adalah hasil olahan, dan yang dibaca dashboard hanya lapis agregat.
- *Minimalisasi kolom.* Pipeline hanya mempertahankan kolom yang benar-benar dipakai menjawab pertanyaan analitik; kolom yang tidak diperlukan tidak dibawa ke lapis olahan.

### Dasar penggunaan data

Data berasal dari publikasi resmi NYC Taxi and Limousine Commission yang memang disediakan untuk umum, melalui salinan Parquet di HuggingFace. Penggunaannya di sini terbatas pada keperluan akademik, dan hasil olahannya dipublikasikan kembali dengan menyebutkan sumber aslinya.

---

## Penilaian

Tugas 2 menghasilkan **dua nilai per mahasiswa**: **Sub-CPMK 3** (analitik skala besar, model, dan evaluasi) dan **Sub-CPMK 4** (data app, deployment, Docker, dan etika data). Setiap nilai dihitung dari tiga komponen:

| Komponen | Bobot | Dinilai dari |
|----------|:-----:|--------------|
| **Produk tim** | 40% | Sama untuk semua anggota |
| **Peran perorangan** | 50% | Rubrik sesuai peran di `identitas.md`, hanya dari commit dan PR milik sendiri |
| **Pemahaman perorangan** | 10% | Penjelasan Anda sendiri di video tentang bagian yang Anda kerjakan |

Setiap kriteria dimulai dari 100 dan dikurangi dengan alasan tertulis, seperti Tugas 1. Bobot di tabel berikut adalah bobot di dalam Sub-CPMK yang sama.

### Produk Tim (40%)

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Skala data | 3 | 50% | Dataset > 1 juta baris atau > 500 MB, terverifikasi lewat tautan HF Datasets |
| Relevansi & insight | 3 | 50% | `docs/architecture.md` terisi; minimal 5 butir di bagian **Insight Utama** |
| Dashboard live & berfungsi | 4 | 40% | URL `*.streamlit.app` di README bisa dibuka; semua filter dan grafik berjalan saat dicoba dosen di masa penilaian |
| Video presentasi & demo | 4 | 35% | Video 3–4 menit sesuai isi wajib di bagian **Video Presentasi** di bawah |
| Etika data & UU PDP | 4 | 25% | Bagian **Etika Data dan UU PDP** di README: risiko data pribadi dan cara melindunginya |

### Video Presentasi

Presentasi kelompok **seluruhnya berupa video rekaman** berdurasi **3–4 menit**; tidak ada presentasi di kelas. Unggah ke YouTube (boleh *unlisted*) atau Google Drive yang bisa dibuka siapa saja, lalu cantumkan tautannya di **Tautan Produk Data**. Setiap anggota **tampil dan bersuara** menjelaskan bagian perannya sendiri; penjelasan ini menjadi nilai **Pemahaman perorangan** (anggota yang tidak tampil mendapat 0).

| Perkiraan waktu | Segmen | Penyaji | Wajib terlihat |
|---|---|---|---|
| 0:00–0:20 | Pembuka | bebas | Kelompok dan anggota, pertanyaan bisnis, sumber dan skala data (jumlah baris, ukuran) |
| 0:20–1:00 | Pipeline data | Data Backend | Alur data mentah → Parquet → HF Datasets, contoh query DuckDB, model dan metrik evaluasi (jika ada) |
| 1:00–2:30 | Demo dashboard | Aplikasi Frontend | Dibuka dari URL `*.streamlit.app` (bukan localhost), memakai filter, KPI dan grafik, **2–3 insight utama beserta angkanya** |
| 2:30–3:10 | Repo dan deploy | Maintainer | PR yang di-review, CI hijau, proteksi `main`, redeploy otomatis setelah merge, cron keep-alive, rilis `v1.0` |
| 3:10–3:40 | Etika dan penutup | bebas | Risiko data pribadi dan UU PDP, keterbatasan analisis, kesimpulan |

Nilai video dimulai dari 100 dan dikurangi:

| Temuan | Pengurangan |
|---|---|
| Durasi di luar 3:00–4:15 | −10 |
| Segmen wajib tidak ada | −10 per segmen |
| Demo dari localhost, bukan URL Streamlit Cloud | −15 |
| Insight hanya membaca grafik, tanpa angka dan maknanya | −10 |
| Suara atau tampilan tidak jelas | −5 |
| Tautan tidak ada atau tidak bisa dibuka | nilai video 0 |

Kelompok dengan anggota kurang dari tiga tetap menyajikan semua segmen.

**Dashboard harus tetap live** sampai nilai diumumkan: dosen membuka URL dan mencoba filter serta grafik sendiri (Langkah 8 tutorial menjaga aplikasi tidak tidur).

### Rubrik Peran (50%)

Bukti diambil dari **commit dan pull request akun GitHub Anda sendiri**: baris yang Anda tulis (dilihat dengan `git blame`) di wilayah peran Anda. Pekerjaan anggota lain di wilayah peran Anda tidak dihitung untuk Anda; membantu peran lain boleh, tetapi tidak menggantikan pekerjaan di peran sendiri.

**Data Backend** — wilayah: `src/`, `tests/`, `scripts/`, `notebooks/`, `data/README.md`

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Pipeline data skala besar | 3 | 40% | Skrip unduh dan pembersihan yang bisa dijalankan ulang; DuckDB/Polars (bukan Pandas); pemrosesan out-of-core; output Parquet; data besar tidak di-commit |
| Analitik lanjutan & evaluasi model | 3 | 35% | Minimal satu analitik lanjutan (ML, NLP/sentimen, forecasting, clustering, atau deteksi anomali) dengan data latih/uji, metrik evaluasi (F1, RMSE, AUC, dll.), dan strategi hemat memori |
| Kualitas data & test | 3 | 25% | Aturan validasi dan penanganan null/duplikat; minimal 3 test sendiri di `tests/` |
| Query engine untuk dashboard | 4 | 60% | `src/queries.py` dipakai `app.py`: kueri berparameter (`?`), agregasi di DuckDB, data dibaca dari HF Datasets (`hf://`) |
| Dokumentasi & publikasi data | 4 | 40% | `data/README.md` diisi sendiri; Parquet olahan dipublikasikan di HuggingFace Datasets |

**Aplikasi Frontend** — wilayah: `app.py`, `pages/`, `.streamlit/config.toml`

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Analisis & narasi insight | 3 | 100% | Minimal 5 narasi insight di dashboard yang menjelaskan grafik dan hasil model |
| Interaktivitas | 4 | 30% | Minimal 3 widget filter; hasil kosong ditangani dengan pesan, bukan error |
| Visualisasi | 4 | 35% | Minimal 6 grafik Plotly/Altair, minimal 3 jenis, dengan judul dan label sumbu |
| Performa & caching | 4 | 20% | `@st.cache_data`/`@st.cache_resource`; data mentah tidak dibaca langsung di aplikasi |
| Tata letak & KPI | 4 | 15% | Kartu KPI (`st.metric`), tab/kolom, filter di sidebar |

**Repo & Deploy Maintainer** — wilayah: `.github/`, `Dockerfile`, `requirements.txt`, `packages.txt`, `README.md`

| Kriteria | Sub-CPMK | Bobot | Yang dinilai |
|----------|:--------:|:-----:|--------------|
| Reprodusibilitas & pengujian otomatis | 3 | 100% | `requirements.txt` dengan versi; CI menjalankan `pytest` dan hijau di `main`; README menjelaskan cara menjalankan |
| Alur kerja Git & pull request | 4 | 35% | Branch protection + status check wajib di `main`; minimal 5 PR di-merge, mayoritas di-review anggota lain; pesan commit bermakna |
| Deploy & Docker | 4 | 40% | Aplikasi live dari `main` di Streamlit Community Cloud; tidak ada token/rahasia di repo; `Dockerfile` menjalankan Streamlit |
| Dokumentasi & rilis | 4 | 25% | README tanpa isian template, AI disclosure terisi, rilis/tag `v1.0` |

Kelompok 2 orang: anggota yang merangkap Maintainer dinilai dengan rata-rata rubrik kedua perannya. Mahasiswa yang mengerjakan sendiri memegang ketiga peran.

### Aturan Kontribusi

- Anggota **tanpa commit sendiri** di wilayah perannya mendapat nilai peran 0.
- Kerjakan bertahap: commit sendiri yang hanya tersebar di kurang dari 3 hari mengurangi nilai peran 10 poin.
- Akun GitHub di `identitas.md` harus sama dengan akun yang dipakai untuk commit, karena kontribusi dihitung dari riwayat commit. Pastikan email commit terhubung ke akun GitHub (*Settings → Emails*).
- Baris `identitas.md` yang belum diisi nama dan NIM mengurangi 10 poin di tiap Sub-CPMK.

---

## Pernyataan Penggunaan AI (AI Disclosure Statement)

Wajib diisi oleh seluruh kelompok:
- **Apakah menggunakan AI (ChatGPT / Claude / GitHub Copilot / LLM lain)?** [Ya / Tidak]
- **Jika Ya, sebutkan alat yang digunakan:** [Sebutkan alat]
- **Komponen mana yang dibantu AI:** [Misal: saran kueri SQL window function, perbaikan CSS layout]
- **Komitmen Tim:** Seluruh anggota tim memahami sepenuhnya kode yang diserahkan dan bertanggung jawab penuh atas integritas serta fungsionalitas aplikasi saat evaluasi/presentasi.
