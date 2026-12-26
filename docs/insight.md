# Temuan Analitik — Audit Tarif & Durasi Rute Taksi NYC (Januari 2026)

Dokumen ini mencatat temuan utama beserta **asal angkanya**, supaya setiap klaim di
README bisa ditelusuri ulang. Semua angka dihitung ulang langsung dari berkas di
`data/aggregated/` (bukan disalin dari dokumen lain) pada 26 Desember 2026.

Dasar data: **3.724.882 baris mentah**, **3.492.504 baris valid (93,76%)**, rentang
jemput 1–31 Januari 2026, 260 zona penjemputan aktif, 39.427 rute unik.

Cara memverifikasi ulang: jalankan `python scripts/verify_data.py` lalu kueri
agregat yang disebut di tiap temuan lewat `src.data.path_agregat(...)`.

> **Catatan metodologi.** Median tidak bisa dijumlahkan antar kelompok. Angka
> "median kota" di dokumen ini selalu diambil dari `agg_median_global`
> (tingkat `global` / `global_jenis_hari_padat`), yang dihitung sekali atas baris
> mentah. Di tempat yang terpaksa memakai rata-rata tertimbang dari median
> kelompok (`agg_jam`, `agg_rute_harian`), angkanya dipakai hanya untuk
> **membandingkan dan mengurutkan**, bukan sebagai nilai mutlak — dan itu
> disebutkan terbuka di temuan yang bersangkutan.

---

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

## Angka rujukan median kota (Januari 2026, 3.492.504 perjalanan valid)

Dari `agg_median_global` tingkat `global`:
durasi **13,48 menit** · fare **15,60 USD** · total **23,05 USD** ·
jarak **1,90 mil** · kecepatan **9,41 mph** · tarif per mil **7,56 USD**.

Sebagai pembanding mengapa median tak boleh dijumlahkan: median dari kolom
`med_durasi` di `agg_rute_harian` menghasilkan 22,27 menit dan rata-rata
tertimbangnya 16,52 menit — keduanya salah terhadap nilai sebenarnya 13,48 menit.
