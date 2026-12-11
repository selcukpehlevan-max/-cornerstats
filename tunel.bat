@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Cornerstats - Cloudflare Tunnel

set "CF=cloudflared"
where cloudflared >nul 2>nul
if not errorlevel 1 goto have_cf
if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" set "CF=%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
if exist "%ProgramFiles%\cloudflared\cloudflared.exe" set "CF=%ProgramFiles%\cloudflared\cloudflared.exe"
:have_cf
"%CF%" --version >nul 2>nul
if errorlevel 1 (
    echo [HATA] cloudflared bulunamadi.
    echo        Indirme: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
    pause
    exit /b 1
)

powershell -NoProfile -Command "try { $r=Invoke-WebRequest -Uri 'http://127.0.0.1:8877/api/health' -UseBasicParsing -TimeoutSec 5; if ($r.StatusCode -ne 200) { exit 1 } } catch { exit 1 }" >nul 2>nul
if errorlevel 1 (
    echo [UYARI] Yerel sunucu 127.0.0.1:8877 adresinde yanit vermiyor.
    echo         Once baslat.bat ile sunucuyu acin, sonra bu dosyayi calistirin.
    echo.
    pause
    exit /b 2
)

echo cloudflared hazir: %CF%
echo.
echo Internetten erisim icin konsolda cikan https://....trycloudflare.com adresini kullanin.
echo Adres her baslatmada degisir. Bilgisayar ve sunucu acik kaldikca calisir.
echo Kapatmak icin Ctrl+C.
echo.
"%CF%" tunnel --url http://127.0.0.1:8877 --no-autoupdate
if errorlevel 1 (
    echo.
    echo [HATA] Tunel baslatilamadi.
    pause
)
endlocal
