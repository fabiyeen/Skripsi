# Hasil pengujian (dibuat otomatis)

## Lingkungan pengujian

- CPU: Intel(R) Xeon(R) Processor @ 2.10GHz (4 inti), RAM 15.7 GiB
- OS: Linux-6.18.44-fc-v1362-x86_64-with-glibc2.39
- Python 3.13.18, PostgreSQL 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1), uvicorn 1 worker, pool koneksi DB pool_size=10, max_overflow=20
- Server, basis data, SMTP sink, dan generator beban berjalan di mesin yang sama.
- Waktu uji: 2026-12-08T03:23:07.228204+00:00

**Tabel 4.x Waktu pemrosesan pesanan (t1 tiket terkirim - t0 pembayaran terverifikasi)**

| Pengiriman e-mail | Pembeli bersamaan | Pesanan | Rata-rata (s) | P50 (s) | P95 (s) | Maks (s) | < 5 s (%) | Throughput (pesanan/s) | Galat |
|---|---|---|---|---|---|---|---|---|---|
| Berkas .eml (tanpa jaringan) | 1 | 100 | 0.084 | 0.080 | 0.122 | 0.188 | 100.0 | 11.1 | 0 |
| Berkas .eml (tanpa jaringan) | 5 | 200 | 0.396 | 0.407 | 0.527 | 0.574 | 100.0 | 10.5 | 0 |
| Berkas .eml (tanpa jaringan) | 10 | 200 | 0.748 | 0.742 | 0.984 | 1.100 | 100.0 | 10.6 | 0 |
| Berkas .eml (tanpa jaringan) | 25 | 200 | 1.691 | 1.618 | 2.519 | 3.761 | 100.0 | 11.2 | 0 |
| Berkas .eml (tanpa jaringan) | 50 | 200 | 2.066 | 1.982 | 2.905 | 4.469 | 100.0 | 11.5 | 0 |
| SMTP lokal | 1 | 100 | 0.088 | 0.089 | 0.125 | 0.157 | 100.0 | 11.1 | 0 |
| SMTP lokal | 5 | 200 | 0.432 | 0.434 | 0.577 | 0.624 | 100.0 | 10.4 | 0 |
| SMTP lokal | 10 | 200 | 0.836 | 0.841 | 1.101 | 1.243 | 100.0 | 10.2 | 0 |
| SMTP lokal | 25 | 200 | 1.858 | 1.851 | 2.732 | 3.796 | 100.0 | 10.7 | 0 |
| SMTP lokal | 50 | 200 | 2.386 | 2.273 | 3.414 | 5.229 | 99.5 | 10.6 | 0 |
| SMTP + jeda 500 ms | 1 | 100 | 0.596 | 0.602 | 0.634 | 0.709 | 100.0 | 10.3 | 0 |
| SMTP + jeda 500 ms | 5 | 200 | 0.959 | 0.955 | 1.114 | 1.249 | 100.0 | 9.7 | 0 |
| SMTP + jeda 500 ms | 10 | 200 | 1.374 | 1.378 | 1.659 | 1.799 | 100.0 | 9.7 | 0 |
| SMTP + jeda 500 ms | 25 | 200 | 2.316 | 2.225 | 3.308 | 3.842 | 100.0 | 10.1 | 0 |
| SMTP + jeda 500 ms | 50 | 200 | 2.688 | 2.563 | 3.612 | 5.244 | 99.5 | 10.3 | 0 |

**Tabel 4.x Waktu respons API dari sisi klien**

| Pengiriman e-mail | Pembeli bersamaan | Buat pesanan P50 (ms) | Buat pesanan P95 (ms) | Webhook P50 (ms) | Webhook P95 (ms) |
|---|---|---|---|---|---|
| Berkas .eml (tanpa jaringan) | 1 | 64 | 94 | 14 | 57 |
| Berkas .eml (tanpa jaringan) | 5 | 344 | 456 | 123 | 204 |
| Berkas .eml (tanpa jaringan) | 10 | 663 | 867 | 255 | 371 |
| Berkas .eml (tanpa jaringan) | 25 | 1360 | 2168 | 613 | 1249 |
| Berkas .eml (tanpa jaringan) | 50 | 2394 | 3216 | 1456 | 2292 |
| SMTP lokal | 1 | 61 | 95 | 15 | 55 |
| SMTP lokal | 5 | 350 | 462 | 127 | 202 |
| SMTP lokal | 10 | 678 | 870 | 268 | 387 |
| SMTP lokal | 25 | 1379 | 2285 | 641 | 1327 |
| SMTP lokal | 50 | 2583 | 3748 | 1660 | 2514 |
| SMTP + jeda 500 ms | 1 | 67 | 100 | 15 | 55 |
| SMTP + jeda 500 ms | 5 | 356 | 510 | 127 | 230 |
| SMTP + jeda 500 ms | 10 | 720 | 923 | 260 | 405 |
| SMTP + jeda 500 ms | 25 | 1320 | 2297 | 763 | 1454 |
| SMTP + jeda 500 ms | 50 | 2469 | 3674 | 1747 | 2726 |

**Tabel 4.x Rincian waktu per tahap (median)**

| Pengiriman e-mail | Pembeli bersamaan | t0 -> tiket terbit, P50 (s) | Tiket terbit -> e-mail terkirim, P50 (s) | Total P50 (s) |
|---|---|---|---|---|
| Berkas .eml (tanpa jaringan) | 1 | 0.024 | 0.054 | 0.080 |
| Berkas .eml (tanpa jaringan) | 5 | 0.189 | 0.200 | 0.407 |
| Berkas .eml (tanpa jaringan) | 10 | 0.395 | 0.356 | 0.742 |
| Berkas .eml (tanpa jaringan) | 25 | 1.033 | 0.600 | 1.618 |
| Berkas .eml (tanpa jaringan) | 50 | 1.405 | 0.560 | 1.982 |
| SMTP lokal | 1 | 0.025 | 0.059 | 0.089 |
| SMTP lokal | 5 | 0.198 | 0.235 | 0.434 |
| SMTP lokal | 10 | 0.408 | 0.416 | 0.841 |
| SMTP lokal | 25 | 1.119 | 0.705 | 1.851 |
| SMTP lokal | 50 | 1.544 | 0.710 | 2.273 |
| SMTP + jeda 500 ms | 1 | 0.024 | 0.570 | 0.602 |
| SMTP + jeda 500 ms | 5 | 0.209 | 0.740 | 0.955 |
| SMTP + jeda 500 ms | 10 | 0.406 | 0.958 | 1.378 |
| SMTP + jeda 500 ms | 25 | 1.128 | 1.122 | 2.225 |
| SMTP + jeda 500 ms | 50 | 1.555 | 1.039 | 2.563 |

**Tabel 4.x Hasil uji double booking (banyak pembeli memilih kursi yang sama bersamaan)**

| Pembeli rebutan 1 kursi | Percobaan | Total permintaan | Berhasil (201) | Ditolak (409) | Galat lain | Percobaan dengan tepat 1 pemenang | Double booking |
|---|---|---|---|---|---|---|---|
| 2 | 20 | 40 | 20 | 20 | 0 | 20/20 | 0 |
| 10 | 20 | 200 | 20 | 180 | 0 | 20/20 | 0 |
| 50 | 20 | 1000 | 20 | 980 | 0 | 20/20 | 0 |
| 100 | 20 | 2000 | 20 | 1980 | 0 | 20/20 | 0 |
| 200 | 20 | 4000 | 20 | 3980 | 0 | 20/20 | 0 |

**Tabel 4.x Uji rebutan pasangan kursi yang saling tumpang tindih**

| Pembeli per percobaan | Percobaan | Total permintaan | Berhasil (201) | Ditolak (409) | Galat lain (termasuk deadlock) | Rata-rata pemenang per blok 6 kursi | Kursi terjual ganda |
|---|---|---|---|---|---|---|---|
| 50 | 20 | 1000 | 45 | 955 | 0 | 2.25 | 0 |

**Tabel 4.x Uji idempotensi webhook (notifikasi pembayaran yang sama dikirim 5 kali bersamaan)**

| Pesanan | Salinan webhook per pesanan | Total webhook | HTTP 200 | Pesanan dengan tepat 1 e-mail | Pesanan dengan > 1 e-mail | Tiket terbit |
|---|---|---|---|---|---|---|
| 50 | 5 | 250 | 250 | 50 | 0 | 50 |

**Tabel 4.x Perbandingan sebelum dan sesudah perbaikan handler webhook (pengiriman e-mail ke berkas, batas waktu 180 s per skenario)**

| Pembeli bersamaan | Pesanan | Sebelum: selesai | Sebelum: P95 (s) | Sebelum: maks (s) | Sebelum: galat | Sesudah: selesai | Sesudah: P95 (s) | Sesudah: maks (s) | Sesudah: galat |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 100 | 100 (100%) | 0.123 | 0.1 | 0 | 100 (100%) | 0.122 | 0.2 | 0 |
| 5 | 200 | 200 (100%) | 0.479 | 0.6 | 0 | 200 (100%) | 0.527 | 0.6 | 0 |
| 10 | 200 | 200 (100%) | 0.805 | 1.0 | 0 | 200 (100%) | 0.984 | 1.1 | 0 |
| 25 | 200 | 200 (100%) | 1.349 | 1.7 | 0 | 200 (100%) | 2.519 | 3.8 | 0 |
| 50 | 200 | 46 (23%) | 2.458 | 150.8 | 120 | 200 (100%) | 2.905 | 4.5 | 0 |

## Keterangan gambar

- **Gambar 4.x** P95 waktu pemrosesan pesanan terhadap jumlah pembeli yang membayar bersamaan
  (`gambar-p95-vs-konkurensi.png`). Garis putus-putus = target P95 < 5 detik.
- **Gambar 4.x** Sebaran waktu pemrosesan per pesanan, jalur SMTP
  (`gambar-sebaran-waktu.png`). Kotak = kuartil 1-3, garis tengah = median, kumis = persentil 5-95.
- **Gambar 4.x** Perbandingan waktu pemrosesan proses manual dan sistem (`gambar-manual-vs-sistem.png`).
  Angka proses manual (15-20 menit) masih perkiraan dari draf dan perlu dikonfirmasi lewat wawancara.
- **Gambar 4.x** Rincian median waktu per tahap pemrosesan, jalur SMTP (`gambar-rincian-tahap.png`).
- **Gambar 4.x** Persentase pesanan yang e-tiketnya terkirim dalam batas 180 detik, sebelum dan sesudah perbaikan handler webhook (`gambar-sebelum-sesudah-perbaikan.png`).
