# m4a2yt

Alat audio & video untuk YouTube. Empat mode dalam satu aplikasi:

| Mode | Fungsi |
|------|--------|
| **Konversi** | Rekaman audio → video MP4 siap upload YouTube |
| **Gabung Audio** | Beberapa rekaman disambung jadi SATU file |
| **Ekstrak Audio** | Ambil audio dari file video → `.m4a` atau `.mp4` |
| **Potong Audio** | Bagi satu file jadi beberapa bagian → `.m4a` atau `.mp4` |

YouTube menolak file audio-only, jadi mode Konversi membungkus audio jadi video
MP4 (layar hitam polos atau gambar pilihan) **tanpa menurunkan kualitas audio**
(audio di-copy asli, bukan di-re-encode).

## Tampilan

| Konversi | Ekstrak Audio |
|---|---|
| ![Konversi](docs/screenshot-konversi.png) | ![Ekstrak](docs/screenshot-ekstrak.png) |

| Potong Audio | Sedang memproses |
|---|---|
| ![Potong](docs/screenshot-potong.png) | ![Proses](docs/screenshot-proses.png) |

## Isi folder

| File | Fungsi |
|------|--------|
| `m4a2yt_gui.py` | GUI (klik-klik, untuk orang awam) |
| `m4a2yt.pyw` | Launcher GUI tanpa jendela terminal (klik 2×) |
| `m4a2yt.py` | CLI (ketik perintah di terminal) |
| `core.py` | Semua logika konversi/ekstrak/gabung/potong |
| `run_tests.py` | Jalankan semua test |
| `smoke_test.py` | Uji cepat GUI (dipakai CI sebelum build .exe) |
| `tests/` | Unit test core + fitur + integrasi GUI |
| `assets/` | Ikon aplikasi |
| `version_info.txt` | Metadata versi yang ditempel ke `.exe` |
| `m4a2yt.spec` | Konfigurasi build PyInstaller |
| `docs/` | Screenshot untuk dokumentasi |
| `.github/workflows/build.yml` | Build otomatis `.exe` via GitHub Actions |

## Cara dapat .exe (paling gampang — tanpa install apa pun)

1. Buka **Releases** di repo GitHub → unduh `m4a2yt.exe` dari rilis terbaru.
2. Klik 2× file itu. Tidak perlu install Python atau ffmpeg (semua sudah di dalam).

> **Soal keamanan:** aplikasi ini **tidak meminta hak administrator** — tidak
> ada prompt UAC saat dibuka, dan tidak ada jendela terminal hitam yang muncul.
> Windows SmartScreen bisa menampilkan peringatan karena file belum
> ditandatangani secara digital; klik **More info → Run anyway**.
>
> Kalau ragu, seluruh kode sumbernya ada di repo ini dan `.exe`-nya dibangun
> otomatis oleh GitHub Actions dari kode tersebut (lihat tab Actions).

### Build sendiri dari source

```
pip install -r requirements-build.txt
pyinstaller --onefile --windowed --name m4a2yt ^
  --icon assets/app.ico --version-file version_info.txt ^
  --collect-data customtkinter --add-data "assets;assets" ^
  --add-binary "ffmpeg.exe;." --add-binary "ffprobe.exe;." ^
  m4a2yt_gui.py
```

`--windowed` **wajib**. Tanpa itu, `.exe` akan membuka jendela terminal hitam
setiap kali dijalankan. Jangan tambahkan `--uac-admin` kecuali memang perlu.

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

### Potong Audio

1. Pindah ke tab **Potong Audio**.
2. Tambah file yang mau dipotong (audio atau video).
3. Pilih **Cara potong**:
   - **Tiap durasi** → potong berkala. Contoh: `5m` (tiap 5 menit),
     `90s`, `1:30`, `1h30m`.
   - **Jumlah bagian** → bagi rata. Contoh: `3` → tiga bagian sama panjang.
4. Pilih **Format hasil** (M4A atau MP4).
5. Lihat keterangan di bawahnya: jumlah bagian dan panjang tiap bagian.
6. Klik **Potong Sekarang**.

Hasil potong dinamai `<nama> - bagian 01.m4a`, `02`, `03`, … dan **tidak
menimpa** file yang sudah ada.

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

# Potong
python m4a2yt.py --split rekaman.m4a --parts 3       # 3 bagian
python m4a2yt.py --split rekaman.m4a --every 10m     # tiap 10 menit
python m4a2yt.py --split rekaman.m4a --every 10m --to mp4
```

| Opsi | Arti |
|------|------|
| `--stitch` | gabung semua file jadi satu (urutan = urutan argumen) |
| `--extract` | ambil audio dari file video/audio |
| `--split` | potong tiap file jadi beberapa bagian |
| `--to {m4a,mp4}` | format hasil untuk `--extract` / `--split` (default `m4a`) |
| `--every WAKTU` | potong tiap WAKTU (`10m`, `90s`, `1:30`, `1h30m`) |
| `--parts N` | potong jadi N bagian sama panjang |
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
| Muncul jendela terminal hitam sekilas | Pakai `.exe` dari Releases (dibangun dengan `--windowed`). Kalau menjalankan dari source, buka lewat `m4a2yt.pyw`, bukan `m4a2yt_gui.py`. |
| Muncul prompt UAC | Seharusnya tidak. `.exe` resmi memakai manifest `asInvoker` (tanpa hak admin). Kalau muncul, pastikan mengunduh dari Releases repo ini. |
| Progress bar langsung 0% → 100% | Hanya mungkin untuk rekaman sangat pendek (<1 detik) yang selesai dalam satu langkah. Selain itu bar bergerak halus. |
| Aplikasi menutup sendiri | Detail error tersimpan di `%LOCALAPPDATA%\m4a2yt\logs\`. |
| YouTube menolak hasil | Pastikan upload file `.mp4` (bukan `.m4a`). |
