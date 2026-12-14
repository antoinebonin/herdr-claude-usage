#!/usr/bin/env python3
"""Tap optionnel pour la status line de Claude Code.

Claude Code envoie sur stdin un JSON contenant `rate_limits`
(five_hour / seven_day : used_percentage, resets_at en secondes epoch)
pour les abonnés Pro / Max. Ce script en garde une copie dans
${XDG_CACHE_HOME:-~/.cache}/herdr-claude-usage/rate_limits.json, que le
plugin Herdr lit pour afficher les % de limites à jour.

Seul `rate_limits` est enregistré (pas le reste de l'entrée).

Usage dans ~/.claude/settings.json :
  "statusLine": {"type": "command",
                 "command": "python3 /chemin/statusline_tap.py"}
Pour garder une status line existante, la chaîner :
  "command": "python3 /chemin/statusline_tap.py --chain 'ma-commande ...'"
Sans --chain, affiche une ligne courte : modèle · 5h x% · 7j y%.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path


def week_label() -> str:
    """Traduction si i18n.py est à côté ; la status line ne doit jamais casser."""
    try:
        from i18n import t

        return t("week_short")
    except Exception:
        return "7d"


def cache_dir() -> Path:
    env = os.environ.get("CLAUDE_USAGE_CACHE_DIR")
    if env:
        d = Path(env).expanduser()
    else:
        d = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "herdr-claude-usage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def main(argv):
    raw = sys.stdin.buffer.read()
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        data = {}
    rl = data.get("rate_limits") if isinstance(data, dict) else None
    if isinstance(rl, dict) and rl:
        try:
            path = cache_dir() / "rate_limits.json"
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            with open(tmp, "w") as fh:
                json.dump({"captured_at": time.time(), "rate_limits": rl}, fh)
            os.replace(tmp, path)
        except OSError:
            pass

    if len(argv) > 2 and argv[1] == "--chain":
        # Relaie l'entrée intacte à la status line existante.
        res = subprocess.run(argv[2], shell=True, input=raw, stdout=subprocess.PIPE)
        sys.stdout.buffer.write(res.stdout)
        return res.returncode

    parts = []
    model = (data.get("model") or {}).get("display_name") if isinstance(data, dict) else None
    if model:
        parts.append(model)
    for name, label in (("five_hour", "5h"), ("seven_day", week_label())):
        w = (rl or {}).get(name) or {}
        if w.get("used_percentage") is not None:
            parts.append(f"{label} {float(w['used_percentage']):.0f}%")
    print(" · ".join(parts))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
