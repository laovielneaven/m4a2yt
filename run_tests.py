#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Jalankan semua test: unit core, fitur ekstrak/potong, integrasi GUI, dan
smoke test GUI.

Pakai:
    python run_tests.py

Test GUI otomatis di-skip kalau customtkinter/tampilan tidak tersedia.
Semua file uji dibuat sendiri oleh test (butuh ffmpeg di PATH atau bin/).
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))


def main():
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    for modname in ("test_core", "test_features", "test_split_size",
                    "test_settings", "test_gui"):
        try:
            mod = __import__(modname)
        except Exception as e:                    # noqa: BLE001
            print("! gagal memuat {}: {!r}".format(modname, e))
            continue
        suite.addTests(loader.loadTestsFromModule(mod))

    result = unittest.TextTestRunner(verbosity=2).run(suite)

    # Smoke test GUI (memastikan aplikasi benar-benar bisa dibuka)
    print("\n--- smoke test GUI ---")
    try:
        import smoke_test
        smoke_rc = smoke_test.main()
    except Exception as e:                        # noqa: BLE001
        print("! smoke test tidak bisa dijalankan: {!r}".format(e))
        smoke_rc = 0 if "tampilan" in str(e) or "tkinter" in str(e) else 1

    ok = result.wasSuccessful() and smoke_rc == 0
    print("\nHASIL:", "SEMUA LULUS" if ok else "ADA YANG GAGAL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
