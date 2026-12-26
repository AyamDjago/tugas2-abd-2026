# Deteksi Anomali Rute-Hari — Analitik Lanjutan

Dokumen ini menjelaskan bagian **analitik lanjutan** peran Data Backend:
`src/anomali.py`. Kodenya berdiri sendiri, tidak mengubah pipeline maupun
kueri dashboard, dan bisa dijalankan dari root repo dengan:

```
python src/anomali.py              # laporan evaluasi lengkap
python src/anomali.py --ringkas    # tanpa tabel temuan
python -m pytest tests/test_anomali.py -v
```

## 1. Yang dideteksi

Bukan satu perjalanan ganjil, melainkan **rute-hari yang berperilaku
menyimpang**: kombinasi (zona jemput, zona antar, tanggal, jam padat/lengang)
yang median durasi atau median tarifnya jauh berbeda dari kebiasaan rute itu
sendiri. Bentuk kejadian nyata yang seperti ini: jalan ditutup, kemacetan tak
biasa, cuaca buruk, atau tarif yang salah tercatat.

Unit analisisnya sengaja rute-hari, bukan perjalanan, karena seluruh fitur
dihitung dari lapis agregat yang sudah ada.

## 2. Hemat memori

Semua fitur berasal dari satu kueri DuckDB berparameter atas
`data/aggregated/agg_rute_harian.parquet` (4,12 MB, 521.867 baris). Berkas
baris mentah `data/processed/trips_clean.parquet` (± 93 MB) **tidak pernah
dibuka** — ada test khusus yang menggagalkan build kalau itu terjadi
(`test_tidak_membuka_berkas_baris_mentah`).

Penyaringan, penghitungan nilai acuan per rute (median dan MAD), dan penurunan
fitur semuanya dikerjakan di dalam mesin SQL. Yang masuk ke memori Python hanya
matriks `float32`:

| Bagian | Memori matriks |
| --- | --- |
| latih | 0,57 MB |
| validasi | 0,29 MB |
| uji | 0,38 MB |
| kolom pengenal (meta) ketiga periode | 2,50 MB |

`IsolationForest` juga dipasang dengan `max_samples` terbatas, jadi tiap pohon
hanya memegang sebagian kecil baris berapa pun besarnya data.

## 3. Pembagian data latih / validasi / uji

Pembagian menurut **waktu**, bukan acak. Pembagian acak akan bocor, karena
nilai acuan per rute dihitung dari hari-hari di sekitarnya.

| Bagian | Tanggal | Baris | Hari | Dipakai untuk |
| --- | --- | --- | --- | --- |
| latih | 1–14 Jan 2026 | 29.885 | 14 | nilai acuan per rute **dan** pelatihan model |
| validasi | 15–21 Jan 2026 | 15.290 | 7 | hanya memilih hiperparameter |
| uji | 22–31 Jan 2026 | 20.063 | 10 | satu-satunya sumber angka yang dilaporkan |

Nilai acuan (median dan MAD tiap rute) dihitung **hanya** dari periode latih
lalu dipakai apa adanya untuk menilai dua periode berikutnya. Ada dua test yang
menjaga ini: `test_acuan_rute_hanya_dari_periode_latih` (nilai acuan satu rute
harus identik di ketiga periode) dan `test_acuan_cocok_dengan_median_periode_latih`.

Rute disaring dulu: minimal 10 perjalanan per rute-hari dan minimal 8 hari
latih per rute, menyisakan **2.409** kombinasi rute × jam padat.

## 4. Model dan fitur

Lima fitur, semuanya relatif terhadap kebiasaan rute itu sendiri:

1. `z_durasi` — (median durasi − acuan) / (MAD + 0,5)
2. `z_fare` — (median tarif − acuan) / (MAD + 0,5)
3. `log_rasio_durasi`
4. `log_rasio_fare`
5. `log_rasio_tarif_per_menit`

Peredam 0,5 menahan pembagian dengan MAD nol pada rute yang sangat seragam.

Model: `RobustScaler` → `IsolationForest` (300 pohon, `contamination = 0,05`,
benih tetap 42). Penskalaan perlu karena fitur z-skor dan fitur log berbeda
skala; tanpa itu pemisahan acak Isolation Forest hampir selalu jatuh di kolom
berskala besar.

**Pemilihan hiperparameter dilakukan di periode validasi, bukan periode uji.**
Kriterianya ditetapkan di muka: F1 rata-rata pada ambang kerja, dirata-ratakan
atas 5 benih × 3 skenario gangguan; average precision hanya pemecah seri.

| `max_samples` | F1 validasi | AP validasi |
| --- | --- | --- |
| 256 | 0,8623 | 0,9154 |
| 1024 | 0,9455 | 0,9789 |
| 4096 | 0,9466 | 0,9749 |
| **16384** | **0,9467** | 0,9676 |

Keempat calon praktis seri pada F1 (0,9455–0,9467); nilai 16384 yang menang.

Pembanding: **z-skor robust** tanpa pelatihan sama sekali — ambil nilai mutlak
terbesar antara `z_durasi` dan `z_fare`. Gunanya untuk melihat apakah modelnya
benar-benar menambah nilai dibanding aturan ambang biasa.

## 5. Evaluasi

Data ini **tidak punya label anomali sungguhan**, jadi F1 atau AUC tidak bisa
dihitung langsung. Dua cara yang dipakai:

### 5a. Injeksi anomali sintetis

Sebagian baris periode uji (5%) sengaja dirusak: median durasi atau median
tarifnya dikali faktor acak 1,5–3,0, separuh ke atas dan separuh ke bawah.
Gangguan dibuat di ruang nilai asli lalu seluruh fitur dihitung ulang, supaya
merambat persis seperti anomali sungguhan akan merambat. Kedua metode menandai
jumlah baris yang sama (5% teratas), jadi precision-nya sebanding.

Hasil di periode uji (1.003 baris disuntik dari 20.063):

| Skenario | Metode | Subset | Precision | Recall | F1 | ROC-AUC | AP |
| --- | --- | --- | --- | --- | --- | --- | --- |
| durasi | Isolation Forest | seluruh uji | 0,540 | 0,540 | 0,540 | 0,961 | 0,499 |
| durasi | z-skor robust | seluruh uji | 0,407 | 0,408 | 0,408 | 0,882 | 0,426 |
| tarif | Isolation Forest | seluruh uji | 0,701 | 0,702 | 0,702 | 0,983 | 0,687 |
| tarif | z-skor robust | seluruh uji | 0,515 | 0,515 | 0,515 | 0,925 | 0,579 |
| campuran | Isolation Forest | seluruh uji | 0,620 | 0,620 | 0,620 | 0,971 | 0,592 |
| campuran | z-skor robust | seluruh uji | 0,456 | 0,457 | 0,456 | 0,902 | 0,500 |
| durasi | Isolation Forest | tanpa hari kejadian | 0,735 | 0,737 | 0,736 | 0,988 | 0,737 |
| tarif | Isolation Forest | tanpa hari kejadian | 0,808 | 0,810 | 0,809 | 0,995 | 0,863 |
| campuran | Isolation Forest | tanpa hari kejadian | 0,764 | 0,765 | 0,764 | 0,991 | 0,804 |
| campuran | z-skor robust | tanpa hari kejadian | 0,611 | 0,612 | 0,612 | 0,964 | 0,663 |

Isolation Forest mengungguli pembanding di semua skenario dan semua subset.

### 5b. Stabilitas antar jendela latih

Periode latih dibelah dua (1–7 dan 8–14 Januari, masing-masing 7 hari), satu
model dilatih di tiap belahan dengan benih berbeda, keduanya menilai periode
uji yang sama. Tidak ada label di sini, jadi ini mengukur **reliabilitas**,
bukan akurasi.

| Ukuran | Nilai |
| --- | --- |
| baris ditandai jendela A / B | 1.004 / 1.004 |
| indeks Jaccard himpunan temuan | **0,856** |
| korelasi peringkat Spearman skor | **0,978** |

Artinya sekitar 86% temuan sama persis walaupun modelnya dilatih dari dua
minggu yang berbeda.

## 6. Temuan nyata: 27–30 Januari 2026

Di luar evaluasi, modul ini juga meringkas rasio durasi harian — median
seluruh rute pada satu hari dibanding acuan rutenya masing-masing:

| Tanggal | Rasio | | Tanggal | Rasio |
| --- | --- | --- | --- | --- |
| 22 Jan | 1,111 | | 27 Jan | **1,300** |
| 23 Jan | 1,093 | | 28 Jan | **1,304** |
| 24 Jan | 1,022 | | 29 Jan | **1,344** |
| 25 Jan | 0,993 | | 30 Jan | **1,318** |
| 26 Jan | 0,925 | | 31 Jan | 1,125 |

**27–30 Januari tampak seperti kejadian sekota**: separuh rute 30% lebih lambat
daripada kebiasaannya sendiri, empat hari berturut-turut. Ambang 1,25 yang
memisahkannya ditetapkan di muka, bukan dicocokkan ke hasil.

Rute-hari paling menyimpang semuanya jatuh di hari-hari itu, terpusat di
koridor Manhattan–Queens (zona 137, 141, 229, 233, 262) dengan durasi 2,5–3,5
kali acuan rutenya, sementara tarifnya hanya naik 1,7–2,3 kali. Pola "durasi
naik jauh lebih cepat daripada tarif" memang khas kemacetan, bukan kesalahan
pencatatan tarif.

Inilah sebabnya angka precision "seluruh periode uji" jauh lebih rendah
daripada "tanpa hari kejadian": detektornya menemukan anomali **nyata** yang
tidak ada di daftar label sintetis, dan setiap temuan nyata itu dihitung
sebagai salah.

## 7. Keterbatasan

Ditulis juga di docstring `src/anomali.py` dan dicetak di akhir laporan.

- **Tidak ada label anomali sungguhan.** Semua angka precision/recall/F1/AUC
  mengukur kemampuan menemukan gangguan **buatan** yang kami suntikkan sendiri,
  dengan bentuk gangguan yang kami tentukan sendiri. Itu **bukan** akurasi
  mendeteksi kemacetan atau kecurangan nyata dan tidak boleh dilaporkan begitu.
- **Precision yang dilaporkan adalah batas bawah.** Baris uji yang tidak
  dirusak diperlakukan sebagai normal, padahal bagian 6 menunjukkan sebagiannya
  memang anomali. Precision sebenarnya kemungkinan lebih tinggi.
- **Tolok ukur sintetis sebetulnya menguntungkan pembanding z-skor**, karena
  gangguannya adalah pergeseran pada besaran yang persis diukur z-skor itu.
  Isolation Forest tetap menang, tapi selisihnya sebenarnya lebih besar
  daripada yang terlihat di tabel.
- **Gangguan sintetis lebih kentara daripada kenyataan.** Anomali nyata bisa
  jauh lebih halus, bertahap, atau mengenai banyak rute sekaligus sehingga
  justru terlihat seperti pola normal.
- **Median agregat, bukan perjalanan per perjalanan.** Satu perjalanan ganjil
  tidak akan terlihat. Itu pilihan sadar demi hemat memori.
- **Rute sepi dibuang.** Syarat n ≥ 10 dan ≥ 8 hari latih menyisakan 2.409 dari
  39.427 rute. Anomali di rute sepi tidak akan pernah terdeteksi di sini.
- **Januari 2026 saja.** Pola musiman dan hari libur tidak bisa dipisahkan dari
  anomali; 1 Januari wajar tampak menyimpang.
- **Bukan sebab-akibat.** Modul ini menandai rute-hari yang menyimpang, bukan
  menjelaskan kenapa. Tidak ada data cuaca, penutupan jalan, atau acara kota
  untuk memastikan dugaan di bagian 6.

## 8. Antarmuka untuk peran lain

```python
from src.anomali import deteksi_anomali_rute_hari

temuan = deteksi_anomali_rute_hari(batas_tampil=50)
```

Mengembalikan `polars.DataFrame` berisi rute, tanggal, `is_jam_padat`, `n`,
nilai terukur, nilai acuan rute, `rasio_durasi`, `rasio_fare`, `skor_anomali`,
dan penanda `ditandai`. Periode uji dinilai **tanpa gangguan buatan apa pun** —
injeksi hanya dipakai untuk mengukur mutu model, tidak pernah masuk keluaran
ini. Fungsi ini menerima koneksi DuckDB bersama sebagai argumen pertama dan
memakai `con.cursor()` di dalamnya, jadi aman dipanggil dari dashboard yang
memegang koneksi `@st.cache_resource`.

Pemanggilan pertama melatih model (± 15 detik), jadi bungkus dengan
`@st.cache_data` kalau dipakai di Streamlit.
