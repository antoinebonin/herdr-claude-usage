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
while [ $# -gt 0 ]; do
  case "$1" in
    --statusline) STATUSLINE=yes; shift ;;
    --keep-statusline) STATUSLINE=no; shift ;;
    --purge) PURGE=yes; shift ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) echo "Option inconnue : $1 (voir --help)" >&2; exit 2 ;;
  esac
done

step() { printf '\n==> %s\n' "$1"; }
command -v python3 >/dev/null 2>&1 || { echo "python3 introuvable" >&2; exit 1; }

RUNNING=no
if command -v "$HERDR" >/dev/null 2>&1 && "$HERDR" status server 2>/dev/null | grep -q '^status: running'; then
  RUNNING=yes
fi

step "Space « ✻ Claude »"
if [ $RUNNING = yes ]; then
  python3 "$DIR/claude_usage.py" remove-space || echo "  impossible de fermer le space (fermez-le à la main)"
else
  echo "  serveur Herdr arrêté : fermez le workspace « ✻ Claude » au prochain lancement s'il reste"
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
  "") echo "  non installé" ;;
  github) "$HERDR" plugin uninstall claude-usage >/dev/null && echo "  désinstallé" ;;
  *) "$HERDR" plugin unlink claude-usage >/dev/null && echo "  lien retiré (fichiers conservés)" ;;
esac

step "Configuration Herdr ($CONFIG)"
python3 "$HELPER" herdr-config-unmerge --config "$CONFIG" || true
if [ $RUNNING = yes ]; then
  "$HERDR" server reload-config >/dev/null && echo "  config rechargée"
fi

step "Status line Claude Code"
STATE=$(python3 "$HELPER" statusline-status --settings "$SETTINGS" 2>/dev/null || echo error)
if [ "$STATE" != "tap" ]; then
  echo "  pas de tap claude-usage : rien à faire"
else
  if [ "$STATUSLINE" = ask ]; then
    STATUSLINE=no
    if [ -t 0 ] && [ -t 1 ]; then
      printf '  Retirer le tap de la status line (la status line d origine est restaurée) ? [o/N] '
      read -r ANSWER || ANSWER=""
      case "$ANSWER" in o|O|oui|y|Y|yes) STATUSLINE=yes ;; esac
    else
      echo "  non interactif : conservée (relancez avec --statusline pour la retirer)"
    fi
  fi
  if [ "$STATUSLINE" = yes ]; then
    python3 "$HELPER" statusline-unset --settings "$SETTINGS" || true
  else
    echo "  conservée"
  fi
fi

if [ $PURGE = yes ]; then
  step "Purge"
  rm -rf "$CACHE" && echo "  cache supprimé : $CACHE"
  if [ "$STATE" = "tap" ] && [ "$STATUSLINE" != yes ]; then
    echo "  copie du tap conservée (la status line l'utilise encore) : $DATA"
  else
    rm -rf "$DATA" && echo "  supprimé : $DATA"
  fi
fi

printf '\nDésinstallation terminée.\n'
