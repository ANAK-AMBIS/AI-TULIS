@echo off
chcp 65001 >nul
title AI TULIS
cd /d "%~dp0"

python --version >nul 2>nul
if errorlevel 1 (
    echo Python belum terpasang.
    echo Pasang dulu dari https://www.python.org/downloads/ dan centang "Add python.exe to PATH".
    pause
    exit /b 1
)

python -c "import PIL, fontTools, fitz" >nul 2>nul
if errorlevel 1 (
    echo Memasang library yang dibutuhkan, tunggu sebentar...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Gagal memasang library. Cek koneksi internet lalu coba lagi.
        pause
        exit /b 1
    )
)

python ai_tulis.py
echo.
pause
