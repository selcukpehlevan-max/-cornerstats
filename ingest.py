# -*- coding: utf-8 -*-
"""Cornerstats - CSV -> SQLite veri alımı ve JSON dışa aktarımı.

Gerçek kaynak dosyalarını doğrular, normalize eder ve veritabanına yazar.
Kaynakta boş olan istatistikler NULL kalır. Önceki geçerli veriler, yeni
dosya bozuk/eksik olduğunda silinmez.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from database import (
    DATA_DIR, DB_PATH, RAW_BASE, SEASON, SOURCE_REPO, SOURCE_URL,
    connect, db_counts, delete_orphan_fixtures, get_or_create_team,
    get_meta, init_db, load_finished, load_fixtures, load_leagues,
    set_meta, upsert_league, upsert_match,
)

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "cache" / "raw"
OPENFOOTBALL_DIR = BASE_DIR / "cache" / "openfootball"
BUILD_CACHE = BASE_DIR / "cache" / "build_summary.json"
SOURCE_LOG = DATA_DIR / "data_source_logs.json"
QUALITY_PATH = DATA_DIR / "quality_report.json"
MATCHES_JSON = DATA_DIR / "matches.json"
FIXTURES_JSON = DATA_DIR / "fixtures.json"

RESULTS_FILE = f"results_{SEASON}.csv"
FIXTURES_FILE = f"fixtures_{SEASON}.csv"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INT_RE = re.compile(r"^-?\d+$")


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def load_json(path: Path, default):
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write_json_atomic(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    tmp.replace(path)


def parse_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or not INT_RE.match(text):
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_date(value: Any) -> Optional[str]:
    text = (str(value) if value is not None else "").strip()
    if not DATE_RE.match(text):
        return None
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return text
    except ValueError:
        return None


def clean_text(value: Any) -> str:
    return (str(value) if value is not None else "").strip()


def match_id(folder: str, date_s: str, home: str, away: str) -> str:
    key = f"{folder}|{date_s}|{home}|{away}".lower()
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]


def read_csv(path: Path) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    errors: list[str] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames or "date" not in reader.fieldnames:
                return [], [f"{path.name}: geçersiz başlık"]
            for idx, row in enumerate(reader, start=2):
                if not any((v or "").strip() for v in row.values()):
                    continue
                rows.append(row)
    except OSError as exc:
        errors.append(f"{path}: okunamadı ({exc})")
    except UnicodeDecodeError as exc:
        errors.append(f"{path}: UTF-8 hatası ({exc})")
    return rows, errors


def league_names() -> dict[str, str]:
    summary = load_json(BUILD_CACHE, {})
    out = {}
    for item in summary.get("leagues", []):
        folder = str(item.get("folder", "")).replace("data/", "").strip("/")
        if folder:
            out[folder] = item.get("league") or folder
    return out


def pretty_name(folder: str) -> str:
    parts = folder.split("_", 2)
    slug = parts[-1] if parts else folder
    return slug.replace("-", " ").title()


def insert_finished(conn, folder: str, row: dict, now: str,
                    source_url: str) -> tuple[bool, Optional[str]]:
    date_s = parse_date(row.get("date"))
    home = clean_text(row.get("home"))
    away = clean_text(row.get("away"))
    if not date_s or not home or not away:
        return False, "tarih/takım eksik"
    ft_home = parse_int(row.get("ft_home"))
    ft_away = parse_int(row.get("ft_away"))
    if ft_home is None or ft_away is None:
        return False, "skor eksik"
    ft_result = clean_text(row.get("ft_result")) or (
        "H" if ft_home > ft_away else "A" if ft_away > ft_home else "D"
    )
    if ft_result not in ("H", "D", "A"):
        ft_result = "H" if ft_home > ft_away else "A" if ft_away > ft_home else "D"

    hid = get_or_create_team(conn, folder, home)
    aid = get_or_create_team(conn, folder, away)
    data = {
        "id": match_id(folder, date_s, home, away),
        "folder": folder, "season": SEASON,
        "gw": parse_int(row.get("gw")),
        "date": date_s,
        "time": clean_text(row.get("time")) or None,
        "home": home, "away": away,
        "home_team_id": hid, "away_team_id": aid,
        "status": "finished",
        "ft_home": ft_home, "ft_away": ft_away, "ft_result": ft_result,
        "ht_home": parse_int(row.get("ht_home")),
        "ht_away": parse_int(row.get("ht_away")),
        "home_shots": parse_int(row.get("home_shots")),
        "away_shots": parse_int(row.get("away_shots")),
        "home_target": parse_int(row.get("home_target")),
        "away_target": parse_int(row.get("away_target")),
        "home_fouls": parse_int(row.get("home_fouls")),
        "away_fouls": parse_int(row.get("away_fouls")),
        "home_corners": parse_int(row.get("home_corners")),
        "away_corners": parse_int(row.get("away_corners")),
        "home_corners_1h": parse_int(row.get("home_corners_1h")),
        "away_corners_1h": parse_int(row.get("away_corners_1h")),
        "home_corners_2h": parse_int(row.get("home_corners_2h")),
        "away_corners_2h": parse_int(row.get("away_corners_2h")),
        "home_yellow": parse_int(row.get("home_yellow")),
        "away_yellow": parse_int(row.get("away_yellow")),
        "home_red": parse_int(row.get("home_red")),
        "away_red": parse_int(row.get("away_red")),
        "goal_minutes": clean_text(row.get("goal_minutes")) or None,
        "provider": clean_text(row.get("source")) or None,
        "source_url": source_url,
        "first_seen": now, "updated_at": now,
    }
    upsert_match(conn, data)
    return True, None


def insert_fixture(conn, folder: str, row: dict, now: str,
                   source_url: str, provider: str = "fixturedl",
                   status: str = "fixture") -> tuple[bool, Optional[str]]:
    date_s = parse_date(row.get("date"))
    home = clean_text(row.get("home"))
    away = clean_text(row.get("away"))
    if not date_s or not home or not away:
        return False, "tarih/takım eksik"
    hid = get_or_create_team(conn, folder, home)
    aid = get_or_create_team(conn, folder, away)
    data = {
        "id": match_id(folder, date_s, home, away),
        "folder": folder, "season": SEASON,
        "gw": parse_int(row.get("gw")),
        "date": date_s,
        "time": clean_text(row.get("time")) or None,
        "home": home, "away": away,
        "home_team_id": hid, "away_team_id": aid,
        "status": status,
        "provider": provider,
        "source_url": source_url,
        "first_seen": now, "updated_at": now,
    }
    if status == "finished":
        ft_home = parse_int(row.get("ft_home"))
        ft_away = parse_int(row.get("ft_away"))
        if ft_home is None or ft_away is None:
            return False, "skor eksik"
        data.update({
            "ft_home": ft_home, "ft_away": ft_away,
            "ft_result": "H" if ft_home > ft_away else "A" if ft_away > ft_home else "D",
        })
    upsert_match(conn, data)
    return True, None


def ingest_league(conn, folder: str, name: str, today: str,
                  errors: list[dict]) -> dict:
    """Bir ligin iki CSV'sini işler. Dosya yoksa mevcut veri korunur."""
    now = now_utc()
    results_url = f"{RAW_BASE}/data/{folder}/{RESULTS_FILE}"
    fixtures_url = f"{RAW_BASE}/data/{folder}/{FIXTURES_FILE}"
    upsert_league(conn, folder, name, results_url, fixtures_url, now)

    outcome = {
        "folder": folder, "name": name,
        "results_file": False, "fixtures_file": False,
        "results_rows": 0, "fixtures_rows": 0,
        "inserted_results": 0, "inserted_fixtures": 0,
        "skipped": 0, "invalid": 0, "deleted_fixtures": 0,
        "openfootball_used": False,
    }

    rpath = RAW_DIR / folder / RESULTS_FILE
    if rpath.exists():
        rows, errs = read_csv(rpath)
        if errs:
            errors.extend({"folder": folder, "error": e} for e in errs)
        else:
            outcome["results_file"] = True
            outcome["results_rows"] = len(rows)
            seen = set()
            for row in rows:
                ok, why = insert_finished(conn, folder, row, now, results_url)
                if ok:
                    outcome["inserted_results"] += 1
                elif why == "tarih/takım eksik":
                    outcome["invalid"] += 1
                else:
                    outcome["skipped"] += 1
                key = (
                    parse_date(row.get("date")), clean_text(row.get("home")),
                    clean_text(row.get("away")),
                )
                if key in seen:
                    errors.append({"folder": folder, "error": f"yinelenen sonuç: {key}"})
                seen.add(key)

    fpath = RAW_DIR / folder / FIXTURES_FILE
    current_ids: list[str] = []
    if fpath.exists():
        rows, errs = read_csv(fpath)
        if errs:
            errors.extend({"folder": folder, "error": e} for e in errs)
        else:
            outcome["fixtures_file"] = True
            outcome["fixtures_rows"] = len(rows)
            seen = set()
            for row in rows:
                date_s = parse_date(row.get("date"))
                home = clean_text(row.get("home"))
                away = clean_text(row.get("away"))
                if not date_s or not home or not away:
                    outcome["invalid"] += 1
                    continue
                if date_s < today:
                    outcome["skipped"] += 1
                    continue
                key = (date_s, home, away)
                if key in seen:
                    errors.append({"folder": folder, "error": f"yinelenen fikstür: {key}"})
                    continue
                seen.add(key)
                ok, _ = insert_fixture(conn, folder, row, now, fixtures_url)
                if ok:
                    current_ids.append(match_id(folder, date_s, home, away))
                    outcome["inserted_fixtures"] += 1
                else:
                    outcome["invalid"] += 1

    # Fikstür dosyası hiç yoksa/boşsa: açık openfootball tamamlaması (yalnızca gerçek veri)
    if outcome["inserted_fixtures"] == 0:
        ob_path = OPENFOOTBALL_DIR / f"{folder}.json"
        ob = load_json(ob_path, None)
        if ob and ob.get("matches"):
            for m in ob["matches"]:
                date_s = parse_date(m.get("date"))
                home = clean_text(m.get("home"))
                away = clean_text(m.get("away"))
                if not date_s or not home or not away:
                    continue
                if date_s < today:
                    continue
                ok, _ = insert_fixture(
                    conn, folder,
                    {"date": date_s, "time": m.get("time"), "home": home,
                     "away": away, "gw": None},
                    now, ob.get("source") or "openfootball/football.json",
                    provider="openfootball",
                )
                if ok:
                    current_ids.append(match_id(folder, date_s, home, away))
                    outcome["inserted_fixtures"] += 1
                    outcome["openfootball_used"] = True

    if outcome["fixtures_file"]:
        outcome["deleted_fixtures"] = delete_orphan_fixtures(
            conn, folder, current_ids, today
        )

    return outcome


def build_exports(conn) -> tuple[list[dict], list[dict], dict]:
    leagues = {r["folder"]: dict(r) for r in load_leagues(conn)}
    finished = load_finished(conn)
    fixtures = load_fixtures(conn, since=today_utc())

    def league_info(folder: str) -> tuple[str, str, str]:
        lg = leagues.get(folder, {})
        return (lg.get("name") or folder, lg.get("country") or "",
                lg.get("country_en") or "")

    match_out: list[dict] = []
    for r in finished:
        lname, country, country_en = league_info(r["folder"])
        corners = None
        if r["home_corners"] is not None and r["away_corners"] is not None:
            corners = {
                "home": r["home_corners"], "away": r["away_corners"],
                "total": r["home_corners"] + r["away_corners"],
            }
            if all(r[k] is not None for k in (
                "home_corners_1h", "away_corners_1h",
                "home_corners_2h", "away_corners_2h",
            )):
                corners["first_half"] = {
                    "home": r["home_corners_1h"], "away": r["away_corners_1h"],
                    "total": r["home_corners_1h"] + r["away_corners_1h"],
                }
                corners["second_half"] = {
                    "home": r["home_corners_2h"], "away": r["away_corners_2h"],
                    "total": r["home_corners_2h"] + r["away_corners_2h"],
                }
        cards = None
        if all(r[k] is not None for k in (
            "home_yellow", "away_yellow", "home_red", "away_red",
        )):
            cards = {
                "home_yellow": r["home_yellow"], "away_yellow": r["away_yellow"],
                "home_red": r["home_red"], "away_red": r["away_red"],
                "total": r["home_yellow"] + r["away_yellow"]
                + r["home_red"] + r["away_red"],
            }
        match_out.append({
            "id": r["id"], "league": r["folder"], "league_name": lname,
            "country": country, "country_en": country_en,
            "date": r["date"], "time": r["time"], "gw": r["gw"],
            "home": r["home"], "away": r["away"],
            "score": {"home": r["ft_home"], "away": r["ft_away"]},
            "ht_score": (
                {"home": r["ht_home"], "away": r["ht_away"]}
                if r["ht_home"] is not None and r["ht_away"] is not None else None
            ),
            "result": r["ft_result"], "corners": corners, "cards": cards,
            "goal_minutes": r["goal_minutes"],
            "shots": (
                {"home": r["home_shots"], "away": r["away_shots"],
                 "home_target": r["home_target"], "away_target": r["away_target"]}
                if r["home_shots"] is not None else None
            ),
            "provider": r["provider"], "source_url": r["source_url"],
            "updated_at": r["updated_at"],
        })

    fixture_out: list[dict] = []
    for r in fixtures:
        lname, country, country_en = league_info(r["folder"])
        fixture_out.append({
            "id": r["id"], "league": r["folder"], "league_name": lname,
            "country": country, "country_en": country_en,
            "date": r["date"], "time": r["time"], "gw": r["gw"],
            "home": r["home"], "away": r["away"],
            "provider": r["provider"], "source_url": r["source_url"],
            "updated_at": r["updated_at"],
        })

    return match_out, fixture_out, leagues


def quality_checks(conn, finished: list[sqlite3_row] | None = None) -> dict:
    from database import load_finished as lf
    rows = finished if finished is not None else lf(conn)
    invariant_bad = []
    zero_corners = 0
    null_corners = 0
    for r in rows:
        if r["home_corners"] is None or r["away_corners"] is None:
            null_corners += 1
            continue
        if r["home_corners"] == 0 and r["away_corners"] == 0:
            zero_corners += 1
        if all(r[k] is not None for k in (
            "home_corners_1h", "away_corners_1h",
            "home_corners_2h", "away_corners_2h",
        )):
            if (r["home_corners_1h"] + r["home_corners_2h"] != r["home_corners"]
                    or r["away_corners_1h"] + r["away_corners_2h"] != r["away_corners"]):
                invariant_bad.append(r["id"])
        elif any(r[k] is not None for k in (
            "home_corners_1h", "away_corners_1h",
            "home_corners_2h", "away_corners_2h",
        )):
            invariant_bad.append(r["id"])
    return {
        "corner_invariant_violations": len(invariant_bad),
        "corner_invariant_violation_ids": invariant_bad[:20],
        "matches_with_zero_zero_corners": zero_corners,
        "matches_without_corner_data": null_corners,
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Cornerstats CSV -> SQLite")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    today = today_utc()
    now = now_utc()
    conn = connect()
    init_db(conn)

    names = league_names()
    folders = sorted([p.name for p in RAW_DIR.glob("*/") if (p / RESULTS_FILE).exists()])
    if not folders:
        print("HATA: cache/raw altında sonuç CSV'si yok. Önce scraper.py çalışmalı.")
        return 2

    errors: list[dict] = []
    outcomes: list[dict] = []
    for idx, folder in enumerate(folders, 1):
        name = names.get(folder) or pretty_name(folder)
        outcome = ingest_league(conn, folder, name, today, errors)
        outcomes.append(outcome)
        if not args.quiet:
            print(
                f"[{idx}/{len(folders)}] {name}: "
                f"{outcome['inserted_results']} sonuç, "
                f"{outcome['inserted_fixtures']} fikstür"
            )
        conn.commit()

    # Kaynak loglarından indirme özeti
    src_log = load_json(SOURCE_LOG, {})
    src_summary = src_log.get("summary", {})
    src_entries = src_log.get("entries", [])
    data_entries = [
        e for e in src_entries
        if e.get("kind") in ("results", "fixtures") and e.get("file")
    ]
    valid_entries = [
        e for e in data_entries
        if e.get("status") in ("downloaded", "not_modified")
    ]
    cached_bytes = sum(int(e.get("bytes") or 0) for e in valid_entries)
    counts = db_counts(conn, today)
    finished = load_finished(conn)
    quality = quality_checks(conn, finished)

    success_leagues = [o for o in outcomes if o["results_file"]]
    fixture_leagues = [o for o in outcomes if o["fixtures_file"]]
    report = {
        "generated_at": now,
        "season": SEASON,
        "source": SOURCE_URL,
        "source_license": src_log.get("license"),
        "source_build_generated_utc": src_log.get("build_generated_utc"),
        "leagues_discovered": src_log.get("discovered_leagues", len(folders)),
        "leagues_ingested": len(success_leagues),
        "leagues_with_fixtures": len(fixture_leagues),
        "fixtures_downloaded": len(valid_entries),
        "requests_not_modified": src_summary.get("not_modified", 0),
        "requests_failed": src_summary.get("failed", 0),
        "requests_not_found": src_summary.get("not_found", 0),
        "requests_blocked": src_summary.get("blocked", 0),
        "bytes_downloaded": cached_bytes,
        "finished_matches": counts["finished"],
        "finished_matches_with_corners": counts["with_corners"],
        "finished_matches_with_cards": counts["with_cards"],
        "finished_matches_with_1h_corners": counts["with_1h"],
        "finished_matches_with_goals": counts["with_goals"],
        "missing_corner_matches": counts["missing_corners"],
        "missing_card_matches": counts["missing_cards"],
        "upcoming_fixtures": counts["fixtures"],
        "teams": counts["teams"],
        "openfootball_fallback_leagues": [
            o["folder"] for o in outcomes if o["openfootball_used"]
        ],
        "parse_errors": errors[:100],
        "parse_error_count": len(errors),
        "quality": quality,
        "database": str(DB_PATH),
    }

    set_meta(conn, "season", SEASON)
    set_meta(conn, "last_ingest_utc", now)
    set_meta(conn, "counts", counts)
    set_meta(conn, "last_source_build_utc", src_log.get("build_generated_utc") or "")
    set_meta(conn, "data_source_repo", SOURCE_URL)
    conn.commit()

    match_out, fixture_out, leagues = build_exports(conn)
    write_json_atomic(MATCHES_JSON, {
        "generated_at": now, "season": SEASON,
        "source": SOURCE_URL, "license": src_log.get("license"),
        "count": len(match_out), "matches": match_out,
    })
    write_json_atomic(FIXTURES_JSON, {
        "generated_at": now, "season": SEASON,
        "source": SOURCE_URL, "count": len(fixture_out),
        "fixtures": fixture_out,
    })
    write_json_atomic(QUALITY_PATH, report)
    print(
        f"DB: {counts['finished']} sonuç, {counts['fixtures']} fikstür, "
        f"{counts['with_corners']} kornerli maç, {counts['with_cards']} kartlı maç"
    )
    print(f"Rapor: {QUALITY_PATH}")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
