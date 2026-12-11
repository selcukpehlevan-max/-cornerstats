# -*- coding: utf-8 -*-
"""Cornerstats otomatik testleri.

Gerçek open-matchday CSV'leri, SQLite veritabanı, JSON dışa aktarımları,
analitik API'leri, scraper politkası ve HTTP sunucusu doğrulanır.

Çalıştırma:
    python test_cornerstats.py

Sonuç: data/test_report.json
"""
from __future__ import annotations

import csv
import io
import json
import os
import platform
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import analytics as analytics_mod  # noqa: E402
import database as db  # noqa: E402
import ingest  # noqa: E402
import scraper  # noqa: E402

TODAY = date.today().isoformat()
DATA = BASE / "data"
DB_PATH = DATA / "cornerstats.db"
LOGS_PATH = DATA / "data_source_logs.json"
QUALITY_PATH = DATA / "quality_report.json"
MATCHES_PATH = DATA / "matches.json"
FIXTURES_PATH = DATA / "fixtures.json"
REPORT_PATH = DATA / "test_report.json"
RAW_DIR = BASE / "cache" / "raw"


def load_json(path: Path, default=None):
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def fetch(url: str, timeout: int = 120):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()


class TestRealData(unittest.TestCase):
    """Gerçek veritabanı, kalite raporu ve dışa aktarımlar."""

    @classmethod
    def setUpClass(cls):
        cls.conn = db.connect()
        cls.counts = db.db_counts(cls.conn, TODAY)
        cls.quality = load_json(QUALITY_PATH, {})
        cls.logs = load_json(LOGS_PATH, {})
        cls.matches = load_json(MATCHES_PATH, {})
        cls.fixtures = load_json(FIXTURES_PATH, {})

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_01_db_schema_and_meta(self):
        self.assertTrue(DB_PATH.is_file(), "data/cornerstats.db yok")
        self.assertGreater(DB_PATH.stat().st_size, 1_000_000)
        tables = {
            r[0] for r in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        for name in ("meta", "leagues", "teams", "matches", "backtest"):
            self.assertIn(name, tables)
        self.assertEqual(db.get_meta(self.conn, "season"), db.SEASON)

    def test_02_counts_match_quality_report(self):
        q = self.quality
        self.assertEqual(self.counts["leagues"], 101)
        self.assertEqual(q["leagues_discovered"], 101)
        self.assertEqual(q["leagues_ingested"], 101)
        self.assertEqual(self.counts["teams"], q["teams"])
        self.assertEqual(self.counts["finished"], q["finished_matches"])
        self.assertEqual(self.counts["fixtures"], q["upcoming_fixtures"])
        self.assertEqual(self.counts["with_corners"],
                         q["finished_matches_with_corners"])
        self.assertEqual(self.counts["with_cards"],
                         q["finished_matches_with_cards"])
        self.assertEqual(self.counts["with_1h"],
                         q["finished_matches_with_1h_corners"])
        self.assertGreater(self.counts["finished"], 10_000)
        self.assertGreater(self.counts["with_corners"], 2_000)
        self.assertEqual(q["parse_error_count"], 0)
        self.assertEqual(q["requests_failed"], 0)
        self.assertEqual(q["requests_not_found"], 0)
        self.assertEqual(q["requests_blocked"], 0)

    def test_03_unique_ids_and_deterministic_hashing(self):
        dup = self.conn.execute(
            "SELECT COUNT(*) FROM (SELECT id FROM matches GROUP BY id "
            "HAVING COUNT(*) > 1)"
        ).fetchone()[0]
        self.assertEqual(dup, 0)
        rows = self.conn.execute(
            "SELECT id, folder, date, home, away FROM matches LIMIT 30"
        ).fetchall()
        for row in rows:
            self.assertEqual(
                row["id"],
                ingest.match_id(row["folder"], row["date"],
                                row["home"], row["away"]),
            )
            self.assertRegex(row["id"], r"^[0-9a-f]{20}$")

    def test_04_null_vs_zero_and_no_fake_results(self):
        c = self.conn
        mixed = c.execute(
            "SELECT COUNT(*) FROM matches WHERE "
            "((home_corners IS NULL) <> (away_corners IS NULL))"
        ).fetchone()[0]
        self.assertEqual(mixed, 0, "korner alanlarından biri NULL diğeri dolu")
        mixed_cards = c.execute(
            "SELECT COUNT(*) FROM matches WHERE "
            "((home_yellow IS NULL) <> (away_yellow IS NULL))"
        ).fetchone()[0]
        self.assertEqual(mixed_cards, 0)
        zero_zero = c.execute(
            "SELECT COUNT(*) FROM matches WHERE status='finished' "
            "AND home_corners=0 AND away_corners=0"
        ).fetchone()[0]
        self.assertEqual(zero_zero, self.quality["quality"]
                         ["matches_with_zero_zero_corners"])
        self.assertEqual(zero_zero, 1)
        negative = c.execute(
            "SELECT COUNT(*) FROM matches WHERE "
            "MIN(COALESCE(home_corners,0),COALESCE(away_corners,0),"
            "COALESCE(home_yellow,0),COALESCE(away_yellow,0),"
            "COALESCE(home_red,0),COALESCE(away_red,0)) < 0"
        ).fetchone()[0]
        self.assertEqual(negative, 0)
        future_finished = c.execute(
            "SELECT COUNT(*) FROM matches WHERE status='finished' AND date > ?",
            (TODAY,),
        ).fetchone()[0]
        self.assertEqual(future_finished, 0)
        past_fixtures = c.execute(
            "SELECT COUNT(*) FROM matches WHERE status='fixture' AND date < ?",
            (TODAY,),
        ).fetchone()[0]
        self.assertEqual(past_fixtures, 0)

    def test_05_goal_and_corner_invariants(self):
        c = self.conn
        bad_ht = c.execute(
            "SELECT COUNT(*) FROM matches WHERE status='finished' AND "
            "ht_home IS NOT NULL AND ft_home IS NOT NULL AND "
            "(ht_home > ft_home OR ht_away > ft_away)"
        ).fetchone()[0]
        self.assertEqual(bad_ht, 0)
        bad_goals = c.execute(
            "SELECT COUNT(*) FROM matches WHERE status='finished' AND "
            "(ft_home < 0 OR ft_away < 0)"
        ).fetchone()[0]
        self.assertEqual(bad_goals, 0)
        bad_corners = c.execute(
            "SELECT COUNT(*) FROM matches WHERE "
            "(home_corners > 40 OR away_corners > 40)"
        ).fetchone()[0]
        self.assertEqual(bad_corners, 0)
        # Kaynakta ilk yarı alanları bu sezon tamamen boş: 0/14.144.
        non_null_1h = c.execute(
            "SELECT COUNT(*) FROM matches WHERE home_corners_1h IS NOT NULL "
            "OR away_corners_1h IS NOT NULL OR home_corners_2h IS NOT NULL "
            "OR away_corners_2h IS NOT NULL"
        ).fetchone()[0]
        self.assertEqual(non_null_1h, 0)
        self.assertEqual(self.quality["finished_matches_with_1h_corners"], 0)

    def test_06_json_exports_match_database(self):
        self.assertEqual(self.matches.get("count"), self.counts["finished"])
        self.assertEqual(len(self.matches.get("matches", [])),
                         self.counts["finished"])
        self.assertEqual(self.fixtures.get("count"), self.counts["fixtures"])
        self.assertEqual(len(self.fixtures.get("fixtures", [])),
                         self.counts["fixtures"])
        db_ids = {
            r[0] for r in self.conn.execute("SELECT id FROM matches")
        }
        export_ids = set()
        for m in self.matches["matches"]:
            self.assertIn(m["id"], db_ids)
            export_ids.add(m["id"])
            self.assertIn("source_url", m)
            self.assertIsInstance(m["home"], str)
            self.assertIsInstance(m["away"], str)
            if m.get("corners"):
                self.assertEqual(
                    m["corners"]["total"],
                    m["corners"]["home"] + m["corners"]["away"],
                )
        self.assertEqual(len(export_ids), self.counts["finished"])
        for f in self.fixtures["fixtures"][:100]:
            self.assertIn(f["id"], db_ids)

    def test_07_quality_report_consistency(self):
        c = self.conn
        q = self.quality
        self.assertEqual(
            q["quality"]["matches_without_corner_data"],
            c.execute("SELECT COUNT(*) FROM matches WHERE status='finished' "
                      "AND home_corners IS NULL").fetchone()[0],
        )
        self.assertEqual(
            q["quality"]["corner_invariant_violations"], 0
        )
        self.assertEqual(
            q["missing_corner_matches"],
            c.execute("SELECT COUNT(*) FROM matches WHERE status='finished' "
                      "AND home_corners IS NULL").fetchone()[0],
        )
        self.assertEqual(
            q["finished_matches_with_goals"], self.counts["finished"]
        )
        self.assertEqual(q["leagues_with_fixtures"], 101)

    def test_08_source_log_policy_and_consistency(self):
        logs = self.logs
        entries = logs.get("entries", [])
        self.assertEqual(len(entries), 203)
        summary = logs.get("summary", {})
        self.assertEqual(summary.get("attempted"), len(entries))
        status_sum = sum(
            summary.get(k, 0) for k in
            ("downloaded", "not_modified", "failed", "not_found", "blocked")
        )
        self.assertEqual(status_sum, len(entries))
        allowed = {"downloaded", "not_modified", "failed", "not_found",
                   "blocked", "cached"}
        for e in entries:
            self.assertIn(e["status"], allowed)
            self.assertTrue(
                e["url"].startswith(
                    "https://raw.githubusercontent.com/oladeeayo/open-matchday/"
                ),
                e["url"],
            )
            self.assertNotIn("api_key", e["url"].lower())
        self.assertIn("open-matchday", logs.get("license", ""))
        self.assertIn("atıf", logs.get("license", "").lower())
        text = LOGS_PATH.read_text(encoding="utf-8").lower()
        for forbidden in ("authorization:", "cookie:", "bearer ", "api_key="):
            self.assertNotIn(forbidden, text)

    def test_09_raw_csv_cache_complete(self):
        folders = [p for p in RAW_DIR.iterdir() if p.is_dir()]
        self.assertEqual(len(folders), 101)
        files = sorted(RAW_DIR.glob("*/*.csv"))
        self.assertEqual(len(files), 202)
        for path in files:
            self.assertGreater(path.stat().st_size, 20, path.name)
            raw = path.read_bytes()
            self.assertFalse(raw.lstrip().lower().startswith(b"<html"), path)
            text = raw.decode("utf-8-sig")
            header = next(csv.reader(io.StringIO(text)))
            header = [h.strip() for h in header]
            self.assertIn("date", header)
            self.assertIn("home", header)
            self.assertIn("away", header)
            if path.name.startswith("results"):
                for col in ("ft_home", "ft_away", "home_corners",
                            "away_corners", "home_yellow", "away_yellow"):
                    self.assertIn(col, header, f"{path}: {col}")
        meta = load_json(BASE / "cache" / "http_meta.json", {})
        self.assertGreaterEqual(len(meta), 202)


class TestParsingAndHelpers(unittest.TestCase):
    """Saf fonksiyonlar ve CSV ayrıştırma."""

    def test_parse_int_keeps_null_and_zero_apart(self):
        self.assertIsNone(ingest.parse_int(None))
        self.assertIsNone(ingest.parse_int(""))
        self.assertIsNone(ingest.parse_int("  "))
        self.assertIsNone(ingest.parse_int("12.5"))
        self.assertEqual(ingest.parse_int("-3"), -3)
        self.assertIsNone(ingest.parse_int("abc"))
        self.assertEqual(ingest.parse_int("0"), 0)
        self.assertEqual(ingest.parse_int(" 12 "), 12)

    def test_parse_date_strict(self):
        self.assertEqual(ingest.parse_date("2026-01-01"), "2026-01-01")
        self.assertIsNone(ingest.parse_date(""))
        self.assertIsNone(ingest.parse_date("2026-13-01"))
        self.assertIsNone(ingest.parse_date("2026/01/01"))
        self.assertIsNone(ingest.parse_date("01.01.2026"))

    def test_match_id_is_stable_and_case_folded(self):
        a = ingest.match_id("ENG_1_premier-league", "2026-01-01",
                            "Arsenal", "Chelsea")
        b = ingest.match_id("eng_1_premier-league", "2026-01-01",
                            "arsenal", "chelsea")
        self.assertEqual(a, b)
        self.assertNotEqual(
            a, ingest.match_id("ENG_1_premier-league", "2026-01-01",
                               "Chelsea", "Arsenal")
        )
        self.assertRegex(a, r"^[0-9a-f]{20}$")

    def test_read_csv_handles_utf8_bom(self):
        sample = next(RAW_DIR.glob("*/*.csv"))
        rows, errors = ingest.read_csv(sample)
        self.assertEqual(errors, [])
        self.assertGreater(len(rows), 0)
        self.assertNotIn("\ufeff", next(iter(rows[0].keys())))
        self.assertIn("date", rows[0])

    def test_clean_text_and_league_country(self):
        self.assertEqual(ingest.clean_text(None), "")
        self.assertEqual(ingest.clean_text("  Arsenal  "), "Arsenal")
        country, country_en, tier = db.league_country(
            "ENG_1_premier-league"
        )
        self.assertEqual(country, "İngiltere")
        self.assertEqual(country_en, "England")
        self.assertEqual(tier, "1")

    def test_safe_math_helpers_keep_null(self):
        self.assertIsNone(analytics_mod.safe_avg([None, None]))
        self.assertEqual(analytics_mod.safe_avg([2, 4, None]), 3)
        self.assertIsNone(analytics_mod.pct(0, 0))
        self.assertEqual(analytics_mod.pct(1, 3), 33.3)
        self.assertEqual(analytics_mod.clamp(120), 100)
        self.assertEqual(analytics_mod.clamp(-5), 0)
        self.assertEqual(analytics_mod.parse_goal_minutes("12, 45+2, 90"),
                         [12, 90])
        self.assertEqual(analytics_mod.parse_goal_minutes(None), [])

    def test_corner_helpers_do_not_invent_data(self):
        missing = {"home_corners": None, "away_corners": 3}
        self.assertFalse(analytics_mod.has_corners(missing))
        self.assertIsNone(analytics_mod.total_corners(missing))
        zero = {"home_corners": 0, "away_corners": 0}
        self.assertTrue(analytics_mod.has_corners(zero))
        self.assertEqual(analytics_mod.total_corners(zero), 0)
        full = {"home_corners": 4, "away_corners": 7}
        self.assertEqual(analytics_mod.total_corners(full), 11)


class TestAnalytics(unittest.TestCase):
    """Analitik hesapların gerçek veriyle doğruluğu."""

    @classmethod
    def setUpClass(cls):
        cls.conn = db.connect()
        cls.a = analytics_mod.Analytics(cls.conn)
        cls.fixture_ids = {
            m["id"] for m in cls.a.fixtures
        }

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_01_table_math_and_samples(self):
        data = self.a.table("all", "overall", 4)
        rows = data["rows"]
        self.assertGreater(len(rows), 300)
        for row in rows:
            self.assertGreater(row["sample"], 0)
            self.assertLessEqual(row["sample"], row["played"])
            if row["avg_for"] is not None:
                self.assertAlmostEqual(
                    row["avg_for"], row["corners_for"] / row["sample"],
                    places=2,
                )
            if row["avg_against"] is not None:
                self.assertAlmostEqual(
                    row["avg_against"], row["corners_against"] / row["sample"],
                    places=2,
                )
            self.assertEqual(
                row["diff"], row["corners_for"] - row["corners_against"]
            )
            self.assertAlmostEqual(
                row["hit_pct"], 100.0 * row["over_threshold"] / row["sample"],
                delta=0.2,
            )
        self.assertEqual(
            len(rows) + data["excluded_teams_no_corner_data"],
            sum(len(v) for v in self.a.teams.values()),
        )

    def test_02_toplist_scope_and_sorting(self):
        data = self.a.toplist("all", "home", 4, 25)
        rows = data["rows"]
        self.assertEqual(data["scope"], "home")
        self.assertLessEqual(len(rows), 25)
        self.assertEqual(len(rows), data["count"])
        prev = None
        for row in rows:
            self.assertGreater(row["sample"], 0)
            if prev is not None:
                self.assertGreaterEqual(prev, row["avg_for"])
            prev = row["avg_for"]

    def test_03_over_models_are_fixture_only(self):
        for line in (8.5, 7.5):
            data = self.a.over_rows(line, "all", 4, 150)
            self.assertEqual(data["line"], line)
            self.assertGreater(len(data["rows"]), 0)
            for row in data["rows"]:
                self.assertIn(row["id"], self.fixture_ids)
                self.assertGreaterEqual(row["date"], self.a.today)
                self.assertAlmostEqual(
                    row["expected_total"],
                    row["expected_home"] + row["expected_away"],
                    delta=0.02,
                )
                self.assertGreaterEqual(row["potential_score"], 0)
                self.assertLessEqual(row["potential_score"], 100)
                self.assertIn(row["confidence"], ("low", "medium", "high"))

    def test_04_potential_rows_are_bounded(self):
        data = self.a.potential_rows("all", 4, 200)
        self.assertGreater(len(data), 100)
        for row in data:
            self.assertIn(row["id"], self.fixture_ids)
            self.assertGreaterEqual(row["date"], self.a.today)
            self.assertGreater(row["sample"], 0)
            self.assertGreaterEqual(row["potential_score"], 0)
            self.assertLessEqual(row["potential_score"], 100)
            self.assertAlmostEqual(
                row["expected_total"],
                row["expected_home"] + row["expected_away"],
                delta=0.02,
            )
            self.assertTrue(row["explanation"])
            self.assertIsNone(row["first_half_expected"])

    def test_05_first_half_is_honestly_empty(self):
        data = self.a.first_half("all", 4)
        self.assertFalse(data["available"])
        self.assertEqual(data["rows"], [])
        self.assertEqual(data["against_rows"], [])
        self.assertEqual(data["coverage_matches"], 0)
        self.assertEqual(data["total_matches"], 14_144)
        self.assertIn("uydurulmadı", data["note"])
        self.assertIn("sağlamıyor", data["note"])

    def test_06_performance_and_windows(self):
        data = self.a.performance()
        overall = data["overall"]
        self.assertEqual(overall["total"],
                         overall["correct"] + overall["wrong"])
        self.assertAlmostEqual(
            overall["accuracy"],
            100.0 * overall["correct"] / overall["total"],
            delta=0.1,
        )
        self.assertGreaterEqual(overall["total"], 1_500)
        self.assertIsNotNone(overall["avg_error"])
        kinds = {row["kind"] for row in data["by_kind"]}
        self.assertEqual(kinds, {"over85", "over75", "home4"})
        for row in data["by_kind"]:
            self.assertEqual(row["total"],
                             row["correct"] + row["wrong"])
        windows = data["windows"]
        self.assertLessEqual(windows["last7"]["total"], overall["total"])
        self.assertLessEqual(windows["last100"]["total"], 100)
        self.assertEqual(len(data["daily"]), 30)
        self.assertEqual(sum(x["sample"] for x in data["calibration"]),
                         overall["total"])

    def test_07_backtest_has_no_lookahead_leakage(self):
        self.a.performance()  # backtest tablosunu tazele
        preds = self.conn.execute(
            "SELECT * FROM backtest WHERE kind='over85' "
            "ORDER BY id LIMIT 30 OFFSET 400"
        ).fetchall()
        self.assertGreater(len(preds), 10)
        for pred in preds:
            match = self.conn.execute(
                "SELECT * FROM matches WHERE id=?", (pred["match_id"],)
            ).fetchone()
            self.assertIsNotNone(match)
            self.assertEqual(pred["date"], match["date"])
            self.assertLessEqual(pred["date"], self.a.today)
            home_hist = self.conn.execute(
                "SELECT home_corners, away_corners FROM matches "
                "WHERE status='finished' AND folder=? AND home=? AND date<? "
                "AND home_corners IS NOT NULL AND away_corners IS NOT NULL "
                "ORDER BY date, id",
                (pred["folder"], match["home"], pred["date"]),
            ).fetchall()
            away_hist = self.conn.execute(
                "SELECT home_corners, away_corners FROM matches "
                "WHERE status='finished' AND folder=? AND away=? AND date<? "
                "AND home_corners IS NOT NULL AND away_corners IS NOT NULL "
                "ORDER BY date, id",
                (pred["folder"], match["away"], pred["date"]),
            ).fetchall()
            self.assertGreaterEqual(len(home_hist), 3)
            self.assertGreaterEqual(len(away_hist), 3)
            h_for = sum(x["home_corners"] for x in home_hist) / len(home_hist)
            h_against = sum(x["away_corners"] for x in home_hist) / len(home_hist)
            a_for = sum(x["away_corners"] for x in away_hist) / len(away_hist)
            a_against = sum(x["home_corners"] for x in away_hist) / len(away_hist)
            expected = (h_for + a_against) / 2 + (a_for + h_against) / 2
            self.assertAlmostEqual(pred["expected"], expected, places=2)
            actual = match["home_corners"] + match["away_corners"]
            self.assertAlmostEqual(pred["actual"], actual, places=6)
            self.assertEqual(pred["predicted"],
                             "over" if expected > 8.5 else "under")
            self.assertEqual(pred["hit"],
                             int(pred["predicted"] ==
                                 ("over" if actual > 8.5 else "under")))

    def test_08_match_and_team_detail(self):
        fixture = self.a.potential_rows("all", 4, 1)[0]
        detail = self.a.match_detail(fixture["id"], 4)
        self.assertEqual(detail["status"], "fixture")
        self.assertIsNone(detail["actual"])
        self.assertIsNotNone(detail["potential"])
        self.assertFalse(detail["lineups_available"])
        self.assertTrue(detail["lineup_note"])
        finished = self.conn.execute(
            "SELECT id FROM matches WHERE status='finished' "
            "AND home_corners IS NOT NULL ORDER BY date DESC LIMIT 1"
        ).fetchone()["id"]
        detail2 = self.a.match_detail(finished, 4)
        self.assertEqual(detail2["status"], "finished")
        self.assertIsNotNone(detail2["actual"])
        self.assertIsNone(detail2["potential"])
        self.assertRegex(detail2["actual"]["score"], r"^\d+-\d+$")
        self.assertIn("diziliş", detail2["lineup_note"].lower())
        team = self.a.team_detail("ENG_1_premier-league", "Arsenal", 4)
        self.assertEqual(team["team"], "Arsenal")
        self.assertGreater(team["overall"]["sample"], 0)
        self.assertGreaterEqual(len(team["matches"]),
                                min(15, team["overall"]["sample"]))
        self.assertLessEqual(len(team["matches"]), 15)
        for m in team["matches"]:
            self.assertIn("total_corners", m)
            self.assertIn("venue", m)
        self.assertIsNone(team["first_half"])
        self.assertIn("Diziliş", team["data_note"])

    def test_09_daily_and_bootstrap(self):
        yesterday = self.conn.execute(
            "SELECT date FROM matches WHERE status='finished' AND date<=? "
            "GROUP BY date ORDER BY date DESC LIMIT 1", (TODAY,)
        ).fetchone()["date"]
        daily = self.a.daily(yesterday, "all", 4)
        self.assertEqual(daily["date"], yesterday)
        self.assertGreater(daily["result_count"], 0)
        for row in daily["results"]:
            self.assertRegex(row["score"], r"^\d+-\d+$")
            if row["corners"] is not None:
                self.assertRegex(row["corners"], r"^\d+-\d+$")
        self.assertEqual(len(daily["dates"]), len(set(daily["dates"])))
        self.assertEqual(daily["dates"], sorted(daily["dates"]))
        boot = self.a.bootstrap()
        self.assertEqual(boot["counts"], db.db_counts(self.conn, TODAY))
        self.assertEqual(boot["counts"]["leagues"], 101)
        self.assertEqual(len(boot["leagues"]), 101)
        self.assertGreater(len(boot["dates"]), 100)
        self.assertIsNotNone(boot["last_update"])
        self.assertTrue(boot["notes"])
        for league in boot["leagues"]:
            self.assertTrue(league["folder"])
            self.assertTrue(league["name"])

    def test_10_sources_are_open_and_keyless(self):
        data = self.a.sources()
        self.assertIn("open-matchday", data["repo"])
        self.assertEqual(len(data["entries"]), 203)
        self.assertIn("atıf", data["license"].lower())
        self.assertFalse(data["scraper"]["api_key"])
        self.assertFalse(data["scraper"]["cookies"])
        self.assertFalse(data["scraper"]["proxy"])
        self.assertFalse(data["scraper"]["login"])
        names = " ".join(s["name"] for s in data["disabled_sources"])
        for name in ("FotMob", "NowGoal", "Sportradar"):
            self.assertIn(name, names)
        self.assertIn("ETag", data["scraper"]["mode"])


class _StubHandler(BaseHTTPRequestHandler):
    counters = {"ratelimit": 0}
    seen = []

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):  # noqa: N802
        type(self).seen.append({
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
        })
        if self.path == "/etag":
            if self.headers.get("If-None-Match") == '"v1"':
                self.send_response(304)
                self.send_header("ETag", '"v1"')
                self.end_headers()
                return
            body = b"date,time,home,away,gw\n2026-01-01,12:00,A,B,1\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("ETag", '"v1"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/forbidden":
            self.send_response(403)
            self.end_headers()
            return
        if self.path == "/ratelimit":
            type(self).counters["ratelimit"] += 1
            if type(self).counters["ratelimit"] == 1:
                self.send_response(429)
                self.send_header("Retry-After", "1")
                self.end_headers()
                return
            body = b"date,time,home,away,gw\n2026-01-02,12:00,C,D,1\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()


class TestScraperPolicy(unittest.TestCase):
    """Koşullu istek, 429 ve 401/403 davranışı yerel sahte sunucuyla."""

    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.old_interval = scraper.MIN_INTERVAL
        scraper.MIN_INTERVAL = 0.0
        cls.dl = scraper.Downloader(verbose=False)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        scraper.MIN_INTERVAL = cls.old_interval

    def test_01_conditional_request_returns_304(self):
        url = self.base + "/etag"
        self.dl.meta[url] = {"etag": '"v1"'}
        status, body, headers = self.dl._request(url)
        self.assertEqual(status, "not_modified")
        self.assertIsNone(body)
        self.assertEqual(headers.get("etag"), '"v1"')

    def test_02_request_headers_have_no_credentials(self):
        url = self.base + "/etag"
        self.dl.meta.pop(url, None)
        seen = len(_StubHandler.seen)
        status, body, _ = self.dl._request(url)
        self.assertEqual(status, "ok")
        self.assertTrue(body.startswith(b"date,"))
        headers = _StubHandler.seen[seen]["headers"]
        self.assertNotIn("authorization", headers)
        self.assertNotIn("cookie", headers)
        self.assertEqual(headers.get("accept-encoding"), "identity")
        self.assertIn("Cornerstats", headers.get("user-agent", ""))

    def test_03_403_blocks_source_permanently(self):
        url = self.base + "/forbidden"
        with self.assertRaises(scraper.SourceBlocked):
            self.dl._request(url)
        self.assertTrue(self.dl.blocked)
        with self.assertRaises(scraper.SourceBlocked):
            self.dl._request(self.base + "/etag")

    def test_04_429_waits_for_retry_after(self):
        url = self.base + "/ratelimit"
        _StubHandler.counters["ratelimit"] = 0
        dl = scraper.Downloader(verbose=False)
        started = time.time()
        status, body, _ = dl._request(url)
        elapsed = time.time() - started
        self.assertEqual(status, "ok")
        self.assertTrue(body.startswith(b"date,"))
        self.assertGreaterEqual(elapsed, 0.95)
        self.assertEqual(_StubHandler.counters["ratelimit"], 2)

    def test_05_csv_validation_rejects_html_and_accepts_real_header(self):
        ok, rows, err = self.dl._validate_csv(
            b"date,time,home,away,gw\n2026-01-01,12:00,A,B,1\n",
            "fixtures",
        )
        self.assertTrue(ok, err)
        self.assertEqual(rows, 1)
        ok, _, err = self.dl._validate_csv(b"<html>blocked</html>", "results")
        self.assertFalse(ok)
        self.assertIn("HTML", err)
        ok, _, err = self.dl._validate_csv(
            b"date,time,home,away,gw\n2026-01-01,12:00,A,B,1\n",
            "results",
        )
        self.assertFalse(ok)
        self.assertIn("eksik", err)


class TestHttpServer(unittest.TestCase):
    """Gerçek HTTP katmanı: statik dosyalar, API'ler, hatalar."""

    @classmethod
    def setUpClass(cls):
        import server as server_mod
        cls.server = server_mod
        cls.service = server_mod.Service()
        server_mod.SERVICE = cls.service
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_mod.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.server.SERVICE = None
        cls.service.conn.close()

    def test_01_static_files(self):
        status, headers, body = fetch(self.base + "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn(b"CORNERSTATS", body)
        status, headers, body = fetch(self.base + "/assets/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers.get("Content-Type", ""))
        self.assertGreater(len(body), 50_000)
        status, headers, body = fetch(self.base + "/assets/style.css")
        self.assertEqual(status, 200)
        self.assertIn("css", headers.get("Content-Type", ""))
        self.assertGreater(len(body), 30_000)
        status, _, body = fetch(self.base + "/favicon.ico")
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")

    def test_02_health(self):
        status, headers, body = fetch(self.base + "/api/health")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["ok"])
        self.assertEqual(data["leagues"], 101)
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_03_api_endpoints(self):
        checks = {
            "/api/bootstrap": ("counts", "leagues", "dates"),
            "/api/overview?threshold=4": ("kpis", "league_table", "today_matches"),
            "/api/table?scope=overall&threshold=4": ("rows", "count"),
            "/api/toplist?scope=home&threshold=4&limit=5": ("rows", "count"),
            "/api/daily?threshold=4": ("date", "fixtures", "results", "dates"),
            "/api/potential?limit=5&threshold=4": ("rows", "note"),
            "/api/over?line=8.5&limit=5&threshold=4": ("rows", "line"),
            "/api/first-half?threshold=4": ("available", "rows", "note"),
            "/api/cards?threshold=4": ("rows", "distribution", "note"),
            "/api/combos?limit=5&threshold=4": ("rows", "note"),
            "/api/trends?limit=10&threshold=4": ("rows", "definitions"),
            "/api/performance": ("overall", "by_kind", "windows"),
            "/api/sources": ("entries", "license", "quality"),
            "/api/search?q=Ars": ("teams", "matches"),
        }
        for path, keys in checks.items():
            status, headers, body = fetch(self.base + path)
            self.assertEqual(status, 200, path)
            data = json.loads(body)
            for key in keys:
                self.assertIn(key, data, f"{path} -> {key}")
        status, _, body = fetch(self.base + "/api/table?scope=home&threshold=4")
        data = json.loads(body)
        self.assertGreater(data["count"], 100)
        self.assertEqual(data["scope"], "home")

    def test_04_error_handling(self):
        status, _, body = fetch(self.base + "/api/does-not-exist")
        self.assertEqual(status, 404)
        self.assertIn("error", json.loads(body))
        status, _, body = fetch(self.base + "/api/table?threshold=99")
        self.assertEqual(status, 400)
        self.assertIn("3-8", json.loads(body)["error"])
        status, _, body = fetch(self.base + "/api/table?scope=bench")
        self.assertEqual(status, 400)
        status, _, body = fetch(self.base + "/api/daily?date=11-12-2026")
        self.assertEqual(status, 400)
        status, _, body = fetch(
            self.base + "/assets/%2e%2e/server.py"
        )
        self.assertEqual(status, 403)
        status, _, body = fetch(self.base + "/assets/yok.js")
        self.assertEqual(status, 404)

    def test_05_search_and_team_detail(self):
        status, _, body = fetch(self.base + "/api/search?q=Ars")
        data = json.loads(body)
        self.assertGreater(len(data["teams"]), 0)
        for team in data["teams"]:
            self.assertIn("ars", team["name"].lower())
        status, _, body = fetch(self.base + "/api/search?q=A")
        self.assertEqual(json.loads(body), {"teams": [], "matches": []})
        team = data["teams"][0]
        query = urllib.parse.urlencode({
            "folder": team["folder"], "name": team["name"], "threshold": 4,
        })
        status, _, body = fetch(self.base + "/api/team?" + query)
        self.assertEqual(status, 200)
        detail = json.loads(body)
        self.assertEqual(detail["team"], team["name"])
        status, _, body = fetch(self.base + "/api/team?folder=yok&name=yok")
        self.assertEqual(status, 404)

    def test_06_security_headers(self):
        status, headers, _ = fetch(self.base + "/api/health")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")
        status, headers, _ = fetch(self.base + "/")
        self.assertEqual(headers.get("Cache-Control"), "no-cache")


class ReportResult(unittest.TextTestResult):
    """Test sürelerini ve sonuçlarını JSON raporu için toplar."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []

    def startTest(self, test):
        self._t0 = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        super().stopTest(test)
        self.records.append((test.id(), round(time.perf_counter() - self._t0, 3)))


def build_report(result: ReportResult, started: datetime,
                 duration: float) -> dict:
    failures = {t.id(): msg for t, msg in result.failures}
    errors = {t.id(): msg for t, msg in result.errors}
    skipped = {t.id(): reason for t, reason in result.skipped}
    tests = []
    for test_id, elapsed in result.records:
        if test_id in failures:
            status = "failed"
            message = failures[test_id].strip().splitlines()[-1][:500]
        elif test_id in errors:
            status = "error"
            message = errors[test_id].strip().splitlines()[-1][:500]
        elif test_id in skipped:
            status = "skipped"
            message = skipped[test_id]
        else:
            status = "passed"
            message = ""
        tests.append({
            "id": test_id, "status": status,
            "duration_sec": elapsed, "message": message,
        })
    tests.sort(key=lambda x: x["id"])
    total = len(tests)
    passed = sum(1 for t in tests if t["status"] == "passed")
    failed = sum(1 for t in tests if t["status"] == "failed")
    errored = sum(1 for t in tests if t["status"] == "error")
    skip = sum(1 for t in tests if t["status"] == "skipped")
    counts = {}
    try:
        conn = db.connect()
        counts = db.db_counts(conn, TODAY)
        conn.close()
    except Exception:  # noqa: BLE001
        counts = {}
    return {
        "app": "Cornerstats",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duration_sec": round(duration, 2),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "command": "python test_cornerstats.py",
        "total": total,
        "passed": passed,
        "failed": failed,
        "errors": errored,
        "skipped": skip,
        "success_rate": round(100.0 * passed / total, 1) if total else 0.0,
        "real_data": counts,
        "tests": tests,
    }


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    started_dt = datetime.now(timezone.utc)
    started = time.perf_counter()
    runner = unittest.TextTestRunner(
        stream=sys.stdout, verbosity=2, resultclass=ReportResult,
    )
    result = runner.run(suite)
    duration = time.perf_counter() - started
    report = build_report(result, started_dt, duration)
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ok = result.wasSuccessful()
    print("\n" + "=" * 66)
    print(f"  TEST SONUCU: {report['passed']}/{report['total']} geçti "
          f"· {report['duration_sec']} sn · %{report['success_rate']} başarı")
    print(f"  Rapor: {REPORT_PATH}")
    if not ok:
        print("  BAŞARISIZ TESTLER:")
        for test, msg in result.failures + result.errors:
            print(f"   - {test.id()}: {msg.strip().splitlines()[-1]}")
    print("=" * 66)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
