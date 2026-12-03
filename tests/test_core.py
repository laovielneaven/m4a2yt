#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test core.py â€” jalan tanpa pytest (cukup `python tests/test_core.py`).

Butuh ffmpeg + ffprobe di PATH (atau di folder bin/). Semua file uji dibuat
sendiri lewat ffmpeg di folder sementara, jadi test tidak butuh file contoh.

Fokus test:
  - parse_res / split_res (pad butuh 'w:h', libx264 butuh dimensi genap)
  - unique_path (tidak menimpa file lama)
  - collect_audio + human_duration
  - konversi: out_dir yang belum ada otomatis dibuat  (bug: dulu gagal)
  - konversi: audio AAC di-copy (kualitas asli), non-AAC di-re-encode
  - konversi: cover dipakai sebagai latar (bug lama: pad=WxH invalid)
  - progres: callback bergerak bertahap, bukan 0 lalu langsung 100
            (bug: ffmpeg selesai sebelum statistik pertama keluar)
  - cancel: proses berhenti dan file setengah jadi dihapus
  - gabung: jalur copy (parameter sama) & jalur re-encode (beda parameter)
  - gabung: hasil tidak menimpa file yang sudah ada
  - ffprobe JSON: durasi & codec terbaca
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import core  # noqa: E402

FFMPEG = core.find_ffmpeg()
FFPROBE = core.find_ffprobe(FFMPEG)


def _skip_without_ffmpeg():
    if not FFMPEG:
        raise unittest.SkipTest("ffmpeg tidak ditemukan di PATH")


def make_audio(path, seconds=2, freq=440, codec="aac", rate=44100, channels=2):
    """Buat file audio uji memakai ffmpeg (sine wave)."""
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
           "-i", "sine=frequency={}:duration={}".format(freq, seconds),
           "-ar", str(rate), "-ac", str(channels)]
    if codec == "aac":
        cmd += ["-c:a", "aac", "-b:a", "128k"]
    else:
        cmd += ["-c:a", codec]
    cmd += [path]
    subprocess.run(cmd, check=True, **_no_window())
    return path


def make_image(path, w=640, h=480, color="navy"):
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
         "-i", "color=c={}:s={}x{}:d=1".format(color, w, h),
         "-frames:v", "1", path],
        check=True, **_no_window())
    return path


def _no_window():
    return core._no_window_kwargs()


_TMP_COUNTER = [0]


def make_tempdir():
    """
    Folder sementara untuk test.

    Sengaja TIDAK memakai tempfile.mkdtemp: mkdtemp membuat folder dengan
    mode 0700 yang di Windows kadang mewarisi ACL terbatas, sehingga tulisan
    di dalamnya ditolak (errno 13). Folder dibuat biasa lewat os.makedirs.

    Lokasi bisa diatur lewat env M4A2YT_TEST_TMP (default: .testtmp di repo).
    """
    base = os.environ.get("M4A2YT_TEST_TMP") or os.path.join(ROOT, ".testtmp")
    os.makedirs(base, exist_ok=True)
    _TMP_COUNTER[0] += 1
    path = os.path.join(base, "run{}-{}".format(os.getpid(), _TMP_COUNTER[0]))
    os.makedirs(path, exist_ok=True)
    return path


def probe(path):
    return core.probe_media(path, FFPROBE)


# --------------------------------------------------------------- utilitas

class TestPureFunctions(unittest.TestCase):
    def test_parse_res_valid(self):
        self.assertEqual(core.parse_res("426x240"), (426, 240))
        self.assertEqual(core.parse_res("640X360"), (640, 360))
        self.assertEqual(core.parse_res("1280*720"), (1280, 720))

    def test_parse_res_rounds_to_even(self):
        # libx264 menolak dimensi ganjil -> harus dibulatkan ke bawah.
        self.assertEqual(core.parse_res("641x361"), (640, 360))

    def test_parse_res_invalid(self):
        for bad in ("", "abc", "640", "x240", "0x0", "1x1"):
            self.assertEqual(core.parse_res(bad), (None, None), bad)

    def test_split_res_falls_back_to_default(self):
        w, h = core.split_res("garbage")
        self.assertEqual((w, h), tuple(core.DEFAULT_RES.split("x")))

    def test_human_duration(self):
        self.assertEqual(core.human_duration(0), "0:00")
        self.assertEqual(core.human_duration(9), "0:09")
        self.assertEqual(core.human_duration(73.4), "1:13")
        self.assertEqual(core.human_duration(3725), "1:02:05")
        self.assertEqual(core.human_duration(None), "0:00")

    def test_is_audio_file(self):
        self.assertTrue(core.is_audio_file("rekaman.M4A"))
        self.assertTrue(core.is_audio_file("lagu.mp3"))
        self.assertFalse(core.is_audio_file("video.mp4"))
        self.assertFalse(core.is_audio_file("tanpa_ekstensi"))


class TestUniquePath(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_returns_same_when_free(self):
        p = os.path.join(self.tmp, "hasil.mp4")
        self.assertEqual(core.unique_path(p), p)

    def test_adds_counter_without_overwriting(self):
        p = os.path.join(self.tmp, "hasil.mp4")
        open(p, "w").close()
        second = core.unique_path(p)
        self.assertEqual(os.path.basename(second), "hasil (2).mp4")
        open(second, "w").close()
        third = core.unique_path(p)
        self.assertEqual(os.path.basename(third), "hasil (3).mp4")


class TestEnsureDir(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_creates_nested_dir(self):
        target = os.path.join(self.tmp, "a", "b", "c")
        self.assertIsNone(core.ensure_dir(target))
        self.assertTrue(os.path.isdir(target))

    def test_existing_dir_is_fine(self):
        self.assertIsNone(core.ensure_dir(self.tmp))


class TestCheckWritable(unittest.TestCase):
    """Pra-cek folder tujuan supaya error tidak muncul setelah proses lama."""

    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_writable_folder_ok(self):
        self.assertIsNone(core.check_writable(self.tmp))

    def test_creates_missing_folder(self):
        target = os.path.join(self.tmp, "baru", "sekali")
        self.assertIsNone(core.check_writable(target))
        self.assertTrue(os.path.isdir(target))

    def test_no_leftover_probe_file(self):
        core.check_writable(self.tmp)
        leftovers = [f for f in os.listdir(self.tmp) if "cek-tulis" in f]
        self.assertEqual(leftovers, [], "file uji tulis harus dibersihkan")

    def test_returns_message_for_impossible_path(self):
        # Path yang mustahil dibuat (di dalam sebuah FILE).
        blocker = os.path.join(self.tmp, "blocker")
        open(blocker, "w").close()
        msg = core.check_writable(os.path.join(blocker, "sub"))
        self.assertIsNotNone(msg)
        self.assertIn("folder tujuan", msg.lower())


class TestFitOutputPath(unittest.TestCase):
    """
    Windows membatasi path 260 karakter (default LongPathsEnabled=0).
    Kalau kelewat, ffmpeg melaporkan 'Permission denied' yang menyesatkan.
    fit_output_path memendekkan nama supaya selalu muat.
    """

    LONG = ("20261202 FGD Kajian Institutional and Asset Management Strategy "
            "MRT Jakarta East-West Line (Phase 1 Stage 1)")

    def test_short_name_unchanged(self):
        out = r"C:\Users\user\Documents"
        path = core.fit_output_path(out, "rapat", " - bagian 01", ".mp4")
        self.assertEqual(os.path.basename(path), "rapat - bagian 01.mp4")

    def test_long_path_is_shortened(self):
        out = r"C:\Users\user\OneDrive\Documents\Proyek MRT\20261202 FGD"
        path = core.fit_output_path(out, self.LONG, " - bagian 01", ".mp4")
        self.assertLessEqual(len(path), core.MAX_SAFE_PATH,
                             "path masih terlalu panjang: %d" % len(path))
        self.assertTrue(path.endswith(".mp4"), "ekstensi harus dipertahankan")
        self.assertIn("bagian 01", path, "penanda bagian harus dipertahankan")

    def test_never_exceeds_limit(self):
        for depth in range(0, 8):
            out = r"C:\Users\user\Documents" + (r"\sub" * depth)
            path = core.fit_output_path(out, self.LONG, " - bagian 07", ".mp4")
            self.assertLessEqual(len(path), core.MAX_SAFE_PATH,
                                 "depth=%d -> %d" % (depth, len(path)))

    def test_keeps_beginning_of_name(self):
        out = r"C:\Users\user\Documents" + (r"\sub" * 6)
        path = core.fit_output_path(out, self.LONG, " - bagian 01", ".mp4")
        # Awal nama (tanggal) harus tetap terbaca supaya file masih dikenali.
        self.assertTrue(os.path.basename(path).startswith("20261202"),
                        os.path.basename(path))

    def test_does_not_cut_mid_word_when_possible(self):
        out = r"C:\Users\user\Documents" + (r"\sub" * 4)
        name = core.fit_output_path(out, self.LONG, " - bagian 01", ".mp4")
        base = os.path.basename(name)
        self.assertFalse(base.rstrip().endswith("-"),
                         "nama tidak boleh berakhir dengan tanda hubung: " + base)

    def test_empty_stem_gets_fallback(self):
        path = core.fit_output_path(r"C:\x", "", " - bagian 01", ".mp4")
        self.assertTrue(os.path.basename(path).startswith("hasil"))

    def test_extension_preserved_for_mkv(self):
        out = r"C:\Users\user\Documents" + (r"\sub" * 6)
        path = core.fit_output_path(out, self.LONG, "", ".mkv")
        self.assertTrue(path.endswith(".mkv"))
        self.assertLessEqual(len(path), core.MAX_SAFE_PATH)

    def test_relative_out_dir_measured_absolutely(self):
        """
        Regresi: out_dir relatif ('..\\hasil') dulu diukur dengan panjang
        relatif sehingga path hasil tetap kelewat batas.
        """
        abs_dir = os.path.abspath(os.path.join(ROOT, "x" * 120))
        path = core.fit_output_path(abs_dir, self.LONG, " - bagian 01", ".mp4")
        self.assertLessEqual(len(os.path.abspath(path)), core.MAX_SAFE_PATH)

    def test_unique_suffix_still_fits(self):
        tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "sub" * 20)
        os.makedirs(out, exist_ok=True)
        base = core.fit_output_path(out, self.LONG, " - bagian 01", ".mp4")
        # Simulasi nama sudah dipakai -> unique_path menambah " (2)".
        open(base, "w").close()
        bumped = core.unique_path(base)
        self.assertLessEqual(len(bumped), core.MAX_SAFE_PATH + 8)


class TestPathWarning(unittest.TestCase):
    def test_no_warning_for_short_path(self):
        self.assertEqual(core.path_warning(r"C:\x", "rapat"), "")

    def test_warning_when_name_shortened(self):
        out = r"C:\Users\user\Documents" + (r"\sub" * 5)
        msg = core.path_warning(out, "N" * 200, " - bagian 01", ".mp4")
        self.assertIn("dipendekkan", msg)

    def test_warning_when_folder_too_deep(self):
        out = r"C:\Users\user\Documents" + (r"\sub" * 60)
        msg = core.path_warning(out, "rapat", " - bagian 01", ".mp4")
        self.assertIn("terlalu dalam", msg)


class TestCollectAudio(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_folder_sorted_and_filtered(self):
        for name in ("b.m4a", "a.m4a", "catatan.txt", "c.MP3"):
            open(os.path.join(self.tmp, name), "w").close()
        files, skipped = core.collect_audio([self.tmp])
        self.assertEqual([os.path.basename(f) for f in files],
                         ["a.m4a", "b.m4a", "c.MP3"])
        self.assertEqual(skipped, [])

    def test_unknown_input_is_skipped(self):
        bogus = os.path.join(self.tmp, "tidak-ada.m4a")
        files, skipped = core.collect_audio([bogus])
        self.assertEqual(files, [])
        self.assertEqual(skipped, [bogus])


# -------------------------------------------------------------- konversi

class TestProbe(unittest.TestCase):
    def setUp(self):
        _skip_without_ffmpeg()
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_probe_reads_duration_and_codec(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=3)
        info = probe(src)
        self.assertTrue(info["has_audio"])
        self.assertFalse(info["has_video"])
        self.assertEqual(info["codec"], "aac")
        self.assertEqual(info["sample_rate"], "44100")
        self.assertEqual(info["channels"], "2")
        self.assertAlmostEqual(info["duration"], 3.0, places=1)

    def test_probe_missing_file_is_empty(self):
        self.assertEqual(probe(os.path.join(self.tmp, "nope.m4a")), {})

    def test_ffmpeg_version(self):
        self.assertIn("ffmpeg version", core.ffmpeg_version(FFMPEG))


class TestConvert(unittest.TestCase):
    def setUp(self):
        _skip_without_ffmpeg()
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_creates_mp4_with_video_and_audio(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"))
        out = os.path.join(self.tmp, "out")
        res = core.convert_one(src, FFMPEG, out_dir=out)
        self.assertTrue(res.ok, res.info)
        self.assertTrue(os.path.isfile(res.dst))
        info = probe(res.dst)
        self.assertTrue(info["has_video"])
        self.assertTrue(info["has_audio"])
        self.assertEqual(info["codec"], "aac")

    def test_output_dir_is_created_automatically(self):
        """Regresi: dulu ffmpeg gagal 'No such file or directory'."""
        src = make_audio(os.path.join(self.tmp, "a.m4a"))
        out = os.path.join(self.tmp, "belum", "ada", "sama-sekali")
        res = core.convert_one(src, FFMPEG, out_dir=out)
        self.assertTrue(res.ok, res.info)
        self.assertTrue(os.path.isdir(out))

    def test_aac_audio_is_copied_not_reencoded(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"))
        res = core.convert_one(src, FFMPEG, out_dir=self.tmp)
        self.assertTrue(res.ok, res.info)
        self.assertIn("copy", res.note)

    def test_non_aac_audio_is_reencoded(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"), codec="alac")
        res = core.convert_one(src, FFMPEG, out_dir=self.tmp)
        self.assertTrue(res.ok, res.info)
        self.assertIn("192k", res.note)
        self.assertEqual(probe(res.dst)["codec"], "aac")

    def test_cover_is_used_as_background(self):
        """Regresi: dulu jalur --cover selalu gagal (pad=WxH tidak valid)."""
        src = make_audio(os.path.join(self.tmp, "a.m4a"))
        cover = make_image(os.path.join(self.tmp, "cover.png"))
        res = core.convert_one(src, FFMPEG, out_dir=self.tmp, cover=cover)
        self.assertTrue(res.ok, res.info)
        self.assertTrue(probe(res.dst)["has_video"])

    def test_custom_resolution_is_honoured(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"))
        res = core.convert_one(src, FFMPEG, out_dir=self.tmp, res="640x360")
        self.assertTrue(res.ok, res.info)
        info = subprocess.run(
            [FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height", "-of", "csv=p=0", res.dst],
            capture_output=True, text=True, check=True, **_no_window()).stdout
        self.assertIn("640,360", info.replace(" ", ""))

    def test_missing_input_reports_error(self):
        res = core.convert_one(os.path.join(self.tmp, "nope.m4a"), FFMPEG)
        self.assertFalse(res.ok)
        self.assertIn("bukan file", res.info)

    def test_missing_cover_reports_error(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"))
        res = core.convert_one(src, FFMPEG, out_dir=self.tmp,
                               cover=os.path.join(self.tmp, "nope.png"))
        self.assertFalse(res.ok)
        self.assertIn("cover", res.info)

    def test_overwrite_false_keeps_old_file(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"))
        first = core.convert_one(src, FFMPEG, out_dir=self.tmp)
        self.assertTrue(first.ok)
        second = core.convert_one(src, FFMPEG, out_dir=self.tmp,
                                  overwrite=False)
        self.assertTrue(second.ok)
        self.assertNotEqual(first.dst, second.dst)


class TestProgress(unittest.TestCase):
    """Regresi: progres dulu melompat 0% -> 100% tanpa bergerak."""

    def setUp(self):
        _skip_without_ffmpeg()
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_progress_moves_in_steps(self):
        # Rekaman panjang supaya encoding tidak selesai dalam satu tick.
        src = make_audio(os.path.join(self.tmp, "long.m4a"), seconds=240)
        seen = []
        res = core.convert_one(src, FFMPEG, out_dir=self.tmp,
                               progress_cb=seen.append)
        self.assertTrue(res.ok, res.info)
        self.assertGreaterEqual(len(seen), 3,
                                "progres harus dilaporkan bertahap: %r" % (seen,))
        self.assertEqual(seen[0], 0.0)
        self.assertAlmostEqual(seen[-1], 1.0, places=3)
        # Harus monoton naik (tidak ada lompatan balik / nilai berulang liar).
        self.assertEqual(seen, sorted(seen))
        # Ada minimal satu nilai di antaranya, bukan langsung 0 -> 1.
        middle = [v for v in seen if 0.0 < v < 1.0]
        self.assertTrue(middle, "tidak ada progres antara: %r" % (seen,))

    def test_progress_never_regresses_on_stitch(self):
        a = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=180)
        b = make_audio(os.path.join(self.tmp, "b.m4a"), seconds=180, freq=660)
        seen = []
        res = core.stitch_audio([a, b], FFMPEG, out_dir=self.tmp,
                                make_video=True, progress_cb=seen.append)
        self.assertTrue(res.ok, res.info)
        self.assertEqual(seen, sorted(seen))
        self.assertGreaterEqual(len(seen), 3, seen)


class TestCancel(unittest.TestCase):
    def setUp(self):
        _skip_without_ffmpeg()
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_cancel_stops_and_cleans_up(self):
        src = make_audio(os.path.join(self.tmp, "long.m4a"), seconds=600)
        event = threading.Event()

        def _prog(ratio):
            if ratio > 0.02:
                event.set()

        res = core.convert_one(src, FFMPEG, out_dir=self.tmp,
                               progress_cb=_prog, cancel=event)
        self.assertFalse(res.ok)
        self.assertIn("dibatalkan", res.info)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "long.mp4")),
                         "file setengah jadi harus dihapus")


# ----------------------------------------------------------------- gabung

class TestStitch(unittest.TestCase):
    def setUp(self):
        _skip_without_ffmpeg()
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.a = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=2)
        self.b = make_audio(os.path.join(self.tmp, "b.m4a"), seconds=2, freq=660)

    def test_same_params_use_copy(self):
        res = core.stitch_audio([self.a, self.b], FFMPEG, out_dir=self.tmp,
                                name="gabung")
        self.assertTrue(res.ok, res.info)
        self.assertIn("copy", res.note)
        self.assertAlmostEqual(probe(res.dst)["duration"], 4.0, places=1)

    def test_different_params_are_reencoded(self):
        c = make_audio(os.path.join(self.tmp, "c.m4a"), seconds=2, freq=880,
                       rate=48000, channels=1)
        res = core.stitch_audio([self.a, c], FFMPEG, out_dir=self.tmp,
                                name="campur", make_video=True)
        self.assertTrue(res.ok, res.info)
        self.assertIn("192k", res.note)
        info = probe(res.dst)
        self.assertTrue(info["has_video"])
        self.assertAlmostEqual(info["duration"], 4.0, places=1)

    def test_make_video_false_keeps_audio_only(self):
        res = core.stitch_audio([self.a, self.b], FFMPEG, out_dir=self.tmp,
                                name="audio-saja")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(os.path.splitext(res.dst)[1], ".m4a")
        self.assertFalse(probe(res.dst)["has_video"])

    def test_does_not_overwrite_existing(self):
        first = core.stitch_audio([self.a, self.b], FFMPEG, out_dir=self.tmp,
                                  name="dobel")
        second = core.stitch_audio([self.a, self.b], FFMPEG, out_dir=self.tmp,
                                   name="dobel")
        self.assertTrue(first.ok and second.ok)
        self.assertNotEqual(first.dst, second.dst)
        self.assertIn("(2)", os.path.basename(second.dst))

    def test_single_file_rejected_by_gui_only_not_core(self):
        # core sendiri mengizinkan 1 file (dipakai ulang); GUI yang menolak.
        res = core.stitch_audio([self.a], FFMPEG, out_dir=self.tmp)
        self.assertTrue(res.ok, res.info)

    def test_no_valid_files(self):
        res = core.stitch_audio([os.path.join(self.tmp, "nope.m4a")], FFMPEG)
        self.assertFalse(res.ok)
        self.assertIn("tidak ada file audio", res.info)

    def test_cover_on_stitch(self):
        cover = make_image(os.path.join(self.tmp, "cover.png"))
        res = core.stitch_audio([self.a, self.b], FFMPEG, out_dir=self.tmp,
                                make_video=True, cover=cover)
        self.assertTrue(res.ok, res.info)
        self.assertTrue(probe(res.dst)["has_video"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

