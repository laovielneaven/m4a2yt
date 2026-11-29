#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test fitur ekstrak & potong (core.py).

Dijalankan oleh `python run_tests.py`. Semua file uji dibuat sendiri lewat
ffmpeg; butuh ffmpeg + ffprobe di PATH (atau di folder bin/).

Fokus:
  - parse_time_spec: berbagai bentuk input waktu dari user
  - plan_split: potong berkala & bagi rata, termasuk kasus tidak valid
  - extract_audio: video -> m4a (copy kalau AAC) & -> mp4 (ada video)
  - extract_audio: audio non-AAC di-re-encode, file tanpa audio ditolak
  - split_audio: jumlah bagian, total durasi, penamaan, tidak menimpa file
  - cancel saat potong
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import core  # noqa: E402
from test_core import (  # noqa: E402
    FFMPEG, FFPROBE, make_audio, make_tempdir, probe, _no_window,
)

HAVE_FFMPEG = bool(FFMPEG)


def make_video(path, seconds=6, audio_codec="aac", with_audio=True,
               size="320x240"):
    """Buat file video uji (testsrc) dengan/tanpa audio."""
    cmd = [FFMPEG, "-y", "-v", "error",
           "-f", "lavfi", "-i",
           "testsrc=size={}:rate=15:duration={}".format(size, seconds)]
    if with_audio:
        cmd += ["-f", "lavfi", "-i",
                "sine=frequency=440:duration={}".format(seconds)]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    if with_audio:
        if audio_codec == "aac":
            cmd += ["-c:a", "aac", "-b:a", "128k"]
        else:
            cmd += ["-c:a", audio_codec]
        cmd += ["-shortest"]
    cmd += [path]
    subprocess.run(cmd, check=True, **_no_window())
    return path


def need_ffmpeg(testcase):
    if not HAVE_FFMPEG:
        raise unittest.SkipTest("ffmpeg tidak ditemukan")


# ------------------------------------------------------------ parse waktu

class TestParseTimeSpec(unittest.TestCase):
    def test_plain_seconds(self):
        self.assertEqual(core.parse_time_spec("90"), 90.0)
        self.assertEqual(core.parse_time_spec("0.5"), 0.5)
        self.assertEqual(core.parse_time_spec("2,5"), 2.5)

    def test_suffix_units(self):
        self.assertEqual(core.parse_time_spec("45s"), 45.0)
        self.assertEqual(core.parse_time_spec("10m"), 600.0)
        self.assertEqual(core.parse_time_spec("1h"), 3600.0)
        self.assertEqual(core.parse_time_spec("1h30m"), 5400.0)
        self.assertEqual(core.parse_time_spec("1j"), None)   # bukan satuan kita

    def test_clock_format(self):
        self.assertEqual(core.parse_time_spec("1:30"), 90.0)
        self.assertEqual(core.parse_time_spec("01:02:03"), 3723.0)
        self.assertEqual(core.parse_time_spec("0:05"), 5.0)

    def test_whitespace_and_case(self):
        self.assertEqual(core.parse_time_spec(" 10 M "), 600.0)

    def test_invalid_inputs(self):
        for bad in (None, "", "   ", "abc", "0", "-5", "10x", "1:2:3:4",
                    ":", "1:", ":30", "m"):
            self.assertIsNone(core.parse_time_spec(bad), bad)


# -------------------------------------------------------------- plan split

class TestPlanSplit(unittest.TestCase):
    def test_every(self):
        plan = core.plan_split(65, every=30)
        self.assertEqual(len(plan), 3)
        self.assertEqual([round(s, 1) for _n, s, _l in plan], [0.0, 30.0, 60.0])
        self.assertAlmostEqual(sum(l for _n, _s, l in plan), 65.0, places=1)

    def test_every_exact_division(self):
        plan = core.plan_split(60, every=30)
        self.assertEqual([l for _n, _s, l in plan], [30.0, 30.0])

    def test_parts(self):
        plan = core.plan_split(60, parts=4)
        self.assertEqual(len(plan), 4)
        self.assertAlmostEqual(sum(l for _n, _s, l in plan), 60.0, places=1)

    def test_parts_one(self):
        self.assertEqual(len(core.plan_split(60, parts=1)), 1)

    def test_too_many_parts_is_invalid(self):
        # 60 detik dibagi 500 bagian -> tiap bagian < 0.5 detik
        self.assertEqual(core.plan_split(60, parts=500), [])

    def test_every_too_short_is_invalid(self):
        self.assertEqual(core.plan_split(60, every=0.1), [])

    def test_unknown_duration(self):
        self.assertEqual(core.plan_split(0, every=10), [])
        self.assertEqual(core.plan_split(None, every=10), [])

    def test_no_parameters(self):
        self.assertEqual(core.plan_split(60), [])

    def test_summarize_split(self):
        info = core.summarize_split([65, 130], every=60)
        self.assertTrue(info["ok"])
        self.assertEqual(info["per_file"], [2, 3])
        self.assertEqual(info["total"], 5)


# ----------------------------------------------------------------- ekstrak

class TestExtract(unittest.TestCase):
    def setUp(self):
        need_ffmpeg(self)
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_video_to_m4a_copies_aac(self):
        src = make_video(os.path.join(self.tmp, "klip.mp4"), seconds=4)
        res = core.extract_audio(src, FFMPEG, out_format="m4a",
                                 out_dir=self.tmp)
        self.assertTrue(res.ok, res.info)
        self.assertEqual(os.path.splitext(res.dst)[1], ".m4a")
        self.assertIn("copy", res.note)
        info = probe(res.dst)
        self.assertTrue(info["has_audio"])
        self.assertFalse(info["has_video"], "m4a tidak boleh punya video")
        self.assertAlmostEqual(info["duration"], 4.0, places=1)

    def test_video_to_mp4_has_video_and_audio(self):
        src = make_video(os.path.join(self.tmp, "klip.mp4"), seconds=4)
        res = core.extract_audio(src, FFMPEG, out_format="mp4",
                                 out_dir=self.tmp)
        self.assertTrue(res.ok, res.info)
        self.assertEqual(os.path.splitext(res.dst)[1], ".mp4")
        info = probe(res.dst)
        self.assertTrue(info["has_video"])
        self.assertTrue(info["has_audio"])
        self.assertAlmostEqual(info["duration"], 4.0, places=1)

    def test_non_aac_audio_is_reencoded(self):
        src = make_video(os.path.join(self.tmp, "klip.mp4"), seconds=3,
                         audio_codec="libmp3lame")
        res = core.extract_audio(src, FFMPEG, out_format="m4a",
                                 out_dir=self.tmp)
        self.assertTrue(res.ok, res.info)
        self.assertIn("192k", res.note)
        self.assertEqual(probe(res.dst)["codec"], "aac")

    def test_video_without_audio_is_rejected(self):
        src = make_video(os.path.join(self.tmp, "diam.mp4"), seconds=2,
                         with_audio=False)
        res = core.extract_audio(src, FFMPEG, out_format="m4a",
                                 out_dir=self.tmp)
        self.assertFalse(res.ok)
        self.assertIn("tidak ada audio", res.info)

    def test_audio_source_works_too(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=3)
        res = core.extract_audio(src, FFMPEG, out_format="mp4",
                                 out_dir=self.tmp)
        self.assertTrue(res.ok, res.info)
        self.assertTrue(probe(res.dst)["has_video"])

    def test_custom_name(self):
        src = make_video(os.path.join(self.tmp, "klip.mp4"), seconds=2)
        res = core.extract_audio(src, FFMPEG, out_format="m4a",
                                 out_dir=self.tmp, name="suara-rapat")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(os.path.basename(res.dst), "suara-rapat.m4a")

    def test_missing_file(self):
        res = core.extract_audio(os.path.join(self.tmp, "nope.mp4"), FFMPEG)
        self.assertFalse(res.ok)
        self.assertIn("bukan file", res.info)

    def test_bad_format(self):
        src = make_video(os.path.join(self.tmp, "klip.mp4"), seconds=2)
        res = core.extract_audio(src, FFMPEG, out_format="avi",
                                 out_dir=self.tmp)
        self.assertFalse(res.ok)
        self.assertIn("format hasil", res.info)

    def test_output_dir_created(self):
        src = make_video(os.path.join(self.tmp, "klip.mp4"), seconds=2)
        out = os.path.join(self.tmp, "baru", "sekali")
        res = core.extract_audio(src, FFMPEG, out_format="m4a", out_dir=out)
        self.assertTrue(res.ok, res.info)
        self.assertTrue(os.path.isdir(out))


# ------------------------------------------------------------------ potong

class TestSplit(unittest.TestCase):
    def setUp(self):
        need_ffmpeg(self)
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = make_audio(os.path.join(self.tmp, "rekaman.m4a"), seconds=30)

    def test_split_by_parts(self):
        res = core.split_audio(self.src, FFMPEG, parts=3, out_format="m4a",
                               out_dir=self.tmp, name="rapat")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(len(res.outputs), 3)
        total = sum(probe(p)["duration"] for p in res.outputs)
        self.assertAlmostEqual(total, 30.0, places=0)
        self.assertEqual([os.path.basename(p) for p in res.outputs], [
            "rapat - bagian 01.m4a", "rapat - bagian 02.m4a",
            "rapat - bagian 03.m4a"])

    def test_split_by_every(self):
        res = core.split_audio(self.src, FFMPEG, every=10, out_format="m4a",
                               out_dir=self.tmp, name="tiap")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(len(res.outputs), 3)
        for p in res.outputs:
            self.assertAlmostEqual(probe(p)["duration"], 10.0, places=0)

    def test_split_to_mp4(self):
        res = core.split_audio(self.src, FFMPEG, parts=2, out_format="mp4",
                               out_dir=self.tmp, name="video")
        self.assertTrue(res.ok, res.info)
        for p in res.outputs:
            info = probe(p)
            self.assertTrue(info["has_video"])
            self.assertTrue(info["has_audio"])

    def test_split_video_source(self):
        vid = make_video(os.path.join(self.tmp, "klip.mp4"), seconds=6)
        res = core.split_audio(vid, FFMPEG, parts=3, out_format="m4a",
                               out_dir=self.tmp, name="dari-video")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(len(res.outputs), 3)
        for p in res.outputs:
            self.assertFalse(probe(p)["has_video"])

    def test_does_not_overwrite(self):
        first = core.split_audio(self.src, FFMPEG, parts=2, out_dir=self.tmp,
                                 name="dobel")
        second = core.split_audio(self.src, FFMPEG, parts=2, out_dir=self.tmp,
                                  name="dobel")
        self.assertTrue(first.ok and second.ok)
        self.assertFalse(set(first.outputs) & set(second.outputs),
                         "file lama tidak boleh tertimpa")

    def test_invalid_parameters(self):
        res = core.split_audio(self.src, FFMPEG, out_dir=self.tmp)
        self.assertFalse(res.ok)
        self.assertIn("tidak valid", res.info)

    def test_no_audio_rejected(self):
        vid = make_video(os.path.join(self.tmp, "diam.mp4"), seconds=2,
                         with_audio=False)
        res = core.split_audio(vid, FFMPEG, parts=2, out_dir=self.tmp)
        self.assertFalse(res.ok)
        self.assertIn("tidak ada audio", res.info)

    def test_progress_covers_whole_job(self):
        seen = []
        res = core.split_audio(self.src, FFMPEG, parts=3, out_dir=self.tmp,
                               name="prog", progress_cb=seen.append)
        self.assertTrue(res.ok, res.info)
        self.assertTrue(seen)
        self.assertAlmostEqual(seen[-1], 1.0, places=3)
        self.assertEqual(seen, sorted(seen), "progres harus monoton naik")

    def test_cancel(self):
        event = threading.Event()
        seen = []

        def _prog(ratio):
            seen.append(ratio)
            if ratio > 0.3:
                event.set()

        res = core.split_audio(self.src, FFMPEG, every=5, out_dir=self.tmp,
                               name="batal", progress_cb=_prog, cancel=event)
        self.assertFalse(res.ok)
        self.assertIn("dibatalkan", res.info)
        self.assertLess(len(res.outputs), 6, "tidak semua bagian harus jadi")


# ------------------------------------------------------- helper file umum

class TestMediaHelpers(unittest.TestCase):
    def test_is_video_file(self):
        self.assertTrue(core.is_video_file("film.MKV"))
        self.assertTrue(core.is_video_file("a.mp4"))
        self.assertFalse(core.is_video_file("a.m4a"))

    def test_is_media_file(self):
        self.assertTrue(core.is_media_file("a.mp4"))
        self.assertTrue(core.is_media_file("a.mp3"))
        self.assertFalse(core.is_media_file("a.txt"))

    def test_collect_files_video(self):
        tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, tmp, True)
        for name in ("a.mp4", "b.mkv", "c.m4a", "d.txt"):
            open(os.path.join(tmp, name), "w").close()
        files, skipped = core.collect_files([tmp], core.VIDEO_EXTS)
        self.assertEqual([os.path.basename(f) for f in files],
                         ["a.mp4", "b.mkv"])
        self.assertEqual(skipped, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
