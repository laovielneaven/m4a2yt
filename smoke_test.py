#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smoke test GUI — instansiasi app, coba semua mode, lalu destroy.

Dipanggil CI di mesin Windows (di mana tkinter tersedia) untuk memastikan
GUI benar-benar bisa dibuka tanpa error sebelum di-bundle jadi .exe.

Yang diuji:
  1. App bisa dibuat & tampil (mainloop jalan sebentar).
  2. Keempat mode (Konversi, Gabung, Ekstrak, Potong) bisa dibuka dan panel
     opsinya muncul/hilang sebagaimana mestinya.
  3. Tombol aksi ikut berganti label sesuai mode.
  4. Opsi resolusi/latar hanya tampil kalau hasilnya video.
  5. Daftar file: tambah, geser urutan (▲▼), hapus, dan ringkasan.
  6. Kontrol opsi (folder tujuan) konsisten.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import m4a2yt_gui as g  # noqa: E402


def _dummy_files(n=3):
    """Path file dummy (tidak perlu benar-benar ada untuk uji UI)."""
    return [os.path.join(HERE, "contoh-{}.m4a".format(i)) for i in range(1, n + 1)]


def main():
    app = g.M4a2YtApp()
    failures = []

    def check(cond, msg):
        if not cond:
            failures.append(msg)

    def _cek_mode():
        # --- mode awal
        check(app.btn_go.cget("text") == "Convert", "label awal harus Convert")
        check(app.frame_stitch.winfo_manager() == "",
              "opsi gabung harus tersembunyi di mode Konversi")
        check(app.frame_extras.winfo_manager() == "grid",
              "opsi resolusi/latar harus tampil (Konversi -> MP4)")

        # --- Gabung Audio
        app._on_mode(g.MODE_STITCH)
        check(app.frame_stitch.winfo_manager() == "grid",
              "opsi gabung harus tampil di mode Gabung Audio")
        check(app.btn_go.cget("text") == "Gabung Jadi Satu",
              "tombol harus berubah jadi Gabung Jadi Satu")
        check(app.frame_extras.winfo_manager() == "grid",
              "gabung default MP4 -> opsi video tampil")
        app.stitch_mp4.set(False)
        app._refresh_options()
        check(app.frame_extras.winfo_manager() == "",
              "gabung audio saja -> opsi video disembunyikan")
        app.stitch_mp4.set(True)
        app._refresh_options()

        # --- Ekstrak Audio
        app._on_mode(g.MODE_EXTRACT)
        check(app.frame_extract.winfo_manager() == "grid",
              "opsi ekstrak harus tampil")
        check(app.frame_stitch.winfo_manager() == "",
              "opsi gabung harus hilang di mode ekstrak")
        check(app.btn_go.cget("text") == "Ekstrak Sekarang",
              "tombol harus jadi Ekstrak Sekarang")
        check(app.frame_extras.winfo_manager() == "",
              "M4A -> opsi video tidak perlu tampil")
        app.fmt_extract.set("MP4")
        app._refresh_options()
        check(app.frame_extras.winfo_manager() == "grid",
              "MP4 -> opsi resolusi/latar tampil")
        app.fmt_extract.set("M4A")
        app._refresh_options()

        # --- Potong Audio
        app._on_mode(g.MODE_SPLIT)
        check(app.frame_split.winfo_manager() == "grid",
              "opsi potong harus tampil")
        check(app.frame_extract.winfo_manager() == "",
              "opsi ekstrak harus hilang di mode potong")
        check(app.btn_go.cget("text") == "Potong Sekarang",
              "tombol harus jadi Potong Sekarang")
        app.split_mode.set(g.SPLIT_PARTS)
        app._on_split_mode(g.SPLIT_PARTS)
        check(app.split_value.get() == "3", "mode bagian -> nilai default 3")
        app.split_mode.set(g.SPLIT_SIZE)
        app._on_split_mode(g.SPLIT_SIZE)
        check(app.split_value.get() == "70", "mode MB -> nilai default 70")
        kwargs, err = app._split_params()
        check(err is None and kwargs == {"max_mb": 70.0},
              "mode MB harus menghasilkan {'max_mb': 70.0}")
        app.split_value.set("abc")
        kwargs, err = app._split_params()
        check(err is not None, "MB tidak valid harus ditolak")
        # Kembali ke mode durasi: nilai non-angka diganti default durasi.
        app.split_mode.set(g.SPLIT_EVERY)
        app._on_split_mode(g.SPLIT_EVERY)
        check(app.split_value.get() == "5m",
              "nilai tidak valid harus diganti default durasi (5m)")

        # --- balik ke Konversi
        app._on_mode(g.MODE_CONVERT)
        check(app.frame_stitch.winfo_manager() == "",
              "opsi gabung harus disembunyikan di mode Konversi")
        check(app.btn_go.cget("text") == "Convert", "tombol harus balik Convert")

        # --- daftar file
        check(app.lbl_empty is not None or app.files == [],
              "keadaan kosong harus menampilkan petunjuk")
        app.files.extend(_dummy_files(3))
        app._render_files()
        check(len(app.scroll.winfo_children()) == 3,
              "3 file harus menghasilkan 3 baris")
        check("3 file" in app.lbl_summary.cget("text"),
              "ringkasan harus menyebut jumlah file")

        # --- geser urutan
        app._on_mode(g.MODE_STITCH)
        first = app.files[0]
        app._move(first, 1)
        check(app.files[1] == first, "geser bawah harus menukar posisi")
        app._move(first, -1)
        check(app.files[0] == first, "geser atas harus mengembalikan posisi")

        # --- hapus file
        target = app.files[-1]
        app._remove_file(target)
        check(target not in app.files, "hapus harus membuang file dari daftar")
        check(len(app.files) == 2, "jumlah file harus berkurang")

        # --- kontrol opsi
        check(app.btn_cancel.cget("state") == "disabled",
              "tombol Batal harus nonaktif saat idle")
        check(app.progress.get() == 0, "progres harus mulai dari 0")
        check(app.ent_out.cget("state") == "disabled",
              "kolom folder tujuan nonaktif kalau pilih 'folder sama'")
        app.out_choice.set("custom")
        app._toggle_out()
        check(app.ent_out.cget("state") == "normal",
              "kolom folder tujuan aktif saat pilih 'folder lain'")
        app.out_choice.set("same")
        app._toggle_out()
        check(app.ent_out.cget("state") == "disabled",
              "kolom folder tujuan kembali nonaktif")

        # --- resolusi & latar
        check(app.res_label.get() in g.core.RES_CHOICES,
              "pilihan resolusi harus valid")
        check(app.cover_path.get() == "", "latar default harus kosong (hitam)")

        # --- validasi input potong
        app._on_mode(g.MODE_SPLIT)
        app.split_value.set("abc")
        kwargs, err = app._split_params()
        check(err is not None, "nilai potong tidak valid harus ditolak")
        app.split_value.set("3")
        app.split_mode.set(g.SPLIT_PARTS)
        kwargs, err = app._split_params()
        check(err is None and kwargs == {"parts": 3},
              "mode bagian harus menghasilkan {'parts': 3}")

        # --- mulai tanpa file: harus ditolak dengan pesan, bukan crash
        app.clear_files()
        app.start()
        check(app._running is False, "start tanpa file tidak boleh jalan")

        app.destroy()

    app.after(300, _cek_mode)
    app.mainloop()

    if failures:
        print("GUI_SMOKE_FAILED")
        for f in failures:
            print("  - " + f)
        return 1
    print("GUI_SMOKE_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
