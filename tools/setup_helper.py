#!/usr/bin/env python3
"""Outils d'installation de claude-usage (appelés par install.sh / uninstall.sh).

  herdr-config-merge   --config PATH [--key KEY | --no-key] [--default-keys FILE]
  herdr-config-unmerge --config PATH
  statusline-set       --settings PATH --tap PATH
  statusline-unset     --settings PATH
  statusline-status    --settings PATH

Principe pour config.toml : les ajouts sont placés dans des blocs balisés
(# >>> claude-usage … / # <<< claude-usage <<<), donc retirables à l'identique.
Un réglage déjà présent (même sans balises) n'est pas dupliqué ; un réglage de
l'utilisateur en conflit n'est jamais modifié : on affiche quoi ajouter à la main.
Une sauvegarde horodatée est faite avant toute écriture.

Codes de retour : 0 = ok (modifié ou rien à faire), 3 = ok mais action manuelle
requise (conflit), 2 = erreur (fichier illisible, TOML/JSON invalide…).
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from i18n import t  # noqa: E402

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

PLUGIN_ID = "claude-usage"
BEGIN = "# >>> claude-usage (ajouté par install.sh, retiré par uninstall.sh) >>>"
END = "# <<< claude-usage <<<"
TOKENS = ("$cu_limits", "$cu_today", "$cu_top")
ACTION = f"{PLUGIN_ID}.dashboard"

ROWS = """rows = [
  ["state_icon", "workspace"],
  ["branch", "git_status"],
  [{ token = "$cu_limits", fg = "#D97757" }],
  [{ token = "$cu_today", dim = true }],
  [{ token = "$cu_top", dim = true }],
]"""


def say(msg: str) -> None:
    print(msg)


def backup(path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.bak-claude-usage-{stamp}")
    n = 1
    while dest.exists():
        dest = path.with_name(f"{path.name}.bak-claude-usage-{stamp}-{n}")
        n += 1
    shutil.copy2(path, dest)
    return dest


def write_with_backup(path: Path, text: str) -> None:
    """Écriture atomique. Un lien symbolique est suivi (dotfiles) et les droits du
    fichier sont conservés ; un fichier créé ici est en 0600."""
    target = path.resolve()
    mode = None
    if target.exists():
        say(t("backup", path=backup(path)))
        mode = stat.S_IMODE(target.stat().st_mode)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=target.name + ".tmp-", dir=target.parent)  # 0600
    tmp = Path(name)
    try:
        with open(fd, "w") as fh:
            fh.write(text)
        if mode is not None:
            tmp.chmod(mode)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# config.toml de Herdr
# --------------------------------------------------------------------------


def strip_blocks(text: str) -> str:
    """Retire les blocs balisés (et la ligne vide qui les précède)."""
    out, skip = [], False
    for line in text.splitlines(keepends=True):
        if line.strip() == BEGIN:
            skip = True
            if out and out[-1].strip() == "":
                out.pop()
            continue
        if skip:
            if line.strip() == END:
                skip = False
            continue
        out.append(line)
    return "".join(out)


def _parse(text: str) -> dict:
    if tomllib is None:
        raise SystemExit(t("need_tomllib"))
    return tomllib.loads(text)


def _uses_rows_tokens(rows) -> bool:
    flat = json.dumps(rows)
    return all(t in flat for t in TOKENS)


def _default_keys(path: str | None) -> dict[str, str]:
    """{action: raccourci} par défaut de Herdr, lus dans la section [keys] (commentée)
    de `herdr --default-config`."""
    if not path:
        return {}
    try:
        text = Path(path).read_text()
    except OSError:
        return {}
    out, in_keys = {}, False
    for line in text.splitlines():
        sect = re.match(r"^#?\s*\[+([a-z_.]+)\]+", line)
        if sect:
            in_keys = sect.group(1) == "keys"
            continue
        m = re.match(r'^#\s*([a-z_]+)\s*=\s*"([^"]+)"', line)
        if in_keys and m:
            out[m.group(1)] = m.group(2)
    return out


def _block(body: str) -> str:
    return f"{BEGIN}\n{body.rstrip()}\n{END}\n"


def merge(text: str, key: str | None, default_keys: dict[str, str]) -> tuple[str, list[str], list[str]]:
    """Renvoie (nouveau texte, messages, conflits)."""
    base = strip_blocks(text)
    data = _parse(base)
    msgs, conflicts = [], []
    ui = data.get("ui") or {}
    sidebar = ui.get("sidebar") or {}
    spaces = sidebar.get("spaces")
    new = base

    # 1. lignes de la barre latérale (Spaces)
    if isinstance(spaces, dict) and "rows" in spaces:
        if _uses_rows_tokens(spaces["rows"]):
            msgs.append(t("rows_present"))
        else:
            conflicts.append(
                t("rows_custom") + "\n"
                '    [{ token = "$cu_limits", fg = "#D97757" }],\n'
                '    [{ token = "$cu_today", dim = true }],\n'
                '    [{ token = "$cu_top", dim = true }],')
    else:
        header = re.search(r"^\[ui\.sidebar\.spaces\][ \t]*(#.*)?$", new, flags=re.M)
        if header:
            pos = header.end()
            if pos < len(new) and new[pos] == "\n":
                pos += 1
            else:
                new = new[:pos] + "\n" + new[pos:]
                pos += 1
            new = new[:pos] + _block(ROWS) + new[pos:]
            msgs.append(t("rows_added_existing"))
        elif spaces is not None or (isinstance(sidebar, dict) and "spaces" in sidebar):
            conflicts.append(t("rows_inline") + "\n  " + ROWS)
        else:
            new = new.rstrip("\n") + "\n\n" + _block("[ui.sidebar.spaces]\n" + ROWS)
            msgs.append(t("rows_added"))

    # 2. raccourci vers le tableau de bord
    if key:
        keys = data.get("keys") or {}
        cmds = keys.get("command") or []
        cmds = cmds if isinstance(cmds, list) else []
        builtin = {v for k, v in keys.items() if isinstance(v, str)}
        # un raccourci par défaut reste pris tant que son action n'est pas redéfinie
        builtin |= {v for a, v in default_keys.items() if a not in keys}
        taken = {c.get("key") for c in cmds if isinstance(c, dict)}
        if any(isinstance(c, dict) and c.get("command") == ACTION for c in cmds):
            msgs.append(t("key_present"))
        elif key in taken or key in builtin:
            conflicts.append(t("key_taken", key=key))
        elif "command" in keys and not re.search(r"^\[\[keys\.command\]\]", new, flags=re.M):
            conflicts.append(t("key_inline",
                               item=f'{{ key = "{key}", type = "plugin_action", command = "{ACTION}" }}'))
        else:
            body = (f'[[keys.command]]\nkey = "{key}"\ntype = "plugin_action"\n'
                    f'command = "{ACTION}"\ndescription = "Claude usage"')
            new = new.rstrip("\n") + "\n\n" + _block(body)
            msgs.append(t("key_added", key=key))

    _parse(new)  # le résultat doit rester un TOML valide
    return new, msgs, conflicts


def cmd_merge(args) -> int:
    path = Path(args.config).expanduser()
    text = path.read_text() if path.exists() else ""
    try:
        new, msgs, conflicts = merge(text, None if args.no_key else args.key,
                                     _default_keys(args.default_keys))
    except Exception as exc:  # TOML invalide, etc. : on ne touche à rien
        say(t("config_unchanged_error", error=exc))
        return 2
    if new == text and not conflicts:
        msgs = [t("entries_present")]
    for m in msgs:
        say("  " + m)
    for c in conflicts:
        say(t("warning", message=c))
    if new != text:
        write_with_backup(path, new)
        say(t("updated_file", path=path))
    else:
        say(t("unchanged_file", path=path))
    return 3 if conflicts else 0


def cmd_unmerge(args) -> int:
    path = Path(args.config).expanduser()
    if not path.exists():
        say(t("missing_file", path=path))
        return 0
    text = path.read_text()
    new = strip_blocks(text)
    try:
        _parse(new)
    except Exception as exc:
        say(t("config_unchanged_error", error=exc))
        return 2
    if new != text:
        write_with_backup(path, new)
        say(t("blocks_removed", path=path))
    else:
        say(t("no_blocks"))
    left = [t for t in TOKENS if t in new] + ([ACTION] if ACTION in new else [])
    if left:
        say(t("leftovers", names=", ".join(left)))
        return 3
    return 0


# --------------------------------------------------------------------------
# statusLine de Claude Code
# --------------------------------------------------------------------------


def _load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text() or "{}")
    if not isinstance(data, dict):
        raise ValueError(t("settings_not_object"))
    return data


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def statusline_set(data: dict, tap: str) -> tuple[dict | None, str]:
    """Renvoie (nouvelles données ou None si rien à faire, message)."""
    tap_cmd = f"python3 {shlex.quote(tap)}"
    sl = data.get("statusLine")
    if isinstance(sl, dict) and "statusline_tap.py" in str(sl.get("command", "")):
        return None, t("tap_present")
    new = dict(data)
    if sl is None:
        new["statusLine"] = {"type": "command", "command": tap_cmd}
        return new, t("tap_added")
    if isinstance(sl, dict) and sl.get("type") == "command" and sl.get("command"):
        sl2 = dict(sl)
        sl2["command"] = f"{tap_cmd} --chain {shlex.quote(sl['command'])}"
        new["statusLine"] = sl2
        return new, t("tap_chained")
    raise ValueError(t("statusline_unsupported"))


def statusline_unset(data: dict) -> tuple[dict | None, str]:
    sl = data.get("statusLine")
    if not (isinstance(sl, dict) and "statusline_tap.py" in str(sl.get("command", ""))):
        return None, t("tap_absent")
    parts = shlex.split(sl["command"])
    new = dict(data)
    if "--chain" in parts and parts.index("--chain") + 1 < len(parts):
        sl2 = dict(sl)
        sl2["command"] = parts[parts.index("--chain") + 1]
        new["statusLine"] = sl2
        return new, t("tap_restored")
    del new["statusLine"]
    return new, t("tap_removed")


def _statusline(args, fn) -> int:
    path = Path(args.settings).expanduser()
    try:
        data = _load_settings(path)
        new, msg = fn(data)
    except (ValueError, OSError) as exc:
        say(t("settings_unchanged_error", error=exc))
        return 2
    say("  " + msg)
    if new is not None:
        write_with_backup(path, _dump(new))
        say(t("updated_file", path=path))
    return 0


def cmd_status(args) -> int:
    try:
        sl = _load_settings(Path(args.settings).expanduser()).get("statusLine")
    except (ValueError, OSError):
        return 2
    if isinstance(sl, dict) and "statusline_tap.py" in str(sl.get("command", "")):
        print("tap")
    elif sl:
        print("other")
    else:
        print("none")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="setup_helper.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("herdr-config-merge")
    m.add_argument("--config", required=True)
    m.add_argument("--key", default="prefix+u")
    m.add_argument("--no-key", action="store_true")
    m.add_argument("--default-keys")
    u = sub.add_parser("herdr-config-unmerge")
    u.add_argument("--config", required=True)
    for name in ("statusline-set", "statusline-unset", "statusline-status"):
        s = sub.add_parser(name)
        s.add_argument("--settings", required=True)
        if name == "statusline-set":
            s.add_argument("--tap", required=True)
    args = p.parse_args(argv)
    if args.cmd == "herdr-config-merge":
        return cmd_merge(args)
    if args.cmd == "herdr-config-unmerge":
        return cmd_unmerge(args)
    if args.cmd == "statusline-set":
        return _statusline(args, lambda d: statusline_set(d, args.tap))
    if args.cmd == "statusline-unset":
        return _statusline(args, statusline_unset)
    return cmd_status(args)


if __name__ == "__main__":
    sys.exit(main())
