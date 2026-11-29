# -*- mode: python ; coding: utf-8 -*-
# =======================================================================
#  Build PORTABLE (disarankan) — model Rufus / TeamViewer Portable
# =======================================================================
#
#  Hasilnya FOLDER, bukan satu file:
#
#      m4a2yt-portable\
#        m4a2yt.exe          <- klik 2x
#        _internal\          <- Python, tkinter, ffmpeg, ffprobe
#
#  Cara pakai: ekstrak zip ke mana saja (flashdisk, folder apa saja),
#  lalu klik 2x m4a2yt.exe. Tidak ada instalasi, tidak ada registry,
#  dan preferensi disimpan di settings.json di folder yang sama sehingga
#  ikut pindah bersama foldernya.
#
#  Kenapa bukan --onefile:
#    --onefile mengekstrak ~88 MB ke %TEMP%\_MEIxxxxx SETIAP kali dibuka.
#    Akibatnya startup lambat, folder temp menumpuk, dan pola
#    "self-extracting exe" adalah pemicu false positive antivirus paling
#    umum. Mode onedir tidak mengekstrak apa pun saat dijalankan.
#
#  Catatan penting:
#    - console=False (--windowed) WAJIB, kalau tidak muncul jendela terminal.
#    - JANGAN pakai UPX: sudah dimatikan di bawah, karena UPX juga pemicu AV.
#    - Tidak ada manifest requireAdministrator -> tidak memicu UAC.
#
#  Build:
#    pyinstaller m4a2yt.spec
# =======================================================================

block_cipher = None

a = Analysis(
    ['m4a2yt_gui.py'],
    pathex=[],
    binaries=[
        ('ffmpeg.exe', '.'),
        ('ffprobe.exe', '.'),
    ],
    datas=[('assets', 'assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,          # <-- kunci mode onedir
    name='m4a2yt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                      # UPX dimatikan (pemicu antivirus)
    console=False,                  # tanpa jendela terminal
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app.ico',
    version='version_info.txt',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='m4a2yt',                  # -> dist/m4a2yt/
)
