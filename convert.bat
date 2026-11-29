@echo off
setlocal
rem ============================================================
rem  m4a2yt - drag & drop helper
rem
rem  Cara pakai: taruh file audio (atau folder) ke ikon
rem  convert.bat ini. Hasil .mp4 muncul di folder yang sama
rem  dengan file aslinya.
rem
rem  Untuk menggabung beberapa rekaman, atau mengatur resolusi,
rem  pakai GUI: m4a2yt_gui.py / m4a2yt.exe
rem ============================================================

rem --- pastikan python tersedia ---------------------------------
where python >nul 2>nul
if errorlevel 1 (
    echo Python tidak ditemukan di PATH.
    echo Install Python 3 dari https://www.python.org/downloads/
    echo lalu jalankan file ini lagi.
    pause
    exit /b 1
)

if "%~1"=="" (
    echo Taruh file audio ^(atau folder^) ke ikon convert.bat ini.
    echo Atau jalankan dari terminal:
    echo     convert.bat "rekaman.m4a"
    pause
    exit /b 1
)

python "%~dp0m4a2yt.py" %*
set RC=%ERRORLEVEL%

echo.
if not "%RC%"=="0" (
    echo Ada file yang gagal. Lihat pesan di atas.
) else (
    echo Selesai.
)
pause
exit /b %RC%
