# Usage
1. Jalankan `python 1-get_kode_provinsi.py` untuk membentuk `kode_provinsi.csv`.
2. Jalankan `python 2-get_kode_pemda.py` untuk membentuk `daftar-pemda-{tahun}.csv` bagi tahun 2017–2026. Daftar 2024 juga disalin ke `kode_pemda.csv` untuk kompatibilitas dengan scraper lama. File tahunan yang sudah ada akan dilewati.
   - Untuk mengambil tahun tertentu: `python 2-get_kode_pemda.py --years 2024 2025 2026`.
   - Untuk mengganti daftar yang sudah ada: `python 2-get_kode_pemda.py --overwrite`.
3. Jalankan `python 3-get_akun_tkdd.py` untuk membentuk daftar akun terpisah `akun-tkdd-{tahun}.csv` untuk setiap tahun 2017–2026. File yang sudah ada akan dilewati.
   - Untuk mengambil tahun tertentu: `python 3-get_akun_tkdd.py --years 2024 2025 2026`.
   - Untuk mengganti file yang sudah ada: `python 3-get_akun_tkdd.py --overwrite`.
4. `4-tkdd_scraper-concurrent.py` adalah scraper lama.
5. Jalankan `5-fetch_tkdd_resumable.py` untuk mengambil data dan melanjutkan target yang belum selesai. Hasil disimpan terpisah ke `data-tkdd-{tahun}.csv`.
6. Alternatif dengan 10 worker: jalankan `python 7-fetch_tkdd_concurrent.py`. Script ini mendahulukan tahun 2026 dan 2025, lalu melanjutkan target lain yang belum selesai. Gunakan `--workers 5` untuk mengubah jumlah koneksi atau `--limit 20` untuk membatasi jumlah target.
7. Pasang `tqdm` jika belum tersedia: `python -m pip install tqdm`.
8. Jalankan `6-monitor_tkdd_fetch_progress.py` di terminal lain untuk memantau progress. Nama tahun tampil pada baris tersendiri dan progress bar diperbarui di baris berikutnya. Tambahkan `--once` untuk menampilkan status satu kali.

## Perbandingan daftar pemda 2017–2026

Perbandingan memakai kode provinsi, kode pemda, dan nama dari setiap `daftar-pemda-{tahun}.csv`.

| Tahun | Jumlah entri | Perubahan dari tahun sebelumnya | Kode dan nama sama? |
|---:|---:|---:|:---|
| 2017 | 576 | — | Acuan |
| 2018 | 576 | 0 | Ya |
| 2019 | 576 | 0 | Ya |
| 2020 | 576 | 0 | Ya |
| 2021 | 576 | 0 | Ya |
| 2022 | 576 | 0 | Ya |
| 2023 | 584 | +8 | Tidak; 75 entri baru dan 67 entri lama berubah/hilang |
| 2024 | 584 | 0 | Ya |
| 2025 | 584 | 0 | Ya |
| 2026 | 584 | 0 | Ya |

Jumlah entri adalah jumlah baris pada daftar, termasuk entri provinsi dan agregat `Semua pemda` jika tersedia; jadi angka ini menunjukkan jumlah target fetch, bukan hanya kabupaten/kota.

# Mengatasi Error Discconnected
Website DJPK akan otomatis berubah menjadi mode maintenance jika kita melakukan requests terlalu banyak dalam rentang waktu yang singkat. Solusinya, ambil data dari web Jaga.id yagn tidak membatasi requests. Selain itu, response sudah dalam bentuk json. Silakan gunakan [jaga-apbd-scraper](https://github.com/BetaUliansyah/jaga-apbd-scraper) atau jaga-tkdd-scraper (under development).
