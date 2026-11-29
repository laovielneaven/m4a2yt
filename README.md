# m4a2yt

Ubah rekaman **.m4a** (Windows Voice Recorder) jadi **.mp4** yang bisa di-upload
ke YouTube.

YouTube menolak file audio-only. Tool ini membungkus audio jadi video MP4
(layar hitam polos, resolusi kecil) **tanpa menurunkan kualitas audio**
(audio di-copy asli, bukan di-re-encode).

Ada juga fitur **gabung (stitch)**: beberapa rekaman disambung jadi SATU file,
urut sesuai yang diatur — berguna kalau rekaman rapat terpotong jadi beberapa
bagian dan mau diunggah sebagai satu video.

## Isi folder

| File | Fungsi |
|------|--------|
| `m4a2yt_gui.py` | GUI (klik-klik, untuk orang awam) |
| `m4a2yt.py`     | CLI (ketik perintah di terminal) |
| `core.py`       | Logika konversi + gabung (dipakai berdua) |
| `run_tests.py`  | Jalankan semua test (unit + integrasi GUI) |
| `smoke_test.py` | Uji cepat GUI (dipakai CI sebelum build .exe) |
| `tests/`        | Unit test `core.py` + test integrasi GUI |
| `docs/`         | Screenshot untuk dokumentasi |
| `requirements-build.txt` | dependensi untuk build .exe |
| `.github/workflows/build.yml` | build otomatis .exe via GitHub Actions |

## Tampilan

| Mode Konversi | Sedang memproses |
|---|---|
| ![Konversi](docs/screenshot-konversi.png) | ![Proses](docs/screenshot-proses.png) |

| Mode Gabung Audio | Selesai |
|---|---|
| ![Gabung](docs/screenshot-gabung.png) | ![Selesai](docs/screenshot-selesai.png) |


## Cara dapat .exe (paling gampang — tanpa install apa pun)

Repo ini sudah dikonfigurasi membangun **satu file `.exe` mandiri**
(Python + GUI + ffmpeg + ffprobe semua di dalam, tidak perlu install apa pun).

1. Buka **Actions** di repo GitHub.
2. Klik **"build-windows-exe"** di kiri → **"Run workflow"** → **"Run workflow"**.
   (Atau dorong tag `v*`, misal `git tag v1.1.0 && git push --tags`.)
3. Tunggu job selesai (hijau).
4. Buka run itu → scroll ke bawah → **Artifacts** → unduh
   `m4a2yt-windows` (file zip berisi `m4a2yt.exe`).
5. Ekstrak zip → klik 2× `m4a2yt.exe`.

> Windows SmartScreen mungkin muncul saat pertama kali (karena belum
> ditandatangani). Klik **"More info" → "Run anyway"**.

## Cara pakai (GUI)

Pilih mode di tombol paling atas: **Konversi** atau **Gabung Audio**.

### Mode Konversi (biasa)

1. Klik **"+ Tambah File"** → pilih satu/lebih file audio.
   (`.m4a` `.mp3` `.wav` `.aac` `.flac` `.ogg` `.opus` `.wma` `.aiff` didukung.)
2. Pilih lokasi simpan:
   - **Folder yang sama dengan file input** (default), atau
   - **Folder lain** (folder dibuat otomatis kalau belum ada).
3. Opsional: ganti **Resolusi** (240p/360p/480p/720p) atau pilih **Latar**
   berupa gambar (default: hitam polos).
4. Klik **Convert**. Hasil `.mp4` muncul di folder tujuan, siap upload YouTube.

Selama proses berjalan: progress bar bergerak + persentase, nama file yang
sedang diproses tampil di bawah bar, dan tombol **Batal** aktif.

### Mode Gabung Audio (stitch)

1. Pindah ke tab **Gabung Audio**.
2. Tambah file (minimal 2). Urutan di daftar = urutan hasil gabungan.
   Geser dengan tombol **▲ / ▼** kalau urutannya salah.
3. Isi **Nama hasil** (opsional; kalau kosong otomatis `gabungan`).
4. Centang **"Langsung jadikan MP4"** kalau mau hasilnya langsung siap upload
   (kalau tidak dicentang, hasilnya file audio gabungan saja).
5. Klik **Gabung Jadi Satu**.

Hasil gabungan **tidak menimpa** file lama: kalau nama sudah ada, otomatis
jadi `gabungan (2).m4a`.

Tombol **Buka** di samping folder tujuan membuka hasil di File Explorer
setelah proses selesai.

## Cara pakai (CLI, dari source)

Syarat: Python 3 + ffmpeg (taruh `ffmpeg.exe` di folder `bin/` sebelah script,
atau tambahkan ke PATH).

```
python m4a2yt.py "rekaman.m4a"
python m4a2yt.py "folder-rekaman"
python m4a2yt.py --res 640x360 --cover gambar.jpg "rekaman.m4a"
```

Gabung beberapa rekaman jadi satu:

```
python m4a2yt.py --stitch bagian1.m4a bagian2.m4a bagian3.m4a
python m4a2yt.py --stitch --mp4 --name "rapat-lengkap" a.m4a b.m4a
python m4a2yt.py --stitch --out D:\hasil folder-rekaman
```

| Opsi | Arti |
|------|------|
| `--stitch` | gabung semua file jadi satu (urutan = urutan argumen) |
| `--name NAMA` | nama file hasil gabungan (tanpa ekstensi) |
| `--mp4` | hasil gabungan langsung MP4 (default: audio saja) |
| `--res 640x360` | ganti resolusi video (default 426x240) |
| `--cover gambar.jpg` | pakai gambar sebagai latar video |
| `--out FOLDER` | folder output (dibuat otomatis kalau belum ada) |
| `--version` | tampilkan versi |

Exit code: `0` kalau semua berhasil, `1` kalau ada yang gagal — aman dipakai
di script.

## Hasil

- Format MP4, codec H.264 (video) + AAC (audio) — kombinasi yang diterima YouTube.
- Audio **di-copy asli** (bukan re-encode) → suara tetap 100% asli.
- Panjang video **sama dengan panjang audio** (tidak ada ekor hitam panjang).
- Resolusi kecil (default 240p) → ukuran file kecil, upload cepat.
- Gabung audio: kalau semua file AAC dengan sample rate & channel sama,
  penyambungan **tanpa re-encode** (kualitas asli utuh, cepat). Kalau beda
  parameter, otomatis di-re-encode AAC 192k supaya tidak gagal.

## Test

```
python run_tests.py          # unit test core + integrasi GUI + smoke test
```

Test membuat file audio contohnya sendiri lewat ffmpeg, jadi butuh
**ffmpeg + ffprobe** di PATH. Test GUI otomatis di-skip kalau tidak ada
tampilan/customtkinter.

## Build .exe sendiri (opsional)

```
pip install -r requirements-build.txt
pyinstaller --onefile --windowed --name m4a2yt --collect-data customtkinter ^
  --add-binary "ffmpeg.exe;." --add-binary "ffprobe.exe;." m4a2yt_gui.py
```

## Kalau ada masalah

| Gejala | Penyebab & solusi |
|--------|-------------------|
| "ffmpeg tidak ditemukan" | Taruh `ffmpeg.exe` + `ffprobe.exe` di folder `bin/` sebelah aplikasi, atau tambahkan ke PATH. Unduh: <https://www.gyan.dev/ffmpeg/builds/> |
| Jendela hitam/terminal muncul sekilas saat memproses | Sudah diperbaiki di v1.1.0: proses ffmpeg dijalankan tanpa jendela (`CREATE_NO_WINDOW` + `STARTUPINFO` tersembunyi). Kalau masih muncul, pastikan memakai build terbaru. |
| Progress bar langsung 0% → 100% | Sudah diperbaiki di v1.1.0: ffmpeg dilapori tiap 0,15 detik sehingga bar bergerak halus. Rekaman sangat pendek (<1 detik) tetap bisa selesai dalam satu langkah. |
| YouTube menolak hasil | Pastikan upload file `.mp4` (bukan `.m4a`). |
