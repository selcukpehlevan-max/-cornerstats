# -*- coding: utf-8 -*-
"""Cornerstats - SQLite katmanı.

Tüm veri gerçek kaynaklardan gelir. Kaynakta boş olan alan NULL olarak
saklanır; 0 ile "veri yok" birbirine karıştırılmaz.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Optional

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "cornerstats.db"

SEASON = "2627"
SOURCE_REPO = "oladeeayo/open-matchday"
SOURCE_URL = f"https://github.com/{SOURCE_REPO}"
RAW_BASE = f"https://raw.githubusercontent.com/{SOURCE_REPO}/master"
LICENSE_NOTE = (
    "open-matchday derlemesi: bilgilendirme ve ticari olmayan kullanım için "
    "ücretsiz; atıf zorunlu. Sağlayıcı hakları kendi sağlayıcılarında kalır."
)

COUNTRY_TR = {
    "ENG": "İngiltere", "ESP": "İspanya", "GER": "Almanya", "ITA": "İtalya",
    "FRA": "Fransa", "UEFA": "Avrupa", "NED": "Hollanda", "POR": "Portekiz",
    "BEL": "Belçika", "TUR": "Türkiye", "GRE": "Yunanistan", "SUI": "İsviçre",
    "AUT": "Avusturya", "DEN": "Danimarka", "SWE": "İsveç", "NOR": "Norveç",
    "ROU": "Romanya", "RUS": "Rusya", "IRE": "İrlanda", "POL": "Polonya",
    "WAL": "Galler", "CRO": "Hırvatistan", "CZE": "Çekya", "UKR": "Ukrayna",
    "CYP": "Kıbrıs", "SVK": "Slovakya", "SVN": "Slovenya", "FIN": "Finlandiya",
    "KAZ": "Kazakistan", "BRA": "Brezilya", "ARG": "Arjantin", "MEX": "Meksika",
    "USA": "ABD", "JPN": "Japonya", "AUS": "Avustralya", "CHN": "Çin",
    "SAU": "Suudi Arabistan", "COL": "Kolombiya", "CHI": "Şili",
    "RSA": "Güney Afrika", "IND": "Hindistan", "ISL": "İzlanda",
    "HUN": "Macaristan", "BUL": "Bulgaristan", "MKD": "Kuzey Makedonya",
    "EGY": "Mısır", "MAR": "Fas", "KOR": "Güney Kore", "THA": "Tayland",
    "IDN": "Endonezya", "BOL": "Bolivya", "ISR": "İsrail", "HKG": "Hong Kong",
    "SCO": "İskoçya",
}

COUNTRY_EN = {
    "ENG": "England", "ESP": "Spain", "GER": "Germany", "ITA": "Italy",
    "FRA": "France", "UEFA": "Europe", "NED": "Netherlands", "POR": "Portugal",
    "BEL": "Belgium", "TUR": "Turkey", "GRE": "Greece", "SUI": "Switzerland",
    "AUT": "Austria", "DEN": "Denmark", "SWE": "Sweden", "NOR": "Norway",
    "ROU": "Romania", "RUS": "Russia", "IRE": "Ireland", "POL": "Poland",
    "WAL": "Wales", "CRO": "Croatia", "CZE": "Czechia", "UKR": "Ukraine",
    "CYP": "Cyprus", "SVK": "Slovakia", "SVN": "Slovenia", "FIN": "Finland",
    "KAZ": "Kazakhstan", "BRA": "Brazil", "ARG": "Argentina", "MEX": "Mexico",
    "USA": "USA", "JPN": "Japan", "AUS": "Australia", "CHN": "China",
    "SAU": "Saudi Arabia", "COL": "Colombia", "CHI": "Chile",
    "RSA": "South Africa", "IND": "India", "ISL": "Iceland",
    "HUN": "Hungary", "BUL": "Bulgaria", "MKD": "North Macedonia",
    "EGY": "Egypt", "MAR": "Morocco", "KOR": "South Korea", "THA": "Thailand",
    "IDN": "Indonesia", "BOL": "Bolivia", "ISR": "Israel", "HKG": "Hong Kong",
    "SCO": "Scotland",
}

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS leagues (
    folder TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    country TEXT,
    country_en TEXT,
    tier TEXT,
    season TEXT NOT NULL,
    source_url TEXT,
    results_url TEXT,
    fixtures_url TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    folder TEXT NOT NULL,
    name TEXT NOT NULL,
    UNIQUE(folder, name)
);

CREATE TABLE IF NOT EXISTS matches (
    id TEXT PRIMARY KEY,
    folder TEXT NOT NULL,
    season TEXT NOT NULL,
    gw INTEGER,
    date TEXT NOT NULL,
    time TEXT,
    home TEXT NOT NULL,
    away TEXT NOT NULL,
    home_team_id INTEGER,
    away_team_id INTEGER,
    status TEXT NOT NULL DEFAULT 'fixture',
    ft_home INTEGER,
    ft_away INTEGER,
    ft_result TEXT,
    ht_home INTEGER,
    ht_away INTEGER,
    home_shots INTEGER,
    away_shots INTEGER,
    home_target INTEGER,
    away_target INTEGER,
    home_fouls INTEGER,
    away_fouls INTEGER,
    home_corners INTEGER,
    away_corners INTEGER,
    home_corners_1h INTEGER,
    away_corners_1h INTEGER,
    home_corners_2h INTEGER,
    away_corners_2h INTEGER,
    home_yellow INTEGER,
    away_yellow INTEGER,
    home_red INTEGER,
    away_red INTEGER,
    goal_minutes TEXT,
    provider TEXT,
    source_url TEXT,
    first_seen TEXT,
    updated_at TEXT,
    UNIQUE(folder, date, home, away)
);

CREATE INDEX IF NOT EXISTS idx_matches_folder ON matches(folder, status);
CREATE INDEX IF NOT EXISTS idx_matches_date ON matches(date);
CREATE INDEX IF NOT EXISTS idx_matches_home ON matches(folder, home);
CREATE INDEX IF NOT EXISTS idx_matches_away ON matches(folder, away);

CREATE TABLE IF NOT EXISTS backtest (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    folder TEXT NOT NULL,
    date TEXT NOT NULL,
    kind TEXT NOT NULL,
    expected REAL,
    predicted TEXT,
    actual REAL,
    hit INTEGER,
    bucket TEXT,
    created_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_backtest_kind ON backtest(kind, date);
"""


def connect(path: Optional[Path] = None,
            check_same_thread: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(
        str(path or DB_PATH), timeout=30,
        check_same_thread=check_same_thread,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def set_meta(conn: sqlite3.Connection, key: str, value: Any) -> None:
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False)
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_meta(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    if row is None:
        return default
    return row["value"]


def league_country(folder: str) -> tuple[str, str, str]:
    """(country_tr, country_en, tier) klasör adından türetilir."""
    parts = folder.split("_")
    code = parts[0] if parts else ""
    tier = ""
    if len(parts) > 1:
        tier = parts[1]
    return (
        COUNTRY_TR.get(code, code),
        COUNTRY_EN.get(code, code),
        tier,
    )


def get_or_create_team(conn: sqlite3.Connection, folder: str, name: str) -> int:
    conn.execute(
        "INSERT OR IGNORE INTO teams(folder, name) VALUES(?, ?)", (folder, name)
    )
    row = conn.execute(
        "SELECT id FROM teams WHERE folder=? AND name=?", (folder, name)
    ).fetchone()
    return int(row["id"])


def upsert_league(
    conn: sqlite3.Connection,
    folder: str,
    name: str,
    results_url: str,
    fixtures_url: str,
    updated_at: str,
) -> None:
    country_tr, country_en, tier = league_country(folder)
    conn.execute(
        """
        INSERT INTO leagues(folder, name, country, country_en, tier, season,
                            source_url, results_url, fixtures_url, updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(folder) DO UPDATE SET
            name=excluded.name,
            country=excluded.country,
            country_en=excluded.country_en,
            tier=excluded.tier,
            season=excluded.season,
            source_url=excluded.source_url,
            results_url=excluded.results_url,
            fixtures_url=excluded.fixtures_url,
            updated_at=excluded.updated_at
        """,
        (
            folder, name, country_tr, country_en, tier, SEASON, SOURCE_URL,
            results_url, fixtures_url, updated_at,
        ),
    )


MATCH_COLUMNS = [
    "id", "folder", "season", "gw", "date", "time", "home", "away",
    "home_team_id", "away_team_id", "status", "ft_home", "ft_away",
    "ft_result", "ht_home", "ht_away", "home_shots", "away_shots",
    "home_target", "away_target", "home_fouls", "away_fouls",
    "home_corners", "away_corners", "home_corners_1h", "away_corners_1h",
    "home_corners_2h", "away_corners_2h", "home_yellow", "away_yellow",
    "home_red", "away_red", "goal_minutes", "provider", "source_url",
    "first_seen", "updated_at",
]

STAT_COLUMNS = [
    "ft_home", "ft_away", "ft_result", "ht_home", "ht_away", "home_shots",
    "away_shots", "home_target", "away_target", "home_fouls", "away_fouls",
    "home_corners", "away_corners", "home_corners_1h", "away_corners_1h",
    "home_corners_2h", "away_corners_2h", "home_yellow", "away_yellow",
    "home_red", "away_red", "goal_minutes",
]


def upsert_match(conn: sqlite3.Connection, row: dict) -> None:
    """Yeni satır gelir; eski geçerli değerlerin üzerine NULL ile yazmaz."""
    existing = conn.execute(
        "SELECT id, first_seen FROM matches WHERE folder=? AND date=? AND home=? AND away=?",
        (row["folder"], row["date"], row["home"], row["away"]),
    ).fetchone()

    if existing and existing["id"] != row["id"]:
        # Tarih düzeltmesi gibi durumlarda eski kaydı taşı.
        conn.execute("DELETE FROM matches WHERE id=?", (existing["id"],))
        row["first_seen"] = existing["first_seen"]

    cols = [c for c in MATCH_COLUMNS if c in row]
    placeholders = ",".join("?" for _ in cols)
    updates = []
    for col in cols:
        if col in ("id", "folder", "date", "home", "away", "first_seen",
                   "season", "status", "updated_at", "source_url",
                   "home_team_id", "away_team_id", "provider"):
            continue
        updates.append(f"{col}=COALESCE(excluded.{col}, matches.{col})")
    updates += [
        "status=excluded.status",
        "updated_at=excluded.updated_at",
        "source_url=excluded.source_url",
        "provider=COALESCE(excluded.provider, matches.provider)",
        "home_team_id=excluded.home_team_id",
        "away_team_id=excluded.away_team_id",
        "time=COALESCE(excluded.time, matches.time)",
        "gw=COALESCE(excluded.gw, matches.gw)",
    ]
    sql = (
        f"INSERT INTO matches({','.join(cols)}) VALUES({placeholders}) "
        f"ON CONFLICT(id) DO UPDATE SET {', '.join(updates)}"
    )
    conn.execute(sql, [row.get(c) for c in cols])


def delete_orphan_fixtures(
    conn: sqlite3.Connection, folder: str, current_ids: Iterable[str],
    today: str,
) -> int:
    """Bu ligin güncel fikstür dosyasında olmayan bayat fikstürleri siler.

    Yalnızca başarıyla indirilen ligler için çağrılır; böylece indirme
    hatası mevcut veriyi silmez.
    """
    ids = list(current_ids)
    keep = ",".join("?" for _ in ids) or "''"
    cur = conn.execute(
        f"DELETE FROM matches WHERE folder=? AND status='fixture' "
        f"AND date >= ? AND id NOT IN ({keep})",
        [folder, today, *ids],
    )
    return cur.rowcount


def load_finished(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM matches WHERE status='finished' ORDER BY date, id"
    ).fetchall()


def load_fixtures(conn: sqlite3.Connection, since: Optional[str] = None) -> list[sqlite3.Row]:
    if since:
        return conn.execute(
            "SELECT * FROM matches WHERE status='fixture' AND date >= ? "
            "ORDER BY date, time, folder",
            (since,),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM matches WHERE status='fixture' ORDER BY date, time, folder"
    ).fetchall()


def load_leagues(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM leagues ORDER BY country, name").fetchall()


def db_counts(conn: sqlite3.Connection, today: str) -> dict:
    def one(sql: str, params: tuple = ()) -> int:
        row = conn.execute(sql, params).fetchone()
        return int(row[0] or 0)

    return {
        "leagues": one("SELECT COUNT(*) FROM leagues"),
        "teams": one("SELECT COUNT(*) FROM teams"),
        "finished": one("SELECT COUNT(*) FROM matches WHERE status='finished'"),
        "fixtures": one(
            "SELECT COUNT(*) FROM matches WHERE status='fixture' AND date >= ?",
            (today,),
        ),
        "with_corners": one(
            "SELECT COUNT(*) FROM matches WHERE status='finished' "
            "AND home_corners IS NOT NULL AND away_corners IS NOT NULL"
        ),
        "with_cards": one(
            "SELECT COUNT(*) FROM matches WHERE status='finished' "
            "AND home_yellow IS NOT NULL AND away_yellow IS NOT NULL "
            "AND home_red IS NOT NULL AND away_red IS NOT NULL"
        ),
        "with_1h": one(
            "SELECT COUNT(*) FROM matches WHERE status='finished' "
            "AND home_corners_1h IS NOT NULL AND away_corners_1h IS NOT NULL "
            "AND home_corners_2h IS NOT NULL AND away_corners_2h IS NOT NULL"
        ),
        "with_goals": one(
            "SELECT COUNT(*) FROM matches WHERE status='finished' "
            "AND ft_home IS NOT NULL AND ft_away IS NOT NULL"
        ),
        "missing_corners": one(
            "SELECT COUNT(*) FROM matches WHERE status='finished' "
            "AND (home_corners IS NULL OR away_corners IS NULL)"
        ),
        "missing_cards": one(
            "SELECT COUNT(*) FROM matches WHERE status='finished' "
            "AND (home_yellow IS NULL OR away_yellow IS NULL "
            "OR home_red IS NULL OR away_red IS NULL)"
        ),
    }
