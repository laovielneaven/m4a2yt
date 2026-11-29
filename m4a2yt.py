#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
m4a2yt (CLI) — ubah rekaman audio (M4A) jadi video MP4 untuk YouTube.

YouTube menolak file audio-only. Script ini membungkus audio jadi MP4
(layar hitam polos, resolusi kecil 240p) tanpa menurunkan kualitas audio.

Cara pakai:
    python m4a2yt.py "rekaman.m4a"
    python m4a2yt.py "folder-berisi-m4a"
    python m4a2yt.py "a.m4a" "b.m4a"

Gabung beberapa rekaman jadi satu:
    python m4a2yt.py --stitch bagian1.m4a bagian2.m4a bagian3.m4a
    python m4a2yt.py --stitch --mp4 --name "rapat-lengkap" a.m4a b.m4a

Opsi:
    --stitch              gabung semua file jadi SATU file (urut sesuai argumen)
    --name NAMA           nama file hasil gabungan (tanpa ekstensi)
    --mp4                 hasil gabungan langsung MP4 (default: audio saja)
    --res 640x360         ganti resolusi video
    --cover gambar.jpg    pakai gambar sebagai latar video
    --out FOLDER          folder output (dibuat otomatis kalau belum ada)
"""

from __future__ import annotations

import argparse
import os
import sys

import core

BAR_WIDTH = 30


def _progress_printer(label=""):
    """Buat callback progres satu baris yang ditimpa terus (hemat output)."""
    state = {"bar": -1}

    def _prog(ratio):
        bar = int(max(0.0, min(1.0, ratio)) * BAR_WIDTH)
        if bar == state["bar"]:
            return
        state["bar"] = bar
        sys.stdout.write("\r  {}[{}{}] {:3.0f}%".format(
            label, "#" * bar, "." * (BAR_WIDTH - bar), ratio * 100))
        sys.stdout.flush()

    return _prog


def build_parser():
    ap = argparse.ArgumentParser(
        description="Audio (M4A) -> MP4 siap upload YouTube.",
        epilog="Contoh: python m4a2yt.py --stitch --mp4 a.m4a b.m4a")
    ap.add_argument("paths", nargs="+",
                    help="file audio atau folder berisi file audio")
    ap.add_argument("--res", default=core.DEFAULT_RES,
                    help="resolusi video (default: {})".format(core.DEFAULT_RES))
    ap.add_argument("--cover", default=None,
                    help="gambar untuk latar video (default: hitam polos)")
    ap.add_argument("--out", default=None,
                    help="folder output (default: sama dengan file input)")
    ap.add_argument("--stitch", action="store_true",
                    help="gabung semua file jadi satu file")
    ap.add_argument("--name", default=None,
                    help="nama file hasil gabungan (tanpa ekstensi)")
    ap.add_argument("--mp4", action="store_true",
                    help="hasil gabungan langsung MP4 (default: audio saja)")
    ap.add_argument("--version", action="version",
                    version="m4a2yt " + core.__version__)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)

    ffmpeg = core.find_ffmpeg()
    if not ffmpeg:
        print("ERROR: ffmpeg tidak ditemukan.")
        print("Unduh: " + core.FFMPEG_DOWNLOAD)
        print("Lalu taruh ffmpeg.exe di folder 'bin' sebelah script, "
              "atau tambahkan ke PATH.")
        return 1

    if args.cover and not os.path.isfile(args.cover):
        print("ERROR: file cover tidak ditemukan: " + args.cover)
        return 1

    if core.parse_res(args.res)[0] is None:
        print("ERROR: --res tidak valid: {} (contoh: 640x360)".format(args.res))
        return 1

    files, skipped = core.collect_audio(args.paths)
    for p in skipped:
        print("  [SKIP] bukan file audio: " + p)
    if not files:
        print("Tidak ada file audio ditemukan.")
        return 1

    # ---------------------------------------------------------- mode gabung
    if args.stitch:
        print("Menggabung {} file (urut sesuai argumen)...".format(len(files)))
        for i, f in enumerate(files, 1):
            print("  {}. {}".format(i, os.path.basename(f)))

        res = core.stitch_audio(
            files, ffmpeg, out_dir=args.out, name=args.name,
            make_video=args.mp4, res=args.res, cover=args.cover,
            progress_cb=_progress_printer())
        print()
        if res.ok:
            print("OK  -> {}  ({}, audio {})".format(res.dst, res.info, res.note))
            return 0
        print("GAGAL: {}".format(res.info))
        return 1

    # ------------------------------------------------------- mode konversi
    print("Memproses {} file (res {}, audio asli kalau AAC)...".format(
        len(files), args.res))
    gagal = 0
    for i, f in enumerate(files, 1):
        print("[{}/{}] {}".format(i, len(files), os.path.basename(f)))
        res = core.convert_one(
            f, ffmpeg, res=args.res, out_dir=args.out, cover=args.cover,
            progress_cb=_progress_printer())
        if res.ok:
            print("\r     OK  -> {}  ({}, audio {})".format(
                res.dst, res.info, res.note))
        else:
            gagal += 1
            print("\r     GAGAL: {}".format(res.info))

    print("Selesai. Hasil ada di: {}{}".format(
        args.out if args.out else "folder masing-masing input",
        "" if not gagal else "  ({} file gagal)".format(gagal)))
    return 0 if not gagal else 1


if __name__ == "__main__":
    sys.exit(main())
