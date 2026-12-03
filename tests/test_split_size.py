#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test potong per UKURAN (maksimal MB) dan potong VIDEO.

Fokus:
  - plan_split_by_size: hitungan durasi per bagian dari bitrate
  - split_audio(max_mb=...): tiap bagian tidak melebihi target, sisa di akhir
  - split_video: mode copy & reencode, per durasi / jumlah / maksimal MB
  - split_media: otomatis memilih audio atau video
  - tidak ada bagian yang tumpang-tindih (total <= ukuran sumber + toleransi)
"""

from __future__ import annotations

import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import core  # noqa: E402
from test_core import FFMPEG, make_audio, make_tempdir  # noqa: E402
from test_features import make_video, need_ffmpeg  # noqa: E402

MB = 1024 * 1024


def sizes_mb(paths):
    return [os.path.getsize(p) / MB for p in paths]


# ------------------------------------------------------------ perhitungan

class TestPlanSplitBySize(unittest.TestCase):
    def test_basic_division(self):
        # 250 detik @ 1 MB/detik, target 70 MB -> 4 bagian
        every, plan = core.plan_split_by_size(250, 1 * MB, 70)
        self.assertGreater(every, 0)
        self.assertEqual(len(plan), 4)
        self.assertAlmostEqual(sum(l for _n, _s, l in plan), 250, places=1)

    def test_last_part_is_remainder(self):
        _every, plan = core.plan_split_by_size(250, 1 * MB, 70)
        lengths = [l for _n, _s, l in plan]
        self.assertAlmostEqual(lengths[0], lengths[1], places=1)
        self.assertLess(lengths[-1], lengths[0], "bagian terakhir = sisa")

    def test_target_bigger_than_file(self):
        _every, plan = core.plan_split_by_size(60, 1 * MB, 500)
        self.assertEqual(len(plan), 1)

    def test_invalid_inputs(self):
        self.assertEqual(core.plan_split_by_size(0, 1 * MB, 70), (0.0, []))
        self.assertEqual(core.plan_split_by_size(100, 0, 70), (0.0, []))
        self.assertEqual(core.plan_split_by_size(100, 1 * MB, 0), (0.0, []))

    def test_target_too_small(self):
        # 100 detik @ 1 MB/detik, target 0.0001 MB -> bagian < MIN_PART_SECONDS
        every, plan = core.plan_split_by_size(100, 1 * MB, 0.0001)
        self.assertEqual(plan, [])

    def test_bytes_per_second(self):
        tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, tmp, True)
        need_ffmpeg(self)
        src = make_audio(os.path.join(tmp, "a.m4a"), seconds=10)
        info = core.probe_media(src, core.find_ffprobe(FFMPEG))
        rate = core.bytes_per_second(src, info)
        self.assertGreater(rate, 0)
        self.assertAlmostEqual(rate, os.path.getsize(src) / 10.0, delta=1000)

    def test_bytes_per_second_missing_file(self):
        self.assertEqual(core.bytes_per_second("/tidak/ada/file.m4a"), 0.0)


# --------------------------------------------------------------- audio MB

class TestSplitAudioBySize(unittest.TestCase):
    def setUp(self):
        need_ffmpeg(self)
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # 120 detik AAC ~128k -> sekitar 1.9 MB
        self.src = make_audio(os.path.join(self.tmp, "audio.m4a"), seconds=120)

    def test_no_part_exceeds_target(self):
        target = 0.6
        res = core.split_audio(self.src, FFMPEG, max_mb=target,
                               out_dir=self.tmp, name="a")
        self.assertTrue(res.ok, res.info)
        self.assertGreaterEqual(len(res.outputs), 3)
        for size in sizes_mb(res.outputs):
            self.assertLessEqual(size, target + 1e-6,
                                 "ada bagian melebihi target: %r" % (sizes_mb(res.outputs),))

    def test_total_not_larger_than_source(self):
        res = core.split_audio(self.src, FFMPEG, max_mb=0.6,
                               out_dir=self.tmp, name="b")
        self.assertTrue(res.ok, res.info)
        total = sum(sizes_mb(res.outputs))
        source = os.path.getsize(self.src) / MB
        # Toleransi kecil untuk header container tiap bagian.
        self.assertLessEqual(total, source * 1.05,
                             "total %0.2f MB > sumber %0.2f MB" % (total, source))

    def test_target_bigger_than_file_gives_one_part(self):
        res = core.split_audio(self.src, FFMPEG, max_mb=500,
                               out_dir=self.tmp, name="c")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(len(res.outputs), 1)

    def test_mp4_output_respects_target(self):
        res = core.split_audio(self.src, FFMPEG, max_mb=1.0,
                               out_format="mp4", out_dir=self.tmp, name="d")
        self.assertTrue(res.ok, res.info)
        for size in sizes_mb(res.outputs):
            self.assertLessEqual(size, 1.0 + 1e-6, sizes_mb(res.outputs))


# --------------------------------------------------------------- video MB

class TestSplitVideo(unittest.TestCase):
    def setUp(self):
        need_ffmpeg(self)
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = make_video(os.path.join(self.tmp, "video.mp4"), seconds=20)

    def test_split_by_parts(self):
        res = core.split_video(self.src, FFMPEG, parts=4, out_dir=self.tmp,
                               name="v")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(len(res.outputs), 4)
        for p in res.outputs:
            info = core.probe_media(p, core.find_ffprobe(FFMPEG))
            self.assertTrue(info["has_video"], "hasil harus tetap video")

    def test_split_by_every(self):
        res = core.split_video(self.src, FFMPEG, every=5, out_dir=self.tmp,
                               name="e")
        self.assertTrue(res.ok, res.info)
        self.assertEqual(len(res.outputs), 4)

    def test_copy_mode(self):
        res = core.split_video(self.src, FFMPEG, parts=2,
                               video_mode=core.VIDEO_COPY,
                               out_dir=self.tmp, name="c")
        self.assertTrue(res.ok, res.info)
        self.assertIn("copy", res.note)

    def test_reencode_mode(self):
        res = core.split_video(self.src, FFMPEG, parts=2,
                               video_mode=core.VIDEO_REENCODE,
                               out_dir=self.tmp, name="r")
        self.assertTrue(res.ok, res.info)
        self.assertIn("presisi", res.note)

    def test_max_mb_respects_target(self):
        source_mb = os.path.getsize(self.src) / MB
        target = source_mb / 3.0
        res = core.split_video(self.src, FFMPEG, max_mb=target,
                               video_mode=core.VIDEO_REENCODE,
                               out_dir=self.tmp, name="m")
        self.assertTrue(res.ok, res.info)
        for size in sizes_mb(res.outputs):
            self.assertLessEqual(size, target + 1e-6,
                                 "bagian melebihi target: %r" % (sizes_mb(res.outputs),))

    def test_max_mb_copy_no_overlap(self):
        source_mb = os.path.getsize(self.src) / MB
        target = source_mb / 3.0
        res = core.split_video(self.src, FFMPEG, max_mb=target,
                               video_mode=core.VIDEO_COPY,
                               out_dir=self.tmp, name="mc")
        self.assertTrue(res.ok, res.info)
        total = sum(sizes_mb(res.outputs))
        # Mode copy menempel ke keyframe. Untuk file uji yang sangat kecil
        # (bitrate rendah, keyframe jarang) bagian bisa jauh melebihi target,
        # jadi yang diuji di sini adalah TIDAK ADA TUMPANG-TINDIH: total
        # seluruh bagian tidak boleh jauh melebihi ukuran sumber.
        self.assertLessEqual(total, source_mb * 1.25,
                             "total %0.2f MB vs sumber %0.2f MB" % (total, source_mb))
        # Dan setiap bagian harus punya isi (bukan file kosong).
        for size in sizes_mb(res.outputs):
            self.assertGreater(size, 0.001)

    def test_copy_mode_warns_when_oversize(self):
        """Mode copy yang tidak bisa memenuhi target harus memberi peringatan."""
        source_mb = os.path.getsize(self.src) / MB
        res = core.split_video(self.src, FFMPEG, max_mb=source_mb / 4.0,
                               video_mode=core.VIDEO_COPY,
                               out_dir=self.tmp, name="warn")
        self.assertTrue(res.ok, res.info)
        sizes = sizes_mb(res.outputs)
        if any(s > source_mb / 4.0 for s in sizes):
            self.assertIn("melebihi", res.info,
                          "harus ada peringatan kalau target tidak tercapai")

    def test_audio_only_file_rejected(self):
        audio = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=5)
        res = core.split_video(audio, FFMPEG, parts=2, out_dir=self.tmp)
        self.assertFalse(res.ok)
        self.assertIn("tidak ada video", res.info)

    def test_mkv_output(self):
        res = core.split_video(self.src, FFMPEG, parts=2, out_format="mkv",
                               out_dir=self.tmp, name="mkv")
        self.assertTrue(res.ok, res.info)
        self.assertTrue(all(p.endswith(".mkv") for p in res.outputs))

    def test_does_not_overwrite(self):
        first = core.split_video(self.src, FFMPEG, parts=2, out_dir=self.tmp,
                                 name="dup")
        second = core.split_video(self.src, FFMPEG, parts=2, out_dir=self.tmp,
                                  name="dup")
        self.assertTrue(first.ok and second.ok)
        self.assertFalse(set(first.outputs) & set(second.outputs))


# ------------------------------------------------------- pemilih otomatis

class TestSplitMedia(unittest.TestCase):
    def setUp(self):
        need_ffmpeg(self)
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_video_source_uses_video_splitter(self):
        src = make_video(os.path.join(self.tmp, "v.mp4"), seconds=10)
        res = core.split_media(src, FFMPEG, parts=2, out_dir=self.tmp,
                               name="auto")
        self.assertTrue(res.ok, res.info)
        for p in res.outputs:
            info = core.probe_media(p, core.find_ffprobe(FFMPEG))
            self.assertTrue(info["has_video"])

    def test_audio_source_uses_audio_splitter(self):
        src = make_audio(os.path.join(self.tmp, "a.m4a"), seconds=10)
        res = core.split_media(src, FFMPEG, parts=2, out_dir=self.tmp,
                               name="auto")
        self.assertTrue(res.ok, res.info)
        for p in res.outputs:
            info = core.probe_media(p, core.find_ffprobe(FFMPEG))
            self.assertFalse(info["has_video"])

    def test_summarize_split_with_size(self):
        # 100 detik, 100 MB -> 1 MB/detik, target 30 MB -> 4 bagian
        info = core.summarize_split([100], sizes=[100 * MB], max_mb=30)
        self.assertTrue(info["ok"])
        self.assertEqual(info["total"], 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
