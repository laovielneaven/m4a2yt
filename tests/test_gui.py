#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test integrasi GUI â€” menjalankan aplikasi sungguhan lalu memeriksa hasilnya.

Yang diuji:
  - Mode Konversi: 2 file -> 2 MP4, progres bar bergerak bertahap (bukan
    0% lalu langsung 100%), tombol pulih setelah selesai.
  - Mode Gabung Audio: 2 file -> 1 MP4 gabungan, durasi = jumlah input.
  - Tombol Batal: proses panjang berhenti, file setengah jadi dihapus,
    UI kembali normal.

Butuh customtkinter + ffmpeg. Di lingkungan tanpa tampilan (headless),
test ini di-skip otomatis alih-alih gagal.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import core  # noqa: E402
from test_core import make_audio, make_tempdir, _no_window  # noqa: E402
from test_features import make_video as _make_video  # noqa: E402

FFMPEG = core.find_ffmpeg()
FFPROBE = core.find_ffprobe(FFMPEG)


def _import_gui():
    try:
        import m4a2yt_gui as gui
        return gui
    except Exception as e:                        # noqa: BLE001
        raise unittest.SkipTest("GUI tidak tersedia: {!r}".format(e))


def _make_app(gui):
    try:
        return gui.M4a2YtApp()
    except Exception as e:                        # noqa: BLE001
        raise unittest.SkipTest("tidak ada tampilan: {!r}".format(e))


def _pump(app, seconds, sampler=None, interval=0.05):
    """Jalankan event loop selama `seconds` sambil memanggil sampler."""
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        if sampler:
            sampler()
        time.sleep(interval)


def _wait_done(app, timeout=180, sampler=None):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if sampler:
            sampler()
        if not app._running:
            app.update()
            return True
        time.sleep(0.05)
    return False


def _probe(path):
    return core.probe_media(path, FFPROBE)


def _probe_duration(path):
    return _probe(path).get("duration")


class TestGuiConvert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not FFMPEG:
            raise unittest.SkipTest("ffmpeg tidak ditemukan")
        cls.gui = _import_gui()

    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.out = os.path.join(self.tmp, "hasil")
        self.a = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=120)
        self.b = make_audio(os.path.join(self.tmp, "b.m4a"), seconds=150, freq=660)

    def test_convert_two_files_with_moving_progress(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)

        app.files.extend([self.a, self.b])
        app._render_files()
        app.out_choice.set("custom")
        app.out_dir.set(self.out)
        app._toggle_out()

        # Rekam semua nilai progres yang dikirim worker ke UI. Ini
        # deterministik, tidak bergantung pada kecepatan encoding vs. polling.
        emitted = []
        real_put = app._q.put

        def spy_put(item, *a, **kw):
            if item and item[0] == "progress":
                emitted.append(round(item[1], 4))
            return real_put(item, *a, **kw)

        app._q.put = spy_put

        samples = []

        def sample():
            samples.append(round(app.progress.get(), 4))

        app.start()
        self.assertTrue(app._running, "proses harus mulai")
        self.assertEqual(app.btn_cancel.cget("state"), "normal",
                         "tombol Batal harus aktif saat memproses")

        self.assertTrue(_wait_done(app, sampler=sample),
                        "proses tidak selesai dalam batas waktu")

        # Hasil
        for name in ("a.mp4", "b.mp4"):
            self.assertTrue(os.path.isfile(os.path.join(self.out, name)),
                            "hasil {} tidak ada".format(name))

        # Progres: harus ada nilai di antara 0 dan 1 (dulu lompat 0 -> 1)
        self.assertTrue(emitted, "tidak ada progres yang dilaporkan")
        middle = [v for v in emitted if 0.0 < v < 1.0]
        self.assertTrue(middle,
                        "progres tidak bergerak bertahap: %r" % (emitted,))
        self.assertGreaterEqual(len(set(emitted)), 4,
                                "terlalu sedikit update progres: %r" % (emitted,))
        self.assertEqual(emitted, sorted(emitted), "progres harus monoton naik")

        # Bar benar-benar naik dan berakhir penuh.
        self.assertGreater(max(samples), 0.0, "progress bar tidak bergerak")
        self.assertAlmostEqual(app.progress.get(), 1.0, places=3)

        # UI pulih
        self.assertEqual(app.btn_go.cget("state"), "normal")
        self.assertEqual(app.btn_cancel.cget("state"), "disabled")
        self.assertIn("berhasil", app.lbl_progress.cget("text").lower())

    def test_convert_creates_missing_output_dir(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        nested = os.path.join(self.out, "belum", "ada")
        app.files.append(self.a)
        app.out_choice.set("custom")
        app.out_dir.set(nested)
        app._toggle_out()
        app.start()
        self.assertTrue(_wait_done(app, timeout=120))
        self.assertTrue(os.path.isfile(os.path.join(nested, "a.mp4")))

    def test_start_without_files_does_not_run(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        app.start()
        self.assertFalse(app._running)
        self.assertEqual(app.btn_go.cget("state"), "normal")


class TestGuiStitch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not FFMPEG:
            raise unittest.SkipTest("ffmpeg tidak ditemukan")
        cls.gui = _import_gui()

    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.a = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=120)
        self.b = make_audio(os.path.join(self.tmp, "b.m4a"), seconds=150, freq=660)

    def test_stitch_to_mp4(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)

        app.files.extend([self.a, self.b])
        app._on_mode(self.gui.MODE_STITCH)
        app.stitch_name.set("rapat")
        app.stitch_mp4.set(True)
        app.out_choice.set("custom")
        app.out_dir.set(self.tmp)
        app._toggle_out()

        app.start()
        self.assertTrue(_wait_done(app, timeout=120))

        out = os.path.join(self.tmp, "rapat.mp4")
        self.assertTrue(os.path.isfile(out), "hasil gabungan tidak ada")
        expected = _probe_duration(self.a) + _probe_duration(self.b)
        self.assertAlmostEqual(_probe_duration(out), expected, places=0)

    def test_stitch_requires_two_files(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        app.files.append(self.a)
        app._on_mode(self.gui.MODE_STITCH)
        app.start()
        self.assertFalse(app._running, "gabung 1 file harus ditolak")


class TestGuiExtract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not FFMPEG:
            raise unittest.SkipTest("ffmpeg tidak ditemukan")
        cls.gui = _import_gui()

    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.video = _make_video(os.path.join(self.tmp, "klip.mp4"), seconds=20)

    def _prepare(self, app, fmt):
        app.files.append(self.video)
        app._on_mode(self.gui.MODE_EXTRACT)
        app.fmt_extract.set(fmt)
        app._refresh_options()
        app.out_choice.set("custom")
        app.out_dir.set(self.tmp)
        app._toggle_out()

    def test_extract_to_m4a(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app, "M4A")
        self.assertEqual(app.btn_go.cget("text"), "Ekstrak Sekarang")
        app.start()
        self.assertTrue(_wait_done(app, timeout=120))

        out = os.path.join(self.tmp, "klip.m4a")
        self.assertTrue(os.path.isfile(out), "hasil ekstrak tidak ada")
        info = _probe(out)
        self.assertTrue(info["has_audio"])
        self.assertFalse(info["has_video"])

    def test_extract_to_mp4(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app, "MP4")
        # Opsi resolusi/latar harus muncul untuk hasil video.
        self.assertEqual(app.frame_extras.winfo_manager(), "grid")
        app.start()
        self.assertTrue(_wait_done(app, timeout=120))

        out = os.path.join(self.tmp, "klip.mp4")
        self.assertTrue(os.path.isfile(out))
        info = _probe(out)
        self.assertTrue(info["has_video"])
        self.assertTrue(info["has_audio"])

    def test_format_m4a_hides_video_options(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app, "M4A")
        self.assertEqual(app.frame_extras.winfo_manager(), "",
                         "opsi resolusi/latar tidak relevan untuk M4A")
        self.assertEqual(app._active_format(), "m4a")


class TestGuiSplit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not FFMPEG:
            raise unittest.SkipTest("ffmpeg tidak ditemukan")
        cls.gui = _import_gui()

    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = make_audio(os.path.join(self.tmp, "rekaman.m4a"), seconds=120)

    def _prepare(self, app, fmt="M4A"):
        app.files.append(self.src)
        app._on_mode(self.gui.MODE_SPLIT)
        app.fmt_split.set(fmt)
        app._refresh_options()
        app.out_choice.set("custom")
        app.out_dir.set(self.tmp)
        app._toggle_out()

    def test_split_by_parts(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app)
        app.split_mode.set(self.gui.SPLIT_PARTS)
        app._on_split_mode(self.gui.SPLIT_PARTS)
        app.split_value.set("3")
        app._update_split_preview()
        app.start()
        self.assertTrue(_wait_done(app, timeout=120))

        made = [f for f in os.listdir(self.tmp) if "bagian" in f]
        self.assertEqual(len(made), 3, made)

    def test_split_by_duration_to_mp4(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app, "MP4")
        app.split_mode.set(self.gui.SPLIT_EVERY)
        app._on_split_mode(self.gui.SPLIT_EVERY)
        app.split_value.set("1m")
        app._update_split_preview()
        app.start()
        self.assertTrue(_wait_done(app, timeout=180))

        made = [f for f in os.listdir(self.tmp) if "bagian" in f]
        self.assertEqual(len(made), 2, made)
        self.assertTrue(all(f.endswith(".mp4") for f in made), made)

    def test_invalid_split_value_is_rejected(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app)
        app.split_value.set("abc")
        app.start()
        self.assertFalse(app._running, "nilai potong tidak valid harus ditolak")

    def test_preview_warns_when_file_shorter_than_chunk(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app)
        # Isi metadata langsung: di test ini kita hanya menguji logika preview,
        # bukan proses probe (yang berjalan asinkron).
        app.meta[self.src] = {"duration": 120.0, "size": 1024}
        app.split_value.set("60m")     # 2 menit < 60 menit -> 1 bagian
        app._update_split_preview()
        text = app.lbl_split_preview.cget("text").lower()
        self.assertIn("tetap 1 file", text)

    def test_preview_lists_parts(self):
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self._prepare(app)
        app.meta[self.src] = {"duration": 120.0, "size": 1024}
        app.split_mode.set(self.gui.SPLIT_PARTS)
        app._on_split_mode(self.gui.SPLIT_PARTS)
        app.split_value.set("3")
        app._update_split_preview()
        text = app.lbl_split_preview.cget("text").lower()
        self.assertIn("3 bagian", text)


class TestGuiPreferences(unittest.TestCase):
    """Preferensi harus bertahan antar sesi (resolusi, format, folder, dsb)."""

    @classmethod
    def setUpClass(cls):
        cls.gui = _import_gui()

    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # Arahkan settings.json ke folder uji supaya tidak mengotori repo.
        self.path = os.path.join(self.tmp, "settings.json")
        self._orig = core.settings_path
        core.settings_path = lambda: self.path
        self.addCleanup(setattr, core, "settings_path", self._orig)

    def test_prefs_are_saved_on_close(self):
        app = _make_app(self.gui)
        app.mode.set(self.gui.MODE_SPLIT)
        app.res_label.set("360p")
        app.fmt_split.set("MP4")
        app.split_mode.set(self.gui.SPLIT_PARTS)
        app.split_value.set("4")
        app.out_choice.set("custom")
        app.out_dir.set(self.tmp)
        app._toggle_out()

        app._on_close()
        self.assertTrue(os.path.isfile(self.path), "settings.json tidak dibuat")

        data = core.load_settings()
        self.assertEqual(data["mode"], self.gui.MODE_SPLIT)
        self.assertEqual(data["res_label"], "360p")
        self.assertEqual(data["fmt_split"], "MP4")
        self.assertEqual(data["split_mode"], self.gui.SPLIT_PARTS)
        self.assertEqual(data["split_value"], "4")
        self.assertEqual(data["out_dir"], self.tmp)

    def test_prefs_are_restored_on_next_launch(self):
        core.save_settings({
            "mode": self.gui.MODE_EXTRACT,
            "res_label": "480p",
            "fmt_extract": "MP4",
            "out_choice": "custom",
            "out_dir": self.tmp,
        })
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)

        self.assertEqual(app.mode.get(), self.gui.MODE_EXTRACT)
        self.assertEqual(app.res_label.get(), "480p")
        self.assertEqual(app.fmt_extract.get(), "MP4")
        self.assertEqual(app.out_choice.get(), "custom")
        self.assertEqual(app.out_dir.get(), self.tmp)
        self.assertEqual(app.ent_out.cget("state"), "normal")

    def test_missing_output_folder_is_not_restored(self):
        gone = os.path.join(self.tmp, "sudah-dihapus")
        core.save_settings({"out_choice": "custom", "out_dir": gone})
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        # Flashdisk dicabut / folder dihapus -> jangan dipakai.
        self.assertEqual(app.out_choice.get(), "same")

    def test_corrupt_settings_do_not_crash(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{bukan json")
        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        self.assertEqual(app.mode.get(), self.gui.MODE_CONVERT)


class TestGuiCancel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not FFMPEG:
            raise unittest.SkipTest("ffmpeg tidak ditemukan")
        cls.gui = _import_gui()

    def test_cancel_stops_process_and_restores_ui(self):
        tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, tmp, True)
        # Rekaman panjang supaya ada waktu untuk membatalkan.
        long_src = make_audio(os.path.join(tmp, "panjang.m4a"), seconds=900)

        app = _make_app(self.gui)
        self.addCleanup(app.destroy)
        app.files.append(long_src)
        app.out_choice.set("custom")
        app.out_dir.set(tmp)
        app._toggle_out()

        app.start()

        # Tunggu progres mulai bergerak, lalu batalkan.
        deadline = time.time() + 30
        while time.time() < deadline and app.progress.get() <= 0.0:
            app.update()
            time.sleep(0.02)
        self.assertGreater(app.progress.get(), 0.0, "progres tidak mulai")

        app.cancel()
        self.assertTrue(_wait_done(app, timeout=60),
                        "pembatalan tidak selesai")

        self.assertEqual(app.btn_go.cget("state"), "normal")
        self.assertIn("dibatalkan", app.lbl_progress.cget("text").lower())
        self.assertFalse(os.path.exists(os.path.join(tmp, "panjang.mp4")),
                         "file setengah jadi harus dihapus")


if __name__ == "__main__":
    unittest.main(verbosity=2)

