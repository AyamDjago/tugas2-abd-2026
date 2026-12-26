# Panduan Dataset — Tugas 2 (Data Product)

Folder ini digunakan untuk menempatkan dataset yang dipakai dalam dashboard analitik.

> **PENTING:** Jangan pernah melakukan `git commit` atau `git push` file dataset besar (>100MB) langsung ke repository GitHub! File data besar harus diabaikan melalui `.gitignore`.

---

## Informasi Dataset Kelompok

- **Nama Dataset:** NYC TLC Yellow Taxi Trip Records — Januari 2026
- **Sumber Data:**
  - Sumber asli (resmi): NYC Taxi & Limousine Commission (TLC), TLC Trip Record Data — https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page
  - Salinan yang dipakai: Hugging Face `huyvu0510/nyc-taxi-trips-2026` — https://huggingface.co/datasets/huyvu0510/nyc-taxi-trips-2026 (dikonversi ulang ke Parquet ZSTD oleh pengunggah memakai DuckDB; kartu dataset tidak mencantumkan lisensi, sehingga atribusi diberikan ke NYC TLC sebagai pemilik data)
  - Revisi yang dikunci: `574e71aedf6d3022ee009d6ebcfa0d6db5b3e1ee` (17 Nov 2026)
  - Data referensi: `taxi_zone_lookup.csv` resmi NYC TLC (ID zona → borough, nama zona)
- **Ukuran File Mentah:** 60,5 MB (60.484.255 byte, `my_data_zstd.parquet`, kompresi ZSTD)
- **Jumlah Baris:** 3.724.889 baris × 20 kolom (memenuhi syarat >1 juta baris)
- **Format File:** Parquet

**Profil kualitas data mentah** (dari statistik kolom Hugging Face dataset viewer untuk revisi di atas, seluruh 3.724.889 baris):

| Temuan | Angka |
|--------|-------|
| Rentang `tpep_pickup_datetime` | 2025-12-31 23:57:29 s.d. 2026-02-01 00:45:01 (ada baris di luar Januari) |
| `fare_amount` | min −2.555,2; maks 2.555,2; median 15,6 USD |
| `total_amount` | min −2.560,2; maks 2.560,2; median 23,05 USD |
| `trip_distance` | min 0; maks 269.097,48 mil (jelas salah catat); median 1,81 mil |
| Nilai kosong (null) | 1.088.058 baris (29,2%) kosong di `passenger_count`, `ratecodeid`, `store_and_fwd_flag`, `congestion_surcharge`, `airport_fee` |
| `pulocationid` / `dolocationid` | 1–265 (264 dan 265 = zona tidak diketahui / di luar NYC) |
| `payment_type` | 0–4 (tidak ada kode 5 atau 6 di bulan ini) |

Nilai uang negatif muncul berpasangan dengan nilai positif yang sama besar, yang mengindikasikan baris koreksi/pembatalan. Kolom kerja dashboard (`tpep_*_datetime`, `pulocationid`, `dolocationid`, `trip_distance`, `fare_amount`, `total_amount`) **tidak punya nilai kosong**.

---

## Instruksi Pengunduhan & Penyiapan Data

Dari root repository:

```bash
pip install -r requirements.txt          # termasuk huggingface_hub
python scripts/download_data.py          # unduh + verifikasi
```

Skrip `scripts/download_data.py`:

1. Mengunduh `my_data_zstd.parquet` dari Hugging Face memakai `hf_hub_download` dengan `repo_id`, `filename`, dan `revision` yang dikunci, ke `data/raw/my_data_zstd.parquet`.
2. Mengunduh `taxi_zone_lookup.csv` dari CDN resmi TLC ke `data/raw/` (kegagalan di langkah ini hanya memberi peringatan).
3. Melewati unduhan bila file sudah ada (pakai `--force` untuk mengunduh ulang, `--no-zones` untuk melewati tabel zona).
4. Mencetak ukuran file, jumlah baris, dan jumlah kolom, lalu memverifikasi ukuran (60.484.255 byte), jumlah baris (3.724.889), serta nama dan tipe ke-20 kolom dari metadata Parquet. Skrip keluar dengan kode 1 jika verifikasi gagal.

Contoh keluaran yang diharapkan:

```text
[unduh] huyvu0510/nyc-taxi-trips-2026/my_data_zstd.parquet @ 574e71a ...
[unduh] https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv
[ok] taxi_zone_lookup.csv: 265 baris zona
[info] file         : data/raw/my_data_zstd.parquet
[info] ukuran       : 60,484,255 byte (57.7 MiB)
[info] jumlah baris : 3,724,889
[info] jumlah kolom : 20  | row group: ...
[ok] verifikasi lolos
```

Alternatif manual tanpa Python:

```bash
mkdir -p data/raw
curl -L -o data/raw/my_data_zstd.parquet \
  "https://huggingface.co/datasets/huyvu0510/nyc-taxi-trips-2026/resolve/574e71aedf6d3022ee009d6ebcfa0d6db5b3e1ee/my_data_zstd.parquet"
curl -L -o data/raw/taxi_zone_lookup.csv \
  "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
```

`data/raw/`, `data/processed/`, `*.parquet`, dan `*.csv` sudah diabaikan oleh `.gitignore`, jadi file data tidak ikut ter-commit.

---

## Skema Struktur Kolom Data

Skema asli `my_data_zstd.parquet`. Semua nama kolom **huruf kecil** (berbeda dari file TLC asli yang memakai `VendorID`, `PULocationID`, dll.). Tipe ditulis dalam notasi Polars, dengan tipe Arrow di kurung. Kolom tebal adalah kolom kerja dashboard.

| Nama Kolom | Tipe Data | Deskripsi Makna Bisnis |
|------------|:---------:|------------------------|
| `vendorid` | Int64 (int64) | Kode penyedia sistem perekam perjalanan (TPEP) |
| **`tpep_pickup_datetime`** | Datetime("us") (timestamp[us]) | Waktu penumpang dijemput / argometer dinyalakan, waktu lokal New York tanpa zona waktu |
| **`tpep_dropoff_datetime`** | Datetime("us") (timestamp[us]) | Waktu penumpang diturunkan / argometer dimatikan |
| `passenger_count` | Float64 (float64) | Jumlah penumpang, diisi pengemudi; 29,2% kosong |
| **`trip_distance`** | Float64 (float64) | Jarak perjalanan menurut argometer, dalam mil |
| `ratecodeid` | Float64 (float64) | Kode tarif akhir: 1 standar, 2 JFK, 3 Newark, 4 Nassau/Westchester, 5 negosiasi, 6 group ride, 99 tidak diketahui; 29,2% kosong |
| `store_and_fwd_flag` | String (string) | `Y` jika data perjalanan sempat disimpan di kendaraan sebelum dikirim ke server, `N` jika tidak; 29,2% kosong |
| **`pulocationid`** | Int64 (int64) | ID zona taksi TLC tempat penjemputan (1–265) |
| **`dolocationid`** | Int64 (int64) | ID zona taksi TLC tempat penurunan (1–265) |
| `payment_type` | Int64 (int64) | Cara bayar: 0 flex fare, 1 kartu kredit, 2 tunai, 3 tanpa biaya, 4 sengketa |
| **`fare_amount`** | Float64 (float64) | Tarif argometer berdasarkan waktu dan jarak (USD) |
| `extra` | Float64 (float64) | Biaya tambahan lain-lain, mis. biaya jam sibuk dan malam (USD) |
| `mta_tax` | Float64 (float64) | Pajak MTA yang dipicu otomatis oleh tarif argometer (USD) |
| `tip_amount` | Float64 (float64) | Tip; hanya tercatat otomatis untuk pembayaran kartu kredit (USD) |
| `tolls_amount` | Float64 (float64) | Total biaya tol selama perjalanan (USD) |
| `improvement_surcharge` | Float64 (float64) | Biaya tambahan perbaikan layanan (USD) |
| **`total_amount`** | Float64 (float64) | Total yang dibayar penumpang, tidak termasuk tip tunai (USD) |
| `congestion_surcharge` | Float64 (float64) | Biaya kemacetan Negara Bagian New York (USD); 29,2% kosong |
| `airport_fee` | Float64 (float64) | Biaya penjemputan di bandara LaGuardia dan JFK (USD); 29,2% kosong |
| `cbd_congestion_fee` | Float64 (float64) | Biaya zona kemacetan Manhattan CBD (MTA, berlaku sejak Januari 2025) (USD) |

Tabel referensi `taxi_zone_lookup.csv`: `LocationID` (Int64), `Borough` (String), `Zone` (String), `service_zone` (String).

---

## Skema Data Olahan — Usulan Kontrak Data (untuk Peran B dan C)

> **Status: sudah diimplementasikan dan diverifikasi.** `scripts/prepare_data.py` benar-benar
> menghasilkan file ini, jadi nama dan tipe kolom di bawah adalah keadaan nyata, bukan rencana.
> Peran B (kueri DuckDB) dan peran C (UI) bisa langsung memakainya. Perubahan nama atau tipe
> kolom harus disepakati bertiga lebih dulu karena akan merusak kueri yang sudah ditulis.

File keluaran: `data/processed/trips_clean.parquet`, dibuat oleh `scripts/prepare_data.py`
(Polars LazyFrame → `sink_parquet`, ZSTD), **diurutkan menurut `tpep_pickup_datetime`**.
Satu baris = satu perjalanan. File ini diabaikan `.gitignore`, jadi tiap anggota
menjalankan sendiri: `python scripts/download_data.py` lalu `python scripts/prepare_data.py`.

**Hasil yang terverifikasi** (dijalankan 2 Des 2026, Polars 2.2.0; angka yang sama juga
dihitung ulang secara terpisah dengan DuckDB langsung dari data mentah):

| Ukuran | Angka |
|--------|-------|
| Baris keluaran | 3.724.882 (7 baris di luar Januari 2026 dibuang) |
| Rentang waktu jemput | 2026-01-01 00:00:00 s.d. 2026-01-31 23:59:59 |
| Baris valid | 3.492.504 (93,8%) |
| Baris tidak valid | 232.378 (6,2%) |
| Perjalanan jam padat | 2.388.843 (2.207.590 di antaranya valid, 63,2% dari baris valid) |
| Ukuran file | sekitar 93 MB, 21 kolom (jumlah byte tepatnya bisa berbeda sedikit antar versi Polars/ZSTD, jadi jangan dijadikan patokan uji) |

Rincian penyebab `is_valid = false` (satu baris bisa kena lebih dari satu sebab):
jarak ≤ 0 sebanyak 125.738; durasi ≤ 0 sebanyak 45.070; `fare_amount` atau
`total_amount` ≤ 0 sebanyak 41.591; zona tidak dikenal 25.249; durasi > 180 menit
sebanyak 1.755; jarak > 100 mil sebanyak 162.

Nama zona sudah digabung ke dalam file ini, jadi **kueri tidak perlu join** ke
`taxi_zone_lookup.csv`. Tidak ada nilai kosong di kolom mana pun kecuali
`kecepatan_mph` (45.070, saat durasi ≤ 0) dan `tarif_per_mil` (125.738, saat jarak ≤ 0).

| Nama Kolom | Tipe (Polars) | Satuan / Nilai | Asal |
|------------|:-------------:|----------------|------|
| `tpep_pickup_datetime` | Datetime("us") | waktu lokal NYC | mentah |
| `tpep_dropoff_datetime` | Datetime("us") | waktu lokal NYC | mentah |
| `tanggal` | Date | 2026-01-01 … 2026-01-31 | tanggal dari pickup |
| `jam_pickup` | Int8 | 0–23 | jam dari pickup |
| `hari_minggu` | Int8 | 1 = Senin … 7 = Minggu (ISO) | dari pickup |
| `jenis_hari` | String | `hari_kerja` / `akhir_pekan` | dari `hari_minggu` |
| `is_jam_padat` | Boolean | jam dengan kemacetan di atas rata-rata; lihat aturan di bawah | turunan |
| `pulocationid` | Int16 | ID zona 1–265 | mentah |
| `dolocationid` | Int16 | ID zona 1–265 | mentah |
| `pu_borough`, `pu_zone` | String | nama borough / zona asal | join `taxi_zone_lookup.csv` |
| `do_borough`, `do_zone` | String | nama borough / zona tujuan | join `taxi_zone_lookup.csv` |
| `trip_distance` | Float32 | mil | mentah |
| `durasi_menit` | Float32 | menit (dropoff − pickup) | turunan |
| `kecepatan_mph` | Float32 | mil per jam; null jika durasi ≤ 0 | turunan |
| `fare_amount` | Float32 | USD | mentah |
| `total_amount` | Float32 | USD | mentah |
| `tarif_per_mil` | Float32 | USD per mil; null jika jarak ≤ 0 | turunan |
| `payment_type` | Int8 | 0–4 | mentah |
| `is_valid` | Boolean | `true` jika lolos semua aturan kualitas | turunan |

Kesepakatan kueri: perbandingan median tarif dan durasi memakai `WHERE is_valid`; persentase baris tidak valid dihitung dari seluruh baris.

Uang, jarak, dan durasi disimpan **Float32**, sesuai rencana di
`docs/architecture.md`. Presisinya jauh lebih dari cukup (nilai terbesar ribuan
dengan dua angka di belakang koma) dan berkasnya jadi sekitar 14 MB lebih kecil.
Satu akibat praktis untuk peran B: `round()` pada kolom Float32 mengembalikan
Float32, sehingga hasilnya bisa tampil seperti `58.900001525878906`. Kalau
angkanya mau dibulatkan untuk tampilan, cast dulu ke DOUBLE:
`round(med_durasi::DOUBLE, 1)`.

**Aturan pembersihan yang dipakai pipeline** (ambang masih bisa diubah tim; ubah
konstanta di bagian atas `scripts/prepare_data.py` lalu jalankan ulang dengan `--force`):

- Batasi waktu jemput ke Januari 2026 (`2026-01-01 00:00` ≤ pickup < `2026-02-01 00:00`).
- Durasi ≤ 0 atau > 180 menit → tidak valid.
- `trip_distance` ≤ 0 atau > 100 mil → tidak valid.
- `fare_amount` ≤ 0 atau `total_amount` ≤ 0 → tidak valid (menyingkirkan baris koreksi bernilai negatif).
- Zona 264/265 (tidak diketahui) → tidak valid.
- Rute (pasangan zona asal→tujuan) baru dibandingkan jika memiliki minimal 30 perjalanan valid per kelompok.
- Jam padat = hari kerja pukul **08:00–19:59**, akhir pekan pukul **11:00–20:59**.

Baris tidak valid **tidak dibuang**, hanya ditandai `is_valid = false`, supaya
persentasenya bisa ditampilkan di dashboard. Baris di luar Januari 2026 **dibuang**.

### Keputusan tim yang sudah disahkan

Tidak ada lagi yang terbuka di kontrak data ini. Empat keputusan berikut sudah final
per 5 Desember 2026 dan jangan diubah sendirian:

**Metrik tarif utama: `fare_amount`.** `total_amount` tetap tersedia sebagai pilihan
di sidebar, tetapi bukan angka utama KPI. Alasannya kolom `extra` pada data mentah
melonjak dari rata-rata sekitar 0,65 USD menjadi sekitar 2,4 USD persis pada pukul
16:00–19:59 hari kerja, karena TLC memang memungut surcharge jam sibuk di jendela itu.
Memakai `total_amount` membuat kesimpulan "jam padat lebih mahal" benar dengan
sendirinya: 93,8% rute tampak lebih mahal, dibanding 53,5% bila memakai `fare_amount`.

**Definisi jam padat diturunkan dari data, bukan dari asumsi jam berangkat kerja.**
Aturannya: jam padat adalah jam yang kecepatan median perjalanannya berada di bawah
median hari itu. Hasilnya hari kerja 08:00–19:59 (median hari 9,08 mph) dan akhir
pekan 11:00–20:59 (median hari 10,22 mph).

Asumsi awal kami, pagi 07:00–09:59 dan sore 16:00–19:59, ternyata tidak didukung data.
Pukul 07:00 justru termasuk lancar (10,51 mph), sedangkan jam termacet adalah 15:00
(7,69 mph) dan 11:00 (7,75 mph) yang semula tidak terhitung. Diuji langsung: jendela
surcharge TLC 16:00–19:59 dibandingkan siang hari kerja 10:00–15:59 malah **0,87 menit
lebih cepat**, dan hanya 28,5% rute yang lebih lama. Kemacetan di Januari 2026 bukan dua
puncak, melainkan satu blok panjang sepanjang jam kerja.

Definisi baru juga jauh lebih tajam saat diuji per rute dengan ambang 30 perjalanan:

| Definisi | Rute lolos | Selisih durasi | Rute lebih lama saat padat |
|---|---:|---:|---:|
| lama (hari kerja 7–9 & 16–19) | 3.291 | +2,18 menit | 84,6% |
| baru, hari kerja | 3.486 | +4,68 menit | 98,1% |
| baru, akhir pekan | 2.365 | +3,46 menit | 98,8% |

Karena istilah "jam sibuk" menyesatkan untuk jendela selebar itu, kolomnya bernama
`is_jam_padat`, bukan `is_jam_sibuk`.

**Baris tidak valid ditandai, tidak dibuang,** supaya persentasenya bisa ditampilkan
sebagai KPI kualitas data.

**Ambang pembersihan disahkan apa adanya.** Durasi di atas 180 menit hanya menyingkirkan
1.755 baris dan jarak di atas 100 mil hanya 162 baris, jadi ambangnya longgar dan tidak
memotong data yang wajar.

---

## Lapis Agregat — `data/aggregated/` (dipakai dashboard)

> **Ini sumber data utama dashboard, bukan `trips_clean.parquet`.** Kueri dan UI
> mengambil pathnya lewat `src/data.py`, tidak pernah menulis path langsung.

Dibuat oleh `scripts/aggregate_data.py` dari `data/processed/trips_clean.parquet`:

```bash
python scripts/aggregate_data.py                        # buat semua agregat
python scripts/aggregate_data.py --force                # tulis ulang
python scripts/aggregate_data.py --force --hanya median_global   # satu agregat saja
```

Enam berkas, **total sekitar 10,2 MB** dibanding 93 MB berkas barisnya, yaitu 11%.
Karena sekecil itu, berkas agregat **sengaja ikut ter-commit** (ada pengecualian
khusus di `.gitignore`), sehingga aplikasi di Streamlit Community Cloud tidak
perlu mengunduh berkas besar saat start dan cold start tidak menanggung ongkos
unduhan.

| Berkas | Nama di `src/data.py` | Baris | Ukuran | Kolom |
|--------|----------------------|------:|-------:|-------|
| `agg_rute.parquet` | `"rute"` | 101.782 | 4,24 MB | `pulocationid`, `dolocationid`, `pu_borough`, `pu_zone`, `do_borough`, `do_zone`, `jenis_hari`, `is_jam_padat`, `n`, `med_durasi`, `med_fare`, `med_total`, `med_jarak`, `med_kecepatan`, `med_tarif_per_mil`, `durasi_p10`, `durasi_p25`, `durasi_p75`, `durasi_p90`, `fare_p10`, `fare_p25`, `fare_p75`, `fare_p90` |
| `agg_rute_harian.parquet` | `"rute_harian"` | 521.867 | 4,32 MB | `pulocationid`, `dolocationid`, `tanggal`, `is_jam_padat`, `n`, `med_durasi`, `med_fare`, `med_total` |
| `agg_jam.parquet` | `"jam"` | 744 | 12,7 KB | `tanggal`, `jam_pickup`, `jenis_hari`, `is_jam_padat`, `n`, `med_durasi`, `med_fare`, `med_total`, `med_kecepatan` |
| `agg_zona.parquet` | `"zona"` | 11.071 | 119 KB | `pulocationid`, `pu_borough`, `pu_zone`, `jam_pickup`, `jenis_hari`, `n`, `med_durasi`, `med_fare`, `med_kecepatan` |
| `agg_median_global.parquet` | `"median_global"` | 103.357 | 1,87 MB | `tingkat`, `pulocationid`, `dolocationid`, `pu_borough`, `pu_zone`, `do_borough`, `do_zone`, `jenis_hari`, `is_jam_padat`, `n`, `med_durasi`, `med_fare`, `med_total`, `med_jarak`, `med_kecepatan`, `med_tarif_per_mil` |
| `agg_kualitas.parquet` | `"kualitas"` | 31 | 4,6 KB | `tanggal`, `n_total`, `n_valid`, `n_durasi_nol`, `n_durasi_panjang`, `n_jarak_nol`, `n_jarak_jauh`, `n_uang_tidak_wajar`, `n_zona_tidak_dikenal` |

Lima berkas pertama hanya berisi baris valid (`WHERE is_valid`). `agg_kualitas`
memakai **seluruh** baris, karena dari situlah persentase baris tidak valid
dihitung untuk kartu KPI. Jumlah `n` di kelima berkas pertama terverifikasi sama
persis dengan 3.492.504 baris valid, dan `sum(n_total)` di `agg_kualitas` sama
dengan 3.724.882.

Cara memakainya:

```python
import duckdb
from src.data import path_agregat

con.execute(
    "SELECT * FROM read_parquet(?) WHERE jenis_hari = ? AND n >= ?",
    [path_agregat("rute"), "hari_kerja", 30],
)
```

**Median tidak bisa dijumlahkan**, dan dashboard dirancang supaya persoalan itu tidak
pernah muncul. Median dari median per hari bukan median suatu rentang tanggal, karena itu
dashboard **tidak menyediakan slider rentang tanggal sembarang**. Pembagiannya:

- `agg_rute` adalah sumber angka KPI dan perbandingan jam padat vs jam lengang.
  Mediannya dihitung sekali atas seluruh Januari 2026, jadi **tepat**.
- `agg_rute_harian` dan `agg_jam` dipakai untuk tren harian. Angkanya juga **tepat**,
  karena dibaca per hari, bukan digabung antar hari.

Dengan begitu tidak ada satu pun angka hampiran di dashboard.

### Median tepat seluruh Januari — `agg_median_global`

Angka "median seluruh Januari" tetap tidak bisa diambil dari `agg_rute` maupun
`agg_rute_harian`. Keduanya menyimpan median **per kelompok**, dan median per
kelompok tidak bisa digabung menjadi median global: menghitung median dari kolom
median, atau rata-rata tertimbangnya, sama-sama memberi angka yang salah.
Buktinya dari data ini sendiri: median durasi seluruh Januari yang tepat adalah
**13,48 menit**, sedangkan median kolom `med_durasi` di `agg_rute_harian`
memberi 22,27 menit (meleset +8,78 menit) dan rata-rata tertimbangnya memberi
16,52 menit (meleset +3,04 menit).

Karena itu `agg_median_global` menghitung mediannya **sekali jalan di atas baris
mentah**, lewat satu kueri `GROUPING SETS`. Satu berkas memuat lima tingkat
agregasi sekaligus, dibedakan kolom `tingkat`:

| `tingkat` | Isi | Baris |
|-----------|-----|------:|
| `global` | seluruh perjalanan valid Januari 2026 | 1 |
| `global_jenis_hari` | `hari_kerja` vs `akhir_pekan` | 2 |
| `global_jenis_hari_padat` | `jenis_hari` × `is_jam_padat` | 4 |
| `rute` | satu baris per rute, seluruh Januari | 39.427 |
| `rute_jenis_hari` | rute × `jenis_hari`, seluruh Januari | 63.923 |

Kolom dimensi yang tidak dipakai di satu tingkat **bernilai NULL** — di tingkat
`global`, misalnya, `pulocationid`, `dolocationid`, `pu_zone`, `jenis_hari`, dan
`is_jam_padat` semuanya NULL. Jadi setiap kueri ke berkas ini **wajib** menyaring
`tingkat`, kalau tidak kelima tingkat akan tercampur. `sum(n)` di masing-masing
tingkat sama persis dengan 3.492.504 baris valid. Dari 39.427 rute di tingkat
`rute`, 7.567 rute punya `n >= 30` sesuai ambang minimal perjalanan per kelompok.

Nilai `tingkat` yang sah tersedia di `src.data.TINGKAT_MEDIAN`, dan
`src.data.tingkat_median_sah()` dipakai sebagai whitelist sebelum nilai dari
widget atau URL masuk ke kueri:

```python
from src.data import path_agregat, tingkat_median_sah

con.execute(
    "SELECT med_durasi, med_fare FROM read_parquet(?) WHERE tingkat = ?",
    [path_agregat("median_global"), tingkat_median_sah("global")],
)

con.execute(
    "SELECT pu_zone, do_zone, n, med_durasi, med_fare FROM read_parquet(?) "
    "WHERE tingkat = ? AND n >= ? ORDER BY n DESC LIMIT 10",
    [path_agregat("median_global"), tingkat_median_sah("rute"), 30],
)
```

Angka hasil nyata di tingkat `global`: median durasi **13,48 menit**, median
`fare_amount` **15,60 USD**, median `total_amount` **23,05 USD**, median jarak
**1,90 mil**, median kecepatan **9,41 mph**.

**Box plot juga dilayani dari lapis agregat.** Box plot hanya butuh lima angka, bukan
jutaan baris, sehingga `agg_rute` menyimpan `durasi_p10/p25/p75/p90` dan
`fare_p10/p25/p75/p90` hasil `quantile_cont()`. Akibatnya **dashboard sama sekali tidak
memerlukan berkas baris mentah 93 MB itu**: aplikasi di Streamlit Community Cloud
cukup jalan dari 10,2 MB yang ikut di repo, tanpa unduhan saat build maupun saat
start.
`src.data.path_trips_penuh()` tetap ada untuk analisis sekali jalan di laptop, bukan
untuk dashboard.

Kalau ambang pembersihan atau definisi jam padat diubah, urutannya:
`python scripts/prepare_data.py --force` lalu `python scripts/aggregate_data.py --force`.

## Tabel Referensi Zona — `data/raw/taxi_zone_lookup.csv` (ikut ter-commit)

Berbeda dari berkas mentah lain di `data/raw/`, tabel zona TLC ini **ikut
ter-commit** (ada pengecualian di `.gitignore`). Ukurannya hanya 12 KB, dan
tanpa berkas ini daftar zona hanya bisa disusun dari nama zona yang kebetulan
muncul di `agg_rute`, yaitu **260 zona** — padahal NYC punya **263 zona sah**
(`LocationID` 1–263; 264 "Unknown" dan 265 "Outside of NYC" bukan zona
sungguhan dan barisnya ditandai tidak valid oleh `scripts/prepare_data.py`).
Tiga zona sisanya tidak pernah menjadi titik jemput maupun tujuan di Januari
2026.

Pathnya diambil lewat pintu akses yang sama dengan agregat:

```python
import duckdb
from src.data import path_zona

con.execute(
    "SELECT LocationID AS zona_id, Borough AS borough, Zone AS zona "
    "FROM read_csv_auto(?) WHERE LocationID NOT IN (?, ?) ORDER BY 2, 3",
    [path_zona(), 264, 265],
)
```

Konstanta `src.data.ZONA_TIDAK_DIKENAL` berisi `(264, 265)` supaya kode lain
tidak perlu menuliskan angka itu lagi.

## Verifikasi Kontrak Data — `scripts/verify_data.py`

Angka-angka di dokumen ini tidak ada gunanya kalau tidak pernah diuji ulang.
`scripts/verify_data.py` memeriksanya langsung ke berkas Parquet:

```bash
python scripts/verify_data.py          # cetak semua pemeriksaan
python scripts/verify_data.py --diam   # hanya yang gagal
```

Skrip keluar dengan kode 1 kalau ada satu pemeriksaan gagal, jadi aman dipakai
sebelum commit atau di CI. Yang diperiksa (52 pemeriksaan):

1. Keenam berkas agregat ada dan jumlah barisnya persis seperti tabel di atas.
2. Rekonsiliasi `sum(n)` = 3.492.504 di `agg_rute`, `agg_rute_harian`,
   `agg_jam`, `agg_zona`, dan di kelima tingkat `agg_median_global`; serta
   `sum(n_total)` = 3.724.882 dan `sum(n_valid)` = 3.492.504 di `agg_kualitas`.
3. Rentang tanggal tepat 1–31 Januari 2026, 31 hari tanpa bolong.
4. Aturan jam padat: hari kerja pukul 08–19, akhir pekan pukul 11–20; dan
   pembagian padat/lengang di `agg_rute` serta `agg_rute_harian` menghasilkan
   jumlah perjalanan yang sama dengan `agg_jam`.
5. Label `jenis_hari` cocok dengan hari ISO dari kolom `tanggal`.
6. Tabel zona berisi 263 zona sah, `LocationID` tidak ganda, semua zona yang
   dipakai agregat ada di tabel itu, dan `agg_rute` bebas zona 264/265.
7. Kolom kunci tidak null dan `n` selalu positif.

Jalankan skrip ini setiap kali `scripts/aggregate_data.py` dijalankan ulang,
atau setiap kali ambang pembersihan dan definisi jam padat diubah — karena
kalau angkanya berubah, dokumen ini dan kueri Peran B ikut harus diperbarui.
