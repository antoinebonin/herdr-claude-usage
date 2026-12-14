#!/usr/bin/env python3
"""Claude Code usage for Herdr (stdlib only).

Sous-commandes :
  segment         une ligne compacte pour ui.tab_bar_right (type = "command")
  dashboard       vue détaillée plein écran, rafraîchie (pane/popup du plugin)
  report          vue détaillée rendue une fois, sans couleurs (tests, pipe)
  json            agrégats bruts en JSON
  refresh         relecture incrémentale des transcripts + résumé
  open-dashboard  ouvre le popup via `herdr plugin pane open` (action du plugin)
  space           vue par dépôt, pane permanent du space « Claude » ; publie
                  aussi les valeurs courtes affichées dans la barre latérale
  repos           vue par dépôt rendue une fois (texte)
  ensure-space    crée / répare le space et le place en tête (startup hook)
  focus-space     idem, puis affiche le space
  remove-space    ferme le space (utilisé par uninstall.sh)
  test-alert      envoie une notification d'essai à Herdr

Sources (lecture seule) :
  - ~/.claude/projects/**/*.jsonl : message.usage des réponses assistant,
    dédupliquées par (message.id, requestId) ;
  - limites du plan : snapshot écrit par statusline_tap.py (optionnel) et/ou
    la clé `cachedUsageUtilization` de ~/.claude.json (cache local de Claude
    Code, mis à jour quand Claude Code interroge l'usage, ex. /usage).
Aucun appel réseau, aucun accès aux identifiants.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import sys
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

import alerts
import forecast
import i18n
from i18n import config_paths, t

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

PLUGIN_ID = "claude-usage"
# Nom donné au pane du space : seul un pane qui le porte peut être fermé par le plugin.
PANE_LABEL = "Claude usage (plugin)"
HOME = Path.home()
CACHE_VERSION = 4

# --------------------------------------------------------------------------
# Tarifs (USD / million de tokens), tarifs publics de l'API Anthropic.
# Écriture cache : 1,25x l'entrée (TTL 5 min), 2x (TTL 1 h).
# Source : skill claude-api de Claude Code 2.1.345 (tableau du 2026-11-03).
# Ce n'est PAS ce que coûte un abonnement Pro/Max : c'est un équivalent API.
# --------------------------------------------------------------------------


def _p(inp, out, read):
    return {"input": inp, "output": out, "cache_write_5m": inp * 1.25,
            "cache_write_1h": inp * 2.0, "cache_read": read}


PRICING = {
    "claude-fable-5-2": _p(8.0, 40.0, 0.20),
    "claude-mythos-5-2": _p(8.0, 40.0, 0.20),
    "claude-fable-5-1": _p(10.0, 50.0, 0.25),
    "claude-mythos-5-1": _p(10.0, 50.0, 0.25),
    "claude-fable-5": _p(10.0, 50.0, 1.00),
    "claude-opus-5-5": _p(4.0, 20.0, 0.20),
    "claude-opus-5": _p(5.0, 25.0, 0.50),
    "claude-opus-4-8": _p(5.0, 25.0, 0.50),
    "claude-opus-4-7": _p(5.0, 25.0, 0.50),
    "claude-opus-4-6": _p(5.0, 25.0, 0.50),
    "claude-sonnet-5-5": _p(2.0, 10.0, 0.10),
    "claude-sonnet-5": _p(2.0, 10.0, 0.20),
    "claude-sonnet-4-6": _p(3.0, 15.0, 0.30),
    "claude-haiku-5-5": _p(0.10, 0.50, 0.01),
    "claude-haiku-4-5": _p(1.0, 5.0, 0.10),
}
# Haiku 5.5 : grille "prompt long" au-delà de 100K tokens de prompt.
LONG_PROMPT = {"claude-haiku-5-5": (100_000, _p(0.50, 2.50, 0.05))}
# Mode rapide (usage.speed == "fast") : 2x le tarif standard.
FAST_MULTIPLIER = 2.0

DEFAULT_CONFIG = {
    "language": "auto",           # auto (système), en, fr, es
    "projects_dirs": [],          # vide = $CLAUDE_CONFIG_DIR/projects ou ~/.claude/projects
    "retention_days": 30,         # fenêtre max lue/gardée en cache
    "min_scan_interval_seconds": 15,
    "dashboard_refresh_seconds": 15,
    "space_label": "✻ Claude",    # nom du workspace dédié dans la barre latérale
    "space_position": "top",      # "top" : replacé en première position ; "keep" : laissé où il est
    "segment": ["limits", "today"],  # items : limits, reset, block, today, week
    "segment_prefix": "✻ ",
    "segment_separator": " · ",
    "show_cost": True,
    "stale_limits_minutes": 30,   # au-delà, la valeur est préfixée de "~"
    "alerts": [80, 95],           # % des limites qui déclenchent une alerte ; [] = aucune
    "alert_sound": True,
    "pricing": {},                # surcharges : [pricing."claude-x"] input=.. output=..
}

# --------------------------------------------------------------------------
# Chemins et configuration
# --------------------------------------------------------------------------


def claude_dir() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() if env else HOME / ".claude"


def claude_json_path() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env).expanduser() / ".claude.json" if env else HOME / ".claude.json"


def cache_dir() -> Path:
    env = os.environ.get("CLAUDE_USAGE_CACHE_DIR")
    if env:
        d = Path(env).expanduser()
    else:
        d = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "herdr-claude-usage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if tomllib is None:
        return cfg
    for p in config_paths():
        if p.is_file():
            try:
                with open(p, "rb") as fh:
                    user = tomllib.load(fh)
            except Exception as exc:  # config invalide : on garde les défauts
                print("claude-usage: " + t("config_ignored", path=p, error=exc), file=sys.stderr)
                break
            for k, v in user.items():
                cfg[k] = v
            break
    cfg["alerts"], invalid = alerts.thresholds(cfg["alerts"])
    for entry in invalid:
        print("claude-usage: " + t("alert_invalid", value=entry), file=sys.stderr)
    return cfg


# --------------------------------------------------------------------------
# Lecture incrémentale des transcripts
# --------------------------------------------------------------------------


def _iso_to_epoch(s) -> float | None:
    if isinstance(s, (int, float)):
        return float(s) / (1000.0 if s > 1e12 else 1.0)
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _extract(o: dict, fallback: str = ""):
    """Renvoie (clé, entrée) pour une ligne assistant avec usage, sinon None.

    entrée = [ts, model, input, output, cw5m, cw1h, cache_read, fast, cwd]
    (cwd = "@<dossier projet>" quand la ligne n'a pas de cwd)
    """
    if o.get("type") != "assistant":
        return None
    m = o.get("message")
    if not isinstance(m, dict):
        return None
    u = m.get("usage")
    model = m.get("model") or "?"
    if not isinstance(u, dict) or model == "<synthetic>":
        return None
    ts = _iso_to_epoch(o.get("timestamp"))
    if ts is None:
        return None
    inp = int(u.get("input_tokens") or 0)
    out = int(u.get("output_tokens") or 0)
    cr = int(u.get("cache_read_input_tokens") or 0)
    cc_total = int(u.get("cache_creation_input_tokens") or 0)
    cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    cw1h = int(cc.get("ephemeral_1h_input_tokens") or 0)
    cw5m = int(cc.get("ephemeral_5m_input_tokens") or 0)
    if cw1h + cw5m != cc_total:  # détail TTL absent ou incohérent : reste compté en 5 min
        cw1h = min(cw1h, cc_total)
        cw5m = cc_total - cw1h
    fast = 1 if u.get("speed") == "fast" else 0
    project = o.get("cwd") or ("@" + fallback if fallback else "@?")
    key = f"{m.get('id') or ''}:{o.get('requestId') or ''}"
    if key == ":":
        key = o.get("uuid") or f"{ts}:{model}:{out}"
    return key, [round(ts, 3), model, inp, out, cw5m, cw1h, cr, fast, project]


_REPO_MEMO: dict[str, tuple[str, bool]] = {}


def repo_of(cwd: str) -> tuple[str, bool]:
    """cwd -> (racine du dépôt git, est_git). Un worktree lié est rattaché à son
    dépôt principal. Sans dépôt : le cwd lui-même (ou le dossier projet Claude)."""
    if cwd in _REPO_MEMO:
        return _REPO_MEMO[cwd]
    res = (cwd, False)
    if not cwd.startswith("@"):
        p = Path(cwd)
        for d in (p, *p.parents):
            if d == HOME or d == d.parent:
                break  # on ne remonte pas jusqu'au $HOME ni à /
            g = d / ".git"
            try:
                if g.is_dir():
                    res = (str(d), True)
                    break
                if g.is_file():
                    gitdir = g.read_text().strip().removeprefix("gitdir:").strip()
                    main = str(d)
                    if "/.git/worktrees/" in gitdir:
                        main = gitdir.split("/.git/worktrees/")[0]
                        if not os.path.isabs(main):  # worktree.useRelativePaths
                            main = os.path.realpath(d / main)
                    res = (main, True)
                    break
            except OSError:
                break
    _REPO_MEMO[cwd] = res
    return res


def _clean(text) -> str:
    """Retire les caractères de contrôle (séquences d'échappement, bidi…) d'un texte
    venu d'un transcript, avant de l'afficher ou de l'envoyer à Herdr."""
    return "".join(ch for ch in str(text) if unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Zl", "Zp"))


def _rel_home(path: str) -> str:
    if path.startswith("@"):
        return path[1:]
    parts = [x for x in path.split("/") if x]
    home = [x for x in str(HOME).split("/") if x]
    if parts[: len(home)] == home:
        parts = parts[len(home):]
        return "/".join(parts) if parts else "~"
    return "/" + "/".join(parts)


def repo_labels(roots) -> dict[str, str]:
    """Nom court par racine : le nom du dossier, complété du parent en cas de doublon."""
    roots = dict(roots) if isinstance(roots, dict) else {r: True for r in roots}
    names = {r: (_rel_home(r).rsplit("/", 1)[-1] or "~") for r in roots}
    count: dict[str, int] = {}
    for n in names.values():
        count[n] = count.get(n, 0) + 1
    out = {}
    for r, n in names.items():
        if not roots[r]:  # hors git : chemin complet depuis ~
            rel = _rel_home(r)
            out[r] = rel if rel.startswith(("/", "~")) or r.startswith("@") else "~/" + rel
        else:
            out[r] = "/".join(_rel_home(r).split("/")[-2:]) if count[n] > 1 else n
    return {r: _clean(label) for r, label in out.items()}


def _projects_dirs(cfg) -> list[Path]:
    dirs = [Path(d).expanduser() for d in cfg.get("projects_dirs") or []]
    return dirs or [claude_dir() / "projects"]


def _load_cache(path: Path) -> dict:
    try:
        with open(path) as fh:
            c = json.load(fh)
        if c.get("version") == CACHE_VERSION:
            return c
    except (OSError, ValueError):
        pass
    return {"version": CACHE_VERSION, "files": {}, "entries": {}, "scanned_at": 0}


def _save_cache(path: Path, cache: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as fh:
        json.dump(cache, fh, separators=(",", ":"))
    os.replace(tmp, path)


def scan(cfg, force: bool = False) -> dict:
    """Met à jour le cache (lecture incrémentale par offset) et le renvoie."""
    cdir = cache_dir()
    cpath = cdir / "cache.json"
    lock = open(cdir / "cache.lock", "w")
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # Un autre processus scanne déjà : on lit le cache tel quel.
            return _load_cache(cpath)
        cache = _load_cache(cpath)
        now = time.time()
        if not force and now - cache.get("scanned_at", 0) < float(cfg["min_scan_interval_seconds"]):
            return cache
        cutoff = now - float(cfg["retention_days"]) * 86400
        files = cache["files"]
        entries = cache["entries"]
        seen = set()
        for root in _projects_dirs(cfg):
            if not root.is_dir():
                continue
            for dirpath, _dirnames, filenames in os.walk(root):
                for name in filenames:
                    if not name.endswith(".jsonl"):
                        continue
                    path = os.path.join(dirpath, name)
                    try:
                        st = os.stat(path)
                    except OSError:
                        continue
                    if st.st_mtime < cutoff:
                        continue  # trop ancien : jamais ouvert
                    seen.add(path)
                    rec = files.get(path)
                    if rec and rec["size"] == st.st_size and rec["mtime"] == st.st_mtime:
                        continue
                    start = 0
                    if rec and rec.get("ino") == st.st_ino and st.st_size >= rec["offset"]:
                        start = rec["offset"]
                    try:
                        with open(path, "rb") as fh:
                            fh.seek(start)
                            data = fh.read()
                    except OSError:
                        continue
                    end = data.rfind(b"\n") + 1  # uniquement les lignes complètes
                    for line in data[:end].split(b"\n"):
                        if b'"usage"' not in line or b'"assistant"' not in line:
                            continue
                        try:
                            got = _extract(json.loads(line), os.path.relpath(path, root).split(os.sep)[0])
                        except ValueError:
                            continue
                        if got and got[1][0] >= cutoff:
                            entries[got[0]] = got[1]
                    files[path] = {"size": st.st_size, "mtime": st.st_mtime,
                                   "ino": st.st_ino, "offset": start + end}
        for path in [p for p in files if p not in seen]:
            del files[path]
        for k in [k for k, e in entries.items() if e[0] < cutoff]:
            del entries[k]
        cache["scanned_at"] = now
        _save_cache(cpath, cache)
        return cache
    finally:
        lock.close()


# --------------------------------------------------------------------------
# Coût et agrégats
# --------------------------------------------------------------------------


def _price_for(model: str, prompt_tokens: int, overrides: dict):
    base = model
    if base not in PRICING and base not in overrides:
        # retire un éventuel suffixe de date (claude-x-20250101)
        parts = base.rsplit("-", 1)
        if len(parts) == 2 and parts[1].isdigit() and len(parts[1]) == 8:
            base = parts[0]
    if base in overrides:
        o = overrides[base]
        inp = float(o.get("input", 0))
        return {"input": inp, "output": float(o.get("output", 0)),
                "cache_write_5m": float(o.get("cache_write_5m", inp * 1.25)),
                "cache_write_1h": float(o.get("cache_write_1h", inp * 2)),
                "cache_read": float(o.get("cache_read", inp * 0.1))}
    if base in LONG_PROMPT and prompt_tokens > LONG_PROMPT[base][0]:
        return LONG_PROMPT[base][1]
    return PRICING.get(base)


def entry_cost(e, overrides) -> float | None:
    _ts, model, inp, out, cw5, cw1, cr, fast, _proj = e
    p = _price_for(model, inp + cw5 + cw1 + cr, overrides)
    if p is None:
        return None
    c = (inp * p["input"] + out * p["output"] + cw5 * p["cache_write_5m"]
         + cw1 * p["cache_write_1h"] + cr * p["cache_read"]) / 1e6
    return c * (FAST_MULTIPLIER if fast else 1.0)


def _bucket():
    return {"requests": 0, "input": 0, "output": 0, "cache_write": 0,
            "cache_read": 0, "total": 0, "cost": 0.0, "unpriced": 0}


def _add(b, e, cost):
    _ts, _model, inp, out, cw5, cw1, cr, _fast, _proj = e
    b["requests"] += 1
    b["input"] += inp
    b["output"] += out
    b["cache_write"] += cw5 + cw1
    b["cache_read"] += cr
    b["total"] += inp + out + cw5 + cw1 + cr
    if cost is None:
        b["unpriced"] += 1
    else:
        b["cost"] += cost


def _blocks(entries):
    """Blocs de 5 h façon ccusage : début arrondi à l'heure, nouveau bloc
    après 5 h depuis le début ou 5 h d'inactivité."""
    blocks = []
    cur = None
    for e in entries:
        ts = e[0]
        if cur is None or ts >= cur["start"] + 5 * 3600 or ts - cur["last"] >= 5 * 3600:
            start = ts - (ts % 3600)
            cur = {"start": start, "end": start + 5 * 3600, "last": ts, "items": []}
            blocks.append(cur)
        cur["last"] = ts
        cur["items"].append(e)
    return blocks


def load_limits(cfg, now: float) -> dict:
    """Limites 5h / 7j : snapshot du tap statusline et/ou ~/.claude.json.
    On garde la mesure la plus récente ; une fenêtre dont resets_at est passé
    est considérée inconnue."""
    cands = []
    tap = cache_dir() / "rate_limits.json"
    try:
        with open(tap) as fh:
            t = json.load(fh)
        rl = t.get("rate_limits") or {}
        w = {}
        for name in ("five_hour", "seven_day"):
            x = rl.get(name)
            if isinstance(x, dict) and x.get("used_percentage") is not None:
                w[name] = {"pct": float(x["used_percentage"]),
                           "resets_at": _iso_to_epoch(x.get("resets_at"))}
        if w:
            cands.append({"source": "statusline", "fetched_at": float(t.get("captured_at", 0)), "windows": w})
    except (OSError, ValueError, TypeError):
        pass
    try:
        with open(claude_json_path()) as fh:
            cu = (json.load(fh) or {}).get("cachedUsageUtilization")  # seule clé lue
        if isinstance(cu, dict):
            util = cu.get("utilization") or {}
            w = {}
            for name in ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet"):
                x = util.get(name)
                if isinstance(x, dict) and x.get("utilization") is not None:
                    pct = x.get("utilization_precise", x.get("utilization"))
                    w[name] = {"pct": float(pct), "resets_at": _iso_to_epoch(x.get("resets_at"))}
            if w:
                cands.append({"source": "~/.claude.json", "fetched_at": _iso_to_epoch(cu.get("fetchedAtMs")) or 0,
                              "windows": w})
    except (OSError, ValueError, TypeError):
        pass
    if not cands:
        return {"source": None, "fetched_at": None, "windows": {}, "expired": {}}
    best = max(cands, key=lambda c: c["fetched_at"])
    live, expired = {}, {}
    for name, w in best["windows"].items():
        if w["resets_at"] is not None and w["resets_at"] <= now:
            expired[name] = w
        else:
            live[name] = w
    age_min = (now - best["fetched_at"]) / 60 if best["fetched_at"] else None
    return {"source": best["source"], "fetched_at": best["fetched_at"], "age_min": age_min,
            "stale": age_min is None or age_min > float(cfg["stale_limits_minutes"]),
            "windows": live, "expired": expired}


def _repo_tables(by_repo, repo_git) -> dict:
    """{période: [{repo, label, git, ...bucket}]} trié par tokens décroissants."""
    labels = repo_labels(repo_git)
    out = {}
    for period, d in by_repo.items():
        rows = [{"repo": r, "label": labels[r], "git": repo_git[r], **b} for r, b in d.items()]
        out[period] = sorted(rows, key=lambda x: -x["total"])
    return out


def aggregate(cfg, cache=None, now=None) -> dict:
    now = now or time.time()
    cache = cache or scan(cfg)
    overrides = cfg.get("pricing") or {}
    entries = sorted(cache["entries"].values(), key=lambda e: e[0])
    local_now = datetime.fromtimestamp(now).astimezone()
    midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    t_today = midnight.timestamp()
    t_7d = (midnight - timedelta(days=6)).timestamp()
    t_30d = (midnight - timedelta(days=29)).timestamp()

    periods = {"today": _bucket(), "7d": _bucket(), "30d": _bucket()}
    by_model, by_day = {}, {}
    by_repo = {"today": {}, "7d": {}, "30d": {}}  # racine -> bucket
    repo_git = {}
    for i in range(7):
        d = (midnight - timedelta(days=6 - i)).date().isoformat()
        by_day[d] = _bucket()
    costs = {}
    for e in entries:
        c = entry_cost(e, overrides)
        costs[id(e)] = c
        ts = e[0]
        root, is_git = repo_of(e[8])
        repo_git[root] = is_git
        if ts >= t_30d:
            _add(periods["30d"], e, c)
            _add(by_repo["30d"].setdefault(root, _bucket()), e, c)
        if ts >= t_7d:
            _add(periods["7d"], e, c)
            _add(by_model.setdefault(_clean(e[1]), _bucket()), e, c)
            _add(by_repo["7d"].setdefault(root, _bucket()), e, c)
            d = datetime.fromtimestamp(ts).date().isoformat()
            if d in by_day:
                _add(by_day[d], e, c)
        if ts >= t_today:
            _add(periods["today"], e, c)
            _add(by_repo["today"].setdefault(root, _bucket()), e, c)

    limits = load_limits(cfg, now)
    # Bloc 5 h : si la fenêtre réelle est connue (resets_at), on l'utilise,
    # sinon estimation façon ccusage à partir des horodatages.
    block = None
    fh = limits["windows"].get("five_hour")
    if fh and fh.get("resets_at"):
        start, end = fh["resets_at"] - 5 * 3600, fh["resets_at"]
        b = _bucket()
        for e in entries:
            if start <= e[0] <= now:
                _add(b, e, costs[id(e)])
        block = {"start": start, "end": end, "estimated": False, **b}
    else:
        bl = _blocks(entries)
        if bl:
            last = bl[-1]
            if now < last["end"] and now - last["last"] < 5 * 3600:
                b = _bucket()
                for e in last["items"]:
                    _add(b, e, costs[id(e)])
                block = {"start": last["start"], "end": last["end"], "estimated": True, **b}
    if block:
        elapsed_h = max((min(now, block["end"]) - block["start"]) / 3600, 1 / 60)
        block["cost_per_hour"] = block["cost"] / elapsed_h
        block["remaining_s"] = max(0, block["end"] - now)

    return {
        "generated_at": now,
        "periods": periods,
        "block": block,
        "by_model": dict(sorted(by_model.items(), key=lambda kv: -kv[1]["cost"])),
        "by_day": by_day,
        "by_repo": _repo_tables(by_repo, repo_git),
        "limits": limits,
        "forecast": forecast.compute(limits, forecast.load_history(cache_dir() / "history.json"), now),
        "files_tracked": len(cache["files"]),
        "entries_cached": len(cache["entries"]),
    }


# --------------------------------------------------------------------------
# Formatage
# --------------------------------------------------------------------------


def ftok(n: float) -> str:
    n = float(n)
    for div, suf in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
        if abs(n) >= div:
            v = n / div
            return f"{v:.1f}{suf}" if v < 100 else f"{v:.0f}{suf}"
    return f"{n:.0f}"


def fcost(c: float) -> str:
    return f"${c:,.2f}" if c < 1000 else f"${c:,.0f}"


def fdur(seconds: float) -> str:
    m = int(max(0, seconds) // 60)
    if m >= 24 * 60:
        return t("duration_days", d=m // 1440, h=(m % 1440) // 60)
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m}min"


def fage(minutes: float | None) -> str:
    if minutes is None:
        return t("age_unknown")
    if minutes < 1:
        return t("age_now")
    return t("age_ago", duration=fdur(minutes * 60))


def fday(d: datetime) -> str:
    """Jour abrégé et date courte, dans la langue courante."""
    return f"{t('weekdays').split()[d.weekday()]} {d.strftime(t('date_format'))}"


def fwhen(ts: float, now: float) -> str:
    d = datetime.fromtimestamp(ts)
    if d.date() == datetime.fromtimestamp(now).date():
        return d.strftime("%H:%M")
    return f"{fday(d)} {d.strftime('%H:%M')}"


def alert_mark(cfg, name: str, pct: float) -> str:
    """Repère visible même quand les notifications Herdr sont désactivées."""
    levels = alerts.thresholds(cfg["alerts"])[0]
    return " ⚠" if alerts.reached(pct, levels.get(name, [])) is not None else ""


def record_history(agg) -> None:
    """Mémorise la mesure courante, pour estimer le rythme récent."""
    try:
        forecast.record(cache_dir() / "history.json", agg["limits"])
    except OSError as exc:
        print(f"claude-usage: {exc}", file=sys.stderr)


def segment_text(cfg, agg) -> str:
    show_cost = cfg.get("show_cost", True)
    lim = agg["limits"]
    parts = []
    items = list(cfg.get("segment") or ["limits", "today"])
    if "limits" in items and not lim["windows"] and "block" not in items:
        items.insert(items.index("limits") + 1, "block")  # repli si limites inconnues
    for item in items:
        if item == "limits":
            mark = "~" if lim.get("stale") else ""
            for name, label in (("five_hour", "5h"), ("seven_day", t("week_short"))):
                w = lim["windows"].get(name)
                if w:
                    parts.append(f"{label} {mark}{w['pct']:.0f}%{alert_mark(cfg, name, w['pct'])}")
        elif item == "reset":
            w = lim["windows"].get("five_hour")
            if w and w.get("resets_at"):
                parts.append(f"↻{fdur(w['resets_at'] - agg['generated_at'])}")
        elif item == "block":
            b = agg["block"]
            if b and b["requests"]:
                s = f"{t('block_short')} {ftok(b['total'])}"
                if show_cost:
                    s += f" {fcost(b['cost'])}"
                parts.append(s + f" ({fdur(b['remaining_s'])})")
        elif item in ("today", "week"):
            p = agg["periods"]["today" if item == "today" else "7d"]
            label = t("today_short" if item == "today" else "last7_short")
            s = f"{label} {ftok(p['total'])}"
            if show_cost:
                s += f" {fcost(p['cost'])}"
            parts.append(s)
    if not parts:
        return ""
    return cfg.get("segment_prefix", "") + cfg.get("segment_separator", " · ").join(parts)


class Style:
    def __init__(self, color: bool):
        self.color = color

    def __call__(self, text, code):
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def bold(self, t): return self(t, "1")
    def dim(self, t): return self(t, "2")
    def accent(self, t): return self(t, "38;5;173")  # orange "Claude"


def _bar(pct: float, width: int, st: Style) -> str:
    pct = max(0.0, min(100.0, pct))
    full = int(round(pct / 100 * width))
    code = "32" if pct < 60 else "33" if pct < 85 else "31"
    return st("█" * full, code) + st.dim("░" * (width - full))


def render_report(cfg, agg, color: bool, width: int = 100) -> str:
    st = Style(color)
    now = agg["generated_at"]
    show_cost = cfg.get("show_cost", True)
    L = []
    title = st.accent(st.bold(t("report_title")))
    stamp = st.dim(t("updated", time=datetime.fromtimestamp(now).strftime("%H:%M:%S")))
    L.append(f" {title}   {stamp}")
    L.append("")

    # Limites du plan
    lim = agg["limits"]
    L.append(" " + st.bold(t("plan_limits")))
    if lim["source"]:
        age = fage(lim.get("age_min"))
        note = st(t("old_measure"), "33") if lim.get("stale") else ""
        L.append("   " + st.dim(t("source", source=lim["source"], age=age)) + note)
    labels = {name: t("limit_" + name)
              for name in ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet")}
    label_w = max(13, *(len(x) + 1 for x in labels.values()))
    if lim["windows"]:
        for name, w in lim["windows"].items():
            reset = ""
            if w.get("resets_at"):
                reset = t("reset_in", when=fwhen(w["resets_at"], now), duration=fdur(w["resets_at"] - now))
            L.append(f"   {labels.get(name, name):<{label_w}}{_bar(w['pct'], 24, st)} {w['pct']:5.1f}%   {st.dim(reset)}")
            f = agg["forecast"].get(name)
            if f:
                if f["hit_at"]:
                    text = st(t("forecast_hit", when=fwhen(f["hit_at"], now)), "33")
                else:
                    text = st.dim(t("forecast_at_reset", pct=f"{f['at_reset']:.0f}"))
                L.append(f"   {'':<{label_w}}→ {text}")
    else:
        if lim["expired"]:
            L.append("   " + st(t("expired"), "33"))
        else:
            L.append("   " + st(t("no_measure"), "33"))
        L.append("   " + st.dim(t("refresh_hint")))
    L.append("")

    # Bloc 5 h
    b = agg["block"]
    if b and b["requests"]:
        kind = t("block_estimated" if b["estimated"] else "block_plan")
        head = (f" {st.bold(t('current_block'))} {st.dim('(' + kind + ')')}  "
                f"{fwhen(b['start'], now)} → {fwhen(b['end'], now)}, {t('remaining', duration=fdur(b['remaining_s']))}")
        L.append(head)
        line = "   " + t("block_totals", tokens=ftok(b["total"]), requests=b["requests"], output=ftok(b["output"]))
        if show_cost:
            line += t("block_cost", cost=fcost(b["cost"]), rate=fcost(b["cost_per_hour"]))
        L.append(line)
    else:
        L.append(" " + st.bold(t("current_block")) + st.dim(t("block_idle")))
    L.append("")

    # Tableau des périodes
    # Colonnes réduites si la fenêtre est étroite.
    compact = width < 100
    lw = 22 if not compact else 18
    cols = [(t("col_" + k), k) for k in ("requests", "input", "output", "cache_write", "cache_read", "total")]
    if compact:
        cols = [c for c in cols if c[1] not in ("input", "cache_write")]
    if show_cost:
        cols.append((t("col_cost"), "cost"))
    cw = 11 if not compact else 10
    L.append(st.bold(f" {t('period'):<{lw}}" + "".join(f"{c[0]:>{cw}}" for c in cols)))

    def row(label, p):
        vals = []
        for _name, k in cols:
            vals.append(str(p[k]) if k == "requests" else fcost(p[k]) if k == "cost" else ftok(p[k]))
        if len(label) > lw - 1:
            label = "…" + label[-(lw - 2):]
        return f" {label:<{lw}}" + "".join(f"{v:>{cw}}" for v in vals)

    for key, label in (("today", t("today")), ("7d", t("days7")), ("30d", t("days30"))):
        L.append(row(label, agg["periods"][key]))
    L.append("")

    L.append(st.bold(t("by_model")))
    for model, p in agg["by_model"].items():
        L.append(row(model.replace("claude-", ""), p))
    L.append("")

    # Par jour : histogramme
    L.append(st.bold(t("by_day")))
    metric = "cost" if show_cost else "total"
    mx = max([d[metric] for d in agg["by_day"].values()] + [1e-9])
    for day, p in agg["by_day"].items():
        d = datetime.fromisoformat(day)
        lab = fday(d)
        n = int(round(p[metric] / mx * 30))
        val = fcost(p["cost"]) if show_cost else ftok(p["total"])
        L.append(f"   {lab:<10} {st.accent('▇' * n)}{' ' * (30 - n)} {val:>9}  {st.dim(ftok(p['total']) + ' tok')}")
    L.append("")

    L.append(st.bold(t("by_repo")))
    for r in agg["by_repo"]["7d"][:6]:
        L.append(row(r["label"] if r["git"] else f"{r['label']} {t('non_git')}", r))
    L.append("")

    unpriced = agg["periods"]["30d"]["unpriced"]
    if show_cost:
        L.append(st.dim(t("cost_note")))
        if unpriced:
            L.append(st.dim(t("unpriced", count=unpriced)))
    L.append(st.dim(t("cache_stats", entries=agg["entries_cached"], files=agg["files_tracked"])))
    return "\n".join(L)


# --------------------------------------------------------------------------
# Commandes
# --------------------------------------------------------------------------


def cmd_segment(cfg):
    try:
        print(segment_text(cfg, aggregate(cfg)))
    except Exception as exc:  # pas d'entrée : herdr efface le segment
        print(f"claude-usage: {exc}", file=sys.stderr)
        return 1
    return 0


def _clip(line: str, width: int) -> str:
    """Coupe une ligne à `width` colonnes visibles (séquences ANSI conservées)."""
    import re

    out, vis = [], 0
    for tok in re.split(r"(\x1b\[[0-9;?]*[A-Za-z])", line):
        if tok.startswith("\x1b["):
            out.append(tok)
            continue
        take = tok[: max(0, width - vis)]
        out.append(take)
        vis += len(take)
    return "".join(out) + ("\x1b[0m" if "\x1b[" in line else "")


def run_live(cfg, render, on_tick=None, allow_quit=True, footer_text=""):
    """Boucle plein écran : rendu, rafraîchissement périodique, touches r / q."""
    import select
    import shutil
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    out = sys.stdout
    resized = {"flag": False}

    def on_winch(_sig, _frm):
        resized["flag"] = True

    signal.signal(signal.SIGWINCH, on_winch)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    refresh = max(2.0, float(cfg["dashboard_refresh_seconds"]))
    try:
        tty.setcbreak(fd)
        out.write("\x1b[?1049h\x1b[?25l")
        force = True
        agg = None
        while True:
            if force or agg is None:
                agg = aggregate(cfg, scan(cfg, force=force))
                force = False
                if on_tick:
                    try:
                        on_tick(agg)
                    except Exception as exc:  # l'affichage continue même si herdr ne répond pas
                        print(f"claude-usage: {exc}", file=sys.stderr)
            cols, rows = shutil.get_terminal_size((100, 40))
            text = render(cfg, agg, color=True, width=cols, height=rows - 1)
            lines = [_clip(x, cols) for x in text.split("\n")[: rows - 1]]
            out.write("\x1b[H\x1b[2J" + "\n".join(lines) + "\n" + Style(True).dim(footer_text))
            out.flush()
            deadline = time.time() + refresh
            while True:
                timeout = deadline - time.time()
                if timeout <= 0:
                    agg = None
                    break
                try:
                    ready, _, _ = select.select([fd], [], [], timeout)
                except InterruptedError:
                    ready = []
                if resized["flag"]:
                    resized["flag"] = False
                    break
                if ready:
                    ch = os.read(fd, 32)
                    if allow_quit and ch in (b"q", b"Q", b"\x1b", b"\x03"):
                        return 0
                    if ch in (b"r", b"R"):
                        force = True
                        break
    except KeyboardInterrupt:
        return 0
    finally:
        out.write("\x1b[?25h\x1b[?1049l")
        out.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def cmd_dashboard(cfg):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print(render_report(cfg, aggregate(cfg), color=False))
        return 0
    return run_live(cfg, lambda c, a, color, width, height: render_report(c, a, color, width),
                    on_tick=record_history, footer_text=t("footer_dashboard"))


# --------------------------------------------------------------------------
# Space Herdr : un workspace dédié en tête de la barre latérale
# --------------------------------------------------------------------------


def herdr_call(method: str, params: dict) -> dict:
    """Requête JSON brute sur le socket Herdr (cf. docs « Socket API »)."""
    import socket

    path = os.environ.get("HERDR_SOCKET_PATH") or str(
        Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "herdr" / "herdr.sock")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(5)
        sock.connect(path)
        sock.sendall(json.dumps({"id": f"claude-usage:{method}", "method": method,
                                 "params": params}).encode() + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    resp = json.loads(buf or b"{}")
    if "error" in resp:
        raise RuntimeError(f"{method}: {resp['error']}")
    return resp.get("result") or {}


def glance_tokens(cfg, agg) -> dict:
    """Valeurs courtes affichées sous le nom du space dans la barre latérale."""
    lim = agg["limits"]
    show_cost = cfg.get("show_cost", True)
    mark = "~" if lim.get("stale") else ""
    parts = [f"{lab} {mark}{lim['windows'][n]['pct']:.0f}%{alert_mark(cfg, n, lim['windows'][n]['pct'])}"
             for n, lab in (("five_hour", "5h"), ("seven_day", t("week_short"))) if n in lim["windows"]]
    b = agg["block"]
    hit = agg["forecast"].get("five_hour", {}).get("hit_at")
    if parts and hit and "five_hour" in lim["windows"]:
        parts[0] += f" →{fwhen(hit, agg['generated_at'])}"
    if parts:
        limits = " · ".join(parts)
    elif b and b["requests"]:
        limits = f"{t('block_short')} {ftok(b['total'])} ↻{fdur(b['remaining_s'])}"
    else:
        limits = None
    day = agg["periods"]["today"]
    today = f"{t('today_short')} {ftok(day['total'])}" + (f" · {fcost(day['cost'])}" if show_cost else "")
    top = None
    rows = agg["by_repo"]["today"]
    if rows and day["total"]:
        top = f"▸ {rows[0]['label']} {rows[0]['total'] / day['total'] * 100:.0f}%"
    return {"cu_limits": limits, "cu_today": today, "cu_top": top, "cu_alive": "1"}


def notify(cfg, title: str, body: str) -> dict:
    """Notification Herdr ; renvoie {"shown": bool, "reason": str}."""
    return herdr_call("notification.show", {"title": title, "body": body,
                                            "sound": "request" if cfg.get("alert_sound", True) else "none"})


def send_alerts(cfg, agg) -> None:
    """Signale les seuils franchis. Une alerte que Herdr n'a pas affichée
    (notifications désactivées, pas de client…) est retentée au passage suivant."""
    path = cache_dir() / "alerts.json"
    state = alerts.load_state(path)
    before = json.dumps(state, sort_keys=True)
    now = agg["generated_at"]
    levels = alerts.thresholds(cfg["alerts"])[0]
    for name, level, w in alerts.due(agg["limits"]["windows"], levels, state, now):
        body = t("alert_body", threshold=f"{level:g}")
        if w.get("resets_at"):
            body += " · " + t("reset_in", when=fwhen(w["resets_at"], now), duration=fdur(w["resets_at"] - now))
        hit = agg.get("forecast", {}).get(name, {}).get("hit_at")
        if hit:
            body += " · " + t("forecast_hit", when=fwhen(hit, now))
        title = t("alert_title", label=t("limit_" + name), pct=f"{w['pct']:.0f}")
        if notify(cfg, title, body).get("shown"):
            state[name] = {"level": level, "resets_at": w.get("resets_at")}
    if json.dumps(state, sort_keys=True) != before:
        alerts.save_state(path, state)


def cmd_test_alert(cfg):
    try:
        res = notify(cfg, t("alert_test_title"), t("alert_test_body"))
    except (OSError, RuntimeError, ValueError) as exc:
        print("claude-usage: " + str(exc), file=sys.stderr)
        return 1
    if res.get("shown"):
        print(t("alert_shown"))
        return 0
    print(t("alert_not_shown", reason=res.get("reason", "?")))
    if res.get("reason") == "disabled":
        print(t("alert_enable_hint"))
    return 1


def _space_reporter(cfg):
    state = {"ws": os.environ.get("HERDR_WORKSPACE_ID")}
    ttl = int(float(cfg["dashboard_refresh_seconds"]) * 3 * 1000 + 10_000)

    def tick(agg):
        if not state["ws"]:
            return
        params = {"source": f"plugin:{PLUGIN_ID}", "tokens": glance_tokens(cfg, agg), "ttl_ms": ttl}
        try:
            herdr_call("workspace.report_metadata", {"workspace_id": state["ws"], **params})
        except RuntimeError:
            # le pane a pu être déplacé : on retrouve son workspace actuel
            pane = herdr_call("pane.get", {"pane_id": os.environ.get("HERDR_PANE_ID", "")})
            state["ws"] = (pane.get("pane") or pane).get("workspace_id")
            herdr_call("workspace.report_metadata", {"workspace_id": state["ws"], **params})
    return tick


def render_repos(cfg, agg, color: bool, width: int = 100, height: int = 40) -> str:
    """Vue du space : tokens par dépôt git pour aujourd'hui / 7 jours / 30 jours."""
    st = Style(color)
    now = agg["generated_at"]
    show_cost = cfg.get("show_cost", True)
    L = []
    L.append(f" {st.accent(st.bold(t('repos_title')))}   "
             f"{st.dim(t('updated', time=datetime.fromtimestamp(now).strftime('%H:%M:%S')))}")
    g = glance_tokens(cfg, agg)
    summary = [x for x in (g["cu_limits"], g["cu_today"]) if x]
    lim = agg["limits"]
    w5 = lim["windows"].get("five_hour")
    if w5 and w5.get("resets_at"):
        summary.append(t("reset_5h", when=fwhen(w5["resets_at"], now)))
    if not lim["windows"]:
        summary.append(st.dim(t("limits_unknown")))
    L.append(" " + "  │  ".join(summary))
    L.append("")

    cols = [(t("col_req" if k == "requests" else "col_" + k), k)
            for k in ("requests", "input", "output", "cache_write", "cache_read", "total")]
    if show_cost:
        cols.append((t("col_cost"), "cost"))
    cw = 11 if width >= 100 else 10
    # Colonnes retirées une à une si la largeur manque (le total et le coût restent).
    for drop in ("input", "cache_write", "requests", "cache_read", "output"):
        if 1 + 16 + cw * len(cols) <= width:
            break
        cols = [c for c in cols if c[1] != drop]
    lw = max(12, min(28, width - cw * len(cols) - 2))

    def fmt(k, v):
        return str(v) if k == "requests" else fcost(v) if k == "cost" else ftok(v)

    def line(label, p, bold=False):
        if len(label) > lw:
            label = "…" + label[-(lw - 1):]
        txt = f" {label:<{lw}}" + "".join(f"{fmt(k, p[k]):>{cw}}" for _n, k in cols)
        return st.bold(txt) if bold else txt

    sections = [("today", t("today")), ("7d", t("days7")), ("30d", t("days30"))]
    fixed = len(L) + len(sections) * 4 + 2  # titres, en-têtes, totaux, blancs, note
    per = max(2, (height - fixed) // len(sections))
    for key, title in sections:
        rows = agg["by_repo"][key]
        tot = agg["periods"][key]
        L.append(" " + st.accent(st.bold(title)) + st.dim(t("repo_count", count=len(rows))))
        L.append(st.dim(f" {t('repository'):<{lw}}" + "".join(f"{n:>{cw}}" for n, _k in cols)))
        shown = rows if len(rows) <= per else rows[: per - 1]
        for r in shown:
            label = r["label"] + ("" if r["git"] else " ·")
            L.append(line(label, r))
        if len(shown) < len(rows):
            rest = _bucket()
            for r in rows[len(shown):]:
                for k in rest:
                    rest[k] += r[k]
            L.append(st.dim(line(t("others", count=len(rows) - len(shown)), rest)))
        if not rows:
            L.append(st.dim(t("no_activity")))
        L.append(line("Total", tot, bold=True))
        L.append("")
    note = t("repos_note")
    if show_cost:
        note += t("repos_note_cost")
    L.append(st.dim(note))
    return "\n".join(L)


def cmd_space(cfg):
    """Pane permanent du space : vue par dépôt + jetons pour la barre latérale."""
    report = _space_reporter(cfg)

    def tick(agg):
        record_history(agg)
        try:
            send_alerts(cfg, agg)
        except Exception as exc:  # une alerte en échec ne bloque pas la barre latérale
            print(f"claude-usage: {exc}", file=sys.stderr)
        report(agg)

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        agg = aggregate(cfg)
        tick(agg)
        print(render_repos(cfg, agg, color=False))
        return 0
    return run_live(cfg, render_repos, on_tick=tick, allow_quit=False,
                    footer_text=t("footer_space"))


def _space_panes(ws_id: str) -> tuple[list[str], list[str]]:
    """(tous les panes du workspace, ceux que le plugin a ouverts)."""
    panes = herdr_call("pane.list", {"workspace_id": ws_id}).get("panes", [])
    return ([p["pane_id"] for p in panes],
            [p["pane_id"] for p in panes if p.get("label") == PANE_LABEL])


def ensure_space(cfg, focus: bool = False) -> str:
    """Crée/répare le space « Claude » : workspace en première position avec un
    pane exécutant la vue `space`. Idempotent (startup hook + action). Les panes
    que le plugin n'a pas ouverts ne sont jamais fermés."""
    label = cfg["space_label"]
    wss = herdr_call("workspace.list", {}).get("workspaces", [])
    ws = next((w for w in wss if w.get("label") == label), None)
    target, stale = None, []
    if ws is None:
        r = herdr_call("workspace.create", {"cwd": str(HOME), "label": label, "focus": False})
        ws_id = r["workspace"]["workspace_id"]
        target = r["root_pane"]["pane_id"]
        stale = [target]  # shell vide créé à l'instant
    else:
        ws_id = ws["workspace_id"]
        if not (ws.get("tokens") or {}).get("cu_alive"):
            panes, stale = _space_panes(ws_id)
            target = (stale or panes or [None])[0]
    if target:
        opened = herdr_call("plugin.pane.open", {
            "plugin_id": PLUGIN_ID, "entrypoint": "space", "placement": "split",
            "target_pane_id": target, "focus": False})
        new_pane = opened["plugin_pane"]["pane"]["pane_id"]
        herdr_call("pane.rename", {"pane_id": new_pane, "label": PANE_LABEL})
        for pane_id in stale:
            if pane_id != new_pane:
                herdr_call("pane.close", {"pane_id": pane_id})
    if cfg.get("space_position", "top") == "top":
        herdr_call("workspace.move", {"workspace_id": ws_id, "insert_index": 0})
    if focus:
        herdr_call("workspace.focus", {"workspace_id": ws_id})
    return ws_id


def remove_space(cfg) -> None:
    """Ferme le space ; s'il contient d'autres panes, ne ferme que ceux du plugin."""
    for w in herdr_call("workspace.list", {}).get("workspaces", []):
        if w.get("label") != cfg["space_label"]:
            continue
        ws_id = w["workspace_id"]
        panes, ours = _space_panes(ws_id)
        if ours and len(ours) == len(panes):
            herdr_call("workspace.close", {"workspace_id": ws_id})
            print(t("space_closed", id=ws_id))
            continue
        for pane_id in ours:
            herdr_call("pane.close", {"pane_id": pane_id})
        print(t("space_kept", id=ws_id))


def cmd_open_dashboard(_cfg):
    herdr = os.environ.get("HERDR_BIN_PATH", "herdr")
    os.execvp(herdr, [herdr, "plugin", "pane", "open", "--plugin", PLUGIN_ID,
                      "--entrypoint", "dashboard", "--focus"])


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "report"
    cfg = load_config()
    i18n.use(cfg.get("language"))
    if cmd == "segment":
        return cmd_segment(cfg)
    if cmd == "dashboard":
        return cmd_dashboard(cfg)
    if cmd == "report":
        import shutil
        width = shutil.get_terminal_size((100, 40)).columns
        print(render_report(cfg, aggregate(cfg, scan(cfg, force=True)), color=sys.stdout.isatty(), width=width))
        return 0
    if cmd == "json":
        print(json.dumps(aggregate(cfg, scan(cfg, force=True)), indent=1, default=str))
        return 0
    if cmd == "refresh":
        t0 = time.time()
        cache = scan(cfg, force=True)
        print(t("refreshed", entries=len(cache["entries"]), files=len(cache["files"]),
                ms=(time.time() - t0) * 1000))
        return 0
    if cmd == "open-dashboard":
        return cmd_open_dashboard(cfg)
    if cmd == "space":
        return cmd_space(cfg)
    if cmd == "repos":
        import shutil
        size = shutil.get_terminal_size((100, 40))
        print(render_repos(cfg, aggregate(cfg, scan(cfg, force=True)), color=sys.stdout.isatty(),
                           width=size.columns, height=max(size.lines, 60)))
        return 0
    if cmd == "test-alert":
        return cmd_test_alert(cfg)
    if cmd == "remove-space":
        remove_space(cfg)
        return 0
    if cmd in ("ensure-space", "focus-space"):
        print(ensure_space(cfg, focus=(cmd == "focus-space")))
        return 0
    print(t("usage"))
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
