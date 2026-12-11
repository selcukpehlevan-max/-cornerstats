# -*- coding: utf-8 -*-
"""Cornerstats - yerel web sunucusu (yalnızca standart kütüphane).

API'ler doğrudan SQLite verisinden beslenir. Dış servis, API anahtarı veya
CDN gerekmez. Varsayılan adres: http://127.0.0.1:8877
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import socket
import sys
import threading
import traceback
import webbrowser
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from database import DB_PATH, SEASON, SOURCE_URL, connect, init_db
from analytics import Analytics

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
AUTO_REFRESH_STATUS_FILE = BASE_DIR / "data" / "auto_refresh_status.json"
LOCK = threading.RLock()
DEFAULT_PORT = int(os.environ.get("CS_PORT", "8877"))
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Service:
    def __init__(self):
        conn = connect(check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=15000")
        init_db(conn)
        self.conn = conn
        self.analytics = Analytics(conn)

    def warm(self):
        with LOCK:
            try:
                self.analytics.performance()
                self.analytics.bootstrap()
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    # ------------------------------------------------------------------ helpers
    def _league(self, params: dict) -> str:
        league = (params.get("league") or ["all"])[0]
        if league != "all" and league not in self.analytics.leagues:
            raise ApiError("bilinmeyen lig", 400)
        return league

    def _threshold(self, params: dict) -> int:
        raw = (params.get("threshold") or ["4"])[0]
        try:
            value = int(raw)
        except ValueError:
            raise ApiError("threshold 3-8 arası olmalı", 400)
        if not 3 <= value <= 8:
            raise ApiError("threshold 3-8 arası olmalı", 400)
        return value

    def _limit(self, params: dict, default: int = 20, maximum: int = 500) -> int:
        try:
            value = int((params.get("limit") or [str(default)])[0])
        except ValueError:
            raise ApiError("limit sayı olmalı", 400)
        return max(1, min(maximum, value))

    def _scope(self, params: dict) -> str:
        scope = (params.get("scope") or ["overall"])[0]
        if scope not in ("overall", "home", "away"):
            raise ApiError("scope overall|home|away olmalı", 400)
        return scope

    def _date(self, params: dict, default: str | None = None):
        raw = (params.get("date") or [default or ""])[0]
        if raw and not DATE_RE.match(raw):
            raise ApiError("tarih YYYY-MM-DD olmalı", 400)
        try:
            if raw:
                date.fromisoformat(raw)
        except ValueError:
            raise ApiError("geçersiz tarih", 400)
        return raw or None

    # --------------------------------------------------------------------- api helpers
    def _bg_load_status(self) -> dict:
        """Arka plan status JSON'ü oku (varsayılan idle)"""
        try:
            if AUTO_REFRESH_STATUS_FILE.exists():
                return json.loads(AUTO_REFRESH_STATUS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        # Varsayılan: 6 saat sonrası timestamp oluştur (en az 24 saat son kontrolden beri)
        import time
        six_hours_later = int(time.time()) + (6 * 3600)  # 6 saat sonrası timestamp
        return {
            "status": "idle",
            "next_check": six_hours_later,
            "enabled": False,
            "last_run_at": None,
        }

    def _bg_save_status(self, data: dict):
        """Arka plan status JSON'ünü yaz"""
        AUTO_REFRESH_STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        AUTO_REFRESH_STATUS_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    # --------------------------------------------------------------------- api
    def api(self, name: str, params: dict) -> dict:
        a = self.analytics
        with LOCK:
            if name == "bootstrap":
                return a.bootstrap()
            if name == "overview":
                return a.overview(self._league(params), self._threshold(params))
            if name == "table":
                return a.table(self._league(params), self._scope(params),
                               self._threshold(params))
            if name == "toplist":
                return a.toplist(self._league(params), self._scope(params),
                                 self._threshold(params),
                                 self._limit(params, 20, 100))
            if name == "daily":
                return a.daily(self._date(params, a.today) or a.today,
                               self._league(params), self._threshold(params))
            if name == "potential":
                return {
                    "rows": a.potential_rows(self._league(params),
                                             self._threshold(params),
                                             self._limit(params, 200, 500)),
                    "note": (
                        "Potansiyel puanı 0-100 ölçeğinde geçmiş korner "
                        "ortalamalarına dayanır; olasılık veya garanti değildir."
                    ),
                }
            if name == "over":
                line_raw = (params.get("line") or ["8.5"])[0]
                if line_raw not in ("8.5", "7.5"):
                    raise ApiError("line 8.5 veya 7.5 olmalı", 400)
                return a.over_rows(float(line_raw), self._league(params),
                                   self._threshold(params),
                                   self._limit(params, 200, 500))
            if name in ("first-half", "firsthalf"):
                return a.first_half(self._league(params), self._threshold(params))
            if name == "cards":
                return a.cards(self._league(params), self._threshold(params))
            if name == "combos":
                return a.combos(self._league(params), self._threshold(params),
                                self._limit(params, 60, 200))
            if name == "trends":
                return a.trends(self._league(params), self._threshold(params),
                                self._limit(params, 120, 300))
            if name == "performance":
                return a.performance()
            if name == "team":
                folder = (params.get("folder") or [""])[0]
                team = (params.get("name") or [""])[0]
                if not folder or not team:
                    raise ApiError("folder ve name gerekli", 400)
                data = a.team_detail(folder, team, self._threshold(params))
                if data.get("error"):
                    raise ApiError(data["error"], 404)
                return data
            if name == "match":
                match_id = (params.get("id") or [""])[0]
                if not match_id:
                    raise ApiError("id gerekli", 400)
                data = a.match_detail(match_id, self._threshold(params))
                if data.get("error"):
                    raise ApiError(data["error"], 404)
                return data
            if name == "sources":
                return a.sources()
            if name == "search":
                q = (params.get("q") or [""])[0].strip()
                league = self._league(params)
                if len(q) < 2:
                    return {"teams": [], "matches": []}
                like = f"%{q}%"
                team_rows = self.conn.execute(
                    "SELECT t.name, t.folder, l.name AS league_name "
                    "FROM teams t LEFT JOIN leagues l ON l.folder=t.folder "
                    "WHERE t.name LIKE ? AND (?='all' OR t.folder=?) "
                    "ORDER BY t.name LIMIT 12",
                    (like, league, league),
                ).fetchall()
                match_rows = self.conn.execute(
                    "SELECT m.id, m.date, m.time, m.home, m.away, m.folder, "
                    "m.status, l.name AS league_name FROM matches m "
                    "LEFT JOIN leagues l ON l.folder=m.folder "
                    "WHERE (m.home LIKE ? OR m.away LIKE ?) "
                    "AND (?='all' OR m.folder=?) "
                    "AND (m.status='fixture' OR m.date >= ?) "
                    "ORDER BY m.date LIMIT 10",
                    (like, like, league, league, a.today),
                ).fetchall()
                return {
                    "teams": [dict(r) for r in team_rows],
                    "matches": [dict(r) for r in match_rows],
                }
            if name == "health":
                return {
                    "ok": True, "season": SEASON, "today": date.today().isoformat(),
                    "leagues": len(a.leagues), "db": str(DB_PATH),
                }
            if name == "auto-refresh-status":
                # Arka plan durumunu kontrol et ve status'u döndür
                status_file = AUTO_REFRESH_STATUS_FILE
                
                def load_bg_status():
                    """Arka plan status JSON'ü oku (varsayılan idle)"""
                    try:
                        if status_file.exists():
                            return json.loads(status_file.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                    today = date.today()
                    six_hours_later = today.replace(hour=6, minute=0, second=0, microsecond=0) + timedelta(hours=6)
                    return {
                        "status": "idle",
                        "next_check": int(six_hours_later.timestamp() * 1000),
                        "enabled": False,
                        "last_run_at": None,
                    }

                def save_bg_status(data):
                    """Arka plan status JSON'ünü yaz"""
                    status_file.parent.mkdir(parents=True, exist_ok=True)
                    status_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

                # Status dosyası varsa oku yoksa varsayılan oluştur
                if status_file.exists():
                    status_data = load_bg_status()
                else:
                    today = date.today()
                    six_hours_later = today.replace(hour=6, minute=0, second=0, microsecond=0) + timedelta(hours=6)
                    status_data = {
                        "status": "idle",
                        "next_check": int(six_hours_later.timestamp() * 1000),
                        "enabled": False,
                        "last_run_at": None,
                    }
                    save_bg_status(status_data)

                # Eğer enabled True ise kontrol zamanını ayarla
                if status_data.get("enabled", False):
                    now = date.today()
                    next_check_ts = status_data.get("next_check", 0) / 1000
                    now_timestamp = now.timestamp()

                    # Kontrol zamanı gelmediyse status'u idle bırak
                    if now_timestamp < next_check_ts:
                        status_data["status"] = "idle"
                    else:
                        # Kontrol zamanı geldi - son durumu kaydet ve idle kal
                        last_run_at = status_data.get("last_run_at")
                        save_bg_status({**status_data})

                return {"status": status_data.get("status", "idle"), "next_check": status_data.get("next_check")}

            raise ApiError("bilinmeyen API", 404)


SERVICE: Service | None = None


class Handler(BaseHTTPRequestHandler):
    server_version = "Cornerstats/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # sessiz, konsolu kirletme
        pass

    def _send(self, status: int, body: bytes, content_type: str,
              extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, data, status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8",
                   {"Cache-Control": "no-store"})

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        params = parse_qs(parsed.query)
        try:
            if path.startswith("/api/"):
                name = path[5:].strip("/")
                if SERVICE is None:
                    raise ApiError("sunucu hazır değil", 503)
                self._json(SERVICE.api(name, params))
                return
            if path in ("/", "/index.html"):
                self._serve_file(BASE_DIR / "index.html", "text/html; charset=utf-8")
                return
            if path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
                return
            if path.startswith("/assets/"):
                rel = path[len("/assets/"):]
                candidate = (ASSETS_DIR / rel).resolve()
                if ASSETS_DIR.resolve() not in candidate.parents:
                    raise ApiError("yasak yol", 403)
                if not candidate.is_file():
                    raise ApiError("dosya yok", 404)
                mime = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
                if candidate.suffix in (".css", ".js"):
                    mime += "; charset=utf-8"
                self._serve_file(candidate, mime)
                return
            raise ApiError("sayfa yok", 404)
        except ApiError as exc:
            if path.startswith("/api/"):
                self._json({"error": str(exc)}, exc.status)
            else:
                self._send(exc.status, str(exc).encode("utf-8"),
                           "text/plain; charset=utf-8")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            if path.startswith("/api/"):
                self._json({"error": f"sunucu hatası: {exc}"}, 500)
            else:
                self._send(500, b"Sunucu hatasi", "text/plain; charset=utf-8")

    def _serve_file(self, path: Path, mime: str):
        try:
            body = path.read_bytes()
        except OSError:
            raise ApiError("dosya okunamadı", 404)
        self._send(200, body, mime, {"Cache-Control": "no-cache"})


def find_port(start: int) -> int:
    # SO_REUSEADDR KULLANMA: Windows'ta 0.0.0.0 üzerinde dinleyen başka bir
    # uygulama varken aynı portu "boş" sanmaya yol açar.
    for port in range(start, start + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("boş port bulunamadı")


class QuietHTTPServer(ThreadingHTTPServer):
    """Tarayıcı bağlantıyı kapatınca gereksiz iz sürme çıktısı üretme."""

    daemon_threads = True

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)


def main(argv=None) -> int:
    global SERVICE
    parser = argparse.ArgumentParser(description="Cornerstats yerel sunucu")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    if not DB_PATH.exists():
        print("HATA: data/cornerstats.db yok. Önce baslat.bat / ingest.py çalıştırın.")
        return 2

    SERVICE = Service()
    threading.Thread(target=SERVICE.warm, daemon=True).start()

    port = int(os.environ["PORT"]) if os.environ.get("PORT") else find_port(args.port)
    server = QuietHTTPServer((os.environ.get("HOST", "127.0.0.1"), port), Handler)
    url = f"http://127.0.0.1:{port}/"
    counts = SERVICE.analytics.conn.execute(
        "SELECT "
        "(SELECT COUNT(1) FROM leagues) AS l, "
        "(SELECT COUNT(1) FROM matches WHERE status='finished') AS f, "
        "(SELECT COUNT(1) FROM matches WHERE status='fixture' AND date>=?) AS x",
        (SERVICE.analytics.today,),
    ).fetchone()
    print("=" * 64)
    print("  CORNERSTATS  |  ücretsiz açık veri terminali")
    print(f"  {counts['l']} lig · {counts['f']} sonuç · {counts['x']} fikstür")
    print(f"  Kaynak: {SOURCE_URL}")
    print(f"  Adres : {url}")
    print("  Kapatmak için bu pencerede Ctrl+C")
    print("=" * 64)
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatıldı.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
