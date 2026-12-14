#!/usr/bin/env python3
"""Prévision d'atteinte des limites du plan (stdlib only).

Session 5 h : rythme de la dernière heure, d'après les mesures mémorisées ; à
défaut, moyenne depuis le début de la fenêtre. Limites hebdomadaires : moyenne
depuis le début de la fenêtre, qui tient compte des nuits et des pauses."""

from __future__ import annotations

import json
import os
from pathlib import Path

DURATIONS = {"five_hour": 5 * 3600, "seven_day": 7 * 86400,
             "seven_day_opus": 7 * 86400, "seven_day_sonnet": 7 * 86400}
# Temps minimal écoulé dans la fenêtre pour que sa moyenne veuille dire quelque chose.
MIN_ELAPSED = {"five_hour": 15 * 60}
MIN_ELAPSED_WEEKLY = 24 * 3600
RECENT_SECONDS = 3600     # période du rythme récent
MIN_SPAN_SECONDS = 900    # en dessous, le rythme récent est trop bruité
KEEP_SECONDS = 2 * 3600
SAME_WINDOW_SECONDS = 300


def load_history(path: Path) -> list:
    """[[horodatage, %, resets_at], ...] de la session 5 h, du plus ancien au plus récent."""
    try:
        with open(path) as fh:
            points = json.load(fh)
        return [p for p in points
                if isinstance(p, list) and len(p) == 3 and all(isinstance(x, (int, float)) for x in p)]
    except (OSError, ValueError, TypeError):
        return []


def record(path: Path, limits: dict) -> None:
    """Mémorise la mesure 5 h courante si elle est nouvelle."""
    w = limits.get("windows", {}).get("five_hour")
    at = limits.get("fetched_at")
    if not w or not at or not w.get("resets_at") or limits.get("stale"):
        return
    points = load_history(path)
    if points and at <= points[-1][0]:
        return
    points.append([at, w["pct"], w["resets_at"]])
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    with open(tmp, "w") as fh:
        json.dump([p for p in points if p[0] >= at - KEEP_SECONDS], fh)
    os.replace(tmp, path)


def _rate(name: str, pct: float, resets_at: float, at: float, history: list) -> float | None:
    """Points de pourcentage consommés par seconde."""
    if name == "five_hour":
        recent = [p for p in history
                  if at - RECENT_SECONDS <= p[0] < at and abs(p[2] - resets_at) <= SAME_WINDOW_SECONDS]
        if recent:
            first = min(recent, key=lambda p: p[0])
            if at - first[0] >= MIN_SPAN_SECONDS:
                return max(0.0, pct - first[1]) / (at - first[0])
    elapsed = at - (resets_at - DURATIONS[name])
    if elapsed < MIN_ELAPSED.get(name, MIN_ELAPSED_WEEKLY):
        return None
    return pct / elapsed


def compute(limits: dict, history: list, now: float) -> dict:
    """{fenêtre: {"hit_at": horodatage ou None, "at_reset": %}}.

    `hit_at` est renseigné quand la limite serait atteinte avant sa réinitialisation.
    Rien n'est prévu à partir d'une mesure ancienne ou d'une limite déjà atteinte."""
    out = {}
    at = limits.get("fetched_at")
    if not at or limits.get("stale"):
        return out
    for name, w in limits.get("windows", {}).items():
        pct, resets_at = w["pct"], w.get("resets_at")
        if name not in DURATIONS or not resets_at or pct >= 100:
            continue
        rate = _rate(name, pct, resets_at, at, history)
        if rate is None:
            continue
        hit = at + (100 - pct) / rate if rate > 0 else None
        if hit is not None and hit < resets_at:
            if hit > now:  # sinon la mesure est dépassée : on ne dit rien
                out[name] = {"hit_at": hit, "at_reset": 100.0}
        else:
            out[name] = {"hit_at": None, "at_reset": min(100.0, pct + rate * (resets_at - at))}
    return out
