# -*- coding: utf-8 -*-
"""Cornerstats - analitik motoru.

Tüm istatistikler SQLite içindeki gerçek maç satırlarından hesaplanır.
Kaynakta olmayan alanlar None döner; 0 ile karıştırılmaz. Hiçbir değer
uydurulmaz. "Potansiyel puanı" bir olasılık iddiası değildir; yalnızca
geçmiş korner ortalamalarından türetilmiş 0-100 ölçeğidir.
"""
from __future__ import annotations

import bisect
import json
import math
import sqlite3
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from database import (
    DATA_DIR, DB_PATH, SEASON, SOURCE_URL, connect, db_counts, init_db,
    load_finished, load_fixtures, load_leagues,
)

BASE_DIR = Path(__file__).resolve().parent
QUALITY_PATH = DATA_DIR / "quality_report.json"
REPORT_PATH = DATA_DIR / "analytics_report.json"
TEST_REPORT_PATH = DATA_DIR / "test_report.json"

SCOPE_TR = {"overall": "Genel", "home": "İç Saha", "away": "Deplasman"}
CONF_TR = {"high": "Yüksek", "medium": "Orta", "low": "Düşük"}

TRENDS = [
    {"key": "corners8", "label": "Maçta 8+ korner", "requires": "corners",
     "desc": "Maç toplamı 8 veya daha fazla korner."},
    {"key": "team4", "label": "Takım 4+ korner", "requires": "corners",
     "desc": "Takım kendi kazandığı korner sayısı 4 veya daha fazla."},
    {"key": "home5", "label": "Ev sahibi 5+ korner", "requires": "home",
     "desc": "Yalnızca takımın iç saha maçlarında ev sahibi 5+ korner."},
    {"key": "away4", "label": "Deplasman 4+ korner", "requires": "away",
     "desc": "Yalnızca takımın deplasman maçlarında deplasman 4+ korner."},
    {"key": "fh3", "label": "İlk yarı 3+ korner", "requires": "1h",
     "desc": "İlk yarı toplam korner 3 veya daha fazla (top-10 lig kapsamı)."},
    {"key": "fh_more", "label": "İlk yarıda daha fazla korner", "requires": "1h",
     "desc": "İlk yarı korneri ikinci yarıdan fazla."},
    {"key": "cards3", "label": "Maçta 3+ kart", "requires": "cards",
     "desc": "Sarı + kırmızı kart toplamı 3 veya daha fazla."},
    {"key": "goal5c", "label": "Gol + takım 5+ korner", "requires": "goal_corners",
     "desc": "Maçta en az 1 gol ve takımın 5+ korneri."},
    {"key": "cards2", "label": "Maçta 1.5 üst kart (2+ kart)", "requires": "cards",
     "desc": "Maç toplam kartı 2 veya daha fazla."},
]


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_local() -> str:
    return date.today().isoformat()


def safe_avg(values: Iterable[Optional[float]]) -> Optional[float]:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    return sum(clean) / len(clean)


def mean_or_none(values: Iterable[Optional[float]]) -> Optional[float]:
    clean = [v for v in values if v is not None]
    if len(clean) != len(list(values)):
        return None
    if not clean:
        return None
    return sum(clean) / len(clean)


def r2(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), 2)


def pct(hits: int, total: int) -> Optional[float]:
    if not total:
        return None
    return round(100.0 * hits / total, 1)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def parse_goal_minutes(value: Optional[str]) -> list[int]:
    if not value:
        return []
    out = []
    for part in str(value).split(","):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return out


def has_corners(m: dict) -> bool:
    return m.get("home_corners") is not None and m.get("away_corners") is not None


def has_1h(m: dict) -> bool:
    return all(m.get(k) is not None for k in (
        "home_corners_1h", "away_corners_1h",
        "home_corners_2h", "away_corners_2h",
    ))


def has_cards(m: dict) -> bool:
    return all(m.get(k) is not None for k in (
        "home_yellow", "away_yellow", "home_red", "away_red",
    ))


def total_corners(m: dict) -> Optional[int]:
    if not has_corners(m):
        return None
    return int(m["home_corners"]) + int(m["away_corners"])


def total_1h(m: dict) -> Optional[int]:
    if not has_1h(m):
        return None
    return int(m["home_corners_1h"]) + int(m["away_corners_1h"])


def total_2h(m: dict) -> Optional[int]:
    if not has_1h(m):
        return None
    return int(m["home_corners_2h"]) + int(m["away_corners_2h"])


def total_cards(m: dict) -> Optional[int]:
    if not has_cards(m):
        return None
    return (int(m["home_yellow"]) + int(m["away_yellow"])
            + int(m["home_red"]) + int(m["away_red"]))


def confidence_level(min_sample: int) -> str:
    if min_sample >= 8:
        return "high"
    if min_sample >= 4:
        return "medium"
    return "low"


class Analytics:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.today = today_local()
        self.leagues: dict[str, dict] = {}
        self.teams: dict[str, list[str]] = defaultdict(list)
        self.finished: list[dict] = []
        self.fixtures: list[dict] = []
        self.by_team: dict[tuple[str, str], list[dict]] = {}
        self.by_folder: dict[str, list[dict]] = defaultdict(list)
        self.fixtures_by_folder: dict[str, list[dict]] = defaultdict(list)
        self.match_index: dict[str, dict] = {}
        self._cache: dict[str, Any] = {}
        self._backtest: Optional[dict] = None
        self.reload()

    # ------------------------------------------------------------------ load
    def reload(self) -> None:
        self._cache.clear()
        self._backtest = None
        self.leagues = {r["folder"]: dict(r) for r in load_leagues(self.conn)}
        self.finished = [dict(r) for r in load_finished(self.conn)]
        self.fixtures = [
            dict(r) for r in load_fixtures(self.conn, since=self.today)
        ]
        self.by_team = defaultdict(list)
        self.by_folder = defaultdict(list)
        self.fixtures_by_folder = defaultdict(list)
        self.match_index = {}
        self.teams = defaultdict(list)

        for m in self.finished:
            m["goal_minutes_list"] = parse_goal_minutes(m.get("goal_minutes"))
            self.by_folder[m["folder"]].append(m)
            self.by_team[(m["folder"], m["home"])].append(m)
            self.by_team[(m["folder"], m["away"])].append(m)
            self.match_index[m["id"]] = m
            self.teams[m["folder"]].append(m["home"])
            self.teams[m["folder"]].append(m["away"])
        for folder in self.by_folder:
            self.by_folder[folder].sort(key=lambda x: (x["date"], x["id"]))
            self.teams[folder] = sorted(set(self.teams[folder]))
        for key, rows in self.by_team.items():
            rows.sort(key=lambda x: (x["date"], x["id"]), reverse=True)

        for m in self.fixtures:
            self.fixtures_by_folder[m["folder"]].append(m)
            self.match_index[m["id"]] = m
        for folder in self.fixtures_by_folder:
            self.fixtures_by_folder[folder].sort(
                key=lambda x: (x["date"], x.get("time") or "", x["id"])
            )

    def meta(self, key: str, default=None):
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key=?", (key,)
        ).fetchone()
        return row["value"] if row else default

    # ------------------------------------------------------------- utilities
    def sample(self, m: dict, folder: str, team: str,
               threshold: int) -> dict:
        is_home = m["home"] == team
        corners_for = m["home_corners"] if is_home else m["away_corners"]
        corners_against = m["away_corners"] if is_home else m["home_corners"]
        result = None
        if m.get("ft_result"):
            result = (m["ft_result"] if is_home
                      else {"H": "A", "A": "H", "D": "D"}.get(m["ft_result"]))
        sample = {
            "id": m["id"], "date": m["date"], "opponent":
                m["away"] if is_home else m["home"],
            "venue": "home" if is_home else "away",
            "corners_for": corners_for, "corners_against": corners_against,
            "total": total_corners(m), "result": result,
            "score_for": m["ft_home"] if is_home else m["ft_away"],
            "score_against": m["ft_away"] if is_home else m["ft_home"],
            "hit": (int(corners_for >= threshold)
                    if corners_for is not None else None),
        }
        if total_cards(m) is not None:
            sample["cards"] = total_cards(m)
        if has_1h(m):
            sample["fh_corners_for"] = (
                m["home_corners_1h"] if is_home else m["away_corners_1h"]
            )
            sample["fh_total"] = total_1h(m)
        return sample

    def team_samples(self, folder: str, team: str, scope: str = "overall",
                     threshold: int = 4, only_corners: bool = True) -> list[dict]:
        rows = self.by_team.get((folder, team), [])
        out = []
        for m in rows:
            if scope == "home" and m["home"] != team:
                continue
            if scope == "away" and m["away"] != team:
                continue
            if only_corners and not has_corners(m):
                continue
            out.append(self.sample(m, folder, team, threshold))
        return out

    def league_played(self, folder: str, team: str, scope: str = "overall") -> int:
        rows = self.by_team.get((folder, team), [])
        if scope == "home":
            return sum(1 for m in rows if m["home"] == team)
        if scope == "away":
            return sum(1 for m in rows if m["away"] == team)
        return len(rows)

    def team_row(self, folder: str, team: str, scope: str, threshold: int) -> dict:
        samples = self.team_samples(folder, team, scope, threshold)
        played = self.league_played(folder, team, scope)
        lg = self.leagues.get(folder, {})
        if not samples:
            return {
                "team": team, "folder": folder,
                "league_name": lg.get("name", folder),
                "country": lg.get("country", ""), "scope": scope,
                "played": played, "sample": 0,
                "points": None, "corners_for": None, "corners_against": None,
                "diff": None, "avg_for": None, "avg_against": None,
                "over_threshold": None, "over5": None, "hit_pct": None,
                "form5": [], "form10": [], "data": False,
            }
        cf = sum(int(s["corners_for"]) for s in samples)
        ca = sum(int(s["corners_against"]) for s in samples)
        over = sum(int(s["hit"]) for s in samples)
        over5 = sum(1 for s in samples if int(s["corners_for"]) >= 5)
        avg_for = cf / len(samples)
        avg_against = ca / len(samples)
        row = {
            "team": team, "folder": folder,
            "league_name": lg.get("name", folder),
            "country": lg.get("country", ""), "scope": scope,
            "played": played, "sample": len(samples),
            "points": over * 3,
            "corners_for": cf, "corners_against": ca, "diff": cf - ca,
            "avg_for": r2(avg_for), "avg_against": r2(avg_against),
            "over_threshold": over, "over5": over5,
            "hit_pct": pct(over, len(samples)),
            "form5": list(reversed(samples[:5])),
            "form10": list(reversed(samples[:10])),
            "data": True,
        }
        return row

    def table(self, league: str = "all", scope: str = "overall",
              threshold: int = 4) -> dict:
        key = f"table|{league}|{scope}|{threshold}"
        if key in self._cache:
            return self._cache[key]
        folders = ([league] if league != "all"
                   else sorted(self.leagues.keys()))
        rows = []
        excluded = 0
        for folder in folders:
            for team in self.teams.get(folder, []):
                row = self.team_row(folder, team, scope, threshold)
                if row["data"]:
                    rows.append(row)
                else:
                    excluded += 1
        rows.sort(key=lambda x: (
            -(x["points"] or 0), -(x["diff"] or 0), -(x["corners_for"] or 0),
            -(x["avg_for"] or 0), -(x["hit_pct"] or 0), x["team"],
        ))
        for i, row in enumerate(rows, 1):
            row["rank"] = i
        result = {
            "scope": scope, "scope_label": SCOPE_TR.get(scope, scope),
            "league": league, "threshold": threshold,
            "rows": rows, "count": len(rows),
            "excluded_teams_no_corner_data": excluded,
            "note": (
                "Puan: takımın maç başına korneri eşik ve üzerindeyse 3 puan. "
                "Sıralama: puan, korner averajı, kazanılan korner, ortalama, "
                "eşik üstü başarı yüzdesi. Tablo yalnızca korner verisi olan "
                "maçları kullanır."
            ),
        }
        self._cache[key] = result
        return result

    def toplist(self, league: str = "all", scope: str = "home",
                threshold: int = 4, limit: int = 20) -> dict:
        scoped = self.table(league, scope, threshold)["rows"]
        rows = [r for r in scoped if r["sample"] >= 2]
        rows.sort(key=lambda x: (-(x["avg_for"] or 0), -(x["diff"] or 0),
                                 x["team"]))
        rows = rows[:limit]
        for i, row in enumerate(rows, 1):
            row["rank"] = i
        return {
            "scope": scope, "scope_label": SCOPE_TR.get(scope, scope),
            "rows": rows, "count": len(rows), "limit": limit,
            "note": ("En az 2 korner verili maçı olan takımlar; sıralama "
                     "maç başına kazanılan korner ortalamasına göre."),
        }

    # ------------------------------------------------------------- potential
    def _venue_avgs(self, folder: str, team: str, scope: str,
                    threshold: int) -> dict:
        samples = self.team_samples(folder, team, scope, threshold)
        if not samples:
            return {}
        fh_samples = [s for s in samples if s.get("fh_corners_for") is not None]
        cards = [s for s in samples if s.get("cards") is not None]
        return {
            "sample": len(samples),
            "for": sum(s["corners_for"] for s in samples) / len(samples),
            "against": sum(s["corners_against"] for s in samples) / len(samples),
            "total": sum(s["total"] for s in samples) / len(samples),
            "fh_for": (safe_avg([s["fh_corners_for"] for s in fh_samples])
                       if fh_samples else None),
            "fh_sample": len(fh_samples),
            "cards": (sum(s["cards"] for s in cards) / len(cards)
                      if cards else None),
            "cards_sample": len(cards),
        }

    def _recent(self, folder: str, team: str, threshold: int,
                limit: int) -> list[dict]:
        return self.team_samples(folder, team, "overall", threshold)[:limit]

    def potential_row(self, m: dict, folder: str, threshold: int) -> Optional[dict]:
        home, away = m["home"], m["away"]
        hh = self._venue_avgs(folder, home, "home", threshold)
        aa = self._venue_avgs(folder, away, "away", threshold)
        if not hh or not aa or hh.get("sample", 0) < 2 or aa.get("sample", 0) < 2:
            return None
        exp_home = safe_avg([hh.get("for"), aa.get("against")])
        exp_away = safe_avg([aa.get("for"), hh.get("against")])
        if exp_home is None or exp_away is None:
            return None
        exp_total = exp_home + exp_away
        ho = self._venue_avgs(folder, home, "overall", threshold)
        ao = self._venue_avgs(folder, away, "overall", threshold)
        card_expected = None
        if ho.get("cards") is not None and ao.get("cards") is not None:
            card_expected = ho["cards"] + ao["cards"]
        first_half = None
        if hh.get("fh_for") is not None and aa.get("fh_for") is not None:
            first_half = hh["fh_for"] + aa["fh_for"]
        recent_home = self._recent(folder, home, threshold, 10)
        recent_away = self._recent(folder, away, threshold, 10)
        totals10 = [s["total"] for s in recent_home + recent_away]
        totals5 = [s["total"] for s in (recent_home[:5] + recent_away[:5])]
        score = clamp((exp_total - 4.0) / 9.0 * 100.0)
        min_sample = min(hh["sample"], aa["sample"])
        conf = confidence_level(min_sample)
        lg = self.leagues.get(folder, {})
        return {
            "id": m["id"], "league": folder,
            "league_name": lg.get("name", folder),
            "country": lg.get("country", ""),
            "date": m["date"], "time": m.get("time"),
            "home": home, "away": away,
            "home_avg": r2(hh.get("for")), "away_avg": r2(aa.get("for")),
            "home_against": r2(hh.get("against")),
            "away_against": r2(aa.get("against")),
            "home_sample": hh["sample"], "away_sample": aa["sample"],
            "sample": hh["sample"] + aa["sample"],
            "expected_home": r2(exp_home), "expected_away": r2(exp_away),
            "expected_total": r2(exp_total),
            "first_half_expected": r2(first_half),
            "card_expected": r2(card_expected),
            "card_score": (round(clamp((card_expected - 1.5) / 5.0 * 100))
                           if card_expected is not None else None),
            "home_last5": r2(safe_avg([s["total"] for s in recent_home[:5]])),
            "home_last10": r2(safe_avg([s["total"] for s in recent_home])),
            "away_last5": r2(safe_avg([s["total"] for s in recent_away[:5]])),
            "away_last10": r2(safe_avg([s["total"] for s in recent_away])),
            "recent5_avg": r2(safe_avg(totals5)),
            "recent10_avg": r2(safe_avg(totals10)),
            "recent_sample": len(totals10),
            "potential_score": int(round(score)),
            "confidence": conf, "confidence_tr": CONF_TR[conf],
            "source_url": m.get("source_url"),
            "explanation": (
                "Beklenen ev sahibi korneri = (ev sahibinin iç saha korner "
                "ortalaması + deplasmanın deplasmanda rakibe verdiği korner "
                "ortalaması) / 2. Aynı formül deplasman için tersi."
            ),
        }

    def potential_rows(self, league: str = "all", threshold: int = 4,
                       limit: int = 200) -> list[dict]:
        key = f"potential|{league}|{threshold}|{limit}"
        if key in self._cache:
            return self._cache[key]
        rows = []
        fixtures = (self.fixtures if league == "all"
                    else [m for m in self.fixtures if m["folder"] == league])
        for m in fixtures:
            row = self.potential_row(m, m["folder"], threshold)
            if row:
                rows.append(row)
        rows.sort(key=lambda x: (-(x["potential_score"] or 0),
                                 -(x["sample"] or 0), x["date"], x["time"] or ""))
        rows = rows[:limit]
        self._cache[key] = rows
        return rows

    def over_rows(self, line: float, league: str = "all",
                  threshold: int = 4, limit: int = 200) -> list[dict]:
        key = f"over|{line}|{league}|{threshold}|{limit}"
        if key in self._cache:
            return self._cache[key]
        pools = {8.5: self.potential_rows(league, threshold, 1000)}
        potentials = pools[8.5]
        rows = []
        for p in potentials:
            folder = p["league"]
            home, away = p["home"], p["away"]
            hh = self.team_samples(folder, home, "home", threshold)
            aa = self.team_samples(folder, away, "away", threshold)
            venue = hh + aa
            if len(venue) < 4:
                continue
            recent_h = self._recent(folder, home, threshold, 10)
            recent_a = self._recent(folder, away, threshold, 10)
            recent = recent_h + recent_a
            v_hits = sum(1 for s in venue if s["total"] > line)
            r_hits = sum(1 for s in recent if s["total"] > line)
            v_rate = v_hits / len(venue) if venue else None
            r_rate = (r_hits / len(recent)) if recent else None
            if v_rate is None:
                continue
            rate = (v_rate * 0.65 + r_rate * 0.35
                    if r_rate is not None else v_rate)
            min_sample = min(len(hh), len(aa))
            conf = confidence_level(min_sample)
            row = dict(p)
            row.update({
                "line": line,
                "line_rate": round(rate * 100, 1),
                "venue_rate": round(v_rate * 100, 1),
                "recent_rate": (round(r_rate * 100, 1)
                                if r_rate is not None else None),
                "venue_hits": v_hits, "venue_sample": len(venue),
                "recent_hits": r_hits, "recent_sample": len(recent),
                "confidence": conf, "confidence_tr": CONF_TR[conf],
                "hit_label": f"{int(line) + 1}+ korner",
            })
            rows.append(row)
        rows.sort(key=lambda x: (-(x["line_rate"] or 0),
                                 -(x["venue_sample"] or 0), x["date"]))
        rows = rows[:limit]
        result = {
            "line": line, "rows": rows, "count": len(rows),
            "note": (
                f"{line} üst = maç toplamı en az {int(line) + 1} korner. "
                "Oran, ev sahibinin iç saha + deplasmanın deplasman maçları "
                "ile iki takımın son 10 maçının birleşik örnekleminden "
                "hesaplanır (%65 saha, %35 güncel form). Tarihsel "
                "gerçekleşmedir; gelecek garantisi değildir."
            ),
        }
        self._cache[key] = result
        return result

    # ------------------------------------------------------------ first half
    def first_half(self, league: str = "all", threshold: int = 4,
                   limit: int = 20) -> dict:
        key = f"fh|{league}|{threshold}|{limit}"
        if key in self._cache:
            return self._cache[key]
        folders = ([league] if league != "all" else sorted(self.leagues))
        rows = []
        coverage = 0
        total_matches = 0
        for folder in folders:
            for m in self.by_folder.get(folder, []):
                total_matches += 1
                if has_1h(m):
                    coverage += 1
            for team in self.teams.get(folder, []):
                # Doğrudan maç kayıtlarından hesapla; örneklem filtresi gerekmez.
                fh_for = []
                fh_against = []
                sh_for = []
                sh_total = []
                fh_totals = []
                last = []
                for m in self.by_team.get((folder, team), []):
                    if not has_1h(m):
                        continue
                    is_home = m["home"] == team
                    f = m["home_corners_1h"] if is_home else m["away_corners_1h"]
                    a = m["away_corners_1h"] if is_home else m["home_corners_1h"]
                    s2 = m["home_corners_2h"] if is_home else m["away_corners_2h"]
                    fh_for.append(f)
                    fh_against.append(a)
                    sh_for.append(s2)
                    sh_total.append(total_2h(m))
                    fh_totals.append(total_1h(m))
                    last.append({
                        "date": m["date"], "opponent":
                            m["away"] if is_home else m["home"],
                        "venue": "home" if is_home else "away",
                        "fh_for": f, "fh_against": a,
                        "fh_total": total_1h(m), "sh_for": s2,
                    })
                n = len(fh_for)
                if not n:
                    continue
                lg = self.leagues.get(folder, {})
                rows.append({
                    "team": team, "folder": folder,
                    "league_name": lg.get("name", folder),
                    "sample": n,
                    "fh_for_avg": r2(sum(fh_for) / n),
                    "fh_against_avg": r2(sum(fh_against) / n),
                    "sh_for_avg": r2(sum(sh_for) / n),
                    "fh_total_avg": r2(sum(fh_totals) / n),
                    "sh_total_avg": r2(safe_avg(sh_total)),
                    "fh_2plus_pct": pct(sum(1 for v in fh_for if v >= 2), n),
                    "fh_3plus_pct": pct(sum(1 for v in fh_for if v >= 3), n),
                    "fh_share_pct": (round(100 * sum(fh_for)
                                           / (sum(fh_for) + sum(sh_for)), 1)
                                     if (sum(fh_for) + sum(sh_for)) else None),
                    "last": list(reversed(last[:10])),
                })
        by_for = sorted(rows, key=lambda x: (-(x["fh_for_avg"] or 0),
                                             -(x["sample"] or 0)))[:limit]
        by_against = sorted(rows, key=lambda x: (-(x["fh_against_avg"] or 0),
                                                 -(x["sample"] or 0)))[:limit]
        for i, row in enumerate(by_for, 1):
            row["rank_for"] = i
        for i, row in enumerate(by_against, 1):
            row["rank_against"] = i
        result = {
            "rows": by_for, "against_rows": by_against,
            "coverage_matches": coverage, "total_matches": total_matches,
            "available": bool(rows),
            "note": (
                (f"Kaynak bu sürümde ilk yarı korner kırılımı sağlamıyor "
                 f"({coverage}/{total_matches} maç). Değer uydurulmadı.")
                if coverage == 0 else
                f"İlk yarı korner kırılımı {coverage} maçta mevcut. "
                "Kapsam dışı maçlar boş bırakılır; değer uydurulmaz."
            ),
        }
        self._cache[key] = result
        return result

    # ----------------------------------------------------------------- cards
    def cards(self, league: str = "all", threshold: int = 4,
              limit: int = 20) -> dict:
        key = f"cards|{league}|{threshold}|{limit}"
        if key in self._cache:
            return self._cache[key]
        folders = ([league] if league != "all" else sorted(self.leagues))
        rows = []
        dist = defaultdict(int)
        for folder in folders:
            for m in self.by_folder.get(folder, []):
                tc = total_cards(m)
                if tc is not None:
                    dist[str(min(tc, 8))] += 1
            for team in self.teams.get(folder, []):
                samples = []
                for m in self.by_team.get((folder, team), []):
                    if not has_cards(m):
                        continue
                    is_home = m["home"] == team
                    yellow = m["home_yellow"] if is_home else m["away_yellow"]
                    red = m["home_red"] if is_home else m["away_red"]
                    opp = (m["away_yellow"] + m["away_red"] if is_home
                           else m["home_yellow"] + m["home_red"])
                    samples.append({
                        "date": m["date"],
                        "opponent": m["away"] if is_home else m["home"],
                        "venue": "home" if is_home else "away",
                        "yellow": yellow, "red": red,
                        "cards": yellow + red, "opp_cards": opp,
                        "match_cards": total_cards(m),
                    })
                if not samples:
                    continue
                n = len(samples)
                lg = self.leagues.get(folder, {})
                home_s = [s for s in samples if s["venue"] == "home"]
                away_s = [s for s in samples if s["venue"] == "away"]
                over25 = sum(1 for s in samples if s["match_cards"] > 2.5)
                over35 = sum(1 for s in samples if s["match_cards"] > 3.5)
                over45 = sum(1 for s in samples if s["match_cards"] > 4.5)
                rows.append({
                    "team": team, "folder": folder,
                    "league_name": lg.get("name", folder),
                    "sample": n,
                    "yellow_avg": r2(sum(s["yellow"] for s in samples) / n),
                    "red_avg": r2(sum(s["red"] for s in samples) / n),
                    "cards_avg": r2(sum(s["cards"] for s in samples) / n),
                    "opp_cards_avg": r2(sum(s["opp_cards"] for s in samples) / n),
                    "match_cards_avg": r2(sum(s["match_cards"] for s in samples) / n),
                    "home_cards_avg": (r2(sum(s["cards"] for s in home_s)
                                          / len(home_s)) if home_s else None),
                    "away_cards_avg": (r2(sum(s["cards"] for s in away_s)
                                          / len(away_s)) if away_s else None),
                    "over25_pct": pct(over25, n),
                    "over35_pct": pct(over35, n),
                    "over45_pct": pct(over45, n),
                    "last5": list(reversed(samples[:5])),
                    "last10": list(reversed(samples[:10])),
                    "total_cards": sum(s["cards"] for s in samples),
                })
        by_cards = sorted(rows, key=lambda x: (-(x["cards_avg"] or 0),
                                               -(x["sample"] or 0)))[:limit]
        by_opp = sorted(rows, key=lambda x: (-(x["opp_cards_avg"] or 0),
                                             -(x["sample"] or 0)))[:limit]
        for i, row in enumerate(by_cards, 1):
            row["rank"] = i
        for i, row in enumerate(by_opp, 1):
            row["rank_opp"] = i
        result = {
            "rows": by_cards, "opponent_rows": by_opp,
            "distribution": {k: v for k, v in sorted(dist.items())},
            "available": bool(rows),
            "first_half_cards_available": False,
            "first_half_cards_note": (
                "Kaynak, ilk yarı kart kırılımı sağlamıyor. Bu nedenle ilk "
                "yarı kart istatistiği gösterilmez; sıfır varsayılmaz."
            ),
            "note": ("Kart oranları yalnızca dört kart alanı da dolu olan "
                     "maçlardan hesaplanır. Sarı ve kırmızı kartlar birlikte "
                     "sayılır."),
        }
        self._cache[key] = result
        return result

    # ---------------------------------------------------------------- combos
    def combo_history(self, league: str = "all") -> list[dict]:
        folders = ([league] if league != "all" else sorted(self.leagues))
        flags = {
            "goal_corner": {"n": 0, "hits": 0},
            "goal_card": {"n": 0, "hits": 0},
            "corner_card": {"n": 0, "hits": 0},
            "all": {"n": 0, "hits": 0},
        }
        for folder in folders:
            for m in self.by_folder.get(folder, []):
                if not has_corners(m) or not has_cards(m):
                    continue
                goals = (m["ft_home"] or 0) + (m["ft_away"] or 0)
                tc = total_corners(m)
                tk = total_cards(m)
                if goals is None or tc is None or tk is None:
                    continue
                for key in flags:
                    flags[key]["n"] += 1
                if goals >= 1 and tc >= 8:
                    flags["goal_corner"]["hits"] += 1
                if goals >= 1 and tk >= 3:
                    flags["goal_card"]["hits"] += 1
                if tc >= 8 and tk >= 3:
                    flags["corner_card"]["hits"] += 1
                if goals >= 1 and tc >= 8 and tk >= 3:
                    flags["all"]["hits"] += 1
        labels = {
            "goal_corner": "Gol + 8 korner",
            "goal_card": "Gol + 3 kart",
            "corner_card": "8 korner + 3 kart",
            "all": "Gol + 8 korner + 3 kart",
        }
        desc = {
            "goal_corner": "Maçta en az 1 gol ve toplam 8+ korner.",
            "goal_card": "Maçta en az 1 gol ve toplam 3+ kart.",
            "corner_card": "Maçta toplam 8+ korner ve 3+ kart.",
            "all": "Maçta en az 1 gol, 8+ korner ve 3+ kart.",
        }
        out = []
        for key, item in flags.items():
            out.append({
                "key": key, "label": labels[key], "description": desc[key],
                "matches": item["n"], "hits": item["hits"],
                "pct": pct(item["hits"], item["n"]),
            })
        return out

    def combos(self, league: str = "all", threshold: int = 4,
               limit: int = 60) -> dict:
        key = f"combos|{league}|{threshold}|{limit}"
        if key in self._cache:
            return self._cache[key]
        history = self.combo_history(league)
        fixtures = (self.fixtures if league == "all"
                    else [m for m in self.fixtures if m["folder"] == league])
        rows = []
        for m in fixtures:
            if len(rows) >= 400:
                break
            folder = m["folder"]
            pool = []
            for team, opponent in ((m["home"], m["away"]), (m["away"], m["home"])):
                for s in self._recent(folder, team, threshold, 10):
                    pool.append(s)
            usable = [s for s in pool if s.get("total") is not None]
            if len(usable) < 4:
                continue
            hit = {"goal_corner": 0, "goal_card": 0,
                   "corner_card": 0, "all": 0}
            n = 0
            for s in usable:
                match = next((x for x in self.by_folder[folder]
                              if x["id"] == s["id"]), None)
                if not match or not has_cards(match):
                    continue
                goals = (match["ft_home"] or 0) + (match["ft_away"] or 0)
                tc = s["total"]
                tk = total_cards(match)
                if tk is None:
                    continue
                n += 1
                if goals >= 1 and tc >= 8:
                    hit["goal_corner"] += 1
                if goals >= 1 and tk >= 3:
                    hit["goal_card"] += 1
                if tc >= 8 and tk >= 3:
                    hit["corner_card"] += 1
                if goals >= 1 and tc >= 8 and tk >= 3:
                    hit["all"] += 1
            if n < 4:
                continue
            lg = self.leagues.get(folder, {})
            rates = {k: pct(v, n) for k, v in hit.items()}
            rows.append({
                "id": m["id"], "league": folder,
                "league_name": lg.get("name", folder),
                "country": lg.get("country", ""),
                "date": m["date"], "time": m.get("time"),
                "home": m["home"], "away": m["away"],
                "sample": n, "hits": hit, "rates": rates,
                "best": max(rates, key=lambda k: rates[k] or 0),
                "confidence": confidence_level(min(10, n)),
            })
        for row in rows:
            row["confidence_tr"] = CONF_TR[row["confidence"]]
        rows.sort(key=lambda x: (-(x["rates"]["all"] or 0), -x["sample"]))
        rows = rows[:limit]
        result = {
            "history": history, "rows": rows, "count": len(rows),
            "definitions": {
                "goal_corner": "1+ gol & 8+ toplam korner",
                "goal_card": "1+ gol & 3+ toplam kart",
                "corner_card": "8+ toplam korner & 3+ toplam kart",
                "all": "1+ gol & 8+ korner & 3+ kart",
            },
            "note": (
                "Fikstür satırları, iki takımın son 10 maçındaki gerçek "
                "kombinasyon tekrarlarından hesaplanır. Örneklem sayısı "
                "gösterilir; düşük örneklem güvenilir değildir."
            ),
        }
        self._cache[key] = result
        return result

    # ---------------------------------------------------------------- trends
    def _trend_eval(self, key: str, m: dict, team: str,
                    threshold: int) -> Optional[bool]:
        is_home = m["home"] == team
        if key in ("corners8", "team4", "home5", "away4"):
            if not has_corners(m):
                return None
            tc = total_corners(m)
            cf = m["home_corners"] if is_home else m["away_corners"]
            if key == "corners8":
                return tc >= 8
            if key == "team4":
                return cf >= threshold
            if key == "home5":
                if not is_home:
                    return None
                return m["home_corners"] >= 5
            if key == "away4":
                if is_home:
                    return None
                return m["away_corners"] >= 4
        if key in ("fh3", "fh_more"):
            if not has_1h(m):
                return None
            if key == "fh3":
                return total_1h(m) >= 3
            return total_1h(m) > total_2h(m)
        if key in ("cards3", "cards2"):
            tk = total_cards(m)
            if tk is None:
                return None
            return tk >= (3 if key == "cards3" else 2)
        if key == "goal5c":
            if not has_corners(m) or m["ft_home"] is None:
                return None
            goals = (m["ft_home"] or 0) + (m["ft_away"] or 0)
            cf = m["home_corners"] if is_home else m["away_corners"]
            return goals >= 1 and cf >= 5
        return None

    def team_trends(self, folder: str, team: str, threshold: int) -> list[dict]:
        out = []
        matches = self.by_team.get((folder, team), [])
        for trend in TRENDS:
            evals = []
            for m in matches:
                value = self._trend_eval(trend["key"], m, team, threshold)
                if value is None:
                    continue
                evals.append((m, value))
            if len(evals) < 5:
                continue
            hits = sum(1 for _, v in evals if v)
            if hits < 3:
                continue
            hit_pct = round(100 * hits / len(evals), 1)
            if hit_pct < 50:
                continue
            last5 = evals[:5]
            last10 = evals[:10]
            home_evals = [(m, v) for m, v in evals if m["home"] == team]
            away_evals = [(m, v) for m, v in evals if m["away"] == team]
            lg = self.leagues.get(folder, {})
            out.append({
                "team": team, "folder": folder,
                "league_name": lg.get("name", folder),
                "trend": trend["key"], "label": trend["label"],
                "description": trend["desc"],
                "hits": hits, "sample": len(evals), "pct": hit_pct,
                "last5_hits": sum(1 for _, v in last5 if v),
                "last5_sample": len(last5),
                "last10_hits": sum(1 for _, v in last10 if v),
                "last10_sample": len(last10),
                "last_date": evals[0][0]["date"],
                "home_hits": sum(1 for _, v in home_evals if v),
                "home_sample": len(home_evals),
                "away_hits": sum(1 for _, v in away_evals if v),
                "away_sample": len(away_evals),
            })
        return out

    def trends(self, league: str = "all", threshold: int = 4,
               limit: int = 120) -> dict:
        key = f"trends|{league}|{threshold}|{limit}"
        if key in self._cache:
            return self._cache[key]
        folders = ([league] if league != "all" else sorted(self.leagues))
        rows = []
        for folder in folders:
            for team in self.teams.get(folder, []):
                rows.extend(self.team_trends(folder, team, threshold))
        rows.sort(key=lambda x: (-(x["pct"] or 0), -(x["hits"] or 0),
                                 x["team"]))
        definition = [{"key": t["key"], "label": t["label"],
                       "description": t["desc"]} for t in TRENDS]
        result = {
            "rows": rows[:limit], "count": len(rows), "definitions": definition,
            "note": ("Yalnızca en az 5 geçerli maçta en az 3 kez tekrarlanan "
                     "ve %50 üzeri gerçekleşen eğilimler listelenir. Tek "
                     "seferlik olaylar trend sayılmaz."),
        }
        self._cache[key] = result
        return result

    # ------------------------------------------------------------- backtest
    def ensure_backtest(self) -> dict:
        if self._backtest is not None:
            return self._backtest
        preds: list[dict] = []
        created = now_utc()
        for folder, matches in self.by_folder.items():
            hist = defaultdict(lambda: {"home": [], "away": []})
            by_date = defaultdict(list)
            for m in matches:
                by_date[m["date"]].append(m)
            for date_s in sorted(by_date):
                group = by_date[date_s]
                for m in group:
                    if not has_corners(m):
                        continue
                    home, away = m["home"], m["away"]
                    hh = hist[home]["home"]
                    aa = hist[away]["away"]
                    if len(hh) < 3 or len(aa) < 3:
                        continue
                    h_for = sum(x[0] for x in hh) / len(hh)
                    h_against = sum(x[1] for x in hh) / len(hh)
                    a_for = sum(x[0] for x in aa) / len(aa)
                    a_against = sum(x[1] for x in aa) / len(aa)
                    exp_home = (h_for + a_against) / 2
                    exp_away = (a_for + h_against) / 2
                    exp_total = exp_home + exp_away
                    actual_total = total_corners(m)
                    actual_home = m["home_corners"]
                    bucket = self._score_bucket(exp_total)
                    for kind, line in (("over85", 8.5), ("over75", 7.5)):
                        predicted = "over" if exp_total > line else "under"
                        actual = "over" if actual_total > line else "under"
                        preds.append({
                            "id": f"{m['id']}|{kind}", "match_id": m["id"],
                            "folder": folder, "date": date_s, "kind": kind,
                            "expected": round(exp_total, 3),
                            "predicted": predicted, "actual": actual_total,
                            "hit": int(predicted == actual), "bucket": bucket,
                            "created_at": created,
                        })
                    predicted = "home4+" if exp_home >= 4.5 else "home4-"
                    actual = "home4+" if actual_home >= 4 else "home4-"
                    preds.append({
                        "id": f"{m['id']}|home4", "match_id": m["id"],
                        "folder": folder, "date": date_s, "kind": "home4",
                        "expected": round(exp_home, 3),
                        "predicted": predicted, "actual": actual_home,
                        "hit": int(predicted == actual), "bucket": bucket,
                        "created_at": created,
                    })
                # Gün sonunda geçmişi güncelle (aynı gün sızıntısını önler)
                for m in group:
                    if not has_corners(m):
                        continue
                    hist[m["home"]]["home"].append(
                        (m["home_corners"], m["away_corners"]))
                    hist[m["away"]]["away"].append(
                        (m["away_corners"], m["home_corners"]))

        self.conn.execute("DELETE FROM backtest")
        self.conn.executemany(
            "INSERT OR REPLACE INTO backtest(id, match_id, folder, date, kind, "
            "expected, predicted, actual, hit, bucket, created_at) "
            "VALUES(:id,:match_id,:folder,:date,:kind,:expected,:predicted,"
            ":actual,:hit,:bucket,:created_at)",
            preds,
        )
        self.conn.commit()
        self._backtest = self._summarize_backtest(preds)
        return self._backtest

    @staticmethod
    def _score_bucket(exp_total: float) -> str:
        score = clamp((exp_total - 4.0) / 9.0 * 100.0)
        if score < 40:
            return "0-39"
        if score < 60:
            return "40-59"
        if score < 80:
            return "60-79"
        return "80-100"

    def _summarize_backtest(self, preds: list[dict]) -> dict:
        def summary(items: list[dict], kind: Optional[str] = None) -> dict:
            subset = [p for p in items if kind is None or p["kind"] == kind]
            total = len(subset)
            correct = sum(1 for p in subset if p["hit"])
            return {
                "total": total, "correct": correct, "wrong": total - correct,
                "accuracy": pct(correct, total),
            }

        by_kind = []
        labels = {"over85": "8.5 üst modeli", "over75": "7.5 üst modeli",
                  "home4": "Ev sahibi 4+ korner modeli"}
        for kind in ("over85", "over75", "home4"):
            item = summary(preds, kind)
            item["kind"] = kind
            item["label"] = labels[kind]
            by_kind.append(item)

        over85 = [p for p in preds if p["kind"] == "over85"]
        errors = [abs(p["actual"] - p["expected"]) for p in over85]
        overall = summary(preds, "over85")
        overall["avg_error"] = r2(safe_avg(errors))

        today = date.today()
        def window(days: Optional[int] = None, last: Optional[int] = None):
            items = sorted(over85, key=lambda p: p["date"], reverse=True)
            if days is not None:
                start = (today - timedelta(days=days - 1)).isoformat()
                items = [p for p in items if p["date"] >= start]
            if last is not None:
                items = items[:last]
            return summary(items)

        buckets = defaultdict(lambda: {"hits": 0, "total": 0})
        for p in over85:
            buckets[p["bucket"]]["total"] += 1
            buckets[p["bucket"]]["hits"] += p["hit"]
        calibration = []
        for key in ("0-39", "40-59", "60-79", "80-100"):
            b = buckets.get(key, {"hits": 0, "total": 0})
            calibration.append({
                "bucket": key, "sample": b["total"], "hits": b["hits"],
                "pct": pct(b["hits"], b["total"]),
            })

        daily_map = defaultdict(lambda: {"hits": 0, "total": 0})
        for p in over85:
            daily_map[p["date"]]["total"] += 1
            daily_map[p["date"]]["hits"] += p["hit"]
        start = today - timedelta(days=29)
        daily = []
        for i in range(30):
            d = (start + timedelta(days=i)).isoformat()
            item = daily_map.get(d, {"hits": 0, "total": 0})
            daily.append({
                "date": d, "predictions": item["total"],
                "hits": item["hits"],
                "accuracy": pct(item["hits"], item["total"]),
            })

        return {
            "generated_at": now_utc(),
            "methodology": (
                "Walk-forward geri test: her maç için yalnızca o maçtan önce "
                "oynanmış iç saha/deplasman maçları kullanıldı. Takımların en "
                "az 3 geçmiş saha maçı yoksa tahmin üretilmedi. Bu bir "
                "geçmişe dönük model doğrulamasıdır; canlı bahis tavsiyesi "
                "değildir."
            ),
            "overall": overall,
            "by_kind": by_kind,
            "windows": {
                "last7": window(days=7),
                "last30": window(days=30),
                "last100": window(last=100),
            },
            "calibration": calibration,
            "daily": daily,
        }

    def performance(self) -> dict:
        return self.ensure_backtest()

    # -------------------------------------------------------------- overview
    def overview(self, league: str = "all", threshold: int = 4) -> dict:
        table = self.table(league, "overall", threshold)
        home = self.toplist(league, "home", threshold, 8)
        away = self.toplist(league, "away", threshold, 8)
        potential = self.potential_rows(league, threshold, 200)
        fixtures_today = [
            m for m in self.fixtures
            if m["date"] == self.today
            and (league == "all" or m["folder"] == league)
        ]
        if not fixtures_today:
            upcoming_dates = sorted({m["date"] for m in self.fixtures
                                     if league == "all" or m["folder"] == league})
            if upcoming_dates:
                fixtures_today = [
                    m for m in self.fixtures
                    if m["date"] == upcoming_dates[0]
                    and (league == "all" or m["folder"] == league)
                ]
        today_rows = []
        for m in fixtures_today:
            row = self.potential_row(m, m["folder"], threshold)
            if row:
                today_rows.append(row)
        today_rows.sort(key=lambda x: -(x["potential_score"] or 0))
        high_corner = sum(1 for r in today_rows if (r["potential_score"] or 0) >= 60)
        high_card = sum(1 for r in today_rows if (r["card_score"] or 0) >= 60)
        perf = self.ensure_backtest()

        start7 = (date.today() - timedelta(days=6)).isoformat()
        recent_matches = [m for m in self.finished
                          if m["date"] >= start7 and has_corners(m)
                          and (league == "all" or m["folder"] == league)]
        recent_by_day = defaultdict(list)
        for m in recent_matches:
            recent_by_day[m["date"]].append(total_corners(m))
        trend7 = []
        for i in range(7):
            d = (date.today() - timedelta(days=6 - i)).isoformat()
            vals = recent_by_day.get(d, [])
            trend7.append({
                "date": d, "matches": len(vals),
                "avg_corners": r2(safe_avg(vals)),
            })

        cards = self.cards(league, threshold, 8)
        trends = self.trends(league, threshold, 60)
        uniq = {}
        for t in trends["rows"]:
            if t["label"] not in uniq:
                uniq[t["label"]] = t
        top_trends = list(uniq.values())[:6]

        corners = 0
        total = 0
        for folder in ([league] if league != "all" else self.leagues):
            for m in self.by_folder.get(folder, []):
                total += 1
                if has_corners(m):
                    corners += 1
        lg = self.leagues.get(league) if league != "all" else None
        return {
            "generated_at": now_utc(),
            "league": league,
            "league_name": lg.get("name") if lg else "Tüm Ligler",
            "today": self.today,
            "kpis": {
                "today_matches": len(fixtures_today),
                "today_high_corner": high_corner,
                "today_high_card": high_card,
                "verified_accuracy": perf["overall"]["accuracy"],
                "analyzed_matches": corners,
                "total_finished": total,
                "last_update": self.meta("last_ingest_utc"),
                "source_build": self.meta("last_source_build_utc"),
            },
            "league_table": table["rows"][:10],
            "league_table_count": table["count"],
            "home_top": home["rows"],
            "away_top": away["rows"],
            "potential_top": potential[:8],
            "today_matches": today_rows[:10],
            "today_date_used": fixtures_today[0]["date"] if fixtures_today else None,
            "trend7": trend7,
            "performance": perf,
            "card_top": cards["rows"][:8],
            "top_trends": top_trends,
            "notes": [
                "Tüm değerler open-matchday açık CSV verisinden hesaplanır.",
                "Boş alan 'veri yok' demektir; 0 ile karıştırılmaz.",
                "Potansiyel puanı geçmiş ortalamalara dayalı 0-100 ölçeğidir; "
                "olasılık veya garanti değildir.",
            ],
        }

    # ------------------------------------------------------------------ daily
    def daily(self, date_s: Optional[str] = None, league: str = "all",
              threshold: int = 4) -> dict:
        dates = sorted({m["date"] for m in self.fixtures})
        chosen = date_s
        if not chosen:
            chosen = self.today
            if chosen not in dates and dates:
                future = [d for d in dates if d >= self.today]
                chosen = future[0] if future else self.today
        fixtures = [m for m in self.fixtures if m["date"] == chosen
                    and (league == "all" or m["folder"] == league)]
        results = [m for m in self.finished if m["date"] == chosen
                   and (league == "all" or m["folder"] == league)]
        fixture_rows = []
        for m in fixtures:
            row = self.potential_row(m, m["folder"], threshold)
            if row:
                fixture_rows.append(row)
            else:
                lg = self.leagues.get(m["folder"], {})
                fixture_rows.append({
                    "id": m["id"], "league": m["folder"],
                    "league_name": lg.get("name", m["folder"]),
                    "country": lg.get("country", ""),
                    "date": m["date"], "time": m.get("time"),
                    "home": m["home"], "away": m["away"],
                    "potential_score": None, "card_score": None,
                    "confidence": "low", "confidence_tr": "Yetersiz veri",
                    "expected_total": None, "sample": 0,
                })
        fixture_rows.sort(key=lambda x: (-(x.get("potential_score") or -1),
                                         x.get("time") or ""))
        result_rows = []
        for m in results:
            result_rows.append({
                "id": m["id"], "league": m["folder"],
                "league_name": self.leagues.get(m["folder"], {}).get("name", m["folder"]),
                "home": m["home"], "away": m["away"], "time": m.get("time"),
                "score": f"{m['ft_home']}-{m['ft_away']}",
                "corners": (f"{m['home_corners']}-{m['away_corners']}"
                            if has_corners(m) else None),
                "total_corners": total_corners(m),
                "total_cards": total_cards(m),
            })
        result_rows.sort(key=lambda x: x["time"] or "")
        return {
            "date": chosen, "dates": dates,
            "fixtures": fixture_rows, "results": result_rows,
            "fixture_count": len(fixture_rows),
            "result_count": len(result_rows),
        }

    # ------------------------------------------------------------ team/match
    def team_detail(self, folder: str, team: str, threshold: int = 4) -> dict:
        if folder not in self.leagues:
            return {"error": "lig bulunamadı"}
        if team not in self.teams.get(folder, []):
            return {"error": "takım bulunamadı"}
        lg = self.leagues[folder]
        overall = self.team_row(folder, team, "overall", threshold)
        home = self.team_row(folder, team, "home", threshold)
        away = self.team_row(folder, team, "away", threshold)
        matches = []
        for m in self.by_team.get((folder, team), [])[:15]:
            is_home = m["home"] == team
            matches.append({
                "id": m["id"], "date": m["date"],
                "opponent": m["away"] if is_home else m["home"],
                "venue": "home" if is_home else "away",
                "score": f"{m['ft_home']}-{m['ft_away']}",
                "result": (m["ft_result"] if is_home else
                           {"H": "A", "A": "H", "D": "D"}.get(m["ft_result"])),
                "corners_for": m["home_corners"] if is_home else m["away_corners"],
                "corners_against": m["away_corners"] if is_home else m["home_corners"],
                "total_corners": total_corners(m),
                "cards": total_cards(m),
                "fh": has_1h(m),
            })
        fh_rows = []
        for m in self.by_team.get((folder, team), []):
            if not has_1h(m):
                continue
            is_home = m["home"] == team
            fh_rows.append({
                "date": m["date"],
                "opponent": m["away"] if is_home else m["home"],
                "venue": "home" if is_home else "away",
                "fh_for": m["home_corners_1h"] if is_home else m["away_corners_1h"],
                "fh_against": m["away_corners_1h"] if is_home else m["home_corners_1h"],
                "sh_for": m["home_corners_2h"] if is_home else m["away_corners_2h"],
            })
        fh = None
        if fh_rows:
            n = len(fh_rows)
            fh = {
                "sample": n,
                "fh_for_avg": r2(sum(x["fh_for"] for x in fh_rows) / n),
                "fh_against_avg": r2(sum(x["fh_against"] for x in fh_rows) / n),
                "sh_for_avg": r2(sum(x["sh_for"] for x in fh_rows) / n),
                "fh_2plus_pct": pct(sum(1 for x in fh_rows if x["fh_for"] >= 2), n),
                "fh_3plus_pct": pct(sum(1 for x in fh_rows if x["fh_for"] >= 3), n),
            }
        card_rows = []
        for m in self.by_team.get((folder, team), []):
            if not has_cards(m):
                continue
            is_home = m["home"] == team
            card_rows.append({
                "date": m["date"],
                "opponent": m["away"] if is_home else m["home"],
                "yellow": m["home_yellow"] if is_home else m["away_yellow"],
                "red": m["home_red"] if is_home else m["away_red"],
                "total_match_cards": total_cards(m),
            })
        cards = None
        if card_rows:
            n = len(card_rows)
            cards = {
                "sample": n,
                "yellow_avg": r2(sum(x["yellow"] for x in card_rows) / n),
                "red_avg": r2(sum(x["red"] for x in card_rows) / n),
                "cards_avg": r2(sum(x["yellow"] + x["red"] for x in card_rows) / n),
                "over25_pct": pct(sum(1 for x in card_rows
                                      if x["total_match_cards"] > 2.5), n),
            }
        return {
            "folder": folder, "team": team,
            "league_name": lg["name"], "country": lg.get("country"),
            "overall": overall, "home": home, "away": away,
            "matches": matches, "first_half": fh, "cards": cards,
            "trends": self.team_trends(folder, team, threshold),
            "threshold": threshold,
            "data_note": (
                "Diziliş, oyuncu, sakatlık ve hakem verisi bu açık kaynakta "
                "yoktur; gösterilmez."
            ),
        }

    def match_detail(self, match_id: str, threshold: int = 4) -> dict:
        m = self.match_index.get(match_id)
        if not m:
            return {"error": "maç bulunamadı"}
        folder = m["folder"]
        lg = self.leagues.get(folder, {})
        is_finished = m.get("status") == "finished"
        home_recent = self.team_samples(folder, m["home"], "overall", threshold)[:10]
        away_recent = self.team_samples(folder, m["away"], "overall", threshold)[:10]
        home_home = self.team_samples(folder, m["home"], "home", threshold)[:10]
        away_away = self.team_samples(folder, m["away"], "away", threshold)[:10]
        potential = None if is_finished else self.potential_row(m, folder, threshold)
        combined = []
        for trend in TRENDS:
            home_evals = [self._trend_eval(trend["key"], x, m["home"], threshold)
                          for x in self.by_team.get((folder, m["home"]), [])]
            away_evals = [self._trend_eval(trend["key"], x, m["away"], threshold)
                          for x in self.by_team.get((folder, m["away"]), [])]
            vals = [v for v in home_evals + away_evals if v is not None]
            if len(vals) >= 6:
                hits = sum(1 for v in vals if v)
                combined.append({
                    "key": trend["key"], "label": trend["label"],
                    "hits": hits, "sample": len(vals),
                    "pct": pct(hits, len(vals)),
                })
        combined.sort(key=lambda x: -(x["pct"] or 0))
        actual = None
        if is_finished:
            actual = {
                "score": f"{m['ft_home']}-{m['ft_away']}",
                "corners": ({"home": m["home_corners"],
                             "away": m["away_corners"],
                             "total": total_corners(m)}
                            if has_corners(m) else None),
                "cards": total_cards(m),
                "first_half": ({"home": m["home_corners_1h"],
                                "away": m["away_corners_1h"],
                                "total": total_1h(m)} if has_1h(m) else None),
            }
        return {
            "id": m["id"], "status": m.get("status"),
            "folder": folder, "league_name": lg.get("name", folder),
            "country": lg.get("country"), "date": m["date"], "time": m.get("time"),
            "home": m["home"], "away": m["away"],
            "potential": potential, "actual": actual,
            "home_recent": home_recent, "away_recent": away_recent,
            "home_home": home_home, "away_away": away_away,
            "combined_trends": combined,
            "source_url": m.get("source_url"),
            "lineups_available": False,
            "lineup_note": (
                "Bu açık veri kaynağı muhtemel/kesin diziliş, oyuncu ve "
                "sakatlık bilgisi sağlamaz. Bu alan boş bırakılmıştır."
            ),
        }

    # ---------------------------------------------------------------- sources
    def sources(self) -> dict:
        log_path = DATA_DIR / "data_source_logs.json"
        try:
            logs = json.loads(log_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logs = {}
        quality = {}
        try:
            quality = json.loads(QUALITY_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return {
            "repo": SOURCE_URL,
            "raw_base": (
                "https://raw.githubusercontent.com/oladeeayo/open-matchday/"
                "master/data"
            ),
            "license": logs.get("license"),
            "attribution": (
                "Veri: open-matchday (github.com/oladeeayo/open-matchday). "
                "Bilgilendirme amaçlı, ticari olmayan kullanım. Sağlayıcı "
                "hakları football-data.co.uk, ESPN, Soccerway, OpenLigaDB, "
                "fixturedownload ve FotMob'a aittir."
            ),
            "scraper": {
                "mode": "koşullu HTTP (ETag / Last-Modified), nazik aralık",
                "api_key": False, "cookies": False, "proxy": False,
                "login": False,
            },
            "disabled_sources": [
                {"name": "FotMob", "reason":
                 "Otomatik erişim izni belirsiz; varsayılan motora bağlanmadı."},
                {"name": "NowGoal", "reason":
                 "HTML görüntüleme scraping izni anlamına gelmez."},
                {"name": "Sportradar", "reason":
                 "Resmi API anahtar/lisans gerektirir; kullanılmıyor."},
            ],
            "second_source": {
                "name": "openfootball/football.json",
                "usage": ("Yalnızca fikstürü hiç olmayan büyük liglerde eksik "
                          "tamamlama için opsiyonel; bulunamazsa veri "
                          "uydurulmaz."),
                "url": "https://github.com/openfootball/football.json",
            },
            "last_run": logs.get("summary", {}),
      "elapsed_sec": logs.get("elapsed_sec"),
            "build_generated_utc": logs.get("build_generated_utc"),
            "quality": quality,
            "entries": logs.get("entries", []),
            "counts": db_counts(self.conn, self.today),
        }

    # ------------------------------------------------------------- bootstrap
    def bootstrap(self) -> dict:
        counts = db_counts(self.conn, self.today)
        leagues = [
            {
                "folder": r["folder"], "name": r["name"],
                "country": r["country"] or "", "country_en": r["country_en"] or "",
                "tier": r["tier"] or "",
            }
            for r in (dict(row) for row in load_leagues(self.conn))
        ]
        date_counts = defaultdict(int)
        for m in self.fixtures:
            date_counts[m["date"]] += 1
        dates = [{"date": d, "count": c}
                 for d, c in sorted(date_counts.items())]
        quality = {}
        try:
            quality = json.loads(QUALITY_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return {
            "app": "Cornerstats", "season": SEASON,
            "generated_at": now_utc(), "today": self.today,
            "counts": counts,
            "leagues": leagues,
            "dates": dates,
            "last_update": self.meta("last_ingest_utc"),
            "source_build": self.meta("last_source_build_utc"),
            "source": SOURCE_URL,
            "quality": {
                "leagues_discovered": quality.get("leagues_discovered"),
                "requests_failed": quality.get("requests_failed"),
                "missing_corner_matches": quality.get("missing_corner_matches"),
                "finished_matches_with_corners":
                    quality.get("finished_matches_with_corners"),
                "corner_invariant_violations":
                    quality.get("quality", {}).get(
                        "corner_invariant_violations"),
            },
            "notes": [
                "API anahtarı, çerez veya üyelik gerekmez.",
                "Veri kaynağı: open-matchday açık CSV deposu.",
                "Eksik alanlar boş gösterilir; uydurma değer yoktur.",
            ],
        }


# ---------------------------------------------------------------- reporting
def build_report(conn: sqlite3.Connection) -> dict:
    analytics = Analytics(conn)
    perf = analytics.performance()
    counts = db_counts(conn, analytics.today)
    quality = {}
    try:
        quality = json.loads(QUALITY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    tests = {}
    try:
        tests = json.loads(TEST_REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    report = {
        "generated_at": now_utc(),
        "season": SEASON,
        "source": SOURCE_URL,
        "leagues_discovered": quality.get("leagues_discovered"),
        "leagues_ingested": quality.get("leagues_ingested"),
        "fixtures_downloaded": quality.get("fixtures_downloaded"),
        "finished_matches": counts["finished"],
        "corner_matches": counts["with_corners"],
        "card_matches": counts["with_cards"],
        "first_half_matches": counts["with_1h"],
        "missing_corner_matches": counts["missing_corners"],
        "missing_card_matches": counts["missing_cards"],
        "upcoming_fixtures": counts["fixtures"],
        "source_updated_at": quality.get("source_build_generated_utc"),
        "failed_requests": quality.get("requests_failed"),
        "blocked_requests": quality.get("requests_blocked"),
        "not_found_requests": quality.get("requests_not_found"),
        "data_quality": quality.get("quality"),
        "backtest": perf["overall"],
        "backtest_by_kind": perf["by_kind"],
        "automatic_tests": tests,
        "notes": [
            "Tüm sayılar gerçek SQLite verisinden üretilmiştir.",
            "Kapsam kaynağa bağlıdır; korner verisi tüm liglerde yoktur.",
        ],
    }
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: Optional[list[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Cornerstats analitik raporu")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args(argv)
    conn = connect()
    init_db(conn)
    if args.report:
        report = build_report(conn)
        print(json.dumps({
            "leagues": report["leagues_discovered"],
            "finished_matches": report["finished_matches"],
            "corner_matches": report["corner_matches"],
            "card_matches": report["card_matches"],
            "fixtures": report["upcoming_fixtures"],
            "backtest": report["backtest"],
        }, ensure_ascii=False, indent=2))
    else:
        a = Analytics(conn)
        print(json.dumps(a.bootstrap(), ensure_ascii=False, indent=2)[:4000])
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
