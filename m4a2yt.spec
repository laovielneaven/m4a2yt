# --- build m4a2yt.exe (satu file mandiri) -------------------------------
#
# Jalankan dari folder repo setelah ffmpeg.exe & ffprobe.exe ada di sini:
#
#   pip install -r requirements-build.txt
#   pyinstaller --onefile --windowed --name m4a2yt ^
#     --icon assets/app.ico ^
#     --version-file version_info.txt ^
#     --collect-data customtkinter ^
#     --add-data "assets;assets" ^
#     --add-binary "ffmpeg.exe;." ^
#     --add-binary "ffprobe.exe;." ^
#     m4a2yt_gui.py
#
# Catatan penting soal "jendela aneh":
#   --windowed (alias --noconsole) WAJIB. Tanpa itu, .exe membuka jendela
#   terminal hitam setiap kali dijalankan. Build resmi di CI memakai flag
#   ini; lihat .github/workflows/build.yml.
#
# Catatan soal UAC:
#   PyInstaller TIDAK menambahkan manifest "requireAdministrator", jadi
#   aplikasi berjalan sebagai user biasa dan TIDAK memicu UAC. Jangan
#   menambahkan --uac-admin kecuali memang perlu akses sistem.
# -----------------------------------------------------------------------

# -*- mode: python ; coding: utf-8 -*-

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
