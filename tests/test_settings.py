#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test preferensi (settings.json), deteksi mode portable, dan pesan error ramah.

Tidak butuh ffmpeg — semuanya fungsi murni / file kecil.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import core  # noqa: E402
from test_core import make_tempdir  # noqa: E402


class TestFriendlyError(unittest.TestCase):
    """Error ffmpeg harus diterjemahkan jadi kalimat yang bisa dimengerti."""

    def test_output_same_as_input(self):
        raw = ("Output C:\\x\\a.mp4 same as Input #1 - exiting\n"
               "Error opening output file")
        msg = core.friendly_error(raw)
        self.assertIn("tidak boleh sama dengan file sumber", msg)
        self.assertIn("detail:", msg, "pesan asli harus tetap disertakan")

    def test_missing_folder(self):
        msg = core.friendly_error(
            "Error opening output C:\\x\\a.mp4: No such file or directory")
        self.assertIn("tidak ditemukan", msg)

    def test_permission_denied(self):
        msg = core.friendly_error("fopen: Permission denied")
        self.assertIn("Akses file ditolak", msg)

    def test_corrupt_file(self):
        msg = core.friendly_error("Invalid data found when processing input")
        self.assertIn("rusak", msg)

    def test_no_space(self):
        msg = core.friendly_error("No space left on device")
        self.assertIn("Ruang penyimpanan habis", msg)

    def test_unknown_error_is_passed_through(self):
        raw = "some totally unknown ffmpeg failure"
        self.assertEqual(core.friendly_error(raw), raw)

    def test_empty(self):
        self.assertEqual(core.friendly_error(""), "")
        self.assertEqual(core.friendly_error(None), "")

    def test_long_unknown_error_is_truncated(self):
        raw = "x" * 900
        self.assertLessEqual(len(core.friendly_error(raw)), 400)


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tempdir()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # Arahkan lokasi settings ke folder uji.
        self._orig = core.settings_path
        self._path = os.path.join(self.tmp, "settings.json")
        core.settings_path = lambda: self._path
        self.addCleanup(setattr, core, "settings_path", self._orig)

    def test_load_returns_empty_when_missing(self):
        self.assertEqual(core.load_settings(), {})

    def test_save_then_load_roundtrip(self):
        data = {"mode": "Potong Audio", "res_label": "360p",
                "out_choice": "custom", "split_value": "5m",
                "stitch_mp4": True, "judul_unicode": "Rekaman Rapat — é"}
        self.assertIsNone(core.save_settings(data))
        self.assertEqual(core.load_settings(), data)

    def test_file_is_valid_json_utf8(self):
        core.save_settings({"x": "é"})
        with open(self._path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"x": "é"})

    def test_corrupt_file_is_ignored(self):
        with open(self._path, "w", encoding="utf-8") as f:
            f.write("{ini bukan json")
        self.assertEqual(core.load_settings(), {})

    def test_non_dict_json_is_ignored(self):
        with open(self._path, "w", encoding="utf-8") as f:
            f.write("[1, 2, 3]")
        self.assertEqual(core.load_settings(), {})

    def test_save_is_atomic_no_tmp_left(self):
        core.save_settings({"a": 1})
        core.save_settings({"a": 2})
        self.assertFalse(os.path.exists(self._path + ".tmp"))
        self.assertEqual(core.load_settings(), {"a": 2})

    def test_save_failure_returns_message(self):
        # Folder yang tidak mungkin dibuat (path mengandung file sebagai dir).
        blocker = os.path.join(self.tmp, "blocker")
        open(blocker, "w").close()
        core.settings_path = lambda: os.path.join(blocker, "sub", "settings.json")
        self.assertIsNotNone(core.save_settings({"a": 1}))


class TestPortableDetection(unittest.TestCase):
    def test_from_source_is_portable(self):
        # Saat dijalankan dari source (tidak frozen), settings ikut folder repo.
        self.assertTrue(core.is_portable())

    def test_app_dir_exists(self):
        self.assertTrue(os.path.isdir(core.app_dir()))

    def test_settings_path_ends_with_json(self):
        self.assertTrue(core.settings_path().endswith("settings.json"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
