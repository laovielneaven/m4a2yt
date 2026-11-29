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

Catatan Windows: semua subprocess (ffmpeg/ffprobe) dibungkus flag
CREATE_NO_WINDOW supaya TIDAK memunculkan jendela terminal/console saat
dijalankan dari aplikasi GUI (--windowed).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

__version__ = "1.2.0"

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
    """Folder tempat binary ditaruh saat app dibundle PyInstaller (--onefile)."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return None


def find_ffmpeg():
    """Cari ffmpeg, urut: (1) bundle frozen, (2) PATH, (3) bin/ sebelah script."""
    base = _frozen_dir()
    if base:
        for name in ("ffmpeg.exe", "ffmpeg"):
            p = os.path.join(base, name)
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
    """True kalau ekstensi termasuk yang didukung."""
    return os.path.splitext(path)[1].lower() in AUDIO_EXTS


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

    err = ensure_dir(out_dir)
    if err:
        return Result(False, None, err, "")

    dst = os.path.join(out_dir, stem + ".mp4")
    if not overwrite:
        dst = unique_path(dst)

    duration = float(info.get("duration") or 0.0)
    in_args, vf_args, tune = _video_input_args(res, cover, duration=duration)

    build = in_args + ["-i", src, "-map", "0:v", "-map", "1:a"] + vf_args

    # Audio: copy asli kalau AAC (kualitas 100%), re-encode kalau bukan
    if info.get("codec") == "aac":
        a_opts = ["-c:a", "copy"]
        audio_note = "copy (asli)"
    else:
        a_opts = ["-c:a", "aac", "-b:a", "192k"]
        audio_note = "aac 192k"

    cmd = [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
           "-nostats", "-progress", "pipe:1",
           "-stats_period", STATS_PERIOD] + build
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-shortest"]
    cmd += tune
    cmd += a_opts
    cmd += [dst]

    rc, err_text = _run_ffmpeg(cmd, duration, progress_cb, cancel)

    if rc == -2:
        _remove_quietly(dst)
        return Result(False, None, "dibatalkan", audio_note)
    if rc == 0 and os.path.isfile(dst):
        size_mb = os.path.getsize(dst) / (1024 * 1024)
        return Result(True, dst, "{:.1f} MB".format(size_mb), audio_note)
    return Result(False, None, _tail(err_text) or "ffmpeg gagal", audio_note)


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
    err = ensure_dir(out_dir)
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

    dst = unique_path(os.path.join(out_dir, name + ext))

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
        return Result(False, None, _tail(err_text) or "ffmpeg gagal", audio_note)
    finally:
        if created_tmp:
            shutil.rmtree(workdir, ignore_errors=True)


# ------------------------------------------------------------------ batch

def collect_audio(paths, exts: Sequence[str] = AUDIO_EXTS):
    """
    Kumpulkan file audio dari argumen (file atau folder).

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
