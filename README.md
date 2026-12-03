# m4a2yt

Alat audio & video untuk YouTube. Empat mode dalam satu aplikasi:

| Mode | Fungsi |
|------|--------|
| **Konversi** | Rekaman audio → video MP4 siap upload YouTube |
| **Gabung Audio** | Beberapa rekaman disambung jadi SATU file |
| **Ekstrak Audio** | Ambil audio dari file video → `.m4a` atau `.mp4` |
| **Potong** | Bagi file **audio atau video** jadi beberapa bagian |

YouTube menolak file audio-only, jadi mode Konversi membungkus audio jadi video
MP4 (layar hitam polos atau gambar pilihan) **tanpa menurunkan kualitas audio**
(audio di-copy asli, bukan di-re-encode).

## Tampilan

| Konversi | Ekstrak Audio |
|---|---|
| ![Konversi](docs/screenshot-konversi.png) | ![Ekstrak](docs/screenshot-ekstrak.png) |

| Potong Audio | Sedang memproses |
|---|---|
| ![Potong video](docs/screenshot-potong-video.png) | ![Proses](docs/screenshot-proses.png) |

## Isi folder

| File | Fungsi |
|------|--------|
| `m4a2yt_gui.py` | GUI (klik-klik, untuk orang awam) |
| `m4a2yt.pyw` | Launcher GUI tanpa jendela terminal (klik 2×) |
| `m4a2yt.py` | CLI (ketik perintah di terminal) |
| `core.py` | Semua logika konversi/ekstrak/gabung/potong |
| `run_tests.py` | Jalankan semua test |
| `smoke_test.py` | Uji cepat GUI (dipakai CI sebelum build) |
| `tests/` | Unit test core, fitur, preferensi + integrasi GUI |
| `assets/` | Ikon aplikasi |
| `version_info.txt` | Metadata versi yang ditempel ke `.exe` |
| `m4a2yt.spec` | Build **portable** (disarankan) |
| `m4a2yt-onefile.spec` | Build satu file (alternatif) |
| `docs/` | Screenshot untuk dokumentasi |
| `LICENSE` | Lisensi MIT |
| `.github/workflows/build.yml` | Build otomatis via GitHub Actions |

## Cara pakai (portable — tanpa install)

Ini cara yang **disarankan**, model yang sama dengan *Rufus* atau
*TeamViewer Portable*.

1. Buka **Releases** di repo GitHub.
2. Unduh **`m4a2yt-portable.zip`** dari rilis terbaru.
3. Ekstrak ke folder mana saja — Desktop, flashdisk, folder proyek, semuanya bisa.
4. Klik 2× **`m4a2yt.exe`** di dalamnya.

Isi folder setelah diekstrak:

```
m4a2yt-portable\
  m4a2yt.exe        <- klik 2x ini
  _internal\        <- Python, tkinter, ffmpeg, ffprobe (jangan diubah)
  README.md
  LICENSE.txt
  settings.json     <- dibuat otomatis saat aplikasi ditutup
```

**Kenapa portable, bukan installer:**

- Tidak ada instalasi, tidak ada entri registry, tidak ada sisa di `AppData`.
- Mau pindah komputer / flashdisk? Cukup salin foldernya — preferensi ikut.
- Uninstall = hapus foldernya. Selesai.

**Preferensi tersimpan otomatis.** Resolusi, folder hasil, format (M4A/MP4),
cara potong, dan gambar latar diingat di `settings.json` **di folder aplikasi**,
jadi ikut pindah bersama foldernya.

> **Soal keamanan:** aplikasi ini **tidak meminta hak administrator** — tidak
> ada prompt UAC, dan tidak ada jendela terminal hitam. Windows SmartScreen
> bisa menampilkan peringatan karena file belum ditandatangani digital; klik
> **More info → Run anyway**. Seluruh kode sumbernya ada di repo ini dan
> `.exe`-nya dibangun otomatis oleh GitHub Actions dari kode tersebut.

### Ada juga versi satu file

Kalau butuh benar-benar satu file (misal dikirim lewat chat/email), unduh
`m4a2yt.exe` dari rilis. Bedanya:

| | `m4a2yt-portable.zip` | `m4a2yt.exe` (satu file) |
|---|---|---|
| Bentuk | folder | satu file ~88 MB |
| Startup | cepat (tanpa ekstrak) | lebih lambat (ekstrak ~88 MB dulu) |
| Sisa di `%TEMP%` | tidak ada | folder `_MEIxxxxx` tiap dijalankan |
| Risiko di-flag antivirus | lebih rendah | lebih tinggi |

### Build sendiri dari source

```
pip install -r requirements-build.txt

# portable (disarankan) -> dist/m4a2yt/
pyinstaller --noconfirm --clean m4a2yt.spec

# satu file -> dist-onefile/m4a2yt.exe
pyinstaller --noconfirm --clean --distpath dist-onefile m4a2yt-onefile.spec
```

Butuh `ffmpeg.exe` dan `ffprobe.exe` di folder repo sebelum build (keduanya
ikut dibundel ke dalam paket).

Kedua spec memakai `console=False` (tanpa jendela terminal) dan `upx=False`
(UPX juga pemicu false positive antivirus). Jangan tambahkan `--uac-admin`
kecuali memang perlu akses sistem.

## Cara pakai (GUI)

Pilih mode di tombol paling atas. Tombol aksi di bawah ikut berubah sesuai mode.

### Konversi

1. Klik **"+ Tambah File"** → pilih satu/lebih file audio.
2. Pilih lokasi simpan (folder yang sama, atau folder lain — dibuat otomatis).
3. Opsional: ganti **Resolusi** (240p/360p/480p/720p) atau **Latar** gambar.
4. Klik **Convert**.

### Gabung Audio

1. Pindah ke tab **Gabung Audio**.
2. Tambah file (minimal 2). Urutan di daftar = urutan hasil gabungan
   (geser dengan **▲ / ▼**).
3. Isi **Nama hasil** (opsional; default `gabungan`).
4. Centang **"Langsung jadikan MP4"** kalau mau hasilnya siap upload
   (kalau tidak, hasilnya file audio gabungan saja).
5. Klik **Gabung Jadi Satu**.

### Ekstrak Audio

1. Pindah ke tab **Ekstrak Audio**.
2. Tambah file video (mp4, mkv, mov, avi, webm, flv, wmv, ts, …).
   File audio juga bisa, kalau cuma mau ganti format.
3. Pilih **Format hasil**:
   - **M4A** → audio saja. Kalau audio sumbernya AAC, di-copy (kualitas 100%,
     hampir instan).
   - **MP4** → video siap YouTube (video latar + audio tadi). Opsi
     resolusi/latar ikut muncul.
4. Klik **Ekstrak Sekarang**.

### Potong (audio & video)

1. Pindah ke tab **Potong**.
2. Tambah file yang mau dipotong — **audio atau video**, keduanya bisa.
3. Pilih **Cara potong**:
   - **Tiap durasi** → potong berkala. Contoh: `5m`, `90s`, `1:30`, `1h30m`.
   - **Jumlah bagian** → bagi rata. Contoh: `3`.
   - **Maksimal MB** → tiap bagian dibatasi ukurannya. Contoh: `70`.
     File 249 MB dengan batas 70 MB menghasilkan
     **67 + 67 + 67 + 47 MB** (bagian terakhir berisi sisanya).
4. Kalau file-nya **video**, muncul pilihan **Cara memotong video**:

   | Mode | Kecepatan | Kualitas | Ketepatan |
   |---|---|---|---|
   | **Cepat (copy)** | sangat cepat | 100% sama | potongan menempel ke keyframe, bisa meleset beberapa detik |
   | **Presisi** (default) | lebih lambat | turun sedikit | tepat sesuai detik yang diminta |

5. Pilih **Format hasil**: audio → `M4A` / `MP4`; video → `MP4` / `MKV`.
6. Lihat keterangan di bawahnya: jumlah bagian dan panjang tiap bagian.
7. Klik **Potong Sekarang**.

> **Soal batas ukuran:** ffmpeg memotong berdasarkan waktu, bukan ukuran file.
> Jadi target MB diterjemahkan dulu ke durasi memakai bitrate, lalu **setiap
> bagian diperiksa ulang** — kalau ternyata kelebihan, bagian itu diulang
> dengan durasi lebih pendek. Hasilnya: tiap bagian **tidak melebihi** target
> (bisa sedikit lebih kecil). Pada mode **Cepat (copy)** batas keyframe bisa
> membuat ukuran meleset; aplikasi akan memberi peringatan.

Hasil potong dinamai `<nama> - bagian 01.m4a`, `02`, `03`, … dan **tidak
menimpa** file yang sudah ada. Total durasi seluruh bagian = durasi sumber
(tidak ada bagian yang tumpang-tindih).

Selama proses berjalan: progress bar bergerak + persentase, nama file yang
sedang diproses tampil di bawah bar, dan tombol **Batal** aktif.

## Cara pakai (CLI)

Syarat: Python 3 + ffmpeg (taruh `ffmpeg.exe` di folder `bin/` sebelah script,
atau tambahkan ke PATH).

```
# Konversi
python m4a2yt.py "rekaman.m4a"
python m4a2yt.py "folder-rekaman"
python m4a2yt.py --res 640x360 --cover gambar.jpg "rekaman.m4a"

# Gabung
python m4a2yt.py --stitch bagian1.m4a bagian2.m4a bagian3.m4a
python m4a2yt.py --stitch --mp4 --name "rapat-lengkap" a.m4a b.m4a

# Ekstrak audio dari video
python m4a2yt.py --extract video.mp4                 # hasil .m4a
python m4a2yt.py --extract --to mp4 video.mp4        # hasil .mp4

# Potong (audio maupun video)
python m4a2yt.py --split rekaman.m4a --parts 3          # 3 bagian
python m4a2yt.py --split rekaman.m4a --every 10m        # tiap 10 menit
python m4a2yt.py --split rekaman.m4a --every 10m --to mp4
python m4a2yt.py --split rekaman.m4a --max-mb 70        # maksimal 70 MB/bagian

# Potong video
python m4a2yt.py --split film.mp4 --max-mb 70 --to mp4
python m4a2yt.py --split film.mp4 --max-mb 70 --video-mode copy   # cepat
python m4a2yt.py --split film.mp4 --parts 4 --to mkv
```

| Opsi | Arti |
|------|------|
| `--stitch` | gabung semua file jadi satu (urutan = urutan argumen) |
| `--extract` | ambil audio dari file video/audio |
| `--split` | potong tiap file jadi beberapa bagian |
| `--to {m4a,mp4,mkv}` | format hasil untuk `--extract` / `--split` (default `m4a`) |
| `--every WAKTU` | potong tiap WAKTU (`10m`, `90s`, `1:30`, `1h30m`) |
| `--parts N` | potong jadi N bagian sama panjang |
| `--max-mb MB` | batas ukuran tiap bagian (bagian terakhir = sisanya) |
| `--video-mode {copy,reencode}` | potong video: cepat atau presisi (default `reencode`) |
| `--name NAMA` | nama dasar hasil gabungan/ekstrak/potong |
| `--mp4` | (khusus `--stitch`) hasil gabungan langsung MP4 |
| `--res 640x360` | resolusi video (default 426x240) |
| `--cover gambar.jpg` | gambar latar video (default hitam polos) |
| `--out FOLDER` | folder output (dibuat otomatis kalau belum ada) |
| `--version` | tampilkan versi |

Exit code: `0` kalau semua berhasil, `1` kalau ada yang gagal — aman dipakai
di script.

## Hasil

- Format MP4: H.264 (video) + AAC (audio) — kombinasi yang diterima YouTube.
- Audio **di-copy asli** kalau sumbernya AAC (tidak ada penurunan kualitas).
- Panjang video **sama dengan panjang audio** (tidak ada ekor hitam panjang).
- Ekstrak ke M4A dari video AAC: kualitas 100% asli dan prosesnya sangat cepat.
- Gabung: kalau semua file AAC dengan sample rate & channel sama, penyambungan
  **tanpa re-encode**. Kalau beda parameter, otomatis di-re-encode AAC 192k.
- Potong: tiap bagian dipotong presisi (bukan sekadar dipotong di keyframe).

## Test

```
python run_tests.py
```

Menjalankan unit test `core.py`, test fitur ekstrak/potong, test integrasi GUI,
dan smoke test. Test membuat file audio/video contohnya sendiri lewat ffmpeg,
jadi butuh **ffmpeg + ffprobe** di PATH. Test GUI otomatis di-skip kalau tidak
ada tampilan/customtkinter.

## Kalau ada masalah

| Gejala | Penyebab & solusi |
|--------|-------------------|
| "ffmpeg tidak ditemukan" | Taruh `ffmpeg.exe` + `ffprobe.exe` di folder `bin/` sebelah aplikasi, atau tambahkan ke PATH. Unduh: <https://www.gyan.dev/ffmpeg/builds/> |
| Muncul jendela terminal hitam sekilas | Pakai paket portable dari Releases (dibangun tanpa console). Kalau menjalankan dari source, buka lewat `m4a2yt.pyw`, bukan `m4a2yt_gui.py`. |
| Muncul prompt UAC | Seharusnya tidak. Build resmi memakai manifest `asInvoker` (tanpa hak admin). Kalau muncul, pastikan mengunduh dari Releases repo ini. |
| Startup terasa lambat | Kalau memakai versi satu file, itu normal (mengekstrak ~88 MB tiap buka). Pakai `m4a2yt-portable.zip` yang startup-nya jauh lebih cepat. |
| Progress bar langsung 0% → 100% | Hanya mungkin untuk rekaman sangat pendek (<1 detik) yang selesai dalam satu langkah. |
| Aplikasi menutup sendiri | Detail error tersimpan di `%LOCALAPPDATA%\m4a2yt\logs\` (atau di `logs\` sebelah aplikasi saat portable). |
| **"Akses file ditolak" / `Permission denied` padahal file tidak dibuka** | Paling sering karena **path terlalu panjang untuk Windows** (batas 260 karakter), bukan file terkunci. Windows melaporkannya sebagai "access denied" yang menyesatkan. Versi 1.4.1 sudah otomatis memendekkan nama hasil; kalau folder tujuannya sendiri sudah terlalu dalam, pindahkan file ke folder yang lebih pendek (mis. `D:\hasil`). |
| Preferensi tidak tersimpan | Folder aplikasi hanya-baca (mis. flashdisk terkunci). Pindahkan ke folder yang bisa ditulis. |
| YouTube menolak hasil | Pastikan upload file `.mp4` (bukan `.m4a`). |

## Lisensi

MIT — lihat [LICENSE](LICENSE). Aplikasi ini membundel FFmpeg yang berlisensi
terpisah; lihat <https://ffmpeg.org/legal.html>.
