# Editor browser regression tests

Start Docker with `docker compose up --build -d`, then run from the repository:

```sh
python3 tests/browser/editor_server.py
```

Open <http://localhost:8765/> in a browser. The page automatically runs the
suite and reports each assertion and a pass/fail total. Reload to rerun; Ctrl+C
stops the server. No additional Python or JavaScript dependencies are required.

The fixture renders the actual Django widgets from the running container and
serves the working-tree editor JavaScript. It runs separately from the admin
site, without authentication, database writes, or changes to admin drafts.
Rebuild/restart the fixture server after changing widget templates.

Coverage includes default, compact, and dynamically cloned inline editors:
format on/off, active button state, text preservation, hidden form value,
pointer event sequence, empty-editor typing, click activation after toolbar
focus, emoji insertion/dismissal, dialog opening, link removal, and isolation
between editors. It also checks repeated inline initialization, nested headings,
collapsed cursors in lists, and link creation, editing, removal, cancellation
and URL validation using the real link dialog.

These tests use the browser's real contenteditable, Selection and execCommand
implementations. Click activation and pointer sequences are dispatched by the
test script; they are not OS-level keyboard, touch, or layout tests.
Upload/network flows are outside
this suite. `manage.py test blog` runs the separate server-side tests.

## Floating save/delete actions

After rebuilding Docker, run `python3 -m http.server 8766 --bind 127.0.0.1 --directory tests/browser`
and open <http://localhost:8766/floating-actions.html>. The fixture loads the built
Django and application CSS from localhost:8000. It checks post/book action rows
at 1078, 768, and 390 pixels, at three scroll positions: equal button heights,
contained delete text, visible controls, and no action-row overflow. Expected:
`18 passed, 0 failed`. This fixture does not submit forms or change stored data.

## Bahasa dan slug post

Setelah rebuild, jalankan `python3 -m http.server 8766 --bind 127.0.0.1 --directory tests/browser`
dan buka `/post-fields.html`. Fixture memakai JavaScript dari build Docker, tanpa menyimpan data.
Dengan keyboard: pastikan slug manual awal tidak berubah saat dimuat; ubah judul;
koreksi slug manual; ubah judul lagi; pilih Indonesia/Inggris. Ulangi dengan field
judul/slug kosong untuk form tambah dan pada lebar 880 serta 390 piksel.
Validasi penyimpanan, konflik slug, bahasa HTML, dan redirect dijalankan oleh tes Django.

## Lebar kolom Judul dan Slug

Dengan server fixture di port 8766, buka `/post-width.html` setelah rebuild Docker.
Menggunakan CSS build terbaru dan nilai panjang pada lebar 1280, 880, dan 390 piksel;
memeriksa input memenuhi area yang tersedia tanpa overflow/clipping. Mencakup form Post dan Buku. Hasil: `12 passed, 0 failed`.

## Kode inline

Suite editor juga menguji tombol `<>` pada editor utama, catatan lama, dan catatan
baru: pilihan sebagian kalimat, toggle aktif/nonaktif, sinkronisasi HTML, penolakan
pilihan lintas paragraf/blok kode, serta Esc diikuti pengetikan biasa. Verifikasi
keyboard nyata tambahan: pilih `docker`, klik `<>`, tekan panah kanan, Esc, lalu
ketik `selesai`; hanya `docker` yang tetap berada dalam `<code>`. Jangan menyimpan
form pengguna untuk pengujian ini; gunakan fixture port 8765.

## Tabel

Suite editor mencakup sisip/hapus/batal, validasi ukuran, dan HTML roundtrip pada
editor utama, catatan lama, serta inline dinamis. Verifikasi keyboard nyata:
ketik di sel pertama, Tab ke sel kedua, Shift+Tab kembali, dan Esc untuk mengetik
paragraf setelah tabel. Gunakan fixture, tanpa menyimpan data pengguna.
Untuk layout, jalankan server statis port 8766 dan buka `/table-layout.html`.
Menggunakan CSS build Docker pada 1280/880/390 piksel, 10 kolom dengan URL panjang
dan teks kaya untuk editor, artikel, dan jurnal. Target: `9 passed, 0 failed`.

Gabung sel diuji pada ketiga varian editor: kanan/bawah, penolakan batas header
atau ukuran tidak sejajar, pisah kembali, pelestarian isi/format, serta HTML
roundtrip. Layout juga mencakup colspan/rowspan dengan teks panjang.
Verifikasi keyboard nyata: isi dua sel dengan Tab, Shift+Tab kembali, gabung
ke kanan melalui dialog, lalu Tab ke sel berikutnya dan Esc ke paragraf.
Hasil verifikasi: 105 tes editor dan 9 tes layout lulus; alur keyboard lulus
pada editor utama, catatan lama, dan inline baru tanpa menyimpan form pengguna.

## Vocabulary

The editor suite checks insertion, replacement, removal, source HTML roundtrip,
missing/draft references, and insertion in the main editor, existing book notes,
and dynamically added book notes. For isolated
Compose projects set `EDITOR_COMPOSE_ARGS` to the Compose project/env/file flags
and optionally `EDITOR_TEST_PORT` (default 8765).

Manual verification: in vocabulary admin, enter a word, fetch API meanings,
choose one, apply and save. Verify fetching alone does not overwrite edits.
In the editor fixture insert a vocabulary with Enter, choose “Tulis setelah
kartu”, and type text/Enter: the text must remain outside the saved reference.
Check public list/detail and embedded cards at mobile and desktop widths.
Use an isolated preview database for admin save checks.

Vocabulary import button styling: serve this folder with `python3 -m http.server
8766 --bind 127.0.0.1 --directory tests/browser` and open
`http://localhost:8766/vocabulary-buttons.html`. Uses the isolated preview's
built CSS on port 8001; checks both buttons, hidden/disabled states, light/dark
and 390/880/1280 widths (6 cases). Also inspect hover and keyboard focus manually.

Vocabulary index: open `/vocabulary-list.html` on the same fixture server. Tests
shared typography/link styling, search and pagination controls, and long URL
wrapping at 390/880/1280 in light/dark mode (6 cases), using port 8001 CSS.

## Random vocabulary sidebar

After rebuilding main Compose, run `python3 tests/browser/random-vocabulary-server.py`
and open `http://localhost:8773/`. It renders an unsaved sample through the actual
Django template and tests wrapping at 390/1008/1280 pixels in light/dark themes.
Expected: 6 passed, 0 failed. No application records are changed.
