#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
m4a2yt GUI (CustomTkinter dark mode) — alat audio & video untuk YouTube.

Empat mode:
  - Konversi     : tiap file audio jadi satu .mp4 (layar hitam) siap upload
  - Gabung Audio : beberapa rekaman digabung jadi SATU file (urut sesuai
                   daftar, bisa diatur ▲▼), hasil audio saja atau langsung .mp4
  - Ekstrak Audio: ambil audio dari file video -> .m4a atau .mp4
  - Potong Audio : bagi satu file jadi beberapa bagian (per durasi atau
                   jumlah bagian), hasil .m4a atau .mp4

Butuh:  customtkinter  (pip install customtkinter)
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

import core

# ------------------------------------------------------------------ tema
ACCENT = "#2ea043"
ACCENT_HOVER = "#3fb950"
DANGER = "#f85149"
DANGER_HOVER = "#ff6b64"
WARN = "#d29922"
MUTED = "#8b949e"
TEXT = "#c9d1d9"
PANEL = "#161b22"
PANEL_DARK = "#11151c"
BORDER = "#21262d"
ROW = "#1b2029"
BTN_NEUTRAL = "#2d333e"
BTN_NEUTRAL_HOVER = "#3b4453"

FONT = "Segoe UI"

MODE_CONVERT = "Konversi"
MODE_STITCH = "Gabung Audio"
MODE_EXTRACT = "Ekstrak Audio"
MODE_SPLIT = "Potong"

MODES = (MODE_CONVERT, MODE_STITCH, MODE_EXTRACT, MODE_SPLIT)

# Label tombol aksi per mode.
ACTION_LABEL = {
    MODE_CONVERT: "Convert",
    MODE_STITCH: "Gabung Jadi Satu",
    MODE_EXTRACT: "Ekstrak Sekarang",
    MODE_SPLIT: "Potong Sekarang",
}

SPLIT_EVERY = "Tiap durasi"
SPLIT_PARTS = "Jumlah bagian"
SPLIT_SIZE = "Maksimal MB"

# Mode potong video.
VLABEL_FAST = "Cepat (copy)"
VLABEL_PRECISE = "Presisi"

# Format hasil per jenis sumber.
AUDIO_FORMATS = ("M4A", "MP4")
VIDEO_FORMATS = ("MP4", "MKV")


# ------------------------------------------------------------- utilitas

def _elide(text, limit):
    """Potong teks panjang di tengah supaya tidak merusak layout."""
    text = str(text)
    if limit <= 8 or len(text) <= limit:
        return text
    keep = limit - 3
    head = keep // 2
    tail = keep - head
    return text[:head] + "..." + text[-tail:]


def open_in_explorer(path):
    """Buka folder (atau sorot file) di file manager, tanpa jendela console."""
    import subprocess
    try:
        if os.name == "nt":
            # Semua lewat subprocess tanpa jendela supaya tidak ada console
            # yang berkedip (sama seperti pemanggilan ffmpeg).
            if os.path.isfile(path):
                subprocess.Popen(["explorer", "/select,{}".format(path)],
                                 **core._no_window_kwargs())
            else:
                subprocess.Popen(["explorer", path],
                                 **core._no_window_kwargs())
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


def log_dir():
    """Folder log (dibuat kalau belum ada)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "m4a2yt", "logs")


def work_area():
    """
    Ukuran area kerja layar dalam piksel fisik (sudah dikurangi taskbar).

    Return (width, height), atau (0, 0) kalau tidak bisa dibaca.
    """
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            rect = wintypes.RECT()
            # SPI_GETWORKAREA = 0x0030
            ok = ctypes.windll.user32.SystemParametersInfoW(
                0x0030, 0, ctypes.byref(rect), 0)
            if ok:
                w = rect.right - rect.left
                h = rect.bottom - rect.top
                if w > 0 and h > 0:
                    return (w, h)
        except Exception:
            pass
    return (0, 0)


def write_crash_log(exc_type, exc_value, exc_tb):
    """
    Simpan jejak error ke file log. Return path log (atau None kalau gagal).

    Berguna untuk .exe tanpa console: user tidak melihat traceback, tapi
    kita tetap punya bukti untuk didiagnosis.
    """
    try:
        folder = log_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "error-{}.log".format(
            time.strftime("%Y%m%d-%H%M%S")))
        with open(path, "w", encoding="utf-8") as f:
            f.write("m4a2yt {}\n".format(core.__version__))
            f.write("waktu : {}\n".format(time.strftime("%Y-%m-%d %H:%M:%S")))
            f.write("python: {}\n".format(sys.version.replace("\n", " ")))
            f.write("exe   : {}\n\n".format(sys.executable))
            traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
        return path
    except Exception:
        return None


def install_crash_handlers():
    """
    Tangkap error yang tidak tertangani supaya tidak muncul dialog "Fatal
    error" bawaan PyInstaller (yang bikin user awam panik).
    """
    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        path = write_crash_log(exc_type, exc_value, exc_tb)
        try:
            messagebox.showerror(
                "m4a2yt",
                "Terjadi kesalahan tak terduga.\n\n"
                "Aplikasi akan ditutup. Detail error disimpan di:\n"
                "{}".format(path or "(log tidak bisa ditulis)"))
        except Exception:
            pass

    sys.excepthook = _hook
    try:
        threading.excepthook = lambda a: _hook(
            a.exc_type, a.exc_value, a.exc_traceback)
    except Exception:
        pass


class M4a2YtApp(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        super().__init__()

        # Console kosong tidak perlu muncul saat .exe dijalankan (lihat core).
        core.hide_own_console()

        self.title("m4a2yt — Audio & Video untuk YouTube")
        self._set_icon()
        # Ukuran awal dihitung dari area kerja layar supaya jendela TIDAK
        # melewati batas bawah layar (CustomTkinter mengalikan ukuran dengan
        # skala DPI, jadi angka mentah bisa jauh lebih besar dari kelihatannya).
        self._apply_initial_geometry()

        self.files = []              # urutan = urutan gabung
        self.meta = {}               # path -> {"duration": float, "size": int}
        self.out_choice = tk.StringVar(value="same")
        self.out_dir = tk.StringVar(value="")
        self.mode = tk.StringVar(value=MODE_CONVERT)
        self.stitch_name = tk.StringVar(value="")
        self.stitch_mp4 = tk.BooleanVar(value=True)
        self.fmt_extract = tk.StringVar(value="M4A")
        self.fmt_split = tk.StringVar(value="M4A")
        self.split_mode = tk.StringVar(value=SPLIT_EVERY)
        self.split_value = tk.StringVar(value="5m")
        self.video_mode = tk.StringVar(value=VLABEL_PRECISE)
        self.res_label = tk.StringVar(value=list(core.RES_CHOICES)[0])
        self.cover_path = tk.StringVar(value="")

        self._q = queue.Queue()
        self._running = False
        self._cancel = threading.Event()
        self._job_total = 1
        self._job_mode = MODE_CONVERT
        self._last_out = None
        self._closing = False
        self._stage_text = "Siap."

        self._build_ui()
        self._on_mode(MODE_CONVERT)
        self._check_ffmpeg()
        self._load_prefs()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        # Poller selalu jalan: metadata durasi yang selesai di-probe di latar
        # belakang tetap ter-update walaupun belum ada proses konversi.
        self.after(80, self._poll)
        # Kalau jendela diperkecil/diperbesar, log tidak boleh mendorong
        # tombol aksi keluar layar.
        self.bind("<Configure>", self._on_configure, add="+")

    # ------------------------------------------------------------ preferensi
    def _load_prefs(self):
        """
        Terapkan preferensi terakhir (resolusi, folder hasil, format, dsb).

        Lokasi settings.json: di folder aplikasi kalau mode portable
        (supaya ikut pindah bersama flashdisk), atau di %LOCALAPPDATA%
        untuk build satu-file.
        """
        data = core.load_settings()
        if not data:
            return
        try:
            if data.get("mode") in MODES:
                self.mode.set(data["mode"])

            res = data.get("res_label")
            if res in core.RES_CHOICES:
                self.res_label.set(res)

            if data.get("out_choice") == "custom":
                out_dir = data.get("out_dir") or ""
                # Hanya pakai kalau foldernya masih ada (flashdisk bisa dicabut).
                if out_dir and os.path.isdir(out_dir):
                    self.out_choice.set("custom")
                    self.out_dir.set(out_dir)
            self._toggle_out()

            if data.get("fmt_extract") in ("M4A", "MP4"):
                self.fmt_extract.set(data["fmt_extract"])
            if data.get("fmt_split") in ("M4A", "MP4"):
                self.fmt_split.set(data["fmt_split"])
            if data.get("split_mode") in (SPLIT_EVERY, SPLIT_PARTS):
                self.split_mode.set(data["split_mode"])
            if data.get("split_value"):
                self.split_value.set(str(data["split_value"]))
            if isinstance(data.get("stitch_mp4"), bool):
                self.stitch_mp4.set(data["stitch_mp4"])

            cover = data.get("cover_path") or ""
            if cover and os.path.isfile(cover):
                self.cover_path.set(cover)

            self._refresh_options()
        except Exception:
            # Preferensi rusak tidak boleh menggagalkan aplikasi.
            pass

    def _collect_prefs(self):
        """Kumpulkan preferensi yang perlu diingat antar sesi."""
        return {
            "mode": self.mode.get(),
            "res_label": self.res_label.get(),
            "out_choice": self.out_choice.get(),
            "out_dir": self.out_dir.get(),
            "fmt_extract": self.fmt_extract.get(),
            "fmt_split": self.fmt_split.get(),
            "split_mode": self.split_mode.get(),
            "split_value": self.split_value.get(),
            "stitch_mp4": bool(self.stitch_mp4.get()),
            "cover_path": self.cover_path.get(),
        }

    def _save_prefs(self):
        """Simpan preferensi; gagal menyimpan tidak boleh mengganggu."""
        try:
            core.save_settings(self._collect_prefs())
        except Exception:
            pass

    # ------------------------------------------------------------ geometri
    def _window_scale(self):
        """
        Faktor skala yang dipakai CustomTkinter untuk ukuran jendela.

        Dengan skala DPI Windows 125%, geometry("900x920") benar-benar menjadi
        1125x1150 piksel — inilah sebab jendela dulu melewati bawah layar.
        """
        try:
            scale = ctk.ScalingTracker.get_window_scaling(self)
            if scale and scale > 0:
                return float(scale)
        except Exception:
            pass
        # Saat __init__, ScalingTracker kadang belum mendaftarkan jendela dan
        # mengembalikan 1.0. winfo_fpixels('1i') selalu tersedia dan akurat.
        try:
            scale = self.winfo_fpixels("1i") / 96.0
            if scale and scale > 0:
                return float(scale)
        except Exception:
            pass
        return 1.0

    def _apply_initial_geometry(self):
        """Atur ukuran & posisi awal supaya pas di area kerja layar."""
        scale = self._window_scale() or 1.0

        # winfo_screenwidth/height mengembalikan piksel FISIK, sedangkan
        # geometry() memakai satuan yang dikali skala DPI. Karena itu semua
        # perhitungan di bawah dikonversi ke satuan Tk (dibagi skala).
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()

        wa_w, wa_h = work_area()
        # work_area() bisa mengembalikan piksel fisik ATAU nilai yang sudah
        # diskalakan (tergantung proses sudah DPI-aware atau belum). Normalisasi
        # dengan membandingkan lebarnya terhadap lebar layar dari Tk.
        if wa_w and wa_h:
            k = float(wa_w) / float(sw) if sw else 1.0
            if k > 0:
                wa_w, wa_h = int(wa_w / k), int(wa_h / k)
        else:
            wa_w, wa_h = sw, sh - int(48 * scale)

        # Sisakan margin: 24 untuk tepi kiri/kanan, dan ruang ekstra di bawah
        # untuk titlebar + border jendela (sekitar 40 piksel fisik) supaya
        # tepi bawah jendela benar-benar masih di dalam area kerja.
        margin_w = 24
        margin_h = 56
        avail_w = int(wa_w / scale) - margin_w
        avail_h = int(wa_h / scale) - margin_h

        w = max(620, min(900, avail_w))
        h = max(500, min(820, avail_h))

        self.minsize(min(700, w), min(480, h))

        x = max(0, int((sw / scale - w) / 2))
        y = max(0, int((wa_h / scale - h) / 2) - 6)
        self.geometry("{}x{}+{}+{}".format(w, h, x, y))
        self._initial_h = h

    def _on_configure(self, event=None):
        """
        Jaga proporsi layout saat jendela diubah ukurannya.

        Kalau tinggi jendela dipersempit, area log dipendekkan lebih dulu
        supaya tombol aksi & progress tetap terlihat (tidak terpotong di
        bawah layar).
        """
        if event is not None and event.widget is not self:
            return
        try:
            scale = self._window_scale() or 1.0
            avail_h = int(self.winfo_height() / scale)
            # Semakin pendek jendela, semakin ringkas area log. Log baru
            # disembunyikan kalau jendelanya benar-benar pendek, supaya
            # tombol aksi & progress tidak pernah terdorong keluar layar.
            if avail_h < 620:
                self.txt.grid_remove()
            else:
                self.txt.grid()
                if avail_h < 720:
                    self.txt.configure(height=52)
                elif avail_h < 820:
                    self.txt.configure(height=76)
                else:
                    self.txt.configure(height=96)
        except Exception:
            pass

    def _set_icon(self):
        """Pasang ikon aplikasi (kalau file aset tersedia)."""
        path = core.asset_path("app.ico")
        if not path:
            return
        try:
            self.iconbitmap(path)
        except Exception:
            pass

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1, minsize=110)   # daftar file melar

        # --- Header -----------------------------------------------------
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(12, 2))
        header.grid_columnconfigure(0, weight=1)

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.grid(row=0, column=0, columnspan=2, sticky="ew")
        title_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            title_row, text="m4a2yt", font=ctk.CTkFont(FONT, 26, "bold"),
            anchor="w").grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            title_row, text="v" + core.__version__,
            font=ctk.CTkFont(FONT, 11), text_color=MUTED, anchor="w"
        ).grid(row=0, column=1, sticky="w", padx=(8, 0), pady=(10, 0))

        self.lbl_status = ctk.CTkLabel(
            header, text="", font=ctk.CTkFont(FONT, 12),
            text_color=MUTED, anchor="e")
        self.lbl_status.grid(row=0, column=1, sticky="e")

        ctk.CTkLabel(
            header,
            text="Rekaman audio & video  →  siap upload YouTube",
            font=ctk.CTkFont(FONT, 13), text_color=MUTED, anchor="w"
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))

        # --- Mode -------------------------------------------------------
        self.seg = ctk.CTkSegmentedButton(
            self, values=list(MODES), variable=self.mode,
            command=self._on_mode, height=36,
            font=ctk.CTkFont(FONT, 12, "bold"))
        self.seg.grid(row=1, column=0, sticky="ew", padx=18, pady=(6, 6))

        # --- Opsi gabung ------------------------------------------------
        self.frame_stitch = ctk.CTkFrame(self, corner_radius=12,
                                         fg_color=PANEL, border_width=1,
                                         border_color=BORDER)
        self.frame_stitch.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 6))
        self.frame_stitch.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            self.frame_stitch, text="Nama hasil",
            font=ctk.CTkFont(FONT, 13, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=(14, 10), pady=(9, 2))

        self.ent_name = ctk.CTkEntry(
            self.frame_stitch, textvariable=self.stitch_name, height=32,
            placeholder_text="gabungan  (kosongkan untuk nama default)")
        self.ent_name.grid(row=0, column=1, columnspan=2, sticky="ew",
                           padx=(0, 14), pady=(9, 2))

        self.chk_mp4 = ctk.CTkCheckBox(
            self.frame_stitch,
            text="Langsung jadikan MP4 (siap upload YouTube)",
            variable=self.stitch_mp4, checkbox_width=20, checkbox_height=20,
            font=ctk.CTkFont(FONT, 12), command=self._refresh_options)
        self.chk_mp4.grid(row=1, column=0, columnspan=3, sticky="w",
                          padx=14, pady=(2, 12))

        # --- Opsi ekstrak ------------------------------------------------
        self.frame_extract = ctk.CTkFrame(self, corner_radius=12,
                                          fg_color=PANEL, border_width=1,
                                          border_color=BORDER)
        self.frame_extract.grid(row=2, column=0, sticky="ew", padx=18,
                                pady=(0, 6))
        self.frame_extract.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(
            self.frame_extract, text="Format hasil",
            font=ctk.CTkFont(FONT, 13, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=(14, 10), pady=12)

        self.seg_fmt_extract = ctk.CTkSegmentedButton(
            self.frame_extract, values=["M4A", "MP4"],
            variable=self.fmt_extract, command=lambda _v: self._refresh_options(),
            width=150, height=30, font=ctk.CTkFont(FONT, 12, "bold"))
        self.seg_fmt_extract.grid(row=0, column=1, sticky="w", pady=12)

        ctk.CTkLabel(
            self.frame_extract,
            text="M4A = audio saja (kualitas asli)   ·   "
                 "MP4 = video siap upload YouTube",
            font=ctk.CTkFont(FONT, 11), text_color=MUTED, anchor="w"
        ).grid(row=0, column=2, columnspan=2, sticky="w", padx=(14, 14))

        # --- Opsi potong -------------------------------------------------
        self.frame_split = ctk.CTkFrame(self, corner_radius=12,
                                        fg_color=PANEL, border_width=1,
                                        border_color=BORDER)
        self.frame_split.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 6))
        self.frame_split.grid_columnconfigure(4, weight=1)

        ctk.CTkLabel(
            self.frame_split, text="Cara potong",
            font=ctk.CTkFont(FONT, 13, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=(14, 10), pady=(9, 2))

        self.seg_split = ctk.CTkSegmentedButton(
            self.frame_split, values=[SPLIT_EVERY, SPLIT_PARTS, SPLIT_SIZE],
            variable=self.split_mode, command=self._on_split_mode,
            width=300, height=30, font=ctk.CTkFont(FONT, 12, "bold"))
        self.seg_split.grid(row=0, column=1, sticky="w", pady=(9, 2))

        self.ent_split = ctk.CTkEntry(
            self.frame_split, textvariable=self.split_value, width=110,
            height=30, justify="center",
            placeholder_text="10m")
        self.ent_split.grid(row=0, column=2, sticky="w", padx=(8, 16),
                            pady=(9, 2))
        self.ent_split.bind("<KeyRelease>", lambda _e: self._update_split_preview())

        ctk.CTkLabel(
            self.frame_split, text="Format hasil",
            font=ctk.CTkFont(FONT, 13, "bold"), anchor="w"
        ).grid(row=0, column=3, sticky="w", padx=(0, 10), pady=(9, 2))

        self.seg_fmt_split = ctk.CTkSegmentedButton(
            self.frame_split, values=list(AUDIO_FORMATS),
            variable=self.fmt_split, command=lambda _v: self._refresh_options(),
            width=150, height=30, font=ctk.CTkFont(FONT, 12, "bold"))
        self.seg_fmt_split.grid(row=0, column=4, sticky="w", pady=(9, 2))

        # Mode potong video: hanya tampil kalau file yang dipilih video.
        self.frame_vmode = ctk.CTkFrame(self.frame_split, fg_color="transparent")
        self.frame_vmode.grid(row=1, column=0, columnspan=5, sticky="ew",
                              padx=14, pady=(2, 2))

        ctk.CTkLabel(
            self.frame_vmode, text="Cara memotong video",
            font=ctk.CTkFont(FONT, 13, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=(0, 10))

        self.seg_vmode = ctk.CTkSegmentedButton(
            self.frame_vmode, values=[VLABEL_FAST, VLABEL_PRECISE],
            variable=self.video_mode, command=lambda _v: self._update_split_preview(),
            width=220, height=30, font=ctk.CTkFont(FONT, 12, "bold"))
        self.seg_vmode.grid(row=0, column=1, sticky="w")

        self.lbl_vmode_hint = ctk.CTkLabel(
            self.frame_vmode, text="", font=ctk.CTkFont(FONT, 11),
            text_color=MUTED, anchor="w")
        self.lbl_vmode_hint.grid(row=0, column=2, sticky="w", padx=(12, 0))

        self.lbl_split_preview = ctk.CTkLabel(
            self.frame_split, text="", font=ctk.CTkFont(FONT, 11),
            text_color=MUTED, anchor="w", justify="left")
        self.lbl_split_preview.grid(row=2, column=0, columnspan=5, sticky="ew",
                                    padx=14, pady=(0, 12))

        # --- Daftar file ------------------------------------------------
        frame_files = ctk.CTkFrame(self, corner_radius=12, fg_color=PANEL,
                                   border_width=1, border_color=BORDER)
        frame_files.grid(row=3, column=0, sticky="nsew", padx=18, pady=(0, 6))
        frame_files.grid_columnconfigure(0, weight=1)
        frame_files.grid_rowconfigure(2, weight=1)

        top_files = ctk.CTkFrame(frame_files, fg_color="transparent")
        top_files.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 2))
        top_files.grid_columnconfigure(0, weight=1)

        self.lbl_files = ctk.CTkLabel(
            top_files, text="File audio", font=ctk.CTkFont(FONT, 14, "bold"),
            anchor="w")
        self.lbl_files.grid(row=0, column=0, sticky="w")

        self.btn_clear = ctk.CTkButton(
            top_files, text="Kosongkan", width=96, height=30,
            fg_color="transparent", hover_color=BTN_NEUTRAL,
            text_color=MUTED, border_width=1, border_color=BORDER,
            command=self.clear_files)
        self.btn_clear.grid(row=0, column=1, padx=(0, 8))

        self.btn_add = ctk.CTkButton(
            top_files, text="+  Tambah File", width=140, height=30,
            font=ctk.CTkFont(FONT, 12, "bold"), command=self.pick_files)
        self.btn_add.grid(row=0, column=2, sticky="e")

        self.lbl_summary = ctk.CTkLabel(
            frame_files, text="", font=ctk.CTkFont(FONT, 11),
            text_color=MUTED, anchor="w")
        self.lbl_summary.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 4))

        self.scroll = ctk.CTkScrollableFrame(
            frame_files, corner_radius=8, fg_color=PANEL_DARK)
        self.scroll.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 10))
        self.scroll.grid_columnconfigure(0, weight=1)

        self.lbl_empty = None

        # --- Opsi keluaran (lokasi + resolusi + latar) -------------------
        frame_out = ctk.CTkFrame(self, corner_radius=12, fg_color=PANEL,
                                 border_width=1, border_color=BORDER)
        frame_out.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 6))
        frame_out.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame_out, text="Hasil", font=ctk.CTkFont(FONT, 14, "bold"),
            anchor="w").grid(row=0, column=0, sticky="w", padx=14, pady=(9, 2))

        dest = ctk.CTkFrame(frame_out, fg_color="transparent")
        dest.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 2))
        dest.grid_columnconfigure(1, weight=1)

        self.rb_same = ctk.CTkRadioButton(
            dest, text="Folder yang sama dengan file input",
            variable=self.out_choice, value="same",
            font=ctk.CTkFont(FONT, 12), command=self._toggle_out)
        self.rb_same.grid(row=0, column=0, columnspan=3, sticky="w",
                          pady=(2, 4))

        self.rb_custom = ctk.CTkRadioButton(
            dest, text="Folder lain", variable=self.out_choice,
            value="custom", font=ctk.CTkFont(FONT, 12),
            command=self._toggle_out)
        self.rb_custom.grid(row=1, column=0, sticky="w", pady=(2, 4))

        self.ent_out = ctk.CTkEntry(
            dest, textvariable=self.out_dir, state="disabled", height=30,
            placeholder_text="Pilih folder tujuan...")
        self.ent_out.grid(row=1, column=1, sticky="ew", padx=(2, 8), pady=(2, 4))

        self.btn_browse = ctk.CTkButton(
            dest, text="Pilih", width=72, height=30,
            fg_color=BTN_NEUTRAL, hover_color=BTN_NEUTRAL_HOVER,
            command=self.pick_outdir, state="disabled")
        self.btn_browse.grid(row=1, column=2, sticky="e", padx=(0, 6),
                             pady=(2, 4))

        self.btn_open_out = ctk.CTkButton(
            dest, text="Buka", width=72, height=30,
            fg_color="transparent", hover_color=BTN_NEUTRAL,
            text_color=MUTED, border_width=1, border_color=BORDER,
            command=self._open_output, state="disabled")
        self.btn_open_out.grid(row=1, column=3, sticky="e", pady=(2, 4))

        # Baris resolusi + latar: hanya relevan kalau hasilnya video.
        self.frame_extras = ctk.CTkFrame(frame_out, fg_color="transparent")
        self.frame_extras.grid(row=2, column=0, sticky="ew", padx=14,
                               pady=(2, 9))
        self.frame_extras.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(
            self.frame_extras, text="Resolusi",
            font=ctk.CTkFont(FONT, 12, "bold"), anchor="w"
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))

        self.opt_res = ctk.CTkOptionMenu(
            self.frame_extras, values=list(core.RES_CHOICES),
            variable=self.res_label, width=168, height=30,
            font=ctk.CTkFont(FONT, 12), fg_color=BTN_NEUTRAL,
            button_color=BTN_NEUTRAL_HOVER, button_hover_color="#4b5563")
        self.opt_res.grid(row=0, column=1, sticky="w")

        ctk.CTkLabel(
            self.frame_extras, text="Latar",
            font=ctk.CTkFont(FONT, 12, "bold"), anchor="w"
        ).grid(row=0, column=2, sticky="w", padx=(18, 8))

        self.ent_cover = ctk.CTkEntry(
            self.frame_extras, textvariable=self.cover_path, height=30,
            placeholder_text="hitam polos (default) — atau pilih gambar")
        self.ent_cover.grid(row=0, column=3, sticky="ew", padx=(0, 8))

        self.btn_cover = ctk.CTkButton(
            self.frame_extras, text="Pilih", width=64, height=30,
            fg_color=BTN_NEUTRAL, hover_color=BTN_NEUTRAL_HOVER,
            command=self.pick_cover)
        self.btn_cover.grid(row=0, column=4, sticky="e", padx=(0, 6))

        self.btn_cover_clear = ctk.CTkButton(
            self.frame_extras, text="✕", width=30, height=30,
            fg_color="transparent", hover_color=BTN_NEUTRAL, text_color=MUTED,
            command=lambda: self.cover_path.set(""))
        self.btn_cover_clear.grid(row=0, column=5, sticky="e")

        # --- Aksi + progres --------------------------------------------
        action = ctk.CTkFrame(self, fg_color="transparent")
        action.grid(row=5, column=0, sticky="ew", padx=18, pady=(0, 4))
        action.grid_columnconfigure(0, weight=1)

        self.btn_go = ctk.CTkButton(
            action, text="Convert", height=46,
            font=ctk.CTkFont(FONT, 15, "bold"),
            fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color="#ffffff",
            # Saat disabled CTkButton memakai text_color_disabled; tanpa ini
            # tulisan "Memproses..." jadi pudar dan sulit dibaca.
            text_color_disabled="#ffffff",
            command=self.start)
        self.btn_go.grid(row=0, column=0, sticky="ew")

        self.btn_cancel = ctk.CTkButton(
            action, text="Batal", width=110, height=46,
            font=ctk.CTkFont(FONT, 13, "bold"),
            fg_color=BTN_NEUTRAL, hover_color=DANGER_HOVER,
            command=self.cancel, state="disabled")
        self.btn_cancel.grid(row=0, column=1, sticky="e", padx=(10, 0))

        self.progress = ctk.CTkProgressBar(self, mode="determinate", height=8,
                                           corner_radius=4)
        self.progress.grid(row=6, column=0, sticky="ew", padx=18, pady=(2, 4))
        self.progress.set(0)

        self.lbl_progress = ctk.CTkLabel(
            self, text="Siap.", font=ctk.CTkFont(FONT, 11), text_color=MUTED,
            anchor="w")
        self.lbl_progress.grid(row=7, column=0, sticky="ew", padx=18,
                               pady=(0, 6))

        # --- Log --------------------------------------------------------
        self.txt = ctk.CTkTextbox(self, height=76, corner_radius=12,
                                  wrap="word", fg_color=PANEL_DARK,
                                  border_width=1, border_color=BORDER,
                                  font=ctk.CTkFont(FONT, 12))
        self.txt.grid(row=8, column=0, sticky="ew", padx=18, pady=(0, 12))
        self.txt.tag_config("ok", foreground=ACCENT)
        self.txt.tag_config("err", foreground=DANGER)
        self.txt.tag_config("warn", foreground=WARN)
        self.txt.tag_config("default", foreground=TEXT)
        self.txt.configure(state="disabled")

    # --------------------------------------------------------------- mode
    def _on_mode(self, value=None):
        """Pindah mode; tampilkan opsi yang relevan dan sesuaikan teks UI."""
        mode = value or self.mode.get()
        self.mode.set(mode)
        self._refresh_options()

    def _on_split_mode(self, value=None):
        """Ganti cara potong: per durasi <-> jumlah bagian."""
        mode = value or self.split_mode.get()
        self.split_mode.set(mode)

        # Ingat mode sebelumnya: angka "3" (jumlah bagian) tidak boleh
        # dianggap sebagai 3 MB saat berpindah ke mode Maksimal MB.
        previous = getattr(self, "_last_split_mode", None)
        self._last_split_mode = mode
        raw = str(self.split_value.get()).strip()
        is_number = raw.replace(".", "").replace(",", "").isdigit()

        if mode == SPLIT_PARTS:
            self.ent_split.configure(placeholder_text="3")
            if not is_number:
                self.split_value.set("3")
        elif mode == SPLIT_SIZE:
            self.ent_split.configure(placeholder_text="70")
            if previous != SPLIT_SIZE or not is_number:
                self.split_value.set("70")
        else:
            self.ent_split.configure(placeholder_text="5m")
            # Nilai yang bukan durasi valid (mis. sisa "abc" dari mode lain)
            # diganti default supaya tidak ada input menggantung yang salah.
            if core.parse_time_spec(raw) is None:
                self.split_value.set("5m")
        self._update_split_preview()

    def _refresh_options(self):
        """Sinkronkan panel opsi, label tombol, dan daftar file dengan mode."""
        mode = self.mode.get()

        # Panel opsi: hanya satu yang tampil.
        self.frame_stitch.grid_remove()
        self.frame_extract.grid_remove()
        self.frame_split.grid_remove()
        if mode == MODE_STITCH:
            self.frame_stitch.grid()
        elif mode == MODE_EXTRACT:
            self.frame_extract.grid()
        elif mode == MODE_SPLIT:
            self.frame_split.grid()

        self.btn_go.configure(text=ACTION_LABEL.get(mode, "Convert"))

        if mode == MODE_STITCH:
            self.lbl_files.configure(
                text="File audio — urutan daftar = urutan hasil gabungan")
            self.rb_same.configure(text="Folder yang sama dengan file pertama")
        elif mode == MODE_EXTRACT:
            self.lbl_files.configure(
                text="File video atau audio — audionya akan diambil")
            self.rb_same.configure(text="Folder yang sama dengan file input")
        elif mode == MODE_SPLIT:
            if self._split_has_video():
                self.lbl_files.configure(
                    text="File video/audio yang akan dipotong "
                         "(satu file = beberapa bagian)")
            else:
                self.lbl_files.configure(
                    text="File yang akan dipotong (satu file = beberapa bagian)")
            self.rb_same.configure(text="Folder yang sama dengan file input")
        else:
            self.lbl_files.configure(text="File audio")
            self.rb_same.configure(text="Folder yang sama dengan file input")

        # Opsi khusus potong video + format hasil yang sesuai jenis file.
        if mode == MODE_SPLIT:
            self._sync_split_options()

        # Resolusi & latar hanya berguna kalau hasilnya video.
        if self._output_is_video():
            self.frame_extras.grid()
        else:
            self.frame_extras.grid_remove()

        self._render_files()
        self._update_split_preview()

    def _split_has_video(self):
        """True kalau ada file VIDEO di daftar (untuk mode Potong)."""
        for path in self.files:
            info = self.meta.get(path) or {}
            if info.get("has_video"):
                return True
            if core.is_video_file(path):
                return True
        return False

    def _sync_split_options(self):
        """Atur pilihan format & tampilkan opsi video sesuai isi daftar."""
        has_video = self._split_has_video()
        choices = list(VIDEO_FORMATS if has_video else AUDIO_FORMATS)

        if list(self.seg_fmt_split.cget("values")) != choices:
            current = self.fmt_split.get().upper()
            self.seg_fmt_split.configure(values=choices)
            if current not in choices:
                self.fmt_split.set(choices[0])

        if has_video:
            self.frame_vmode.grid()
            if self.video_mode.get() == VLABEL_FAST:
                self.lbl_vmode_hint.configure(
                    text="Cepat & tanpa turun kualitas, tapi potongan bisa "
                         "meleset beberapa detik")
            else:
                self.lbl_vmode_hint.configure(
                    text="Potongan tepat, tapi prosesnya lebih lama")
        else:
            self.frame_vmode.grid_remove()

    def _output_is_video(self):
        """True kalau mode + opsi saat ini menghasilkan video BARU (dibuat)."""
        mode = self.mode.get()
        if mode == MODE_CONVERT:
            return True
        if mode == MODE_STITCH:
            return bool(self.stitch_mp4.get())
        if mode == MODE_EXTRACT:
            return self.fmt_extract.get().upper().startswith("MP4")
        if mode == MODE_SPLIT:
            # Potong video asli tidak butuh resolusi/latar — videonya sudah ada.
            if self._split_has_video():
                return False
            return self.fmt_split.get().upper().startswith("MP4")
        return True

    def _active_format(self):
        """Format hasil mode ekstrak/potong: 'm4a'/'mp4'/'mkv'."""
        label = (self.fmt_split.get() if self.mode.get() == MODE_SPLIT
                 else self.fmt_extract.get())
        return label.strip().lower()

    def _toggle_out(self):
        on = self.out_choice.get() == "custom"
        state = "normal" if on else "disabled"
        self.ent_out.configure(state=state)
        self.btn_browse.configure(state=state)
        if not on:
            self.out_dir.set("")

    # -------------------------------------------------------------- aksi
    def pick_files(self):
        mode = self.mode.get()
        if mode in (MODE_EXTRACT, MODE_SPLIT):
            title = ("Pilih video atau audio" if mode == MODE_EXTRACT
                     else "Pilih file yang akan dipotong")
            filetypes = [
                ("Video & audio",
                 "*.mp4 *.m4v *.mkv *.mov *.avi *.webm *.flv *.wmv *.ts "
                 "*.mpg *.mpeg *.3gp *.m4a *.mp3 *.wav *.aac *.flac *.ogg "
                 "*.opus *.wma *.aiff"),
                ("Video", "*.mp4 *.mkv *.mov *.avi *.webm"),
                ("Audio", "*.m4a *.mp3 *.wav *.aac *.flac *.ogg *.opus"),
                ("Semua file", "*.*"),
            ]
        else:
            title = "Pilih file audio"
            filetypes = [
                ("File audio", "*.m4a *.m4b *.mp3 *.wav *.aac *.flac "
                               "*.ogg *.opus *.wma *.aiff"),
                ("Rekaman M4A", "*.m4a"),
                ("Semua file", "*.*"),
            ]
        paths = filedialog.askopenfilenames(title=title, filetypes=filetypes)
        added = [p for p in paths if p not in self.files]
        self.files.extend(added)
        self._render_files()
        if added:
            self._probe_async(added)

    def pick_cover(self):
        p = filedialog.askopenfilename(
            title="Pilih gambar latar",
            filetypes=[("Gambar", "*.jpg *.jpeg *.png *.bmp *.webp"),
                       ("Semua file", "*.*")])
        if p:
            self.cover_path.set(p)

    def pick_outdir(self):
        d = filedialog.askdirectory(title="Pilih folder tujuan")
        if d:
            self.out_dir.set(d)

    def clear_files(self):
        if self._running:
            return
        self.files.clear()
        self.meta.clear()
        self._render_files()

    def _move(self, path, delta):
        """Geser file naik/turun di daftar (ubah urutan gabung)."""
        try:
            i = self.files.index(path)
        except ValueError:
            return
        j = i + delta
        if 0 <= j < len(self.files):
            self.files[i], self.files[j] = self.files[j], self.files[i]
            self._render_files()

    def _remove_file(self, path):
        if self._running:
            return
        if path in self.files:
            self.files.remove(path)
        self.meta.pop(path, None)
        self._render_files()

    def _open_output(self):
        target = self._last_out or (self.out_dir.get().strip() or None)
        if not target:
            if self.files:
                target = os.path.dirname(self.files[0])
        if target and os.path.exists(target):
            open_in_explorer(target)

    # -------------------------------------------------------- daftar file
    def _probe_async(self, paths):
        """Isi durasi/ukuran di latar belakang supaya UI tidak membeku."""
        ffmpeg = core.find_ffmpeg()
        ffprobe = core.find_ffprobe(ffmpeg)

        def work():
            for p in paths:
                try:
                    info = core.probe_media(p, ffprobe)
                    size = os.path.getsize(p)
                    self.meta[p] = {
                        "duration": info.get("duration") or 0.0,
                        "size": size,
                        "has_video": bool(info.get("has_video")),
                        "has_audio": bool(info.get("has_audio")),
                    }
                except OSError:
                    pass
            self._q.put(("meta", None, None))

        threading.Thread(target=work, daemon=True).start()

    def _render_files(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        self._update_summary()

        if not self.files:
            if self.mode.get() == MODE_EXTRACT:
                hint = ("Belum ada file.\nKlik \u201c+ Tambah File\u201d untuk "
                        "memilih video.")
            elif self.mode.get() == MODE_SPLIT:
                hint = ("Belum ada file.\nKlik \u201c+ Tambah File\u201d untuk "
                        "memilih rekaman yang mau dipotong.")
            else:
                hint = ("Belum ada file.\nKlik \u201c+ Tambah File\u201d untuk "
                        "memilih rekaman.")
            self.lbl_empty = ctk.CTkLabel(
                self.scroll, text=hint, font=ctk.CTkFont(FONT, 13),
                text_color=MUTED, justify="center", anchor="center")
            self.lbl_empty.grid(row=0, column=0, sticky="ew", pady=44)
            return

        stitch = self.mode.get() == MODE_STITCH
        last = len(self.files) - 1
        for i, p in enumerate(self.files):
            self._build_row(i, p, stitch, first=(i == 0), last=(i == last))

    def _build_row(self, i, path, stitch, first, last):
        # Tinggi tetap + propagate dimatikan: baris tetap rapi walau mode
        # berganti (dulu tinggi baris beda-beda sehingga teks terpotong).
        row = ctk.CTkFrame(self.scroll, corner_radius=8, fg_color=ROW,
                           height=58)
        row.grid(row=i, column=0, sticky="ew", pady=3, padx=1)
        row.grid_propagate(False)

        info = self.meta.get(path) or {}
        dur = info.get("duration") or 0.0
        size = info.get("size") or 0

        col = 0
        if stitch:
            num = ctk.CTkLabel(
                row, text=str(i + 1), width=22,
                font=ctk.CTkFont(FONT, 13, "bold"), text_color=ACCENT,
                anchor="center")
            num.grid(row=0, column=col, rowspan=2, padx=(10, 4), pady=6)
            col += 1

            up = ctk.CTkButton(
                row, text="▲", width=24, height=24, fg_color=BTN_NEUTRAL,
                hover_color=BTN_NEUTRAL_HOVER, font=ctk.CTkFont(FONT, 9),
                state="disabled" if first else "normal",
                command=lambda p=path: self._move(p, -1))
            up.grid(row=0, column=col, rowspan=2, padx=(0, 2), pady=6)
            col += 1

            down = ctk.CTkButton(
                row, text="▼", width=24, height=24, fg_color=BTN_NEUTRAL,
                hover_color=BTN_NEUTRAL_HOVER, font=ctk.CTkFont(FONT, 9),
                state="disabled" if last else "normal",
                command=lambda p=path: self._move(p, 1))
            down.grid(row=0, column=col, rowspan=2, padx=(0, 8), pady=6)
            col += 1

        name = os.path.basename(path)
        name_lbl = ctk.CTkLabel(
            row, text=_elide(name, 44), font=ctk.CTkFont(FONT, 13, "bold"),
            anchor="w", justify="left")
        name_lbl.grid(row=0, column=col, sticky="ew", padx=(2, 8),
                      pady=(9, 0))

        bits = []
        if dur:
            bits.append(core.human_duration(dur))
        if size:
            bits.append("{:.1f} MB".format(size / (1024 * 1024)))
        if info.get("has_video"):
            bits.append("video")
        bits.append(os.path.dirname(path))
        sub_lbl = ctk.CTkLabel(
            row, text=_elide("  ·  ".join(bits), 86),
            font=ctk.CTkFont(FONT, 11), text_color=MUTED,
            anchor="w", justify="left")
        sub_lbl.grid(row=1, column=col, sticky="ew", padx=(2, 8),
                     pady=(0, 9))

        row.grid_columnconfigure(col, weight=1)

        remove = ctk.CTkButton(
            row, text="✕", width=28, height=28, fg_color="transparent",
            hover_color=BTN_NEUTRAL, text_color=DANGER,
            font=ctk.CTkFont(FONT, 12),
            command=lambda p=path: self._remove_file(p))
        remove.grid(row=0, column=col + 1, rowspan=2, padx=(0, 8), pady=6)

    def _update_summary(self):
        if not self.files:
            self.lbl_summary.configure(text="")
            return
        total_dur = sum((self.meta.get(p) or {}).get("duration") or 0.0
                        for p in self.files)
        total_size = sum((self.meta.get(p) or {}).get("size") or 0
                         for p in self.files)
        parts = ["{} file".format(len(self.files))]
        if total_dur:
            parts.append("total " + core.human_duration(total_dur))
        if total_size:
            parts.append("{:.1f} MB".format(total_size / (1024 * 1024)))
        self.lbl_summary.configure(text="  ·  ".join(parts))

    def _split_params(self):
        """Baca opsi potong. Return (kwargs, pesan_error)."""
        raw = self.split_value.get().strip()
        mode = self.split_mode.get()

        if mode == SPLIT_PARTS:
            try:
                parts = int(raw)
            except (TypeError, ValueError):
                return (None, "Jumlah bagian harus angka (contoh: 3).")
            if parts < 1:
                return (None, "Jumlah bagian minimal 1.")
            return ({"parts": parts}, None)

        if mode == SPLIT_SIZE:
            try:
                max_mb = float(raw.replace(",", "."))
            except (TypeError, ValueError):
                return (None, "Batas ukuran harus angka dalam MB (contoh: 70).")
            if max_mb <= 0:
                return (None, "Batas ukuran harus lebih dari 0 MB.")
            return ({"max_mb": max_mb}, None)

        every = core.parse_time_spec(raw)
        if every is None:
            return (None, "Durasi potong tidak valid. Contoh: 10m, 90s, 1:30.")
        return ({"every": every}, None)

    def _update_split_preview(self):
        if not hasattr(self, "lbl_split_preview"):
            return
        if self.mode.get() != MODE_SPLIT:
            return
        if not self.files:
            self.lbl_split_preview.configure(
                text="Tambahkan file untuk melihat hasil pembagiannya.",
                text_color=MUTED)
            return

        kwargs, err = self._split_params()
        if err:
            self.lbl_split_preview.configure(text=err, text_color=WARN)
            return

        durs = [(self.meta.get(p) or {}).get("duration") or 0.0
                for p in self.files]
        sizes = [(self.meta.get(p) or {}).get("size") or 0
                 for p in self.files]
        if not any(durs):
            self.lbl_split_preview.configure(
                text="Durasi belum terbaca — coba lagi sebentar.",
                text_color=MUTED)
            return

        if "max_mb" in kwargs:
            info = core.summarize_split(durs, sizes=sizes, **kwargs)
        else:
            info = core.summarize_split(durs, **kwargs)

        if not info["ok"]:
            self.lbl_split_preview.configure(
                text="Pembagian tidak valid untuk file sependek ini.",
                text_color=WARN)
            return

        if len(self.files) == 1:
            shown = [core.human_duration(x) for x in info["first"][:6]]
            extra = "" if len(info["first"]) <= 6 else "  …"
            text = "Akan jadi {} bagian: {}{}".format(
                info["total"], " · ".join(shown), extra)
            if "max_mb" in kwargs:
                text += "  (tiap bagian ≤ {:g} MB)".format(kwargs["max_mb"])
            if info["total"] <= 1:
                # Jangan biarkan user mengira sudah terpotong padahal tidak.
                if "max_mb" in kwargs:
                    text = ("File ini sudah di bawah {:g} MB, jadi tidak perlu "
                            "dipotong.").format(kwargs["max_mb"])
                else:
                    text = ("File ini lebih pendek dari batas potong, jadi "
                            "hasilnya tetap 1 file. Kecilkan durasinya kalau "
                            "memang mau dipotong.")
                self.lbl_split_preview.configure(text=text, text_color=WARN)
                return
            self.lbl_split_preview.configure(text=text, text_color=MUTED)
        else:
            extra = ""
            if "max_mb" in kwargs:
                extra = "  (tiap bagian ≤ {:g} MB)".format(kwargs["max_mb"])
            self.lbl_split_preview.configure(
                text="{} file → total {} bagian{}".format(
                    len(self.files), info["total"], extra),
                text_color=MUTED)

    # ---------------------------------------------------------------- log
    def _log(self, msg, color="default"):
        self.txt.configure(state="normal")
        self.txt.insert("end", msg + "\n", color)
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _check_ffmpeg(self):
        ffmpeg = core.find_ffmpeg()
        if ffmpeg:
            # Tampilkan mode portable supaya user tahu aplikasi tidak
            # menulis apa pun ke sistem (tidak ada instalasi/registry).
            label = "ffmpeg siap · portable" if core.is_portable() else "ffmpeg siap"
            self.lbl_status.configure(text=label, text_color=ACCENT)
        else:
            self.lbl_status.configure(text="ffmpeg tidak ditemukan",
                                      text_color=DANGER)
            self._log("⚠ ffmpeg tidak ditemukan.", "err")
            self._log("Unduh: " + core.FFMPEG_DOWNLOAD, "default")
            self._log("Taruh ffmpeg.exe di folder 'bin' sebelah aplikasi, "
                      "atau tambahkan ke PATH.", "default")

    # -------------------------------------------------------------- proses
    def start(self):
        if self._running:
            return
        if not self.files:
            self._log("Belum ada file. Klik \u201c+ Tambah File\u201d dulu.",
                      "err")
            return
        ffmpeg = core.find_ffmpeg()
        if not ffmpeg:
            self._log("ffmpeg tidak ditemukan — lihat README.md.", "err")
            return

        mode = self.mode.get()

        if mode == MODE_STITCH and len(self.files) < 2:
            self._log("Gabung butuh minimal 2 file. Tambah file lagi, "
                      "atau pakai mode Konversi.", "err")
            return

        split_kwargs = None
        if mode == MODE_SPLIT:
            split_kwargs, err = self._split_params()
            if err:
                self._log(err, "err")
                return

        if self.out_choice.get() == "custom":
            out_dir = self.out_dir.get().strip()
            if not out_dir:
                self._log("Pilih folder tujuan dulu.", "err")
                return
            # Folder tujuan dibuat kalau belum ada (dulu ffmpeg langsung gagal
            # dengan 'No such file or directory').
            err = core.ensure_dir(out_dir)
            if err:
                self._log(err, "err")
                return
        else:
            out_dir = None

        cover = self.cover_path.get().strip() or None
        if cover and not os.path.isfile(cover):
            self._log("File gambar latar tidak ditemukan: " + cover, "err")
            return

        # Snapshot: user tidak bisa mengubah daftar selama proses berjalan,
        # tapi snapshot tetap membuat worker kebal terhadap perubahan.
        files = list(self.files)

        self._running = True
        self._cancel.clear()
        self._job_mode = mode
        self._job_total = 1 if mode in (MODE_STITCH, MODE_SPLIT) else len(files)
        self._last_out = out_dir

        self.btn_go.configure(state="disabled", text="Memproses...",
                              fg_color="#238636", text_color="#ffffff")
        self.btn_cancel.configure(state="normal")
        self.seg.configure(state="disabled")
        self.btn_add.configure(state="disabled")
        self.btn_clear.configure(state="disabled")
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")
        self.progress.set(0)
        self._stage_text = "Menyiapkan..."
        self.lbl_progress.configure(text=self._stage_text, text_color=MUTED)

        res = core.RES_CHOICES.get(self.res_label.get(), core.DEFAULT_RES)
        fmt = self._active_format()

        if mode == MODE_STITCH:
            target, args = self._worker_stitch, (
                files, ffmpeg, out_dir, self.stitch_name.get().strip(),
                bool(self.stitch_mp4.get()), res, cover)
        elif mode == MODE_EXTRACT:
            target, args = self._worker_extract, (
                files, ffmpeg, out_dir, fmt, res, cover)
        elif mode == MODE_SPLIT:
            vmode = (core.VIDEO_COPY if self.video_mode.get() == VLABEL_FAST
                     else core.VIDEO_REENCODE)
            target, args = self._worker_split, (
                files, ffmpeg, out_dir, split_kwargs, fmt, res, cover, vmode)
        else:
            target, args = self._worker_convert, (
                files, ffmpeg, out_dir, res, cover)

        threading.Thread(target=self._guarded, args=(target, args),
                         daemon=True).start()

    def _guarded(self, target, args):
        """Bungkus worker: exception apa pun dilaporkan, UI tidak nyangkut."""
        try:
            target(*args)
        except Exception as e:                      # noqa: BLE001
            write_crash_log(*sys.exc_info())
            self._q.put(("err", "Kesalahan tak terduga: {!r}\n".format(e),
                         self._job_total))
            self._q.put(("done", 0, self._job_total))

    def _worker_convert(self, files, ffmpeg, out_dir, res, cover):
        total = len(files)
        ok_count = 0
        cancelled = False

        for i, src in enumerate(files, 1):
            if self._cancel.is_set():
                cancelled = True
                break

            name = os.path.basename(src)
            self._q.put(("stage", "Mengonversi {}/{}: {}".format(
                i, total, name), i))

            def _prog(ratio, i=i, total=total):
                overall = (i - 1 + ratio) / total
                self._q.put(("progress", overall, i))

            res_one = core.convert_one(
                src, ffmpeg, res=res, out_dir=out_dir, cover=cover,
                progress_cb=_prog, cancel=self._cancel)

            if res_one.ok:
                ok_count += 1
                self._q.put(("ok", "[✓] {} → {}\n      ({}, audio {})".format(
                    name, os.path.basename(res_one.dst or ""),
                    res_one.info, res_one.note), i))
            elif "dibatalkan" in (res_one.info or "").lower():
                cancelled = True
                break
            else:
                self._q.put(("err", "[✗] {} GAGAL — {}".format(
                    name, res_one.info), i))

        self._q.put(("done", ok_count, total, cancelled))

    def _worker_stitch(self, files, ffmpeg, out_dir, name, make_video, res,
                       cover):
        total = len(files)
        self._q.put(("stage", "Menggabung {} file...".format(total), 1))

        def _prog(ratio):
            self._q.put(("progress", ratio, 1))

        res_one = core.stitch_audio(
            files, ffmpeg, out_dir=out_dir, name=name or None,
            make_video=make_video, res=res, cover=cover,
            progress_cb=_prog, cancel=self._cancel)

        cancelled = "dibatalkan" in (res_one.info or "").lower()
        if res_one.ok:
            self._q.put(("ok", "[✓] {} file digabung → {}\n      ({}, audio {})"
                         .format(total, os.path.basename(res_one.dst or ""),
                                 res_one.info, res_one.note), 1))
        elif not cancelled:
            self._q.put(("err", "[✗] Gagal gabung — {}".format(res_one.info), 1))

        self._q.put(("done", 1 if res_one.ok else 0, 1, cancelled))

    def _worker_extract(self, files, ffmpeg, out_dir, out_format, res, cover):
        total = len(files)
        ok_count = 0
        cancelled = False

        for i, src in enumerate(files, 1):
            if self._cancel.is_set():
                cancelled = True
                break

            name = os.path.basename(src)
            self._q.put(("stage", "Mengekstrak {}/{}: {}".format(
                i, total, name), i))

            def _prog(ratio, i=i, total=total):
                self._q.put(("progress", (i - 1 + ratio) / total, i))

            res_one = core.extract_audio(
                src, ffmpeg, out_format=out_format, out_dir=out_dir,
                res=res, cover=cover, progress_cb=_prog, cancel=self._cancel)

            if res_one.ok:
                ok_count += 1
                self._q.put(("ok", "[✓] {} → {}\n      ({}, audio {})".format(
                    name, os.path.basename(res_one.dst or ""),
                    res_one.info, res_one.note), i))
            elif "dibatalkan" in (res_one.info or "").lower():
                cancelled = True
                break
            else:
                self._q.put(("err", "[✗] {} GAGAL — {}".format(
                    name, res_one.info), i))

        self._q.put(("done", ok_count, total, cancelled))

    def _worker_split(self, files, ffmpeg, out_dir, split_kwargs, out_format,
                      res, cover, video_mode=core.VIDEO_REENCODE):
        total = len(files)
        ok_count = 0
        parts_total = 0
        cancelled = False

        for i, src in enumerate(files, 1):
            if self._cancel.is_set():
                cancelled = True
                break

            name = os.path.basename(src)
            self._q.put(("stage", "Memotong {}/{}: {}".format(
                i, total, name), i))

            def _prog(ratio, i=i, total=total):
                self._q.put(("progress", (i - 1 + ratio) / total, i))

            multi = core.split_media(
                src, ffmpeg, out_dir=out_dir, out_format=out_format,
                video_mode=video_mode, res=res, cover=cover,
                progress_cb=_prog, cancel=self._cancel,
                **(split_kwargs or {}))

            if multi.ok:
                ok_count += 1
                parts_total += len(multi.outputs)
                self._q.put(("ok", "[✓] {} → {} bagian\n      ({}{})"
                             .format(name, len(multi.outputs), multi.info,
                                     ", " + multi.note if multi.note else ""), i))
            elif "dibatalkan" in (multi.info or "").lower():
                cancelled = True
                break
            else:
                self._q.put(("err", "[✗] {} GAGAL — {}".format(
                    name, multi.info), i))

        self._q.put(("done", ok_count, total, cancelled, parts_total))

    def cancel(self):
        if self._running:
            self._cancel.set()
            self.btn_cancel.configure(state="disabled", text="Membatalkan...")
            self.lbl_progress.configure(text="Membatalkan...")

    def _poll(self):
        if self._closing:
            return
        try:
            while True:
                item = self._q.get_nowait()
                kind = item[0]

                if kind == "progress":
                    value = item[1]
                    self.progress.set(value)
                    # Tampilkan persentase supaya jelas prosesnya hidup,
                    # terutama untuk rekaman pendek yang selesai cepat.
                    self.lbl_progress.configure(
                        text="{}  ·  {:.0f}%".format(self._stage_text,
                                                     value * 100),
                        text_color=MUTED)
                    continue

                if kind == "stage":
                    self._stage_text = item[1]
                    self.lbl_progress.configure(text=self._stage_text,
                                                text_color=MUTED)
                    continue

                if kind == "meta":
                    if self.mode.get() == MODE_SPLIT:
                        # Jenis file (video/audio) baru diketahui setelah
                        # probe selesai -> sesuaikan opsi & format hasil.
                        self._refresh_options()
                    else:
                        self._render_files()
                    self._update_split_preview()
                    continue

                if kind == "ok":
                    self._log(item[1], "ok")
                    continue

                if kind == "err":
                    self._log(item[1], "err")
                    continue

                if kind == "done":
                    self._finish(*item[1:])
                    continue
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _finish(self, ok_count, total, cancelled=False, parts_total=0):
        self.progress.set(1.0 if not cancelled else self.progress.get())
        self._running = False
        self.btn_go.configure(
            state="normal",
            text=ACTION_LABEL.get(self._job_mode, "Convert"),
            fg_color=ACCENT, text_color="#ffffff")
        self.btn_cancel.configure(state="disabled", text="Batal")
        self.seg.configure(state="normal")
        self.btn_add.configure(state="normal")
        self.btn_clear.configure(state="normal")

        if cancelled:
            self.lbl_progress.configure(text="Dibatalkan.", text_color=WARN)
            self._log("Dibatalkan oleh pengguna.", "warn")
            return

        if ok_count:
            self.btn_open_out.configure(state="normal")
            if self._job_mode == MODE_SPLIT:
                self.lbl_progress.configure(
                    text="Selesai — {} bagian siap.".format(parts_total),
                    text_color=ACCENT)
            elif self._job_mode == MODE_STITCH:
                self.lbl_progress.configure(text="Selesai — hasil siap.",
                                            text_color=ACCENT)
            elif self._job_mode == MODE_EXTRACT:
                self.lbl_progress.configure(
                    text="Selesai — {} file diekstrak.".format(ok_count),
                    text_color=ACCENT)
            else:
                self.lbl_progress.configure(
                    text="Selesai — {} file berhasil.".format(ok_count),
                    text_color=ACCENT)
        else:
            self.lbl_progress.configure(text="Gagal.", text_color=DANGER)

        if self._job_mode == MODE_STITCH:
            self._log("Selesai: gabungan {}.".format(
                "berhasil" if ok_count else "GAGAL"),
                "ok" if ok_count else "err")
        elif self._job_mode == MODE_SPLIT:
            self._log("Selesai: {} bagian dari {} file.".format(
                parts_total, ok_count), "ok" if ok_count else "err")
        else:
            self._log("Selesai: {} dari {} file berhasil.".format(
                ok_count, total), "ok" if ok_count else "err")

    def _on_close(self):
        if self._running:
            if not messagebox.askyesno(
                    "Masih memproses",
                    "Proses masih berjalan. Batalkan dan keluar?"):
                return
            self._cancel.set()
        self._save_prefs()
        self._closing = True
        self.destroy()


def main():
    install_crash_handlers()
    try:
        app = M4a2YtApp()
        app.mainloop()
        return 0
    except Exception:                              # noqa: BLE001
        path = write_crash_log(*sys.exc_info())
        try:
            messagebox.showerror(
                "m4a2yt",
                "Aplikasi gagal dijalankan.\n\nDetail error disimpan di:\n{}"
                .format(path or "(log tidak bisa ditulis)"))
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
