"""Tests de tools/setup_helper.py (fusion de config.toml, status line).

Lancer : python3 -m unittest discover -s tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import setup_helper as h  # noqa: E402

try:
    import tomllib
except ImportError:  # pragma: no cover
    tomllib = None

USER_CONFIG = """onboarding = false

[ui]
status_indicators = "symbols"

[ui.sound]
enabled = true
"""


@unittest.skipIf(tomllib is None, "Python 3.11+ requis")
class MergeTest(unittest.TestCase):
    def test_merge_then_unmerge_roundtrip(self):
        new, msgs, conflicts = h.merge(USER_CONFIG, "prefix+u", {})
        self.assertFalse(conflicts)
        data = tomllib.loads(new)
        self.assertIn("$cu_limits", json.dumps(data["ui"]["sidebar"]["spaces"]["rows"]))
        self.assertEqual(data["keys"]["command"][0]["command"], "claude-usage.dashboard")
        self.assertTrue(data["ui"]["sound"]["enabled"])  # config utilisateur intacte
        again, _, _ = h.merge(new, "prefix+u", {})
        self.assertEqual(again, new)  # idempotent
        self.assertEqual(h.strip_blocks(new).rstrip("\n"), USER_CONFIG.rstrip("\n"))

    def test_existing_unmarked_entries_are_recognised(self):
        cfg = USER_CONFIG + (
            '\n[ui.sidebar.spaces]\nrows = [["workspace"], [{ token = "$cu_limits" }], '
            '[{ token = "$cu_today" }], [{ token = "$cu_top" }]]\n'
            '\n[[keys.command]]\nkey = "prefix+u"\ntype = "plugin_action"\n'
            'command = "claude-usage.dashboard"\n')
        new, msgs, conflicts = h.merge(cfg, "prefix+u", {})
        self.assertEqual(new, cfg)
        self.assertFalse(conflicts)

    def test_conflicts_are_not_clobbered(self):
        cfg = USER_CONFIG + ('\n[ui.sidebar.spaces]\nrows = [["workspace"]]\n'
                             '\n[[keys.command]]\nkey = "prefix+u"\ntype = "popup"\ncommand = "htop"\n')
        new, msgs, conflicts = h.merge(cfg, "prefix+u", {})
        self.assertEqual(len(conflicts), 2)
        self.assertEqual(new, cfg)

    def test_default_key_conflict_and_override(self):
        _, _, conflicts = h.merge(USER_CONFIG, "prefix+q", {"detach": "prefix+q"})
        self.assertTrue(conflicts)
        cfg = USER_CONFIG + '\n[keys]\ndetach = "prefix+shift+q"\n'
        _, _, conflicts = h.merge(cfg, "prefix+q", {"detach": "prefix+q"})
        self.assertFalse(conflicts)  # l'action par défaut a été déplacée : prefix+q est libre

    def test_rows_inserted_under_existing_table(self):
        cfg = USER_CONFIG + "\n[ui.sidebar.spaces]\nrow_gap = 1\n"
        new, _, conflicts = h.merge(cfg, None, {})
        self.assertFalse(conflicts)
        spaces = tomllib.loads(new)["ui"]["sidebar"]["spaces"]
        self.assertEqual(spaces["row_gap"], 1)
        self.assertIn("rows", spaces)
        self.assertEqual(h.strip_blocks(new), cfg)


class StatuslineTest(unittest.TestCase):
    def test_set_chain_and_unset(self):
        tap = "/opt/plugins/herdr claude/statusline_tap.py"
        d, _ = h.statusline_set({"theme": "dark"}, tap)
        self.assertEqual(d["statusLine"]["command"], "python3 '/opt/plugins/herdr claude/statusline_tap.py'")
        self.assertIsNone(h.statusline_set(d, tap)[0])  # déjà configuré
        back, _ = h.statusline_unset(d)
        self.assertEqual(back, {"theme": "dark"})

        orig = {"statusLine": {"type": "command", "command": "bash ~/my status.sh", "padding": 0}}
        d, _ = h.statusline_set(orig, tap)
        self.assertIn("--chain", d["statusLine"]["command"])
        self.assertEqual(d["statusLine"]["padding"], 0)
        back, _ = h.statusline_unset(d)
        self.assertEqual(back, orig)

    def test_files_are_backed_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "settings.json"
            p.write_text('{"a": 1}\n')
            rc = h.main(["statusline-set", "--settings", str(p), "--tap", "/x/statusline_tap.py"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(list(Path(tmp).glob("settings.json.bak-claude-usage-*"))), 1)
            self.assertIn("statusLine", json.loads(p.read_text()))

    def test_mode_and_symlink_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "dotfiles" / "settings.json"
            real.parent.mkdir()
            real.write_text('{"a": 1}\n')
            real.chmod(0o600)
            link = Path(tmp) / "settings.json"
            link.symlink_to(real)
            self.assertEqual(h.main(["statusline-set", "--settings", str(link), "--tap", "/x/statusline_tap.py"]), 0)
            self.assertTrue(link.is_symlink())
            self.assertEqual(real.stat().st_mode & 0o777, 0o600)
            self.assertIn("statusLine", json.loads(real.read_text()))
            new = Path(tmp) / "new.json"
            h.write_with_backup(new, "{}\n")
            self.assertEqual(new.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
