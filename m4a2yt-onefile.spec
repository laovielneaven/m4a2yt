# -*- mode: python ; coding: utf-8 -*-
# =======================================================================
#  Build SATU FILE (alternatif) — praktis untuk dikirim lewat chat/email
# =======================================================================
#
#  Hasil: dist-onefile/m4a2yt.exe (satu file, ~88 MB)
#
#  Tradeoff yang perlu diketahui:
#    Setiap kali dibuka, file ini mengekstrak seluruh isinya (~88 MB) ke
#    %TEMP%\_MEIxxxxx. Akibatnya startup lebih lambat, folder temp
#    menumpuk, dan pola self-extracting ini lebih sering memicu
#    peringatan antivirus.
#
#  Untuk pemakaian sehari-hari, pakai build portable (m4a2yt.spec).
#
#  Build:
#    pyinstaller m4a2yt-onefile.spec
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
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='m4a2yt',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app.ico',
    version='version_info.txt',
)
