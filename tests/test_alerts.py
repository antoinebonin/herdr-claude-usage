"""Tests des alertes de limites (seuils, mémoire, envoi à Herdr simulé).

Lancer : python3 -m unittest discover -s tests
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import alerts  # noqa: E402
import claude_usage as cu  # noqa: E402
import i18n  # noqa: E402

NOW = 1_800_000_000.0


def _agg(pct, resets_at=NOW + 3600, now=NOW):
    return {"generated_at": now, "limits": {"windows": {"five_hour": {"pct": pct, "resets_at": resets_at}}}}


class ThresholdsTest(unittest.TestCase):
    def test_list_table_and_disable(self):
        levels, invalid = alerts.thresholds([90, 50, 90])
        self.assertEqual((levels["five_hour"], levels["seven_day"], invalid), ([50, 90], [50, 90], []))
        levels, invalid = alerts.thresholds({"five_hour": [70], "seven_day": []})
        self.assertEqual((levels["five_hour"], levels["seven_day"], invalid), ([70], [], []))
        self.assertEqual(levels["seven_day_opus"], alerts.DEFAULT_LEVELS)

    def test_invalid_values_keep_defaults(self):
        for value in (80, "80", [0], [120], [True], {"five_hour": "90"}, {"typo": [50]}):
            levels, invalid = alerts.thresholds(value)
            self.assertEqual(levels["five_hour"], alerts.DEFAULT_LEVELS, value)
            self.assertEqual(len(invalid), 1, value)


class NotifyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"CLAUDE_USAGE_CACHE_DIR": tmp.name, "CLAUDE_USAGE_LANG": "en"})
        env.start()
        self.addCleanup(env.stop)
        i18n.use()
        self.sent, self.shown = [], True

        def call(method, params):
            self.sent.append((method, params))
            return {"shown": self.shown, "reason": "shown" if self.shown else "disabled"}

        patcher = mock.patch.object(cu, "herdr_call", call)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = dict(cu.DEFAULT_CONFIG, alerts=[80, 95])

    def test_once_per_threshold_and_per_window(self):
        for pct in (50, 82, 85, 96, 99):
            cu.send_alerts(self.cfg, _agg(pct))
        self.assertEqual([p["title"] for _m, p in self.sent],
                         ["Claude: 5h session at 82%", "Claude: 5h session at 96%"])
        self.assertEqual(self.sent[0][0], "notification.show")
        self.assertIn("80%", self.sent[0][1]["body"])
        # fenêtre suivante : l'alerte se déclenche à nouveau
        cu.send_alerts(self.cfg, _agg(81, resets_at=NOW + 5 * 3600 + 3600, now=NOW + 3700))
        self.assertEqual(len(self.sent), 3)

    def test_retried_until_shown(self):
        self.shown = False
        cu.send_alerts(self.cfg, _agg(90))
        self.shown = True
        cu.send_alerts(self.cfg, _agg(90))
        cu.send_alerts(self.cfg, _agg(90))
        self.assertEqual(len(self.sent), 2)

    def test_unknown_reset_rearms_below_thresholds(self):
        for pct in (90, 90, 10, 90):
            cu.send_alerts(self.cfg, _agg(pct, resets_at=None))
        self.assertEqual(len(self.sent), 2)

    def test_disabled_and_mark(self):
        cu.send_alerts(dict(self.cfg, alerts=[]), _agg(100))
        self.assertEqual(self.sent, [])
        self.assertEqual(cu.alert_mark(self.cfg, "five_hour", 80), " ⚠")
        self.assertEqual(cu.alert_mark(self.cfg, "five_hour", 79), "")


if __name__ == "__main__":
    unittest.main()
