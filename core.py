#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core — logika konversi audio -> MP4 (YouTube-ready) yang dipakai bersama
oleh CLI (m4a2yt.py) dan GUI (m4a2yt_gui.py).

Aturan kualitas:
  - Video : H.264 (libx264), layar hitam polos, resolusi kecil (default 240p)
  - Audio : di-copy ASLI kalau AAC (tanpa re-encode), kalau bukan AAC -> AAC 192k

Fitur gabung (stitch):
  - Beberapa file audio digabung jadi SATU file, urut sesuai urutan yang
    diberikan. Kalau semua file parameternya sama dan codec-nya AAC ->
    digabung tanpa re-encode (-c copy) = kualitas asli utuh. Kalau beda
    (codec / sample rate / channel) -> re-encode AAC 192k supaya tidak gagal.
  - make_video=True langsung menghasilkan MP4 (video hitam/cover), jadi
    sekali proses tanpa file antara.

Fitur ekstrak (extract):
  - Audio diambil dari file video (mp4/mkv/mov/avi/...). Hasilnya bisa .m4a
    (audio saja, di-copy kalau AAC) atau .mp4 siap YouTube.

Fitur potong (split):
  - Satu file dibagi jadi beberapa bagian: potong berkala tiap N menit
    (`every`) atau bagi rata jadi N bagian (`parts`). Tiap bagian bisa
    .m4a atau .mp4.

Catatan Windows: semua subprocess (ffmpeg/ffprobe) dibungkus flag
CREATE_NO_WINDOW + STARTUPINFO tersembunyi supaya TIDAK memunculkan jendela
terminal/console saat dijalankan dari aplikasi GUI (--windowed).
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

__version__ = "1.4.1"

DEFAULT_RES = "426x240"          # 240p, kecil
DEFAULT_FPS = 10                 # video statis, fps kecil = file kecil

# Interval lapor progres ffmpeg (detik). Default ffmpeg 0.5 detik terlalu
# jarang: untuk rekaman pendek seluruh encoding selesai lebih cepat dari itu,
# sehingga progres bar melompat 0% -> 100% tanpa pernah bergerak.
STATS_PERIOD = "0.15"
PROGRESS_STEP = 0.01             # kirim progres tiap kenaikan >= 1%

# Pilihan resolusi yang ditawarkan GUI (nama -> "WxH").
RES_CHOICES = {
    "240p (paling kecil)": "426x240",
    "360p": "640x360",
    "480p": "854x480",
    "720p (HD)": "1280x720",
}

# Ekstensi audio yang diterima. ffmpeg bisa membaca semuanya; .m4a tetap
# yang utama (rekaman Windows Voice Recorder).
AUDIO_EXTS = (".m4a", ".m4b", ".mp3", ".wav", ".aac", ".flac",
              ".ogg", ".oga", ".opus", ".wma", ".aiff", ".m4r")

# Ekstensi video yang audionya bisa diekstrak (ffmpeg membaca semuanya).
VIDEO_EXTS = (".mp4", ".m4v", ".mkv", ".mov", ".avi", ".webm", ".flv",
              ".wmv", ".ts", ".mts", ".m2ts", ".mpg", ".mpeg", ".3gp",
              ".ogv", ".webm")

# Semua input yang bisa dipakai mode "potong" (audio maupun video).
MEDIA_EXTS = AUDIO_EXTS + VIDEO_EXTS

# Format hasil untuk mode ekstrak/potong (label GUI -> ekstensi).
OUT_FORMATS = {"M4A (audio saja)": "m4a", "MP4 (siap YouTube)": "mp4"}

MIN_PART_SECONDS = 0.5           # potongan lebih pendek dari ini tidak berguna

# Windows membatasi panjang path ke 260 karakter (MAX_PATH) kecuali
# LongPathsEnabled diaktifkan (default-nya MATI). Kalau kelewat batas,
# Windows tidak bilang "path too long" — dia mengembalikan "access denied",
# yang diteruskan ffmpeg sebagai "Permission denied". Itu sebabnya file
# bernama panjang gagal dengan pesan yang menyesatkan.
# Kita jaga semua path hasil di bawah batas ini supaya aman di Windows
# bawaan, tanpa perlu user mengubah registry.
MAX_SAFE_PATH = 240

# --- potong per ukuran (maksimal MB) -----------------------------------
# ffmpeg memotong berdasarkan WAKTU, bukan ukuran. Jadi ukuran target
# diterjemahkan dulu ke durasi memakai bitrate (byte/detik).
SIZE_SAFETY = 0.96               # target efektif 96% agar tidak melewati batas
VIDEO_SAMPLE_SECONDS = 20.0      # panjang contoh encode untuk menebak bitrate
VIDEO_SPLIT_CRF = 23             # kualitas potong video (lebih baik dari convert)

# --- potong video -------------------------------------------------------
VIDEO_COPY = "copy"              # -c copy: cepat, tanpa turun kualitas
VIDEO_REENCODE = "reencode"      # encode ulang: potongan presisi
VIDEO_OUT_FORMATS = ("mp4", "mkv")

FFMPEG_DOWNLOAD = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"

CREATE_NO_WINDOW = 0x08000000    # Windows: jangan buka jendela console

# Channel count -> channel layout yang dipakai saat menyamakan format.
_LAYOUT_BY_CHANNELS = {"1": "mono", "2": "stereo", "6": "5.1", "8": "7.1"}

ProgressCb = Optional[Callable[[float], None]]


class Result(NamedTuple):
    """Hasil satu operasi konversi/gabung.

    Tetap bisa di-unpack seperti tuple lama: ``ok, dst, info, note = res``.
    """
    ok: bool
    dst: Optional[str]
    info: str
    note: str


class MultiResult(NamedTuple):
    """Hasil operasi yang menghasilkan BANYAK file (potong audio).

    ``outputs`` berisi path semua file yang berhasil dibuat.
    """
    ok: bool
    outputs: List[str]
    info: str
    note: str


# --------------------------------------------------------------- utilitas

def _startupinfo():
    """
    STARTUPINFO yang memaksa jendela anak TERSEMBUNYI (Windows).

    CREATE_NO_WINDOW saja kadang tidak cukup: kalau proses induk tidak punya
    console (kasus .exe PyInstaller --windowed atau pythonw.exe), Windows
    membuat console baru untuk ffmpeg dan jendela hitam kosong itu muncul
    sekilas selama proses lalu hilang saat selesai. SW_HIDE menutup celah itu.
    """
    if os.name != "nt":
        return None
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        return si
    except Exception:
        return None


def _no_window_kwargs():
    """Extra kwargs subprocess agar tidak muncul jendela console di Windows."""
    if os.name == "nt":
        return {
            "creationflags": CREATE_NO_WINDOW,
            "startupinfo": _startupinfo(),
            "close_fds": True,
        }
    return {}


def hide_own_console():
    """
    Sembunyikan jendela console milik proses ini sendiri (kalau ada).

    Hanya dilakukan saat app dibundel (frozen): kalau user menjalankan .exe
    yang dibangun tanpa --windowed, console kosong ikut terbuka dan terlihat
    seperti "terminal blank". Saat dijalankan dari terminal oleh developer,
    console itu sengaja dibiarkan (dipakai untuk melihat traceback).
    """
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if not hwnd:
            return False
        # Hanya sembunyikan kalau console itu memang milik kita sendiri,
        # bukan terminal induk tempat user menjalankan perintah.
        pid = ctypes.wintypes.DWORD() if hasattr(ctypes, "wintypes") else None
        if pid is not None:
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value and pid.value != os.getpid():
                return False
        ctypes.windll.user32.ShowWindow(hwnd, 0)   # SW_HIDE
        return True
    except Exception:
        return False


def _frozen_dir():
    """Folder tempat binary ditaruh saat app dibundle PyInstaller."""
    if getattr(sys, "frozen", False):
        # onefile -> folder _MEI sementara; onedir -> folder _internal
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return None


def app_dir():
    """
    Folder aplikasi (tempat .exe / script berada).

    Dipakai untuk menyimpan preferensi saat mode portable, supaya
    settings.json ikut pindah bersama foldernya (flashdisk, dsb).
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def is_portable():
    """
    True kalau aplikasi dijalankan dalam mode portable.

    Mode portable = build onedir (ada folder 'portable.marker' atau
    settings.json bisa ditulis di sebelah .exe). Untuk build onefile,
    folder _MEI dibuang tiap keluar, jadi preferensi disimpan di
    %LOCALAPPDATA% agar tidak hilang.
    """
    if not getattr(sys, "frozen", False):
        # Dari source: simpan di folder repo (memudahkan development).
        return True
    # onefile selalu mengekstrak ke folder _MEIxxxxx sementara
    mei = getattr(sys, "_MEIPASS", "")
    if mei and os.path.basename(mei).startswith("_MEI"):
        return False
    return True


def settings_path():
    """Lokasi file preferensi (settings.json)."""
    if is_portable():
        return os.path.join(app_dir(), "settings.json")
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "m4a2yt", "settings.json")


def load_settings():
    """
    Baca preferensi tersimpan. Return dict (kosong kalau belum ada/rusak).

    Nilai yang tidak dikenal diabaikan, jadi file lama tetap aman dipakai.
    """
    path = settings_path()
    try:
        import json
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_settings(data):
    """
    Simpan preferensi. Return None kalau sukses, pesan error kalau gagal.

    Kegagalan menyimpan TIDAK boleh menggagalkan aplikasi — hanya diabaikan
    (mis. flashdisk read-only).
    """
    path = settings_path()
    try:
        import json
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)          # atomik: file lama tidak setengah jadi
        return None
    except Exception as e:
        return str(e)


def find_ffmpeg():
    """
    Cari ffmpeg, urut:
      1. folder bundle PyInstaller (_internal pada build portable)
      2. folder yang sama dengan .exe (bisa ditimpa user)
      3. PATH
      4. bin/ sebelah script
    """
    base = _frozen_dir()
    if base:
        for name in ("ffmpeg.exe", "ffmpeg"):
            p = os.path.join(base, name)
            if os.path.isfile(p):
                return p

    # Portable: user boleh menaruh ffmpeg.exe sendiri di sebelah m4a2yt.exe
    for folder in filter(None, (app_dir(),)):
        for name in ("ffmpeg.exe", "ffmpeg"):
            p = os.path.join(folder, name)
            if os.path.isfile(p):
                return p

    p = shutil.which("ffmpeg")
    if p:
        return p

    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("ffmpeg.exe", "ffmpeg"):
        cand = os.path.join(here, "bin", name)
        if os.path.isfile(cand):
            return cand
    return None


def find_ffprobe(ffmpeg):
    """Dapatkan ffprobe di folder yang sama dengan ffmpeg (atau PATH)."""
    if not ffmpeg:
        return None
    base, name = os.path.split(ffmpeg)
    for cand_name in (name.replace("ffmpeg", "ffprobe", 1), "ffprobe", "ffprobe.exe"):
        cand = os.path.join(base, cand_name)
        if os.path.isfile(cand):
            return cand
    return shutil.which("ffprobe")


def asset_path(name):
    """Path aset (mis. ikon) baik saat dijalankan dari source maupun frozen."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in filter(None, (_frozen_dir(), here)):
        cand = os.path.join(base, "assets", name)
        if os.path.isfile(cand):
            return cand
        cand = os.path.join(base, name)
        if os.path.isfile(cand):
            return cand
    return None


def ensure_dir(path):
    """Buat folder (rekursif). Return None kalau sukses, pesan error kalau gagal."""
    try:
        os.makedirs(path, exist_ok=True)
        return None
    except OSError as e:
        return "folder tujuan tidak bisa dibuat: {}".format(e)


def is_audio_file(path):
    """True kalau ekstensi termasuk audio yang didukung."""
    return os.path.splitext(path)[1].lower() in AUDIO_EXTS


def is_video_file(path):
    """True kalau ekstensi termasuk video yang didukung."""
    return os.path.splitext(path)[1].lower() in VIDEO_EXTS


def is_media_file(path):
    """True kalau audio ATAU video."""
    return os.path.splitext(path)[1].lower() in MEDIA_EXTS


def parse_res(res):
    """
    '426x240' -> (426, 240), sudah dibulatkan ke angka GENAP.

    libx264 menolak dimensi ganjil (mis. 640x361), dan filter `pad` tidak
    menerima 'WxH' (harus 'w:h'). Dua hal itu dulu bikin jalur --cover gagal.
    Return (None, None) kalau formatnya tidak valid.
    """
    try:
        w, h = str(res).lower().replace("*", "x").strip().split("x", 1)
        w, h = int(w), int(h)
    except Exception:
        return (None, None)
    if w < 16 or h < 16:
        return (None, None)
    return (w - (w % 2), h - (h % 2))


def split_res(res):
    """
    Versi string dari parse_res, dengan fallback default (kompatibilitas).
    '426x240' -> ('426', '240')
    """
    w, h = parse_res(res)
    if w is None:
        w, h = parse_res(DEFAULT_RES)
    return (str(w), str(h))


def unique_path(dst):
    """
    Jangan timpa file yang sudah ada: 'hasil.mp4' -> 'hasil (2).mp4'.
    Dipakai fitur gabung supaya rekaman lama tidak hilang tanpa sengaja.
    """
    if not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(dst)
    i = 2
    while os.path.exists("{} ({}){}".format(base, i, ext)):
        i += 1
    return "{} ({}){}".format(base, i, ext)


def _same_file(a, b):
    """True kalau dua path menunjuk file yang sama (abaikan besar/kecil huruf)."""
    try:
        return (os.path.normcase(os.path.abspath(a))
                == os.path.normcase(os.path.abspath(b)))
    except Exception:
        return False


def _avoid_source(dst, src):
    """
    Pastikan file hasil tidak menunjuk file SUMBER itu sendiri.

    Contoh nyata: ekstrak 'klip.mp4' jadi MP4 di folder yang sama akan
    menghasilkan path yang sama persis. ffmpeg menolaknya ("Output same as
    Input - exiting") dan dulu pesan itu membingungkan user.
    """
    if _same_file(dst, src):
        return unique_path(dst)
    return dst


def _shorten_stem(stem, room):
    """
    Pendekkan nama dasar supaya muat, tanpa memotong di tengah kata
    kalau bisa. Return string yang panjangnya <= room.
    """
    stem = (stem or "").strip()
    if room < 8:
        return stem[:max(1, room)]
    if len(stem) <= room:
        return stem

    cut = stem[:room]
    # Usahakan berhenti di spasi terakhir supaya tidak terpotong di
    # tengah kata (mis. "...Management Stra" -> "...Management").
    space = cut.rfind(" ")
    if space >= room * 0.6:
        cut = cut[:space]
    cut = cut.rstrip(" .-_()")
    return cut or stem[:room]


def fit_output_path(out_dir, stem, tail="", ext=".mp4",
                    limit=MAX_SAFE_PATH):
    """
    Bangun path hasil dan PENDEKKAN nama dasar kalau total path terlalu
    panjang untuk Windows.

    Contoh: nama file 108 karakter di folder bernama sama menghasilkan path
    257 karakter; ditambah ' - bagian 01' jadi lewat 260 dan ffmpeg gagal
    dengan 'Permission denied'. Di sini nama dipotong supaya muat.

    Penting: panjang diukur dari path ABSOLUT. Kalau out_dir relatif
    (mis. '..\\hasil'), memakai panjang relatif akan salah hitung dan
    file tetap kelewat batas.

    `tail` adalah bagian setelah nama dasar (mis. ' - bagian 01').
    """
    ext = ext or ""
    tail = tail or ""

    # Ukur dari path absolut, tapi kembalikan path dalam bentuk aslinya.
    abs_prefix = len(os.path.abspath(os.path.join(out_dir, "")))
    # Sisakan ruang untuk akhiran " (2)" dari unique_path.
    reserve = 6
    room = limit - abs_prefix - len(tail) - len(ext) - reserve
    if room < 1:
        room = 1

    name = _shorten_stem(stem, room)
    if not name:
        name = "hasil"
    return os.path.join(out_dir, "{}{}{}".format(name, tail, ext))


def path_warning(out_dir, stem, tail="", ext=".mp4"):
    """
    Peringatan kalau nama hasil harus dipendekkan karena path kepanjangan.

    Return '' kalau tidak perlu dipendekkan.
    """
    abs_prefix = len(os.path.abspath(os.path.join(out_dir, "")))
    room = MAX_SAFE_PATH - abs_prefix - len(tail or "") - len(ext or "") - 6
    if room >= 8 and len(stem or "") > room:
        return ("nama file dipendekkan karena path terlalu panjang untuk "
                "Windows (batas 260 karakter)")
    if room < 8:
        return ("folder tujuan terlalu dalam untuk Windows (batas 260 "
                "karakter) — pindahkan file ke folder yang lebih dekat ke "
                "drive, mis. D:\\hasil")
    return ""


def check_writable(folder):
    """
    Pastikan folder tujuan benar-benar bisa ditulis.

    Return None kalau aman, atau pesan yang menjelaskan penyebabnya.
    Dipanggil SEBELUM proses dimulai supaya user tidak menunggu lama lalu
    dapat error yang membingungkan.
    """
    err = ensure_dir(folder)
    if err:
        return err
    probe = os.path.join(folder, ".m4a2yt-cek-tulis.tmp")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return None
    except OSError as e:
        reason = getattr(e, "strerror", None) or str(e)
        return ("Folder tujuan tidak bisa ditulis ({}). Kemungkinan: hanya-baca, "
                "dilindungi antivirus, atau sedang disinkronkan "
                "(OneDrive/Drive).".format(reason))
    finally:
        try:
            if os.path.exists(probe):
                os.remove(probe)
        except OSError:
            pass


# ------------------------------------------------------------------ probe

def _run_probe(cmd, timeout=60):
    """
    Jalankan perintah probe.

    Return tuple (returncode, stdout). returncode != 0 berarti ffprobe gagal
    membaca file (mis. file tidak ada / bukan media) — stdout diabaikan.
    """
    try:
        out = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", **_no_window_kwargs(),
        )
        return (out.returncode, out.stdout or "")
    except Exception:
        return (-1, "")


def probe_media(src, ffprobe):
    """
    Info media lewat SATU panggilan ffprobe (JSON).

    Return dict:
        duration    : float detik (0.0 kalau tidak diketahui)
        codec       : nama codec audio ('')
        sample_rate : string ('')
        channels    : string ('')
        layout      : channel layout ('')
        has_audio   : bool
        has_video   : bool

    Return {} kalau ffprobe tidak ada atau file tidak terbaca.
    """
    if not ffprobe or not src:
        return {}
    rc, raw = _run_probe([
        ffprobe, "-v", "error",
        "-show_entries",
        "format=duration:stream=codec_type,codec_name,sample_rate,channels,channel_layout",
        "-of", "json", src,
    ])
    if rc != 0 or not raw.strip():
        return {}
    try:
        import json
        data = json.loads(raw)
    except Exception:
        return {}

    streams = data.get("streams") or []
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    has_video = any(s.get("codec_type") == "video" for s in streams)

    duration = 0.0
    try:
        duration = float((data.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0

    return {
        "duration": duration,
        "codec": str(audio.get("codec_name") or "").lower(),
        "sample_rate": str(audio.get("sample_rate") or ""),
        "channels": str(audio.get("channels") or ""),
        "layout": str(audio.get("channel_layout") or ""),
        "has_audio": bool(audio),
        "has_video": has_video,
    }


def probe_duration(src, ffprobe):
    """Durasi media dalam detik (float). Return 0.0 kalau gagal."""
    return float(probe_media(src, ffprobe).get("duration") or 0.0)


def probe_audio_codec(src, ffprobe):
    """Nama codec stream audio utama ('' kalau gagal dideteksi)."""
    return probe_media(src, ffprobe).get("codec", "")


def probe_audio_info(src, ffprobe):
    """
    Info stream audio pertama: dict(codec, sample_rate, channels).
    Return {} kalau gagal. Dipakai untuk memutuskan boleh -c copy atau tidak.
    """
    info = probe_media(src, ffprobe)
    if not info or not info.get("has_audio"):
        return {}
    return {"codec": info["codec"],
            "sample_rate": info["sample_rate"],
            "channels": info["channels"]}


def ffmpeg_version(ffmpeg):
    """Baris pertama `ffmpeg -version` ('' kalau gagal)."""
    if not ffmpeg:
        return ""
    _rc, out = _run_probe([ffmpeg, "-version"])
    return out.splitlines()[0].strip() if out else ""


# --------------------------------------------------------------- eksekusi

def _run_ffmpeg(cmd, duration, progress_cb=None, cancel=None):
    """
    Jalankan ffmpeg, parse progres real-time dari stdout ("-progress pipe:1").

    Return tuple (returncode, stderr_text). Kode khusus:
        -1 : ffmpeg gagal dijalankan
        -2 : dibatalkan lewat `cancel` (threading.Event)

    CATATAN: pakai `out_time_us` SAJA (selalu microsecond di semua versi
    ffmpeg). `out_time_ms` tidak bisa diandalkan — di beberapa build nilainya
    sama dengan out_time_us (bukan milidetik), bisa bikin progres melesat 100%.
    """
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", **_no_window_kwargs())
    except Exception as e:
        return (-1, "gagal mulai ffmpeg: {}".format(e))

    # Baca stderr di thread terpisah agar tidak deadlock (buffer penuh)
    stderr_buf = []

    def _drain_err():
        try:
            stderr_buf.append(proc.stderr.read())
        except Exception:
            pass
        finally:
            try:
                proc.stderr.close()
            except Exception:
                pass

    t = threading.Thread(target=_drain_err, daemon=True)
    t.start()

    seconds_in = 0.0
    last_ratio = -1.0
    cancelled = False

    if progress_cb:
        progress_cb(0.0)

    try:
        for line in proc.stdout:
            if cancel is not None and cancel.is_set():
                cancelled = True
                try:
                    proc.terminate()
                except Exception:
                    pass
                break

            line = line.strip()
            if line.startswith("out_time_us="):
                value = line.split("=", 1)[1]
                try:
                    seconds_in = int(value) / 1_000_000.0
                except ValueError:
                    pass   # ffmpeg menulis "N/A" di awal

            if progress_cb and duration > 0:
                ratio = max(0.0, min(1.0, seconds_in / duration))
                # Kirim hanya kalau naik (>=1%). Jangan paksa kirim saat ratio
                # 1.0: ffmpeg masih menulis beberapa baris penutup setelahnya
                # dan dulu itu memicu callback 1.0 berulang-ulang.
                if ratio - last_ratio >= PROGRESS_STEP:
                    last_ratio = ratio
                    progress_cb(ratio)
    except Exception:
        pass
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass

    try:
        rc = proc.wait(timeout=15)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        rc = proc.wait()

    t.join(timeout=5)

    if cancelled:
        return (-2, "dibatalkan")

    if rc == 0 and progress_cb:
        progress_cb(1.0)
    return (rc, "".join(stderr_buf))


def _tail(text, limit=400):
    """Potong pesan error supaya rapi ditampilkan di GUI/log."""
    text = (text or "").strip()
    return text[-limit:] if len(text) > limit else text


# Error ffmpeg yang sering muncul -> penjelasan untuk pengguna awam.
# Urut: yang paling spesifik lebih dulu.
_FRIENDLY_ERRORS = (
    # ffmpeg menulis "Output C:\...\a.mp4 same as Input #1 - exiting",
    # jadi yang dicari bagian yang selalu ada, bukan kalimat utuhnya.
    ("same as input",
     "File hasil tidak boleh sama dengan file sumber. "
     "Pilih folder hasil yang berbeda."),
    ("no such file or directory",
     "File atau folder tidak ditemukan. Pastikan filenya masih ada dan "
     "folder tujuan bisa ditulis."),
    ("permission denied",
     "Akses file ditolak. Penyebab paling sering: (1) path/nama file "
     "terlalu panjang untuk Windows (batas 260 karakter) — coba pendekkan "
     "nama file atau pindahkan ke folder yang lebih dekat ke drive; "
     "(2) file sedang dipakai aplikasi lain / antivirus / sinkronisasi "
     "OneDrive; (3) folder tujuan hanya-baca."),
    ("filename too long",
     "Nama atau path file terlalu panjang untuk Windows. Pendekkan nama "
     "file atau pindahkan ke folder yang lebih pendek."),
    ("path too long",
     "Path file terlalu panjang untuk Windows. Pendekkan nama file atau "
     "pindahkan ke folder yang lebih pendek."),
    ("invalid data found when processing input",
     "File ini tidak bisa dibaca — kemungkinan rusak atau bukan file "
     "audio/video yang didukung."),
    ("does not contain any stream",
     "File ini tidak punya audio yang bisa diambil."),
    ("could not find codec parameters",
     "Informasi audio di file ini tidak terbaca. Coba file lain."),
    ("unknown encoder",
     "Format hasil tidak didukung oleh ffmpeg yang terpasang."),
    ("no space left",
     "Ruang penyimpanan habis. Kosongkan sebagian lalu coba lagi."),
    ("invalid argument",
     "Parameter pemrosesan ditolak ffmpeg. Coba pengaturan lain "
     "(resolusi/format)."),
    ("error while opening encoder",
     "Gagal menyiapkan encoder video. Coba resolusi lain."),
    ("conversion failed",
     "Proses konversi gagal di tengah jalan."),
    ("invalid duration",
     "Durasi file tidak valid sehingga tidak bisa dipotong."),
)


def friendly_error(err_text):
    """
    Terjemahkan pesan error ffmpeg jadi kalimat yang bisa dimengerti user.

    Pesan asli tetap disertakan di baris kedua supaya masih bisa
    didiagnosis. Return '' kalau tidak ada error.
    """
    raw = (err_text or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    for needle, human in _FRIENDLY_ERRORS:
        if needle in low:
            return "{}\n      detail: {}".format(human, _tail(raw, 220))
    return _tail(raw)


def _video_input_args(res, cover, fps=DEFAULT_FPS, duration=0.0):
    """
    Argumen input + filter video: layar hitam polos atau gambar cover.

    `duration` (detik) dipakai untuk MEMBATASI panjang sumber video. Tanpa
    batas, sumber video berjalan selamanya dan `-shortest` tidak selalu
    memotongnya dengan benar pada filtergraph kompleks — hasilnya video jadi
    lebih panjang dari audionya (dulu: audio 4 detik menghasilkan file 6,8
    detik, ekor hitam tanpa suara).

    Return (input_args, vf_args, tune).
    """
    w, h = parse_res(res)
    if w is None:
        w, h = parse_res(DEFAULT_RES)
    res_str = "{}x{}".format(w, h)

    # Sedikit lebih panjang dari audio supaya ujung audio tidak terpotong,
    # lalu `-shortest` yang merapikan.
    tail = (float(duration) + 0.2) if duration and duration > 0 else 0.0

    if cover:
        in_args = ["-loop", "1"]
        if tail:
            in_args += ["-t", "{:.3f}".format(tail)]
        in_args += ["-i", cover]
        vf = ["-vf", "scale={res}:force_original_aspect_ratio=decrease,"
                      "pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1".format(
                          res=res_str, w=w, h=h)]
        return (in_args, vf, ["-tune", "stillimage"])

    color = "color=c=black:s={}:r={}".format(res_str, fps)
    if tail:
        color += ":d={:.3f}".format(tail)
    return (["-f", "lavfi", "-i", color], [], [])


def _audio_out_args(codec, out_format):
    """
    Opsi codec audio + catatan kualitas.

    AAC selalu di-copy (kualitas asli, cepat). Codec lain di-re-encode AAC
    192k karena MP4/M4A tidak bisa menyimpan semua codec.
    """
    if str(codec).lower() == "aac":
        return (["-c:a", "copy"], "copy (asli)")
    return (["-c:a", "aac", "-b:a", "192k"], "aac 192k")


def _encode_one(src, ffmpeg, info, dst, duration, start=0.0, limit=0.0,
                out_format="mp4", res=DEFAULT_RES, cover=None,
                progress_cb: ProgressCb = None, cancel=None):
    """
    Encode SATU file (atau satu potongan) ke `dst`.

    start : detik awal yang diambil (0 = dari awal)
    limit : batas panjang hasil dalam detik (0 = ikut panjang sumber)
    out_format : 'mp4' (video + audio) atau 'm4a' (audio saja)

    Return tuple (returncode, stderr, note). Kode return sama seperti
    `_run_ffmpeg` (-1 gagal start, -2 dibatalkan).
    """
    codec = (info or {}).get("codec") or ""
    a_opts, note = _audio_out_args(codec, out_format)

    seek = ["-ss", "{:.3f}".format(float(start))] if start and start > 0 else []
    tail = ["-t", "{:.3f}".format(float(limit))] if limit and limit > 0 else []

    head = [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-nostats", "-progress", "pipe:1",
            "-stats_period", STATS_PERIOD]

    if out_format == "m4a":
        # Audio saja: buang video kalau sumbernya video.
        cmd = head + seek + ["-i", src, "-vn", "-map", "0:a:0"]
        cmd += ["-movflags", "+faststart"] + a_opts + tail + [dst]
        return _run_ffmpeg(cmd, duration, progress_cb, cancel) + (note,)

    # MP4: video latar (hitam polos / gambar) + audio sumber.
    in_args, vf_args, tune = _video_input_args(res, cover, duration=duration)
    cmd = head + in_args + seek + ["-i", src, "-map", "0:v", "-map", "1:a"]
    cmd += list(vf_args)
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-shortest"]
    cmd += tune
    cmd += a_opts + tail + [dst]
    return _run_ffmpeg(cmd, duration, progress_cb, cancel) + (note,)


def convert_one(src, ffmpeg, res=DEFAULT_RES, out_dir=None, cover=None,
                progress_cb: ProgressCb = None, cancel=None,
                overwrite=True) -> Result:
    """
    Konversi satu file audio -> MP4 (video hitam polos atau gambar cover).

    progress_cb : callback rasio 0.0..1.0, dipanggil real-time.
    cancel      : threading.Event; kalau di-set proses dihentikan.
    overwrite   : False -> hasil tidak menimpa file yang sudah ada.
    """
    if not os.path.isfile(src):
        return Result(False, None, "bukan file: " + src, "")
    if cover and not os.path.isfile(cover):
        return Result(False, None, "file cover tidak ditemukan: " + cover, "")

    ffprobe = find_ffprobe(ffmpeg)
    info = probe_media(src, ffprobe)
    if info and not info.get("has_audio"):
        return Result(False, None, "tidak ada stream audio di: " + src, "")

    stem = os.path.splitext(os.path.basename(src))[0]
    if not out_dir:
        out_dir = os.path.dirname(os.path.abspath(src))

    err = check_writable(out_dir)
    if err:
        return Result(False, None, err, "")

    dst = fit_output_path(out_dir, stem, "", ".mp4")
    dst = _avoid_source(dst, src)
    if not overwrite:
        dst = unique_path(dst)

    duration = float(info.get("duration") or 0.0)
    rc, err_text, note = _encode_one(
        src, ffmpeg, info, dst, duration, out_format="mp4", res=res,
        cover=cover, progress_cb=progress_cb, cancel=cancel)

    if rc == -2:
        _remove_quietly(dst)
        return Result(False, None, "dibatalkan", note)
    if rc == 0 and os.path.isfile(dst):
        size_mb = os.path.getsize(dst) / (1024 * 1024)
        return Result(True, dst, "{:.1f} MB".format(size_mb), note)
    return Result(False, None, friendly_error(err_text) or "ffmpeg gagal", note)


def _remove_quietly(path):
    """Hapus file hasil yang tidak valid (mis. sisa proses yang dibatalkan)."""
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def _make_workdir(fallback_base=None):
    """
    Buat folder kerja sementara yang dijamin bisa ditulis.

    Tidak memakai tempfile.mkdtemp: mkdtemp membuat folder bermode 0700 yang
    di Windows kadang mewarisi ACL terbatas sehingga penulisan di dalamnya
    ditolak (PermissionError). os.makedirs biasa mewarisi ACL induk.

    Urutan percobaan: folder temp sistem -> folder tujuan output.
    Return path, atau None kalau semuanya gagal.
    """
    import uuid
    bases = [tempfile.gettempdir()]
    if fallback_base:
        bases.append(fallback_base)
    for base in bases:
        if not base:
            continue
        for _ in range(5):
            path = os.path.join(
                base, "m4a2yt-stitch-{}".format(uuid.uuid4().hex[:8]))
            try:
                os.makedirs(path, exist_ok=False)
                return path
            except FileExistsError:
                continue
            except OSError:
                break
    return None


def _write_concat_list(srcs, workdir):
    """
    Tulis daftar file untuk concat demuxer ffmpeg.
    Path absolut, backslash diubah ke '/' (aman di Windows), tanda kutip
    tunggal di-escape sesuai aturan concat demuxer.
    """
    lines = []
    for p in srcs:
        p = os.path.abspath(p).replace("\\", "/")
        p = p.replace("'", "'\\''")
        lines.append("file '{}'".format(p))
    path = os.path.join(workdir, "concat.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _channel_layout(channels):
    """Channel count -> nama layout untuk aformat."""
    return _LAYOUT_BY_CHANNELS.get(str(channels or "1"), "stereo")


def stitch_audio(srcs, ffmpeg, out_dir=None, name=None, make_video=False,
                 res=DEFAULT_RES, cover=None, progress_cb: ProgressCb = None,
                 cancel=None, workdir=None) -> Result:
    """
    Gabung beberapa file audio jadi SATU file, urut sesuai `srcs`.

    make_video=False -> hasil audio saja (.m4a / ekstensi sesuai input)
    make_video=True  -> hasil .mp4 (video hitam/cover + audio gabungan)

    Tanpa re-encode kalau memungkinkan: semua file harus AAC dengan sample
    rate & jumlah channel sama. Selain itu di-re-encode AAC 192k.
    File hasil tidak menimpa file lama (diberi akhiran " (2)" dst).

    workdir : folder sementara (default: folder temp sistem).
    """
    srcs = [s for s in srcs if os.path.isfile(s)]
    if not srcs:
        return Result(False, None, "tidak ada file audio yang valid", "")
    if cover and not os.path.isfile(cover):
        return Result(False, None, "file cover tidak ditemukan: " + cover, "")

    ffprobe = find_ffprobe(ffmpeg)
    infos = [probe_media(s, ffprobe) for s in srcs]

    missing = [os.path.basename(s) for s, i in zip(srcs, infos)
               if not i or not i.get("has_audio")]
    if missing:
        return Result(False, None,
                      "tidak ada stream audio: " + ", ".join(missing), "")

    duration = sum(float(i.get("duration") or 0.0) for i in infos)

    keys = {(i["codec"], i["sample_rate"], i["channels"]) for i in infos}
    can_copy = len(keys) == 1 and infos[0]["codec"] == "aac"

    if name:
        name = os.path.splitext(os.path.basename(name))[0].strip()
    if not name:
        name = "gabungan"

    if not out_dir:
        out_dir = os.path.dirname(os.path.abspath(srcs[0]))
    err = check_writable(out_dir)
    if err:
        return Result(False, None, err, "")

    if make_video:
        ext = ".mp4"
    else:
        # Hasil audio saja: ikuti ekstensi input pertama supaya tidak ada
        # file .m4a berisi MP3 (dulu selalu .m4a).
        ext = os.path.splitext(srcs[0])[1].lower() or ".m4a"
        if ext not in AUDIO_EXTS:
            ext = ".m4a"

    dst = unique_path(fit_output_path(out_dir, name, "", ext))

    created_tmp = workdir is None
    if created_tmp:
        workdir = _make_workdir(out_dir)
        if not workdir:
            return Result(False, None,
                          "folder sementara tidak bisa dibuat "
                          "(cek izin folder temp / folder tujuan)", "")

    try:
        inputs = []
        if make_video:
            in_args, vf_args, tune = _video_input_args(
                res, cover, duration=duration)
            inputs += in_args
            audio_start = 1
        else:
            vf_args = []
            tune = []
            audio_start = 0

        if can_copy:
            # Jalur cepat: semua AAC & parameternya sama -> sambung tanpa decode
            try:
                lst = _write_concat_list(srcs, workdir)
            except OSError as e:
                return Result(False, None,
                              "gagal menulis daftar gabung: {}".format(e), "")
            inputs += ["-f", "concat", "-safe", "0", "-i", lst]
            maps = (["-map", "0:v", "-map", "{}:a".format(audio_start)]
                    if make_video else [])
            a_opts = ["-c:a", "copy"]
            audio_note = "copy (asli, {} file)".format(len(srcs))
        else:
            # Parameter beda: decode semua, samakan format, sambung via filter.
            # (concat demuxer + re-encode bisa menyisipkan jeda/drift durasi,
            #  concat FILTER presisi karena frame digabung setelah di-decode.)
            ref = infos[0]
            sr = ref.get("sample_rate") or "44100"
            layout = _channel_layout(ref.get("channels"))
            chain = []
            for k, p in enumerate(srcs):
                inputs += ["-i", p]
                chain.append(
                    "[{k}:a]aresample={sr},aformat=sample_fmts=fltp:"
                    "channel_layouts={ly}[a{k}]".format(
                        k=k + audio_start, sr=sr, ly=layout))
            pads = "".join("[a{}]".format(k + audio_start)
                           for k in range(len(srcs)))
            chain.append("{}concat=n={}:v=0:a=1[aout]".format(pads, len(srcs)))
            inputs += ["-filter_complex", ";".join(chain)]
            maps = (["-map", "0:v", "-map", "[aout]"] if make_video
                    else ["-map", "[aout]"])
            a_opts = ["-c:a", "aac", "-b:a", "192k"]
            audio_note = "aac 192k ({} file)".format(len(srcs))

        cmd = [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
               "-nostats", "-progress", "pipe:1",
           "-stats_period", STATS_PERIOD] + inputs
        if make_video:
            cmd += maps
            cmd += list(vf_args)
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    "-shortest"]
            cmd += tune
        else:
            cmd += maps + ["-movflags", "+faststart"]
        cmd += a_opts
        cmd += [dst]

        rc, err_text = _run_ffmpeg(cmd, duration, progress_cb, cancel)

        if rc == -2:
            _remove_quietly(dst)
            return Result(False, None, "dibatalkan", audio_note)
        if rc == 0 and os.path.isfile(dst):
            size_mb = os.path.getsize(dst) / (1024 * 1024)
            return Result(True, dst, "{:.1f} MB".format(size_mb), audio_note)
        return Result(False, None, friendly_error(err_text) or "ffmpeg gagal", audio_note)
    finally:
        if created_tmp:
            shutil.rmtree(workdir, ignore_errors=True)


# ------------------------------------------------------- ekstrak & potong

def extract_audio(src, ffmpeg, out_format="m4a", out_dir=None, name=None,
                  res=DEFAULT_RES, cover=None, progress_cb: ProgressCb = None,
                  cancel=None, overwrite=True) -> Result:
    """
    Ambil audio dari sebuah file (video atau audio) dan simpan sebagai file baru.

    out_format:
        "m4a" -> audio saja (.m4a). Kalau audio sumbernya AAC, di-COPY
                 (kualitas 100% asli, prosesnya hampir instan).
        "mp4" -> video MP4 siap YouTube (video hitam/cover + audio tadi).

    `name` opsional untuk mengganti nama hasil (tanpa ekstensi).
    """
    if not os.path.isfile(src):
        return Result(False, None, "bukan file: " + src, "")
    if cover and not os.path.isfile(cover):
        return Result(False, None, "file cover tidak ditemukan: " + cover, "")

    if out_format not in ("m4a", "mp4"):
        return Result(False, None, "format hasil tidak dikenal: " + str(out_format), "")

    ffprobe = find_ffprobe(ffmpeg)
    info = probe_media(src, ffprobe)
    if not info:
        return Result(False, None, "file tidak bisa dibaca: " + src, "")
    if not info.get("has_audio"):
        return Result(False, None,
                      "tidak ada audio di file ini: " + os.path.basename(src), "")

    if name:
        stem = os.path.splitext(os.path.basename(name))[0].strip()
    else:
        stem = os.path.splitext(os.path.basename(src))[0]
    if not stem:
        stem = "hasil"

    if not out_dir:
        out_dir = os.path.dirname(os.path.abspath(src))
    err = check_writable(out_dir)
    if err:
        return Result(False, None, err, "")

    dst = fit_output_path(out_dir, stem, "", "." + out_format)
    dst = _avoid_source(dst, src)
    if not overwrite:
        dst = unique_path(dst)

    duration = float(info.get("duration") or 0.0)
    rc, err_text, note = _encode_one(
        src, ffmpeg, info, dst, duration, out_format=out_format, res=res,
        cover=cover, progress_cb=progress_cb, cancel=cancel)

    if rc == -2:
        _remove_quietly(dst)
        return Result(False, None, "dibatalkan", note)
    if rc == 0 and os.path.isfile(dst):
        size_mb = os.path.getsize(dst) / (1024 * 1024)
        return Result(True, dst, "{:.1f} MB".format(size_mb), note)
    return Result(False, None, friendly_error(err_text) or "ffmpeg gagal", note)


_TIME_TOKEN_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*([hms])", re.IGNORECASE)


def parse_time_spec(text):
    """
    Ubah teks waktu dari user jadi detik (float). None kalau tidak valid.

    Bentuk yang diterima:
        "90"            -> 90 detik
        "45s"           -> 45 detik
        "10m"           -> 600 detik
        "1h"            -> 3600 detik
        "1h30m"         -> 5400 detik
        "1:30"          -> 90 detik  (menit:detik)
        "01:02:03"      -> 3723 detik (jam:menit:detik)
    """
    if text is None:
        return None
    s = str(text).strip().lower().replace(" ", "")
    if not s:
        return None

    # Format jam:menit:detik
    if ":" in s:
        parts = s.split(":")
        if len(parts) > 3 or not all(parts):
            return None
        try:
            nums = [float(p.replace(",", ".")) for p in parts]
        except ValueError:
            return None
        if any(n < 0 for n in nums):
            return None
        total = 0.0
        for n in nums:
            total = total * 60.0 + n
        return total if total > 0 else None

    # Format bersufiks: 1h30m, 10m, 45s
    tokens = _TIME_TOKEN_RE.findall(s)
    if tokens:
        leftover = _TIME_TOKEN_RE.sub("", s)
        if leftover:                     # ada sisa yang tidak dikenali
            return None
        total = 0.0
        for value, unit in tokens:
            mult = {"h": 3600.0, "m": 60.0, "s": 1.0}[unit.lower()]
            total += float(value.replace(",", ".")) * mult
        return total if total > 0 else None

    # Angka polos = detik
    try:
        value = float(s.replace(",", "."))
    except ValueError:
        return None
    return value if value > 0 else None


def bytes_per_second(src, info=None):
    """
    Laju data file sumber dalam byte/detik (0.0 kalau tidak diketahui).

    Dipakai untuk mode potong "maksimal MB": ffmpeg memotong berdasarkan
    WAKTU, jadi ukuran target harus diterjemahkan dulu ke durasi lewat
    bitrate rata-rata file.
    """
    try:
        size = os.path.getsize(src)
    except OSError:
        return 0.0
    duration = float((info or {}).get("duration") or 0.0)
    if duration <= 0 or size <= 0:
        return 0.0
    return size / duration


def plan_split_by_size(duration, rate, max_mb):
    """
    Rencana potong supaya tiap bagian TIDAK MELEBIHI `max_mb` MB.

    duration : durasi total (detik)
    rate     : perkiraan byte/detik hasil potong
    max_mb   : batas ukuran tiap bagian (MB)

    Return (panjang_bagian_detik, plan). (0.0, []) kalau tidak valid.

    Catatan: ffmpeg tidak bisa memotong berdasarkan ukuran file. Karena itu
    ukuran diterjemahkan ke durasi memakai bitrate. Hasilnya berupa batas
    atas: tiap bagian dijamin <= max_mb, tapi bisa sedikit lebih kecil.
    """
    try:
        duration = float(duration or 0.0)
        rate = float(rate or 0.0)
        max_mb = float(max_mb or 0.0)
    except (TypeError, ValueError):
        return (0.0, [])

    if duration <= 0 or rate <= 0 or max_mb <= 0:
        return (0.0, [])

    target_bytes = max_mb * 1024 * 1024
    # Ambil 96% dari target: lebih baik bagian sedikit lebih kecil daripada
    # melewati batas yang diminta user.
    every = (target_bytes * 0.96) / rate
    if every < MIN_PART_SECONDS:
        return (0.0, [])
    every = min(every, duration)
    return (every, plan_split(duration, every=every))


def _audio_rate_for_split(src, info, out_format):
    """
    Perkiraan byte/detik hasil potong AUDIO.

    - AAC yang di-copy -> pakai laju file sumber (akurat).
    - Selain itu di-re-encode AAC 192k -> laju bisa diprediksi.
    - Hasil MP4 (video latar + audio) menambah sedikit overhead video.
    """
    codec = (info or {}).get("codec") or ""
    if out_format == "m4a" and codec == "aac":
        rate = bytes_per_second(src, info)
        if rate > 0:
            return rate
    # 192 kbit/s + overhead container; MP4 menambah video latar kecil.
    rate = (192_000 / 8.0) * 1.03
    if out_format == "mp4":
        rate += 4096        # ±4 KB/detik untuk video hitam resolusi kecil
    return rate


def _video_rate_for_split(src, ffmpeg, info, video_mode, out_format,
                          workdir=None):
    """
    Perkiraan byte/detik hasil potong VIDEO.

    copy     : laju file sumber (copy mempertahankan bitrate) -> akurat.
    reencode : ukuran hasil ditentukan encoder (CRF), bukan ukuran file
               asli. Jadi dibuat contoh encode pendek lalu diukur.
    """
    duration = float(info.get("duration") or 0.0)

    if video_mode == VIDEO_COPY:
        return bytes_per_second(src, info)

    # Encode contoh: cukup akurat karena CRF menghasilkan bitrate ~konstan.
    sample = min(VIDEO_SAMPLE_SECONDS, duration)
    if sample < MIN_PART_SECONDS:
        return 0.0

    tmp = workdir
    created = False
    if not tmp:
        tmp = _make_workdir()
        created = True
    if not tmp:
        return 0.0

    dst = os.path.join(tmp, "sampel_ukuran.{}".format(out_format))
    try:
        rc, _err = _encode_video_segment(
            src, ffmpeg, info, dst, 0.0, sample,
            video_mode=VIDEO_REENCODE, out_format=out_format)
        if rc != 0 or not os.path.isfile(dst):
            return 0.0
        return os.path.getsize(dst) / sample
    finally:
        _remove_quietly(dst)
        if created:
            shutil.rmtree(tmp, ignore_errors=True)


def _encode_video_segment(src, ffmpeg, info, dst, start, length,
                          video_mode=VIDEO_REENCODE, out_format="mp4",
                          progress_cb: ProgressCb = None, cancel=None):
    """
    Encode satu potongan VIDEO ke `dst`.

    video_mode:
        VIDEO_COPY     -> "-c copy". Sangat cepat, tanpa penurunan kualitas,
                          tapi potongan menempel ke keyframe terdekat sehingga
                          titik potong bisa meleset beberapa detik.
        VIDEO_REENCODE -> encode ulang H.264 CRF 23. Titik potong presisi,
                          tapi lebih lambat dan ada penurunan kualitas kecil.

    Return (returncode, stderr).
    """
    seek = ["-ss", "{:.3f}".format(float(start))] if start and start > 0 else []
    tail = ["-t", "{:.3f}".format(float(length))] if length and length > 0 else []

    cmd = [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
           "-nostats", "-progress", "pipe:1",
           "-stats_period", STATS_PERIOD]
    cmd += seek + ["-i", src]
    cmd += ["-map", "0:v:0", "-map", "0:a?"]
    cmd += tail

    if video_mode == VIDEO_COPY:
        cmd += ["-c", "copy", "-avoid_negative_ts", "make_zero"]
    else:
        cmd += ["-c:v", "libx264", "-crf", str(VIDEO_SPLIT_CRF),
                "-preset", "veryfast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k"]

    if out_format == "mp4":
        cmd += ["-movflags", "+faststart"]

    cmd += [dst]
    return _run_ffmpeg(cmd, length, progress_cb, cancel)


def _split_by_size(duration, rate, max_mb, encode_segment,
                   progress_cb=None, cancel=None, max_attempts=3):
    """
    Inti potong "maksimal MB" dengan koreksi adaptif.

    encode_segment(start, length, index, progress) harus mengembalikan
    (ok, dst, err, size_bytes, actual_length).

    `actual_length` adalah panjang isi hasil yang SEBENARNYA. Ini penting
    untuk mode copy: ffmpeg menempelkan potongan ke keyframe terdekat,
    sehingga hasilnya bisa lebih panjang dari yang diminta. Kalau posisi
    berikutnya tidak dimajukan sesuai panjang nyata, potongan akan saling
    tumpang-tindih (total file jadi lebih besar dari sumber).

    Cara kerja:
      1. Panjang bagian ditebak dari bitrate (target x 96% / bitrate).
      2. Bagian di-encode, ukurannya diperiksa.
      3. Kalau melebihi target, bagian itu DIULANG dengan panjang lebih
         pendek (maks 3 percobaan).
      4. Bitrate diperbarui dari hasil nyata, jadi bagian berikutnya makin
         tepat (galat tidak menumpuk).

    Return (outputs, errors, oversize, cancelled, note).
    """
    target = float(max_mb) * 1024 * 1024
    pos = 0.0
    index = 1
    est = float(rate)
    outputs, errors, oversize = [], [], []
    note = ""
    cancelled = False

    while pos < duration - 1e-6:
        if cancel is not None and cancel.is_set():
            cancelled = True
            break

        remaining = duration - pos
        if est > 0:
            length = min((target * SIZE_SAFETY) / est, remaining)
        else:
            length = remaining
        length = max(length, MIN_PART_SECONDS)

        attempt = 0
        while True:
            base = pos

            def _prog(ratio, base=base, length=length):
                if progress_cb and duration > 0:
                    overall = (base + max(0.0, min(1.0, ratio)) * length) / duration
                    progress_cb(max(0.0, min(1.0, overall)))

            ok, dst, err, size, actual = encode_segment(pos, length, index, _prog)
            actual = actual if actual and actual > 0 else length

            if not ok:
                errors.append("bagian {}: {}".format(
                    index, friendly_error(err) or "ffmpeg gagal"))
                break

            if size <= target:
                outputs.append(dst)
                pos += actual
                index += 1
                if actual > 0:
                    est = size / actual
                break

            # Melebihi target -> ulangi bagian ini dengan panjang lebih pendek.
            _remove_quietly(dst)
            attempt += 1

            if actual > length * 1.05:
                # Mode copy menempel ke keyframe: hasilnya bisa jauh lebih
                # panjang dari yang diminta. Mengecilkan durasi tidak akan
                # menolong (keyframe berikutnya tetap jauh), jadi bagian ini
                # diterima apa adanya lalu DIPERINGATKAN ke pengguna.
                ok, dst, err, size, actual = encode_segment(
                    pos, length, index, _prog)
                actual = actual if actual and actual > 0 else length
                if ok:
                    outputs.append(dst)
                    oversize.append((os.path.basename(dst), size))
                    pos += actual
                    index += 1
                    if actual > 0:
                        est = size / actual
                else:
                    errors.append("bagian {}: {}".format(
                        index, friendly_error(err) or "ffmpeg gagal"))
                break

            if attempt >= max_attempts or length <= MIN_PART_SECONDS * 2:
                # Tidak bisa diperkecil lagi. Terima apa adanya dan laporkan.
                ok, dst, err, size, actual = encode_segment(
                    pos, length, index, _prog)
                actual = actual if actual and actual > 0 else length
                if ok:
                    outputs.append(dst)
                    oversize.append((os.path.basename(dst), size))
                    pos += actual
                    index += 1
                    if actual > 0:
                        est = size / actual
                else:
                    errors.append("bagian {}: {}".format(
                        index, friendly_error(err) or "ffmpeg gagal"))
                break

            length = max(MIN_PART_SECONDS,
                         length * (target / size) * 0.9)

        if errors:
            break

    return (outputs, errors, oversize, cancelled, note)


def split_video(src, ffmpeg, every=None, parts=None, max_mb=None,
                out_format="mp4", video_mode=VIDEO_REENCODE,
                out_dir=None, name=None, progress_cb: ProgressCb = None,
                cancel=None) -> MultiResult:
    """
    Potong satu file VIDEO jadi beberapa bagian.

    Pembagian dipilih salah satu:
        every  : panjang tiap bagian (detik)
        parts  : jumlah bagian sama panjang
        max_mb : batas ukuran tiap bagian (MB)

    out_format : "mp4" atau "mkv"
    video_mode : VIDEO_COPY (cepat) atau VIDEO_REENCODE (presisi)

    Nama hasil: '<nama> - bagian 01.<ext>', dst. Tidak menimpa file lama.
    """
    if not os.path.isfile(src):
        return MultiResult(False, [], "bukan file: " + src, "")
    if out_format not in VIDEO_OUT_FORMATS:
        return MultiResult(
            False, [], "format hasil video tidak dikenal: " + str(out_format), "")

    ffprobe = find_ffprobe(ffmpeg)
    info = probe_media(src, ffprobe)
    if not info:
        return MultiResult(False, [], "file tidak bisa dibaca: " + src, "")
    if not info.get("has_video"):
        return MultiResult(
            False, [],
            "tidak ada video di file ini: " + os.path.basename(src), "")

    duration = float(info.get("duration") or 0.0)
    if duration <= 0:
        return MultiResult(False, [], "durasi file tidak terbaca", "")

    if name:
        stem = os.path.splitext(os.path.basename(name))[0].strip()
    else:
        stem = os.path.splitext(os.path.basename(src))[0]
    if not stem:
        stem = "potongan"

    if not out_dir:
        out_dir = os.path.dirname(os.path.abspath(src))
    err = check_writable(out_dir)
    if err:
        return MultiResult(False, [], err, "")

    target_bytes = (max_mb or 0) * 1024 * 1024
    note = ("copy (tanpa encode ulang)" if video_mode == VIDEO_COPY
            else "encode ulang (presisi)")

    def _dst_for(index):
        # fit_output_path memendekkan nama kalau path jadi terlalu panjang
        # untuk Windows (penyebab "Permission denied" yang menyesatkan).
        return unique_path(fit_output_path(
            out_dir, stem, " - bagian {:02d}".format(index),
            "." + out_format))

    if max_mb:
        rate = _video_rate_for_split(src, ffmpeg, info, video_mode, out_format)
        if rate <= 0:
            return MultiResult(
                False, [],
                "ukuran hasil tidak bisa diperkirakan untuk file ini. "
                "Pakai 'Tiap durasi' atau 'Jumlah bagian'.", "")

        def _encode(start, length, index, prog):
            dst = _dst_for(index)
            rc, err_text = _encode_video_segment(
                src, ffmpeg, info, dst, start, length,
                video_mode=video_mode, out_format=out_format,
                progress_cb=prog, cancel=cancel)
            if rc == -2:
                _remove_quietly(dst)
                return (False, None, "dibatalkan", 0, 0)
            if rc == 0 and os.path.isfile(dst):
                # Mode copy menempel ke keyframe: panjang nyata bisa berbeda
                # dari yang diminta, jadi diukur supaya tidak tumpang-tindih.
                actual = probe_duration(dst, ffprobe) or length
                return (True, dst, "", os.path.getsize(dst), actual)
            _remove_quietly(dst)
            return (False, None, err_text, 0, 0)

        outputs, errors, oversize, cancelled, _note = _split_by_size(
            duration, rate, max_mb, _encode,
            progress_cb=progress_cb, cancel=cancel)

        if cancelled:
            return MultiResult(False, outputs, "dibatalkan", note)
        if errors:
            return MultiResult(False, outputs, "; ".join(errors), note)
        if not outputs:
            return MultiResult(False, [], "tidak ada bagian yang berhasil dibuat", note)

        total_mb = sum(os.path.getsize(p) for p in outputs) / (1024 * 1024)
        info_text = "{} bagian, {:.1f} MB".format(len(outputs), total_mb)
        if oversize:
            info_text += (" ({} bagian sedikit melebihi {} MB karena batas "
                          "keyframe)").format(len(oversize), max_mb)
        warn = path_warning(out_dir, stem, " - bagian 01", "." + out_format)
        if warn:
            info_text += " (" + warn + ")"
        return MultiResult(True, outputs, info_text, note)

    plan = plan_split(duration, every=every, parts=parts)
    if not plan:
        return MultiResult(
            False, [],
            "parameter potong tidak valid (minimal {} detik per "
            "bagian)".format(MIN_PART_SECONDS), "")

    total_len = sum(length for _n, _s, length in plan) or 1.0
    done_len = 0.0
    outputs = []
    errors = []
    cancelled = False

    for number, start, length in plan:
        if cancel is not None and cancel.is_set():
            cancelled = True
            break

        dst = _dst_for(number)
        base_len = done_len

        def _prog(ratio, base_len=base_len, length=length):
            if progress_cb:
                overall = (base_len + max(0.0, min(1.0, ratio)) * length) / total_len
                progress_cb(max(0.0, min(1.0, overall)))

        rc, err_text = _encode_video_segment(
            src, ffmpeg, info, dst, start, length,
            video_mode=video_mode, out_format=out_format,
            progress_cb=_prog, cancel=cancel)

        if rc == -2:
            _remove_quietly(dst)
            cancelled = True
            break
        if rc == 0 and os.path.isfile(dst):
            outputs.append(dst)
        else:
            errors.append("bagian {}: {}".format(
                number, friendly_error(err_text) or "ffmpeg gagal"))
        done_len += length

    if progress_cb and not cancelled and not errors:
        progress_cb(1.0)

    if cancelled:
        return MultiResult(False, outputs, "dibatalkan", note)
    if errors:
        return MultiResult(False, outputs, "; ".join(errors), note)
    if not outputs:
        return MultiResult(False, [], "tidak ada bagian yang berhasil dibuat", note)

    total_mb = sum(os.path.getsize(p) for p in outputs) / (1024 * 1024)
    info_text = "{} bagian, {:.1f} MB".format(len(outputs), total_mb)
    warn = path_warning(out_dir, stem, " - bagian 01", "." + out_format)
    if warn:
        info_text += " (" + warn + ")"
    return MultiResult(True, outputs, info_text, note)


def split_media(src, ffmpeg, every=None, parts=None, max_mb=None,
                out_format=None, video_mode=VIDEO_REENCODE,
                out_dir=None, name=None, res=DEFAULT_RES, cover=None,
                progress_cb: ProgressCb = None, cancel=None) -> MultiResult:
    """
    Potong file audio ATAU video — pintu masuk tunggal untuk GUI dan CLI.

    Untuk sumber video, `video_mode` menentukan cepat (copy) atau presisi
    (encode ulang). Untuk sumber audio, `out_format` m4a/mp4 seperti biasa.
    """
    if not os.path.isfile(src):
        return MultiResult(False, [], "bukan file: " + src, "")

    ffprobe = find_ffprobe(ffmpeg)
    info = probe_media(src, ffprobe)
    if not info:
        return MultiResult(False, [], "file tidak bisa dibaca: " + src, "")

    if info.get("has_video"):
        fmt = out_format if out_format in VIDEO_OUT_FORMATS else "mp4"
        return split_video(
            src, ffmpeg, every=every, parts=parts, max_mb=max_mb,
            out_format=fmt, video_mode=video_mode, out_dir=out_dir,
            name=name, progress_cb=progress_cb, cancel=cancel)

    fmt = out_format if out_format in ("m4a", "mp4") else "m4a"
    return split_audio(
        src, ffmpeg, every=every, parts=parts, max_mb=max_mb,
        out_format=fmt, out_dir=out_dir, name=name, res=res, cover=cover,
        progress_cb=progress_cb, cancel=cancel)


def plan_split(duration, every=None, parts=None):
    """
    Hitung pembagian file jadi beberapa potongan.

    every : panjang tiap potongan dalam detik (potong berkala)
    parts : jumlah potongan yang diinginkan (bagi rata)

    Return list of (nomor, mulai_detik, panjang_detik). List kosong kalau
    parameter tidak valid atau durasi tidak diketahui.
    """
    try:
        duration = float(duration or 0.0)
    except (TypeError, ValueError):
        return []
    if duration <= 0:
        return []

    if every:
        try:
            every = float(every)
        except (TypeError, ValueError):
            return []
        if every < MIN_PART_SECONDS:
            return []
        count = int(math.ceil(duration / every - 1e-9))
        plan = []
        for i in range(count):
            start = i * every
            length = min(every, duration - start)
            if length <= 1e-6:
                break
            plan.append((i + 1, round(start, 3), round(length, 3)))
        return plan

    if parts:
        try:
            parts = int(parts)
        except (TypeError, ValueError):
            return []
        if parts < 1:
            return []
        if duration / parts < MIN_PART_SECONDS:
            return []
        seg = duration / parts
        plan = []
        for i in range(parts):
            start = i * seg
            # Potongan terakhir menyerap sisa pembulatan supaya total pas.
            length = seg if i < parts - 1 else duration - start
            plan.append((i + 1, round(start, 3), round(length, 3)))
        return plan

    return []


def split_audio(src, ffmpeg, every=None, parts=None, max_mb=None,
                out_format="m4a", out_dir=None, name=None, res=DEFAULT_RES,
                cover=None, progress_cb: ProgressCb = None,
                cancel=None) -> MultiResult:
    """
    Potong satu file jadi beberapa bagian AUDIO.

    every  : panjang tiap bagian (detik)  — potong berkala
    parts  : jumlah bagian yang diinginkan — bagi rata
    max_mb : batas ukuran tiap bagian (MB) — dihitung dari bitrate

    out_format: "m4a" (audio saja) atau "mp4" (siap YouTube).
    Nama hasil: '<nama> - bagian 01.<ext>', dst. Tidak menimpa file lama.

    progress_cb menerima rasio 0..1 untuk SELURUH proses (bukan per bagian).
    """
    if not os.path.isfile(src):
        return MultiResult(False, [], "bukan file: " + src, "")
    if cover and not os.path.isfile(cover):
        return MultiResult(False, [], "file cover tidak ditemukan: " + cover, "")
    if out_format not in ("m4a", "mp4"):
        return MultiResult(False, [], "format hasil tidak dikenal: " + str(out_format), "")

    ffprobe = find_ffprobe(ffmpeg)
    info = probe_media(src, ffprobe)
    if not info:
        return MultiResult(False, [], "file tidak bisa dibaca: " + src, "")
    if not info.get("has_audio"):
        return MultiResult(False, [],
                           "tidak ada audio di file ini: " + os.path.basename(src), "")

    duration = float(info.get("duration") or 0.0)

    if name:
        stem = os.path.splitext(os.path.basename(name))[0].strip()
    else:
        stem = os.path.splitext(os.path.basename(src))[0]
    if not stem:
        stem = "potongan"

    if not out_dir:
        out_dir = os.path.dirname(os.path.abspath(src))
    err = check_writable(out_dir)
    if err:
        return MultiResult(False, [], err, "")

    def _dst_for(index):
        # fit_output_path memendekkan nama kalau path jadi terlalu panjang
        # untuk Windows (penyebab "Permission denied" yang menyesatkan).
        return unique_path(fit_output_path(
            out_dir, stem, " - bagian {:02d}".format(index),
            "." + out_format))

    if max_mb:
        rate = _audio_rate_for_split(src, info, out_format)
        if duration <= 0:
            return MultiResult(False, [], "durasi file tidak terbaca", "")
        if rate <= 0:
            return MultiResult(False, [], "ukuran file tidak terbaca", "")

        notes = []

        def _encode(start, length, index, prog):
            dst = _dst_for(index)
            rc, err_text, note = _encode_one(
                src, ffmpeg, info, dst, length, start=start, limit=length,
                out_format=out_format, res=res, cover=cover,
                progress_cb=prog, cancel=cancel)
            if note:
                notes.append(note)
            if rc == -2:
                _remove_quietly(dst)
                return (False, None, "dibatalkan", 0, 0)
            if rc == 0 and os.path.isfile(dst):
                return (True, dst, "", os.path.getsize(dst), length)
            _remove_quietly(dst)
            return (False, None, err_text, 0, 0)

        outputs, errors, oversize, cancelled, _note = _split_by_size(
            duration, rate, max_mb, _encode,
            progress_cb=progress_cb, cancel=cancel)
        note = notes[0] if notes else ""

        if cancelled:
            return MultiResult(False, outputs, "dibatalkan", note)
        if errors:
            return MultiResult(False, outputs, "; ".join(errors), note)
        if not outputs:
            return MultiResult(False, [], "tidak ada bagian yang berhasil dibuat", note)

        total_mb = sum(os.path.getsize(p) for p in outputs) / (1024 * 1024)
        info_text = "{} bagian, {:.1f} MB".format(len(outputs), total_mb)
        if oversize:
            info_text += " ({} bagian sedikit melebihi {} MB)".format(
                len(oversize), max_mb)
        warn = path_warning(out_dir, stem, " - bagian 01", "." + out_format)
        if warn:
            info_text += " (" + warn + ")"
        return MultiResult(True, outputs, info_text, note)

    plan = plan_split(duration, every=every, parts=parts)
    if not plan:
        if duration <= 0:
            return MultiResult(False, [], "durasi file tidak terbaca", "")
        return MultiResult(
            False, [],
            "parameter potong tidak valid (minimal {} detik per bagian)".format(
                MIN_PART_SECONDS), "")

    total_len = sum(length for _n, _s, length in plan) or 1.0
    done_len = 0.0
    outputs = []
    errors = []
    note = ""
    cancelled = False

    for number, start, length in plan:
        if cancel is not None and cancel.is_set():
            cancelled = True
            break

        dst = _dst_for(number)
        base_len = done_len

        def _prog(ratio, base_len=base_len, length=length):
            if progress_cb:
                overall = (base_len + max(0.0, min(1.0, ratio)) * length) / total_len
                progress_cb(max(0.0, min(1.0, overall)))

        rc, err_text, note = _encode_one(
            src, ffmpeg, info, dst, length, start=start, limit=length,
            out_format=out_format, res=res, cover=cover,
            progress_cb=_prog, cancel=cancel)

        if rc == -2:
            _remove_quietly(dst)
            cancelled = True
            break
        if rc == 0 and os.path.isfile(dst):
            outputs.append(dst)
        else:
            errors.append("bagian {}: {}".format(
                number, friendly_error(err_text) or "ffmpeg gagal"))
        done_len += length

    if progress_cb and not cancelled and not errors:
        progress_cb(1.0)

    if cancelled:
        return MultiResult(False, outputs, "dibatalkan", note)
    if errors:
        return MultiResult(False, outputs, "; ".join(errors), note)
    if not outputs:
        return MultiResult(False, [], "tidak ada bagian yang berhasil dibuat", note)

    total_mb = sum(os.path.getsize(p) for p in outputs) / (1024 * 1024)
    info_text = "{} bagian, {:.1f} MB".format(len(outputs), total_mb)
    warn = path_warning(out_dir, stem, " - bagian 01", "." + out_format)
    if warn:
        info_text += " (" + warn + ")"
    return MultiResult(True, outputs, info_text, note)


# ------------------------------------------------------------------ batch

def collect_files(paths, exts: Sequence[str] = AUDIO_EXTS):
    """
    Kumpulkan file dengan ekstensi tertentu dari argumen (file atau folder).

    Folder dipindai satu level (tidak rekursif) dan diurutkan menurut nama,
    supaya urutan gabungan bisa diprediksi.

    Return (files, skipped) — `skipped` berisi path yang dilewati.
    """
    exts = tuple(e.lower() for e in exts)
    files, skipped = [], []
    for p in paths:
        if os.path.isdir(p):
            for f in sorted(os.listdir(p)):
                full = os.path.join(p, f)
                if os.path.isfile(full) and os.path.splitext(f)[1].lower() in exts:
                    files.append(full)
        elif os.path.isfile(p) and os.path.splitext(p)[1].lower() in exts:
            files.append(p)
        else:
            skipped.append(p)
    return files, skipped


def collect_audio(paths, exts: Sequence[str] = AUDIO_EXTS):
    """Alias lama: kumpulkan file audio saja."""
    return collect_files(paths, exts)


def summarize_split(durations, every=None, parts=None, sizes=None,
                    max_mb=None):
    """
    Ringkasan hasil potong untuk ditampilkan di GUI (sebelum diproses).

    `durations` : list durasi (detik) tiap file
    `sizes`     : list ukuran (byte) sejajar dengan durations; dipakai untuk
                  mode max_mb (menghitung bitrate tiap file)

    Return dict:
        ok       : bool
        total    : jumlah seluruh bagian
        per_file : list jumlah bagian per file
        first    : list panjang tiap bagian untuk file pertama
    """
    per_file, first = [], []
    for i, dur in enumerate(durations):
        if max_mb:
            size = 0
            if sizes and i < len(sizes):
                size = sizes[i] or 0
            rate = (size / float(dur)) if dur and size else 0.0
            _every, plan = plan_split_by_size(dur, rate, max_mb)
        else:
            plan = plan_split(dur, every=every, parts=parts)
        per_file.append(len(plan))
        if i == 0:
            first = [length for _n, _s, length in plan]
    return {"ok": bool(per_file) and all(per_file),
            "total": sum(per_file),
            "per_file": per_file,
            "first": first}


def describe_inputs(files, ffmpeg):
    """Ringkasan durasi total (dipakai GUI untuk info kecil di bawah daftar)."""
    ffprobe = find_ffprobe(ffmpeg)
    total = 0.0
    for f in files:
        total += probe_duration(f, ffprobe)
    return total


def human_duration(seconds):
    """73.4 -> '1:13'; 3725 -> '1:02:05'."""
    try:
        seconds = int(round(float(seconds)))
    except (TypeError, ValueError):
        return "0:00"
    if seconds < 0:
        seconds = 0
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return "{}:{:02d}:{:02d}".format(h, m, s)
    return "{}:{:02d}".format(m, s)
