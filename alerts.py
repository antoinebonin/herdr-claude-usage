#!/usr/bin/env python3
"""Alertes sur les limites du plan : seuils configurés et mémoire de ce qui a
déjà été signalé (stdlib only). L'envoi de la notification est fait par
claude_usage.py."""

from __future__ import annotations

import json
import os
from pathlib import Path

WINDOWS = ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet")
DEFAULT_LEVELS = [80, 95]
# Deux sources peuvent donner la même fin de fenêtre à quelques secondes près.
SAME_WINDOW_SECONDS = 300


def _valid(levels) -> list | None:
    if not isinstance(levels, list):
        return None
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x <= 100 for x in levels):
        return None
    return sorted(set(levels))


def thresholds(value) -> tuple[dict, list]:
    """Clé `alerts` de la config -> ({fenêtre: seuils croissants}, entrées invalides).

    Une liste vaut pour toutes les fenêtres ; une table règle fenêtre par fenêtre,
    celles qui n'y figurent pas gardant les seuils par défaut. [] désactive."""
    out = {name: list(DEFAULT_LEVELS) for name in WINDOWS}
    if isinstance(value, dict):
        invalid = []
        for name, levels in value.items():
            valid = _valid(levels)
            if name not in out or valid is None:
                invalid.append(f"{name} = {levels!r}")
            else:
                out[name] = valid
        return out, invalid
    valid = _valid(value)
    if valid is None:
        return out, [repr(value)]
    return {name: list(valid) for name in WINDOWS}, []


def reached(pct: float, levels: list):
    """Plus haut seuil atteint, ou None."""
    return max((x for x in levels if pct >= x), default=None)


def load_state(path: Path) -> dict:
    try:
        with open(path) as fh:
            state = json.load(fh)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    with open(tmp, "w") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def due(windows: dict, levels: dict, state: dict, now: float) -> list[tuple]:
    """[(fenêtre, seuil, mesure)] à signaler. Oublie dans `state` les alertes d'une
    fenêtre terminée, pour qu'elles se déclenchent à nouveau dans la suivante."""
    out = []
    for name, w in windows.items():
        level = reached(w["pct"], levels.get(name, []))
        previous = state.get(name)
        if previous:
            before, after = previous.get("resets_at"), w.get("resets_at")
            if before:
                over = now >= before or bool(after and abs(after - before) > SAME_WINDOW_SECONDS)
            else:  # fin de fenêtre inconnue : on réarme quand l'usage repasse sous les seuils
                over = level is None
            if over:
                del state[name]
                previous = None
        if level is not None and (not previous or level > previous.get("level", 0)):
            out.append((name, level, w))
    return out
