#!/bin/sh
# Désinstalle le plugin Herdr claude-usage. Relançable sans risque.
#
# Options :
#   --statusline       retirer aussi le tap de la status line Claude Code sans poser la question
#   --keep-statusline  ne pas toucher à la status line
#   --purge            supprimer aussi le cache (~/.cache/herdr-claude-usage) et la copie du tap
#   -h, --help         cette aide
set -eu

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
HERDR=${HERDR_BIN_PATH:-herdr}
CONFIG=${HERDR_CONFIG_PATH:-${XDG_CONFIG_HOME:-$HOME/.config}/herdr/config.toml}
SETTINGS=${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json
DATA=${XDG_DATA_HOME:-$HOME/.local/share}/herdr-claude-usage
CACHE=${CLAUDE_USAGE_CACHE_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/herdr-claude-usage}
HELPER="$DIR/tools/setup_helper.py"

STATUSLINE=ask
PURGE=no
step() { printf '\n==> %s\n' "$1"; }
# Message traduit : msg CLÉ [nom=valeur ...] (voir i18n.py)
msg() { python3 "$DIR/i18n.py" "$@"; }
command -v python3 >/dev/null 2>&1 || { echo "python3 not found" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --statusline) STATUSLINE=yes; shift ;;
    --keep-statusline) STATUSLINE=no; shift ;;
    --purge) PURGE=yes; shift ;;
    -h|--help) msg uninstall_help; exit 0 ;;
    *) msg unknown_option "option=$1" >&2; exit 2 ;;
  esac
done

RUNNING=no
if command -v "$HERDR" >/dev/null 2>&1 && "$HERDR" status server 2>/dev/null | grep -q '^status: running'; then
  RUNNING=yes
fi

step "$(msg step_space)"
if [ $RUNNING = yes ]; then
  python3 "$DIR/claude_usage.py" remove-space || msg space_close_failed
else
  msg space_server_stopped
fi

step "Plugin"
SOURCE=$("$HERDR" plugin list --json 2>/dev/null | python3 -c '
import json, sys
try:
    plugins = json.load(sys.stdin)["result"]["plugins"]
except Exception:
    plugins = []
for p in plugins:
    if p.get("plugin_id") == "claude-usage":
        print((p.get("source") or {}).get("kind", "?"))
' || true)
case "$SOURCE" in
  "") msg not_installed ;;
  github) "$HERDR" plugin uninstall claude-usage >/dev/null && msg uninstalled ;;
  *) "$HERDR" plugin unlink claude-usage >/dev/null && msg unlinked ;;
esac

step "$(msg step_config "path=$CONFIG")"
python3 "$HELPER" herdr-config-unmerge --config "$CONFIG" || true
if [ $RUNNING = yes ]; then
  "$HERDR" server reload-config >/dev/null && msg reloaded
fi

step "$(msg step_statusline_short)"
STATE=$(python3 "$HELPER" statusline-status --settings "$SETTINGS" 2>/dev/null || echo error)
if [ "$STATE" != "tap" ]; then
  msg no_tap
else
  if [ "$STATUSLINE" = ask ]; then
    STATUSLINE=no
    if [ -t 0 ] && [ -t 1 ]; then
      printf '%s ' "$(msg ask_remove)"
      read -r ANSWER || ANSWER=""
      case "$ANSWER" in o|O|oui|y|Y|yes|s|S|si|sí) STATUSLINE=yes ;; esac
    else
      msg kept_hint
    fi
  fi
  if [ "$STATUSLINE" = yes ]; then
    python3 "$HELPER" statusline-unset --settings "$SETTINGS" || true
  else
    msg kept
  fi
fi

if [ $PURGE = yes ]; then
  step "$(msg step_purge)"
  rm -rf "$CACHE" && msg cache_removed "path=$CACHE"
  if [ "$STATE" = "tap" ] && [ "$STATUSLINE" != yes ]; then
    msg tap_copy_kept "path=$DATA"
  else
    rm -rf "$DATA" && msg removed "path=$DATA"
  fi
fi

printf '\n%s\n' "$(msg uninstall_done)"
