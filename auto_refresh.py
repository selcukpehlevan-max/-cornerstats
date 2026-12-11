#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Otomatik Veri Yenileme Sistemi (Background Scraper)

Web sunucusu çalışırken arkaplanda koşullu veri kontrolü yapar.
- Her 6 saatte bir (veya kullanıcı ayarında) tüm CSV'leri kontrol eder
- 304 Not Modified dönerse → değişmedi, yenilik yok (yeniden indirme YOK)
- 200 OK ve yeni veri varsa → otomatik güncelleme
- Log dosyasına her işlemi kaydeder

Kullanım:
    background_scraper.bat (Windows'ta Windows Service veya scheduler ile)
    python auto_refresh.py      # Direkt arkaplanda çalıştır
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_PATH = LOG_DIR / "auto_refresh.log"
HTTP_META_PATH = BASE_DIR / "cache" / "http_meta.json"
SOURCE_LOG_PATH = BASE_DIR / "data" / "data_source_logs.json"

# Varsayılan ayarlar
DEFAULT_INTERVAL_HOURS = 6  # Aralık (saat)
MIN_INTERVAL_SECONDS = 3600  # Minimum 1 saat (rate limiting için)
MAX_CHECKED_AT_AGE_HOURS = 24  # En eski kontrol, 24 saatten büyükse tekrar dene

def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def now_local() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def log(msg: str) -> None:
    ts = now_local()
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass

def load_json_safe(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"checked_at": "", "files_checked": 0, "last_successful": None}

def save_json_atomic(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)

def is_recent_check(checked_at_str: str, hours_max: int = MAX_CHECKED_AT_AGE_HOURS) -> bool:
    if not checked_at_str:
        return False
    try:
        dt = datetime.fromisoformat(checked_at_str.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - dt
        return delta.total_seconds() <= hours_max * 3600
    except (ValueError, TypeError):
        return False

def should_check_http_meta(meta_path: Path) -> bool:
    meta = load_json_safe(meta_path)
    checked_at = meta.get("last_checked", "")
    if is_recent_check(checked_at):
        log(f"HTTP meta önbellek taze ({checked_at}) - kontrol gerekmiyor")
        return False
    return True

def run_scraper_force() -> tuple[bool, dict]:
    """Otomatik scraper'ı koşullu şekilde çalıştır."""
    result = {
        "timestamp": now_local(),
        "action": "auto_check",
        "status": None,
        "details": {},
    }
    
    try:
        log("Otomatik veri kontrolü başlatılıyor...")
        
        # Scraper'ı koşullu şekilde çalıştır (force=False = normal koşullu istek)
        proc = subprocess.run(
            [sys.executable, str(BASE_DIR / "scraper.py")],
            capture_output=True,
            text=True,
            timeout=300  # 5 dakika zaman sınırı
        )
        
        if proc.returncode == 0:
            result["status"] = "success"
            
            # Çıktıdan detayları çıkar
            output_lines = proc.stdout.strip().split("\n")
            details = []
            for line in output_lines[-20:]:  # Son 20 satırı al
                if ("downloaded" in line or "not_modified" in line):
                    if "OK" in line:
                        bytes_sent = line.split("(")[1].split(",")[0] if "(" in line else "?"
                        details.append(f"{bytes_sent} bayt yeni veri")
                    elif "not_modified" in line.lower():
                        details.append("304 - Değişmedi (yeniden indirme YOK)")
            result["details"] = details
            log(f"✓ Başarılı: {len(details)} işlem")
        else:
            error_msg = proc.stderr.strip() or proc.stdout.strip()[:200]
            result["status"] = "failed"
            result["error"] = f"hata kodu: {proc.returncode}\n{error_msg}"
            log(f"✗ HATA: {result['error']}")
            
    except subprocess.TimeoutExpired:
        result["status"] = "timeout"
        result["error"] = "Scraper zaman aşımına uğradı (5 dk)"
        log("⏱️ Zaman aşımı - scraper durduruldu")
    
    # Meta dosyasını güncelle
    save_json_atomic(HTTP_META_PATH, {
        "last_checked": now_utc(),
        "files_checked": result.get("details_count", 0),
        "auto_refreshed": result["status"] == "success",
    })
    
    return result

def main():
    parser = argparse.ArgumentParser(
        description="Otomatik veri yenileme sistemi (background scraper)"
    )
    parser.add_argument(
        "--interval", 
        type=int, 
        default=6, 
        help="İnterval saat (varsayılan: 6)"
    )
    parser.add_argument(
        "--min-hours",
        type=int,
        default=24,
        help="Min aralık (önceki kontrol en geç bu süre sonra tekrar dene - varsayılan: 24)"
    )
    parser.add_argument(
        "--once", 
        action="store_true", 
        help="Sadece bir kez çalıştır (scheduler için)"
    )
    args = parser.parse_args()
    
    log("=" * 60)
    log(f"Otomatik Veri Yenileme Sistemi")
    log(f"Aralık: {args.interval} saat")
    log(f"Minimum tekrar aralığı: {args.min_hours} saat")
    log("=" * 60)
    
    interval_seconds = args.interval * 3600
    
    if not args.once:
        log("⏳ Background modu aktif - döngü başlatılıyor...")
        log(f"Her {args.interval} saatte bir kontrol yapılacak.")
        
        while True:
            result = run_scraper_force()
            
            # Durum raporunu kaydet
            save_json_atomic(
                BASE_DIR / "data" / "auto_refresh_status.json",
                {
                    "timestamp": now_utc(),
                    "status": result["status"],
                    "details": result.get("details", []),
                    "next_check_in_minutes": interval_seconds // 60,
                    "error": result.get("error"),
                }
            )
            
            # Durum loguna ekle
            status_icon = "✓" if result["status"] == "success" else ("✗" if result["status"] == "failed" else "🔄")
            log(f"{status_icon} Son işlem: {result['status']}")
            
            # İnterval kadar bekle (minimum min_hours ile)
            wait_time = max(
                interval_seconds, 
                args.min_hours * 3600
            )
            log(f"🕐 Bekleniyor... {wait_time // 3600} saat ({wait_time // 60} dakika)")
            
            time.sleep(wait_time)
    else:
        # Tek seferli çalıştırma
        result = run_scraper_force()
        
        if result["status"] == "success":
            print("\n✅ Otomatik veri yenileme başarılı!")
            print(f"⏰ Sonraki kontrol: {args.interval} saat sonra")
        else:
            print(f"\n❌ Hata: {result.get('error', 'Bilinmeyen hata')}")
            if result["status"] != "failed":
                print("⚠️ Tekrar denemek ister misiniz? (python auto_refresh.py)")

if __name__ == "__main__":
    main()
