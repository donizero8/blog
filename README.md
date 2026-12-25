# Dony’s Notebook

Blog Django + PostgreSQL dalam Docker, dengan editor admin bergaya Medium dan dukungan blok kode.

Profil penulis di sidebar dapat diubah melalui menu **Profil situs** di admin, termasuk foto, headline, bio, lokasi, LinkedIn, dan GitHub. Foto tersimpan persisten di volume Docker `media_data`.

Reading journal tersedia di `/library/`. Buku, status baca, progres, rating, sampul, pelajaran, dan catatan per bab dikelola melalui menu **Buku** di admin.

Di form Buku, sampul dapat diunggah manual atau diambil dari URL HTTPS gambar. Gambar dari URL divalidasi, diperkecil, lalu disimpan ke media lokal saat buku disimpan. Tidak diperlukan Google Books API key.

## Menjalankan

```bash
cp .env.example .env
docker compose up --build -d
docker compose exec web python manage.py createsuperuser
```

Buka blog di http://localhost:8000 dan editor di http://localhost:8000/admin/.

Saat membuat tulisan, pilih status **Terbit** agar muncul di halaman depan. Gunakan tombol `</>` atau `Ctrl/⌘ + Enter` untuk membuat blok kode.

## Metadata SEO

Halaman detail tulisan dan buku memiliki meta description otomatis (maksimal 160 karakter)
dan canonical ke `SITE_URL` (default `https://donysnotebook.page`). Isi `SITE_URL` dengan
asal URL publik lengkap, tanpa path, query, atau fragmen. Canonical tidak mengikuti host
permintaan maupun parameter pelacakan.

Deskripsi tulisan memakai ringkasan, lalu teks isi, lalu judul. Deskripsi buku memakai
pemikiran, lalu pelajaran, lalu judul dan penulis. HTML dibuang dan spasi dirapikan;
catatan buku, termasuk catatan privat, tidak dipakai untuk metadata. Tidak diperlukan
migrasi database. Rebuild container setelah perubahan kode atau `SITE_URL`.

Sitemap XML otomatis tersedia di `/sitemap.xml`: beranda, perpustakaan, timeline
bacaan, tulisan berstatus Terbit, dan halaman detail buku. Draf, pencarian,
URL admin, URL lama yang redirect, dan catatan privat tidak dicantumkan.
URL menggunakan `SITE_URL`, sama dengan canonical. `lastmod` tulisan memakai
waktu pembaruan; buku tidak mengirim `lastmod` karena catatan bisa berubah terpisah.
`/robots.txt` mencantumkan alamat sitemap dan meminta crawler melewati `/admin/`.
Setelah deploy, kirim `https://donysnotebook.page/sitemap.xml` melalui Google Search Console.

Pada admin Post, pilihan Bahasa mengatur `lang` halaman detail: Indonesia (`id`)
atau Inggris (`en`). Post baru default Indonesia; migrasi mempertahankan Inggris
untuk post lama. Ini tidak menerjemahkan isi maupun label antarmuka.
Mengedit judul memperbarui slug; koreksi manual setelahnya tetap digunakan sampai
judul diubah lagi. Slug lama dicatat sejak fitur ini dipasang dan mengarahkan ke
URL terbaru dengan 301, hanya ketika post terbit. Slug milik post lain, termasuk
riwayatnya, tidak dapat digunakan ulang. Perubahan slug historis sebelum migrasi
tidak dapat dipulihkan otomatis. Gunakan penyimpanan model/form, bukan QuerySet.update
atau bulk_create, saat mengubah judul/slug agar riwayat URL tetap tercatat.

Pilihan Bahasa juga tersedia pada Buku dan mengatur `lang` halaman detail buku.
Buku baru default Indonesia; buku lama dipertahankan dalam Inggris saat migrasi.
Pilihan ini menyatakan bahasa isi jurnal, bukan menerjemahkan isi atau label antarmuka.

Tombol `<>` pada editor memberi format **kode inline** pada kata/command yang
dipilih dalam satu kalimat, misalnya `docker compose up`. Klik lagi ketika kursor
berada di kode untuk melepas format. Tekan Esc untuk keluar dan melanjutkan teks
biasa setelah kode. Tombol `</>` tetap digunakan untuk blok kode beberapa baris.

Tombol **Tabel** menyisipkan tabel setelah paragraf aktif. Pilih 1–20 baris
(termasuk baris judul) dan 1–10 kolom. Isi sel langsung di editor; Tab/Shift+Tab
berpindah sel dan Esc keluar ke paragraf setelah tabel. Untuk menghapus, letakkan
kursor di dalam tabel, buka **Tabel**, lalu pilih **Hapus tabel**.

Untuk menggabungkan sel, klik sel awal lalu buka ikon tabel: pilih **Gabung ke
kanan** atau **Gabung ke bawah**. Sel harus memiliki rentang yang sejajar dan
berada pada bagian tabel yang sama (baris judul tidak digabung dengan isi).
**Pisahkan sel** mengembalikan kotak-kotaknya; seluruh isi tetap di sel kiri atas.

### Perlindungan login admin

Lima kegagalan untuk kombinasi nama pengguna dan IP yang sama memblokir login selama
15 menit. Axes menghapus penghitung saat login berhasil atau setelah masa tunggu
berakhir. Mencoba saat diblokir tidak memperpanjang blokir. Superuser dapat melihat
riwayat di bagian Axes. Setiap kegagalan yang dihitung disimpan terpisah dari
penghitung, termasuk kegagalan kelima.

**Deployment otomatis.** GitHub Actions memakai DOMAIN dan PROJECT_PATH dari
environment production. Droplet memerlukan Python 3, Docker Compose, cron aktif
dan akses crontab untuk pengguna deployment. Pengguna non-root cukup memiliki
akses baca ke `/etc/nginx/nginx.conf` dan konfigurasi situs yang disertakan
langsung dari `sites-enabled` atau `conf.d`. Workflow tidak memanggil sudo.
Pemeriksaan ini membaca berkas di disk dan tidak menguji sintaks lengkap
Nginx host atau status konfigurasi di memori. Untuk root, workflow tetap
menjalankan `/usr/sbin/nginx -T`. Jika pemeriksaan gagal, deployment
berhenti sebelum container diganti. Workflow tidak menimpa sertifikat atau
konfigurasi Nginx host.

Pemeriksaan host mengharapkan blok HTTPS port 443 dengan nama domain eksplisit
dan `location /` seperti di `deploy/nginx-host.conf.example`. Nginx host harus
menimpa `X-Real-IP` dengan `$remote_addr` dan meneruskan ke `127.0.0.1:8080`.
Jika memakai snippet terpisah, CDN, load balancer atau lokasi khusus admin,
sesuaikan pemeriksaan dan verifikasi sumber IP tepercaya. Jaga port 8080 hanya
di loopback dan jangan publikasikan port Django. Setelah deployment pertama,
bandingkan IP dua jaringan di riwayat Axes. Pemeriksaan HTTP otomatis hanya
membaca halaman utama dan form login tanpa mengirim kredensial.

Workflow memvalidasi konfigurasi Nginx Docker, membuat ulang container jika
isi konfigurasi berubah dan memuat ulang upstream setelah aplikasi diperbarui.
Untuk deployment manual, gunakan nilai NGINX_CONFIG_SHA yang sama dengan workflow.

**Pemeliharaan.** Workflow mengisi `@PROJECT_PATH@` di `deploy/login-history.cron`
dan mengelola satu entri bertanda `# donysnotebook:login-history` di crontab
pengguna deployment. Jadwal default pukul 03.15 waktu host menghapus riwayat
lebih dari 90 hari tanpa mengubah blokir. Ubah template di repo untuk mengganti
jadwal. Jika ada entri manual berbeda untuk perintah yang sama, periksa konflik
sebelum deploy ulang. Entri lain dipertahankan.

Untuk membuka blokir satu pasangan melalui SSH dari direktori proyek, ganti
alamat IP dan nama pengguna contoh berikut dengan data dari Access attempts.

```sh
docker compose --env-file .env -f compose.prod.yaml exec -T web python manage.py axes_reset_ip_username 192.0.2.1 nama_pengguna
```

Jika perlu kembali ke versi sebelumnya, nonaktifkan entri cron ini dan deploy
ulang versi aplikasi serta konfigurasi Nginx sebelumnya. Pertahankan tabel Axes
dan volume PostgreSQL agar riwayat tetap tersedia.

### Rate limiting Nginx

Di production, Nginx Docker membatasi permintaan per IP publik sebelum
meneruskannya ke Django. Pengunjung dengan IP yang sama berbagi kuota.
Ketiga penghitung terpisah dan aktif langsung saat deployment.

| Permintaan | Laju rata-rata | Burst tambahan |
|---|---:|---:|
| Pencarian artikel dan buku di `/search/` | 30/menit | 5 |
| Pencarian di `/vocabulary/` | 30/menit | 5 |
| Pengiriman komentar ke `/posts/<slug>/` | 5/menit | 2 |

Pencarian dengan parameter `q` berisi nilai ikut dihitung saat berpindah
halaman. Membaca artikel, membuka daftar vocabulary tanpa kata kunci dan
login admin tidak memakai kuota ini. Saat kuota penuh, Nginx langsung
menampilkan halaman bawaan HTTP 429. Komentar yang ditolak tidak tersimpan.
Kapasitas pulih bertahap satu permintaan per 2 detik untuk tiap jenis
pencarian dan per 12 detik untuk komentar.

Pastikan Nginx host menimpa `X-Real-IP` dan port 8080 tetap terikat ke
loopback. Jika header kosong, Nginx Docker memakai IP koneksi sehingga
sejumlah pengunjung dapat berbagi batas proxy. Periksa konfigurasi host
jika banyak pengunjung terkena batas bersamaan.

Jalankan `python3 tests/nginx_rate_limits.py` dari root repo dengan Docker aktif.
Tes memakai Nginx sementara dan server tiruan pada port loopback acak.
Server development Django yang diakses langsung tidak melewati pembatasan.

Pantau penolakan per rute pada log container Nginx dengan perintah berikut.

```sh
docker compose --env-file .env -f compose.prod.yaml logs --since 1h nginx | grep 'limit=REJECTED'
```

Jika batas mengganggu penggunaan normal, ubah laju atau burst di
`deploy/nginx-container.conf` lalu jalankan kembali CI/CD. Untuk pemulihan
segera, kembali ke versi konfigurasi terakhir yang berfungsi lewat deploy
sebelumnya. Pertahankan penerusan IP untuk Axes.
