"""Tests de la prévision d'atteinte des limites.

Lancer : python3 -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import claude_usage as cu  # noqa: E402
import forecast  # noqa: E402
import i18n  # noqa: E402

NOW = 1_800_000_000.0
RESET = NOW + 3 * 3600  # fenêtre 5 h commencée il y a 2 h


def _limits(pct, resets_at=RESET, at=NOW, name="five_hour", stale=False):
    return {"fetched_at": at, "stale": stale, "windows": {name: {"pct": pct, "resets_at": resets_at}}}


class ForecastTest(unittest.TestCase):
    def test_window_average_without_history(self):
        # 60 % en 2 h : les 40 % restants en 1 h 20, avant le reset
        f = forecast.compute(_limits(60), [], NOW)["five_hour"]
        self.assertAlmostEqual(f["hit_at"], NOW + 4800, places=3)
        # 20 % en 2 h : 50 % au reset, limite pas atteinte
        f = forecast.compute(_limits(20), [], NOW)["five_hour"]
        self.assertIsNone(f["hit_at"])
        self.assertAlmostEqual(f["at_reset"], 50.0)

    def test_recent_rate_wins_for_the_session(self):
        # 30 points en 30 min : bien plus rapide que la moyenne de la fenêtre
        f = forecast.compute(_limits(50), [[NOW - 1800, 20.0, RESET]], NOW)["five_hour"]
        self.assertAlmostEqual(f["hit_at"], NOW + 3000, places=3)
        # pause : aucun point consommé, on reste au niveau actuel
        f = forecast.compute(_limits(50), [[NOW - 1800, 50.0, RESET]], NOW)["five_hour"]
        self.assertEqual(f, {"hit_at": None, "at_reset": 50.0})

    def test_ignores_other_window_and_short_history(self):
        average = forecast.compute(_limits(60), [], NOW)
        for history in ([[NOW - 1800, 0.0, RESET - 5 * 3600]], [[NOW - 60, 0.0, RESET]]):
            self.assertEqual(forecast.compute(_limits(60), history, NOW), average, history)

    def test_no_forecast_when_unreliable(self):
        self.assertEqual(forecast.compute(_limits(60, stale=True), [], NOW), {})
        self.assertEqual(forecast.compute(_limits(100), [], NOW), {})
        self.assertEqual(forecast.compute(_limits(5, resets_at=NOW + 5 * 3600 - 60), [], NOW), {})
        self.assertEqual(forecast.compute(_limits(30, resets_at=NOW + 7 * 86400 - 3600, name="seven_day"), [], NOW), {})
        # l'heure prévue est déjà passée
        self.assertEqual(forecast.compute(_limits(99), [], NOW + 600), {})

    def test_history_is_recorded_once_and_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            for at, pct in ((NOW - 3 * 3600, 1), (NOW - 600, 10), (NOW - 600, 11), (NOW, 20)):
                forecast.record(path, _limits(pct, at=at))
            forecast.record(path, _limits(90, at=NOW + 60, stale=True))
            self.assertEqual([p[1] for p in forecast.load_history(path)], [10, 20])
            path.write_text("pas du json")
            self.assertEqual(forecast.load_history(path), [])


class DisplayTest(unittest.TestCase):
    def test_report_sidebar_and_alert_mention_the_time(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
                os.environ, {"CLAUDE_USAGE_CACHE_DIR": tmp, "CLAUDE_USAGE_LANG": "en", "HOME": tmp}):
            i18n.use()
            limits = dict(_limits(85), source="statusline", age_min=0.0, expired={})
            cfg = dict(cu.DEFAULT_CONFIG)
            with mock.patch.object(cu, "load_limits", return_value=limits):
                agg = cu.aggregate(cfg, {"entries": {}, "files": {}}, now=NOW)
            when = cu.fwhen(agg["forecast"]["five_hour"]["hit_at"], NOW)
            self.assertIn(f"limit reached around {when}", cu.render_report(cfg, agg, color=False))
            self.assertIn(f"→{when}", cu.glance_tokens(cfg, agg)["cu_limits"])
            sent = []
            with mock.patch.object(cu, "herdr_call", lambda m, p: sent.append(p) or {"shown": True}):
                cu.send_alerts(cfg, agg)
            self.assertIn(f"limit reached around {when}", sent[0]["body"])


if __name__ == "__main__":
    unittest.main()
