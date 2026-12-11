@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Cornerstats - Acik Veri Terminali
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"

echo ============================================================
echo   CORNERSTATS - acik veri korner analiz terminali
echo   API anahtari yok - ucretli servis yok - demo veri yok
echo ============================================================
echo.

rem ---------------------------------------------------------- Python
set "PY="
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo [HATA] Python bulunamadi.
    echo        https://www.python.org/downloads/ adresinden Python 3.9+
    echo        kurun ve "Add python.exe to PATH" secenegini isaretleyin.
    echo.
    pause
    exit /b 1
)
%PY% -c "import sys; print('Python', sys.version.split()[0]); raise SystemExit(0 if sys.version_info >= (3, 9) else 1)"
if errorlevel 1 (
    echo [HATA] Python 3.9 veya daha yeni bir surum gerekli.
    pause
    exit /b 1
)
echo.

rem ---------------------------------------------------------- klasorler
for %%D in (data cache cache\raw logs assets) do (
    if not exist "%%D" mkdir "%%D"
)

rem ---------------------------------------------------------- 1) indirme
echo [1/5] Acik kaynak CSV dosyalari kontrol ediliyor...
%PY% scraper.py
if errorlevel 1 (
    if exist "cache\raw" (
        echo [UYARI] Indirme tamamlanamadi; mevcut dogrulanmis onbellek kullanilacak.
        echo         Kaynak 401/403 verdiyse indirme bilerek durduruldu.
    ) else (
        echo [HATA] Kaynak indirilemedi ve yerel onbellek yok.
        echo        Internet baglantisini kontrol edip tekrar deneyin.
        pause
        exit /b 2
    )
)
echo.

rem ---------------------------------------------------------- 2) SQLite + JSON
echo [2/5] CSV -\^> SQLite ve JSON disa aktarimi...
%PY% ingest.py
if errorlevel 1 (
    echo [HATA] Veri alimi tamamlanamadi. data\cornerstats.db olusmadi.
    pause
    exit /b 3
)
echo.

rem ---------------------------------------------------------- 3) testler
echo [3/5] Otomatik testler (gercek veriyle)...
%PY% test_cornerstats.py
if errorlevel 1 (
    echo [UYARI] Bazi testler basarisiz. Ayrinti: data\test_report.json
) else (
    echo [OK] Tum testler gecti. Ayrinti: data\test_report.json
)
echo.

rem ---------------------------------------------------------- 4) rapor
echo [4/5] Analitik rapor ve walk-forward geri test...
%PY% analytics.py --report
if errorlevel 1 (
    echo [UYARI] Analitik rapor uretilemedi; sunucu mevcut veriyle acilacak.
)
echo.

rem ---------------------------------------------------------- 5) sunucu
echo [5/5] Yerel sunucu baslatiliyor (varsayilan port 8877)...
echo       Tarayici otomatik acilacak. Kapatmak icin Ctrl+C.
echo.
%PY% server.py
if errorlevel 1 (
    echo.
    echo [HATA] Sunucu beklenmedik sekilde kapandi.
    pause
)
endlocal
