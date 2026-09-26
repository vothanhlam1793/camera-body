@echo off
chcp 65001 > nul
echo ============================================================
echo  NVLExporterGUI - Build Release
echo ============================================================
echo.

cd /d "%~dp0"

echo [1/3] Cai dat dependencies...
py -m pip install -r requirements.txt -q
if errorlevel 1 (
    echo [!] pip install that bai
    pause
    exit /b 1
)

echo [2/3] Build exe (onedir)...
py -m PyInstaller ^
    --noconfirm --clean --onedir --windowed ^
    --name EvidenceExporterGUI ^
    --add-data "src\logo.png;." ^
    --add-binary "vendor\ffmpeg\bin\ffprobe.exe;." ^
    --add-binary "vendor\ffmpeg\bin\ffmpeg.exe;." ^
    --add-binary "vendor\ffmpeg\bin\avcodec-62.dll;." ^
    --add-binary "vendor\ffmpeg\bin\avdevice-62.dll;." ^
    --add-binary "vendor\ffmpeg\bin\avfilter-11.dll;." ^
    --add-binary "vendor\ffmpeg\bin\avformat-62.dll;." ^
    --add-binary "vendor\ffmpeg\bin\avutil-60.dll;." ^
    --add-binary "vendor\ffmpeg\bin\swresample-6.dll;." ^
    --add-binary "vendor\ffmpeg\bin\swscale-9.dll;." ^
    src\evidence_export_gui.py

if errorlevel 1 (
    echo [!] Build that bai
    pause
    exit /b 1
)

echo.
echo [3/3] Ket qua:
echo   dist\EvidenceExporterGUI\EvidenceExporterGUI.exe
echo.
echo Copy nguyen thu muc dist\EvidenceExporterGUI\ sang may khac de chay.
echo ============================================================
pause
