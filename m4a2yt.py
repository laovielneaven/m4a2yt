#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
m4a2yt (CLI) — alat audio untuk YouTube.

Empat mode:
  konversi  : rekaman audio -> video MP4 (siap upload YouTube)
  gabung    : beberapa rekaman disambung jadi SATU file
  ekstrak   : ambil audio dari file video -> .m4a atau .mp4
  potong    : bagi satu file jadi beberapa bagian (per durasi / jumlah bagian)

Contoh:
    python m4a2yt.py "rekaman.m4a"
    python m4a2yt.py "folder-berisi-m4a"
    python m4a2yt.py --stitch bagian1.m4a bagian2.m4a bagian3.m4a
    python m4a2yt.py --stitch --mp4 --name "rapat-lengkap" a.m4a b.m4a
    python m4a2yt.py --extract video.mp4
    python m4a2yt.py --extract --to mp4 video.mp4
    python m4a2yt.py --split rekaman.m4a --parts 3
    python m4a2yt.py --split rekaman.m4a --every 10m --to mp4

Opsi:
    --stitch              gabung semua file jadi SATU file
    --extract             ambil audio dari file video/audio
    --split               potong tiap file jadi beberapa bagian
    --to {m4a,mp4}        format hasil untuk --extract / --split (default m4a)
    --every WAKTU         potong tiap WAKTU (10m, 90s, 1:30, 1h30m)
    --parts N             potong jadi N bagian sama panjang
    --name NAMA           nama dasar hasil gabungan/ekstrak/potong
    --mp4                 (khusus --stitch) hasil gabungan langsung MP4
    --res 640x360         resolusi video
    --cover gambar.jpg    gambar latar video (default hitam polos)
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
        description="Alat audio untuk YouTube: konversi, gabung, ekstrak, potong.",
        epilog="Contoh: python m4a2yt.py --extract --to mp4 video.mp4")
    ap.add_argument("paths", nargs="+",
                    help="file media atau folder berisi file media")

    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--stitch", action="store_true",
                      help="gabung semua file jadi satu file")
    mode.add_argument("--extract", action="store_true",
                      help="ambil audio dari file video/audio")
    mode.add_argument("--split", action="store_true",
                      help="potong tiap file jadi beberapa bagian")

    ap.add_argument("--to", choices=["m4a", "mp4", "mkv"], default="m4a",
                    help="format hasil --extract / --split (default: m4a)")
    ap.add_argument("--every", default=None,
                    help="panjang tiap potongan, mis. 10m / 90s / 1:30")
    ap.add_argument("--parts", default=None,
                    help="jumlah potongan sama panjang, mis. 3")
    ap.add_argument("--max-mb", default=None,
                    help="batas ukuran tiap potongan dalam MB, mis. 70 "
                         "(bagian terakhir berisi sisanya)")
    ap.add_argument("--video-mode", choices=["copy", "reencode"],
                    default="reencode",
                    help="potong video: copy (cepat, potongan bisa meleset) "
                         "atau reencode (presisi, default)")
    ap.add_argument("--name", default=None,
                    help="nama dasar hasil gabungan/ekstrak/potong")
    ap.add_argument("--mp4", action="store_true",
                    help="(khusus --stitch) hasil gabungan langsung MP4")
    ap.add_argument("--res", default=core.DEFAULT_RES,
                    help="resolusi video (default: {})".format(core.DEFAULT_RES))
    ap.add_argument("--cover", default=None,
                    help="gambar untuk latar video (default: hitam polos)")
    ap.add_argument("--out", default=None,
                    help="folder output (default: sama dengan file input)")
    ap.add_argument("--version", action="version",
                    version="m4a2yt " + core.__version__)
    return ap


def _fail(msg, code=1):
    print("ERROR: " + msg)
    return code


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
        return _fail("file cover tidak ditemukan: " + args.cover)

    if core.parse_res(args.res)[0] is None:
        return _fail("--res tidak valid: {} (contoh: 640x360)".format(args.res))

    # ------------------------------------------------------------ validasi
    every = parts = max_mb = None
    if args.split:
        chosen = [x for x in (args.every, args.parts, args.max_mb) if x]
        if not chosen:
            return _fail("--split butuh salah satu: --every WAKTU, --parts N, "
                         "atau --max-mb MB")
        if len(chosen) > 1:
            return _fail("pilih salah satu: --every / --parts / --max-mb")
        if args.every:
            every = core.parse_time_spec(args.every)
            if every is None:
                return _fail("--every tidak valid: {} (contoh: 10m, 90s, "
                             "1:30)".format(args.every))
        if args.parts:
            try:
                parts = int(args.parts)
            except (TypeError, ValueError):
                return _fail("--parts harus angka: " + str(args.parts))
            if parts < 1:
                return _fail("--parts minimal 1")
        if args.max_mb:
            try:
                max_mb = float(str(args.max_mb).replace(",", "."))
            except (TypeError, ValueError):
                return _fail("--max-mb harus angka (MB): " + str(args.max_mb))
            if max_mb <= 0:
                return _fail("--max-mb harus lebih dari 0")
    elif args.every or args.parts or args.max_mb:
        return _fail("--every / --parts / --max-mb hanya dipakai bersama "
                     "--split")

    # ------------------------------------------------------- kumpulkan file
    if args.extract:
        exts, label = core.MEDIA_EXTS, "media"
    elif args.split:
        exts, label = core.MEDIA_EXTS, "media"
    else:
        exts, label = core.AUDIO_EXTS, "audio"

    files, skipped = core.collect_files(args.paths, exts)
    for p in skipped:
        print("  [SKIP] bukan file {}: {}".format(label, p))
    if not files:
        print("Tidak ada file {} ditemukan.".format(label))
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

    # --------------------------------------------------------- mode ekstrak
    if args.extract:
        print("Mengekstrak audio dari {} file (hasil: {})...".format(
            len(files), args.to.upper()))
        gagal = 0
        for i, f in enumerate(files, 1):
            print("[{}/{}] {}".format(i, len(files), os.path.basename(f)))
            res = core.extract_audio(
                f, ffmpeg, out_format=args.to, out_dir=args.out,
                name=args.name if len(files) == 1 else None,
                res=args.res, cover=args.cover,
                progress_cb=_progress_printer())
            if res.ok:
                print("\r     OK  -> {}  ({}, audio {})".format(
                    res.dst, res.info, res.note))
            else:
                gagal += 1
                print("\r     GAGAL: {}".format(res.info))
        print("Selesai.{}{}".format(
            "" if not gagal else "  ({} file gagal)".format(gagal),
            "" if args.out else "  Hasil ada di folder masing-masing input."))
        return 0 if not gagal else 1

    # ---------------------------------------------------------- mode potong
    if args.split:
        if every:
            cara = "tiap {}".format(core.human_duration(every))
        elif max_mb:
            cara = "maksimal {:g} MB per bagian".format(max_mb)
        else:
            cara = "{} bagian sama panjang".format(parts)
        print("Memotong {} file (hasil: {}, {})...".format(
            len(files), args.to.upper(), cara))
        gagal = 0
        total_bagian = 0
        for i, f in enumerate(files, 1):
            print("[{}/{}] {}".format(i, len(files), os.path.basename(f)))
            res = core.split_media(
                f, ffmpeg, every=every, parts=parts, max_mb=max_mb,
                out_format=args.to, out_dir=args.out,
                name=args.name if len(files) == 1 else None,
                res=args.res, cover=args.cover,
                video_mode=(core.VIDEO_COPY if args.video_mode == "copy"
                            else core.VIDEO_REENCODE),
                progress_cb=_progress_printer())
            print()
            if res.ok:
                total_bagian += len(res.outputs)
                for p in res.outputs:
                    size = os.path.getsize(p) / (1024 * 1024)
                    print("     OK  -> {}  ({:.1f} MB)".format(
                        os.path.basename(p), size))
                print("     ({}{})".format(
                    res.info, ", " + res.note if res.note else ""))
            else:
                gagal += 1
                print("     GAGAL: {}".format(res.info))
        print("Selesai: {} bagian dibuat dari {} file diproses{}.{}".format(
            total_bagian, len(files),
            "" if not gagal else "  ({} file gagal)".format(gagal),
            "" if args.out else "  Hasil ada di folder masing-masing input."))
        return 0 if not gagal else 1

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
