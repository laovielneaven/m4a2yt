#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Launcher GUI m4a2yt untuk pengguna source (.pyw).

Kenapa file ini ada:
    Kalau `m4a2yt_gui.py` dibuka dengan python.exe, Windows ikut membuka
    jendela terminal hitam kosong di belakang aplikasi — terlihat seperti
    "jendela aneh" dan bikin orang awam curiga. File .pyw dijalankan dengan
    pythonw.exe (tanpa console), jadi cukup klik 2× file ini dan GUI langsung
    terbuka bersih seperti aplikasi biasa.

    Pengguna .exe tidak perlu ini: build resmi sudah memakai --windowed.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from m4a2yt_gui import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
