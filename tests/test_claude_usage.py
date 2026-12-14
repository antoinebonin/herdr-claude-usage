"""Tests de claude_usage.py sur des données synthétiques (aucune donnée réelle).

Lancer : python3 -m unittest discover -s tests
"""

import importlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _line(mid, out, model="claude-opus-5-5", cwd="/nowhere/demo", ts=None):
    ts = ts or time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    return json.dumps({
        "type": "assistant", "timestamp": ts, "requestId": "r" + mid, "cwd": cwd,
        "message": {"id": mid, "model": model, "usage": {
            "input_tokens": 10, "output_tokens": out,
            "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 100000,
            "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 1000}}}})


class ClaudeUsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir()
        self.env = dict(os.environ)
        os.environ.update({"HOME": str(self.home), "XDG_CACHE_HOME": str(self.home / ".cache"),
                           "XDG_CONFIG_HOME": str(self.home / ".config"), "CLAUDE_USAGE_LANG": "fr"})
        for k in ("CLAUDE_CONFIG_DIR", "CLAUDE_USAGE_CACHE_DIR", "CLAUDE_USAGE_CONFIG",
                  "HERDR_PLUGIN_CONFIG_DIR"):
            os.environ.pop(k, None)
        sys.path.insert(0, str(ROOT))
        import claude_usage
        import i18n
        i18n.use()
        self.cu = importlib.reload(claude_usage)
        self.cfg = dict(self.cu.DEFAULT_CONFIG, min_scan_interval_seconds=0)
        self.proj = self.home / ".claude" / "projects" / "-demo"
        self.proj.mkdir(parents=True)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        sys.path.remove(str(ROOT))
        self.tmp.cleanup()

    def test_incremental_dedupe_and_cost(self):
        f = self.proj / "s.jsonl"
        l2 = _line("m2", 50)
        # doublon (streaming) + ligne incomplète en fin de fichier
        f.write_text(_line("m1", 100) + "\n" + _line("m1", 100) + "\n" + l2[:40])
        c = self.cu.scan(self.cfg, force=True)
        self.assertEqual(len(c["entries"]), 1)
        with open(f, "a") as fh:
            fh.write(l2[40:] + "\n" + _line("m3", 1, model="<synthetic>") + "\n")
        c = self.cu.scan(self.cfg, force=True)
        self.assertEqual(sorted(c["entries"]), ["m1:rm1", "m2:rm2"])
        today = self.cu.aggregate(self.cfg, c)["periods"]["today"]
        expected = 2 * (10 * 4 + 1000 * 8 + 100000 * 0.2) / 1e6 + (100 + 50) * 20 / 1e6
        self.assertAlmostEqual(today["cost"], expected, places=9)
        self.assertEqual(today["requests"], 2)

    def test_repo_grouping(self):
        repo = self.home / "code" / "demo-api"
        (repo / ".git").mkdir(parents=True)
        (repo / "src").mkdir()
        wt = self.home / "wt" / "demo-api-feature"
        wt.mkdir(parents=True)
        (wt / ".git").write_text(f"gitdir: {repo}/.git/worktrees/feature\n")
        loose = self.home / "notes"
        loose.mkdir()
        f = self.proj / "s.jsonl"
        f.write_text("\n".join([
            _line("a", 1, cwd=str(repo)), _line("b", 1, cwd=str(repo / "src")),
            _line("c", 1, cwd=str(wt)), _line("d", 1, cwd=str(loose))]) + "\n")
        agg = self.cu.aggregate(self.cfg, self.cu.scan(self.cfg, force=True))
        rows = {r["label"]: r for r in agg["by_repo"]["today"]}
        self.assertEqual(rows["demo-api"]["requests"], 3)  # dépôt + sous-dossier + worktree
        self.assertTrue(rows["demo-api"]["git"])
        self.assertIn("~/notes", rows)
        self.assertFalse(rows["~/notes"]["git"])

    def test_worktree_with_relative_gitdir(self):
        """git worktree.useRelativePaths : le chemin part du dossier du worktree."""
        home = self.home.resolve()  # git et Claude Code manipulent des chemins réels
        repo = home / "code" / "demo-api"
        (repo / ".git").mkdir(parents=True)
        wt = home / "wt" / "feature"
        wt.mkdir(parents=True)
        (wt / ".git").write_text("gitdir: ../../code/demo-api/.git/worktrees/feature\n")
        self.assertEqual(self.cu.repo_of(str(wt)), (str(repo), True))

    def test_render_and_glance(self):
        (self.proj / "s.jsonl").write_text(_line("a", 10) + "\n")
        agg = self.cu.aggregate(self.cfg, self.cu.scan(self.cfg, force=True))
        text = self.cu.render_repos(self.cfg, agg, color=False, width=120, height=50)
        self.assertIn("Aujourd'hui", text)
        self.assertIn("30 jours", text)
        g = self.cu.glance_tokens(self.cfg, agg)
        self.assertTrue(g["cu_today"].startswith("auj. "))
        for w in (50, 80, 130):
            for line in self.cu.render_repos(self.cfg, agg, color=False, width=w).splitlines()[3:-1]:  # la note finale est coupée par _clip
                self.assertLessEqual(len(line), max(w, 60), line)

    def test_limits_from_statusline_tap(self):
        cache = self.cu.cache_dir()
        now = time.time()
        (cache / "rate_limits.json").write_text(json.dumps({"captured_at": now, "rate_limits": {
            "five_hour": {"used_percentage": 42.0, "resets_at": int(now + 3600)},
            "seven_day": {"used_percentage": 7.5, "resets_at": int(now - 10)}}}))
        lim = self.cu.load_limits(self.cfg, now)
        self.assertEqual(lim["source"], "statusline")
        self.assertEqual(lim["windows"]["five_hour"]["pct"], 42.0)
        self.assertIn("seven_day", lim["expired"])  # reset passé : valeur inconnue

    def test_control_characters_are_stripped(self):
        (self.proj / "s.jsonl").write_text(
            _line("a", 1, cwd="/tmp/evil\x1b]0;PWNED\x07\u202e", model="m\x1b[2J") + "\n")
        agg = self.cu.aggregate(self.cfg, self.cu.scan(self.cfg, force=True))
        out = (self.cu.render_report(self.cfg, agg, color=False, width=120)
               + self.cu.render_repos(self.cfg, agg, color=False, width=120)
               + str(self.cu.glance_tokens(self.cfg, agg)["cu_top"]))
        for ch in ("\x1b", "\x07", "\u202e"):
            self.assertNotIn(ch, out)

    def _fake_herdr(self, panes, tokens=None):
        calls = []

        def call(method, params):
            calls.append((method, params))
            if method == "workspace.list":
                return {"workspaces": [{"workspace_id": "w1", "label": self.cfg["space_label"],
                                        "tokens": tokens or {}}]}
            if method == "pane.list":
                return {"panes": panes}
            if method == "plugin.pane.open":
                return {"plugin_pane": {"pane": {"pane_id": "w1:p9"}}}
            return {}

        self.cu.herdr_call = call
        return calls

    def test_only_plugin_panes_are_closed(self):
        user = {"pane_id": "w1:p1"}
        ours = {"pane_id": "w1:p2", "label": self.cu.PANE_LABEL}
        for panes, closed in (([user, ours], ["w1:p2"]), ([user], [])):
            calls = self._fake_herdr(panes)
            self.cu.ensure_space(self.cfg)
            self.assertEqual([p["pane_id"] for m, p in calls if m == "pane.close"], closed)
            self.assertIn(("pane.rename", {"pane_id": "w1:p9", "label": self.cu.PANE_LABEL}), calls)
            calls = self._fake_herdr(panes)
            self.cu.remove_space(self.cfg)
            self.assertEqual([p["pane_id"] for m, p in calls if m == "pane.close"], closed)
            self.assertNotIn("workspace.close", [m for m, _ in calls])
        calls = self._fake_herdr([ours])
        self.cu.remove_space(self.cfg)
        self.assertIn("workspace.close", [m for m, _ in calls])


if __name__ == "__main__":
    unittest.main()
