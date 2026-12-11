# -*- coding: utf-8 -*-
"""Cornerstats - ücretsiz açık veri indiricisi.

Kaynak: open-matchday (GitHub, herkese açık raw CSV).
API anahtarı, çerez, token, proxy veya gizli imza kullanılmaz.

- HTTP ETag / Last-Modified ile koşullu istek (304 ise yeniden indirmez)
- Lig listesi build_summary.json'dan keşfedilir
- 429 -> Retry-After'a uyar (tek deneme)
- 401/403 -> kaynak durdurulur, raporlanır; mevcut dosyalar korunur
- İndirilen her dosya başlık doğrulamasından geçer; bozuk dosya eskisinin
  üzerine yazılmaz.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from database import (
    DATA_DIR, LICENSE_NOTE, RAW_BASE, SEASON, SOURCE_REPO, SOURCE_URL,
)

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
RAW_DIR = CACHE_DIR / "raw"
LOG_DIR = BASE_DIR / "logs"
for _d in (CACHE_DIR, RAW_DIR, LOG_DIR, DATA_DIR):
    _d.mkdir(parents=True, exist_ok=True)

BUILD_URL = f"{RAW_BASE}/build_summary.json"
INDEX_URL = f"{RAW_BASE}/LEAGUE_INDEX.md"
USER_AGENT = "Cornerstats/1.0 (personal non-commercial dashboard; data: open-matchday)"
HTTP_META_PATH = CACHE_DIR / "http_meta.json"
BUILD_CACHE = CACHE_DIR / "build_summary.json"
INDEX_CACHE = CACHE_DIR / "LEAGUE_INDEX.md"
SOURCE_LOG_PATH = DATA_DIR / "data_source_logs.json"
MIN_INTERVAL = 0.35  # aynı hosta ardışık istekler arası nazik bekleme

OPENFOOTBALL = {
    "ENG_1_premier-league": "en.1",
    "ESP_1_la-liga": "es.1",
    "GER_1_bundesliga": "de.1",
    "ITA_1_serie-a": "it.1",
    "FRA_1_ligue-1": "fr.1",
}
OPENFOOTBALL_BASE = (
    "https://raw.githubusercontent.com/openfootball/football.json/master/2026-27"
)

RESULTS_FILE = f"results_{SEASON}.csv"
FIXTURES_FILE = f"fixtures_{SEASON}.csv"
RESULTS_HEADER = {
    "gw", "date", "time", "home", "away", "ft_home", "ft_away", "ft_result",
    "home_corners", "away_corners", "home_yellow", "away_yellow",
    "home_red", "away_red",
}
FIXTURES_HEADER = {"gw", "date", "time", "home", "away"}


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_local() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_json(path: Path, default):
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


class SourceBlocked(RuntimeError):
    pass


class Downloader:
    def __init__(self, force: bool = False, verbose: bool = True):
        self.force = force
        self.verbose = verbose
        self.meta = load_json(HTTP_META_PATH, {})
        self.entries: list[dict] = []
        self.stats = {
            "attempted": 0, "downloaded": 0, "not_modified": 0, "failed": 0,
            "not_found": 0, "blocked": 0, "total_bytes": 0,
        }
        self.blocked = False
        self._last_request = 0.0
        self.started = time.time()
        self._log_lines: list[str] = []

    # ------------------------------------------------------------------ utils
    def log(self, message: str) -> None:
        line = f"[{now_local()}] {message}"
        self._log_lines.append(line)
        if self.verbose:
            print(line, flush=True)

    def _throttle(self) -> None:
        delta = time.time() - self._last_request
        if delta < MIN_INTERVAL:
            time.sleep(MIN_INTERVAL - delta)
        self._last_request = time.time()

    def _request(self, url: str, conditional: bool = True):
        """(status, body|None, headers) döndürür. 304 -> status 'not_modified'."""
        if self.blocked:
            raise SourceBlocked("kaynak daha önce 401/403 ile durduruldu")
        cached = self.meta.get(url, {})
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/csv,application/json,text/plain,*/*",
            "Accept-Encoding": "identity",
        }
        if conditional and not self.force:
            if cached.get("etag"):
                headers["If-None-Match"] = cached["etag"]
            if cached.get("last_modified"):
                headers["If-Modified-Since"] = cached["last_modified"]

        attempt = 0
        while True:
            attempt += 1
            self._throttle()
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    body = resp.read()
                    hdrs = {k.lower(): v for k, v in resp.headers.items()}
                    return "ok", body, hdrs
            except urllib.error.HTTPError as exc:
                code = exc.code
                hdrs = {k.lower(): v for k, v in (exc.headers or {}).items()}
                if code == 304:
                    return "not_modified", None, hdrs
                if code == 429:
                    retry = hdrs.get("retry-after", "30")
                    try:
                        wait = min(max(int(float(retry)), 1), 120)
                    except ValueError:
                        wait = 30
                    if attempt == 1:
                        self.log(f"429 rate limit; Retry-After={wait}s bekleniyor")
                        time.sleep(wait)
                        continue
                    raise RuntimeError("429: Retry-After sonrası da limit devam ediyor")
                if code in (401, 403):
                    self.blocked = True
                    raise SourceBlocked(f"{code} erişim engeli: {url}")
                if code == 404:
                    return "not_found", None, hdrs
                if code >= 500 and attempt == 1:
                    time.sleep(2)
                    continue
                raise RuntimeError(f"HTTP {code}: {url}")
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt == 1:
                    time.sleep(2)
                    continue
                raise RuntimeError(f"ağ hatası: {exc}")

    def _record(self, entry: dict) -> None:
        self.entries.append(entry)
        self.stats["attempted"] += 1
        status = entry["status"]
        if status in self.stats:
            self.stats[status] += 1
        if entry.get("bytes"):
            self.stats["total_bytes"] += int(entry["bytes"])

    def _save_meta(self) -> None:
        write_json_atomic(HTTP_META_PATH, self.meta)

    # --------------------------------------------------------------- discovery
    def discover(self) -> tuple[list[dict], dict]:
        """Ligleri keşfeder. build_summary -> LEAGUE_INDEX -> önbellek sırası."""
        summary: Optional[dict] = None
        try:
            status, body, hdrs = self._request(BUILD_URL)
            if status == "ok" and body:
                data = json.loads(body.decode("utf-8-sig"))
                if isinstance(data.get("leagues"), list) and data["leagues"]:
                    summary = data
                    BUILD_CACHE.write_bytes(body)
                    self.meta[BUILD_URL] = {
                        "etag": hdrs.get("etag"),
                        "last_modified": hdrs.get("last-modified"),
                        "fetched_at": now_utc(),
                        "bytes": len(body),
                    }
                    self._record({
                        "url": BUILD_URL, "file": "build_summary.json",
                        "league": None, "kind": "discovery", "status": "downloaded",
                        "http_status": 200, "bytes": len(body),
                        "etag": hdrs.get("etag"), "last_modified": hdrs.get("last-modified"),
                        "checked_at": now_utc(),
                    })
            elif status == "not_modified":
                summary = load_json(BUILD_CACHE, None)
                self._record({
                    "url": BUILD_URL, "file": "build_summary.json",
                    "league": None, "kind": "discovery",
                    "status": "not_modified", "http_status": 304,
                    "etag": self.meta.get(BUILD_URL, {}).get("etag"),
                    "checked_at": now_utc(),
                })
            elif status == "not_found":
                self._record({
                    "url": BUILD_URL, "file": "build_summary.json",
                    "league": None, "kind": "discovery",
                    "status": "not_found", "http_status": 404,
                    "checked_at": now_utc(),
                })
                self.log("build_summary.json bulunamadı; önbellek denenecek")
        except SourceBlocked as exc:
            self.log(f"Keşif durduruldu: {exc}")
        except Exception as exc:  # noqa: BLE001
            self.log(f"build_summary indirilemedi: {exc}")

        if not summary:
            summary = load_json(BUILD_CACHE, None)
            if summary:
                self.log("build_summary.json önbellekten kullanılıyor")

        leagues: list[dict] = []
        if summary:
            for item in summary.get("leagues", []):
                folder = str(item.get("folder", "")).replace("data/", "").strip("/")
                if not folder:
                    continue
                leagues.append({
                    "folder": folder,
                    "name": item.get("league") or folder,
                    "results": int(item.get("results") or 0),
                    "fixtures": int(item.get("fixtures") or 0),
                    "latest": item.get("latest"),
                })

        if not leagues:
            leagues = self._discover_from_index()

        if not leagues:
            # Son çare: önceki indirmelerin klasörleri (yalnızca gerçek dosyalar)
            for p in sorted(RAW_DIR.glob("*/")):
                if (p / RESULTS_FILE).exists():
                    leagues.append({
                        "folder": p.name, "name": p.name,
                        "results": 0, "fixtures": 0, "latest": None,
                    })
            if leagues:
                self.log("Lig listesi yerel önbellekten türetildi")

        return leagues, (summary or {})

    def _discover_from_index(self) -> list[dict]:
        try:
            status, body, hdrs = self._request(INDEX_URL)
            if status == "ok" and body:
                INDEX_CACHE.write_bytes(body)
                self.meta[INDEX_URL] = {
                    "etag": hdrs.get("etag"),
                    "last_modified": hdrs.get("last-modified"),
                    "fetched_at": now_utc(),
                }
            elif status == "not_modified":
                body = INDEX_CACHE.read_bytes() if INDEX_CACHE.exists() else b""
            else:
                body = INDEX_CACHE.read_bytes() if INDEX_CACHE.exists() else b""
        except Exception as exc:  # noqa: BLE001
            self.log(f"LEAGUE_INDEX erişilemedi: {exc}")
            body = INDEX_CACHE.read_bytes() if INDEX_CACHE.exists() else b""

        if not body:
            return []
        text = body.decode("utf-8-sig", errors="replace")
        out = []
        for m in re.finditer(
            r"^\|\s*`([A-Z0-9_]+_[^`]+)`\s*\|\s*([^|]+?)\s*\|", text, re.M
        ):
            folder, name = m.group(1), m.group(2).strip()
            out.append({"folder": folder, "name": name, "results": 0,
                        "fixtures": 0, "latest": None})
        if out:
            self.log(f"LEAGUE_INDEX.md'den {len(out)} lig keşfedildi")
        return out

    # --------------------------------------------------------------- downloads
    def _validate_csv(self, body: bytes, kind: str) -> tuple[bool, int, str]:
        try:
            text = body.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            return False, 0, f"UTF-8 çözülemedi: {exc}"
        if "<html" in text[:500].lower():
            return False, 0, "HTML yanıtı (CSV değil)"
        reader = csv.reader(io.StringIO(text))
        try:
            header = next(reader)
        except StopIteration:
            return False, 0, "boş dosya"
        cols = {c.strip().lstrip("\ufeff") for c in header}
        required = RESULTS_HEADER if kind == "results" else FIXTURES_HEADER
        missing = required - cols
        if missing:
            return False, 0, f"eksik sütunlar: {sorted(missing)}"
        rows = 0
        for row in reader:
            if row and any(cell.strip() for cell in row):
                rows += 1
        return True, rows, ""

    def download_file(self, league: dict, kind: str) -> Optional[Path]:
        folder = league["folder"]
        filename = RESULTS_FILE if kind == "results" else FIXTURES_FILE
        url = f"{RAW_BASE}/data/{folder}/{filename}"
        dest = RAW_DIR / folder / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "url": url, "file": f"{folder}/{filename}", "league": league["name"],
            "kind": kind, "checked_at": now_utc(),
        }
        try:
            status, body, hdrs = self._request(url)
        except SourceBlocked as exc:
            entry.update({"status": "blocked", "error": str(exc)})
            self.stats["attempted"] += 1
            self.stats["blocked"] += 1
            self.entries.append(entry)
            raise
        except Exception as exc:  # noqa: BLE001
            entry.update({"status": "failed", "error": str(exc)})
            self.stats["attempted"] += 1
            self.stats["failed"] += 1
            self.entries.append(entry)
            self.log(f"HATA {folder}/{filename}: {exc}")
            return None

        self.stats["attempted"] += 1
        if status == "not_modified":
            cached = self.meta.get(url, {})
            entry.update({
                "status": "not_modified", "http_status": 304,
                "etag": cached.get("etag"),
                "last_modified": cached.get("last_modified"),
                "bytes": cached.get("bytes"),
                "rows": cached.get("rows"),
                "downloaded_at": cached.get("fetched_at"),
            })
            self.stats["not_modified"] += 1
            self.entries.append(entry)
            return dest if dest.exists() else None

        if status == "not_found":
            entry.update({"status": "not_found", "http_status": 404})
            self.stats["not_found"] += 1
            self.entries.append(entry)
            self.log(f"YOK {folder}/{filename} (404) - mevcut dosya korunuyor")
            return None

        ok, rows, error = self._validate_csv(body, kind)
        if not ok:
            entry.update({"status": "failed", "http_status": 200,
                          "error": f"doğrulama: {error}"})
            self.stats["failed"] += 1
            self.entries.append(entry)
            self.log(f"GEÇERSİZ {folder}/{filename}: {error}")
            return None

        tmp = dest.with_suffix(".csv.tmp")
        tmp.write_bytes(body)
        os.replace(tmp, dest)
        sha = hashlib.sha256(body).hexdigest()
        self.meta[url] = {
            "etag": hdrs.get("etag"),
            "last_modified": hdrs.get("last-modified"),
            "fetched_at": now_utc(),
            "bytes": len(body),
            "rows": rows,
            "sha256": sha,
        }
        entry.update({
            "status": "downloaded", "http_status": 200,
            "etag": hdrs.get("etag"),
            "last_modified": hdrs.get("last-modified"),
            "bytes": len(body), "rows": rows, "sha256": sha,
            "downloaded_at": now_utc(),
        })
        self.stats["downloaded"] += 1
        self.stats["total_bytes"] += len(body)
        self.entries.append(entry)
        self.log(f"OK  {folder}/{filename} ({rows} satır, {len(body)} bayt)")
        return dest

    # ------------------------------------------------- openfootball (opsiyonel)
    def openfootball_probe(self, league: dict) -> None:
        """Yalnızca fikstürü hiç olmayan büyük ligler için eksik tamamlama.

        openfootball/football.json AÇIK kaynağı denenir. Bulunamazsa hiçbir
        veri uydurulmaz; sadece loga 'kaynak yok' yazılır.
        """
        folder = league["folder"]
        slug = OPENFOOTBALL.get(folder)
        if not slug:
            return
        outdir = CACHE_DIR / "openfootball"
        outdir.mkdir(parents=True, exist_ok=True)
        dest = outdir / f"{folder}.json"
        if dest.exists():
            return
        url = f"{OPENFOOTBALL_BASE}/{slug}.json"
        try:
            status, body, hdrs = self._request(url)
        except Exception as exc:  # noqa: BLE001
            self._record({
                "url": url, "file": f"openfootball/{folder}.json",
                "league": league["name"], "kind": "openfootball",
                "status": "failed", "error": str(exc), "checked_at": now_utc(),
            })
            return
        if status != "ok" or not body:
            self._record({
                "url": url, "file": f"openfootball/{folder}.json",
                "league": league["name"], "kind": "openfootball",
                "status": "not_found" if status == "not_found" else "not_modified",
                "http_status": 404 if status == "not_found" else 304,
                "checked_at": now_utc(),
            })
            return
        try:
            data = json.loads(body.decode("utf-8-sig"))
            matches = data.get("matches") or []
            norm = []
            for m in matches:
                date = (m.get("date") or "")[:10]
                home, away = m.get("home"), m.get("away")
                if not (date and home and away):
                    continue
                norm.append({"date": date, "time": (m.get("time") or "")[:5],
                             "home": home, "away": away,
                             "score": (m.get("score") or {}).get("ft")})
            if not norm:
                raise ValueError("kullanılabilir maç yok")
            write_json_atomic(dest, {
                "source": url, "league": league["name"],
                "fetched_at": now_utc(), "matches": norm,
            })
            self._record({
                "url": url, "file": f"openfootball/{folder}.json",
                "league": league["name"], "kind": "openfootball",
                "status": "downloaded", "http_status": 200,
                "rows": len(norm), "bytes": len(body),
                "checked_at": now_utc(),
            })
        except Exception as exc:  # noqa: BLE001
            self._record({
                "url": url, "file": f"openfootball/{folder}.json",
                "league": league["name"], "kind": "openfootball",
                "status": "failed", "error": str(exc), "checked_at": now_utc(),
            })

    # --------------------------------------------------------------------- run
    def run(self, max_leagues: Optional[int] = None) -> dict:
        self.log("open-matchday açık veri deposu keşfediliyor...")
        leagues, summary = self.discover()
        if max_leagues:
            leagues = leagues[:max_leagues]
        if not leagues:
            self.log("HATA: Hiçbir lig keşfedilemedi. İnternet veya önbellek yok.")
            self._write_logs(summary, leagues, error="lig listesi boş")
            return self.last_report

        self.log(f"{len(leagues)} lig keşfedildi. CSV dosyaları kontrol ediliyor...")
        ok_leagues: list[str] = []
        for i, league in enumerate(leagues, 1):
            if self.blocked:
                self.log("Kaynak 401/403 verdiği için indirme durduruldu.")
                break
            self.log(f"[{i}/{len(leagues)}] {league['name']}")
            got_results = self.download_file(league, "results")
            got_fixtures = self.download_file(league, "fixtures")
            if got_results or (RAW_DIR / league["folder"] / RESULTS_FILE).exists():
                ok_leagues.append(league["folder"])
            if not got_fixtures and not (
                RAW_DIR / league["folder"] / FIXTURES_FILE
            ).exists():
                self.openfootball_probe(league)

        self._save_meta()
        self._write_logs(summary, leagues)
        self.log(
            f"Bitti: {self.stats['downloaded']} indirildi, "
            f"{self.stats['not_modified']} değişmedi, "
            f"{self.stats['failed']} hata, {self.stats['not_found']} 404, "
            f"{self.stats['total_bytes']} bayt"
        )
        self.last_report["ok_leagues"] = ok_leagues
        return self.last_report

    def _write_logs(self, summary: dict, leagues: list[dict],
                    error: Optional[str] = None) -> None:
        previous = load_json(SOURCE_LOG_PATH, {})
        prev_entries = {
            e.get("url"): e for e in previous.get("entries", [])
            if isinstance(e, dict)
        }
        merged = []
        for e in self.entries:
            old = prev_entries.get(e.get("url"), {})
            if e["status"] in ("not_modified", "failed", "blocked") and old:
                e.setdefault("downloaded_at", old.get("downloaded_at"))
                e.setdefault("rows", old.get("rows"))
                e.setdefault("bytes", old.get("bytes"))
            merged.append(e)

        successful = [e for e in merged if e["status"] in ("downloaded", "not_modified")]
        self.last_report = {
            "updated_at": now_utc(),
            "source_repo": SOURCE_URL,
            "source_repo_slug": SOURCE_REPO,
            "season": SEASON,
            "license": LICENSE_NOTE,
            "build_generated_utc": summary.get("generated_utc") if summary else None,
            "discovered_leagues": len(leagues),
            "files_ok": len(successful),
            "summary": dict(self.stats),
            "elapsed_sec": round(time.time() - self.started, 1),
            "error": error,
            "entries": merged,
        }
        # Önceki başarılı indirme bilgisini kaybetmemek için entry'leri tut.
        write_json_atomic(SOURCE_LOG_PATH, self.last_report)
        try:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            (LOG_DIR / f"scraper_{stamp}.log").write_text(
                "\n".join(self._log_lines) + "\n", encoding="utf-8"
            )
        except OSError:
            pass


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Cornerstats ücretsiz veri indiricisi")
    parser.add_argument("--force", action="store_true", help="koşullu isteği atla")
    parser.add_argument("--max-leagues", type=int, default=None,
                        help="test için ilk N lig")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    dl = Downloader(force=args.force, verbose=not args.quiet)
    report = dl.run(max_leagues=args.max_leagues)
    summary = report.get("summary", {})
    if summary.get("downloaded", 0) == 0 and summary.get("not_modified", 0) == 0:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
