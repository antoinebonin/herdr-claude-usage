#!/bin/sh
# Installe (ou met à jour) le plugin Herdr claude-usage. Idempotent : relançable sans risque.
#
#   ./install.sh                       lie ce dossier (herdr plugin link)
#   ./install.sh --github [OWNER/REPO] installation gérée par Herdr (herdr plugin install),
#                                      dépôt par défaut : antoinebonin/herdr-claude-usage
#
# Options :
#   --key KEY          raccourci du tableau de bord (défaut : prefix+u)
#   --no-key           ne pas ajouter de raccourci
#   --statusline       configurer le tap de status line Claude Code sans poser la question
#   --no-statusline    ne pas proposer le tap de status line
#   -h, --help         cette aide
set -eu

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
HERDR=${HERDR_BIN_PATH:-herdr}
CONFIG=${HERDR_CONFIG_PATH:-${XDG_CONFIG_HOME:-$HOME/.config}/herdr/config.toml}
SETTINGS=${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json
DATA=${XDG_DATA_HOME:-$HOME/.local/share}/herdr-claude-usage
HELPER="$DIR/tools/setup_helper.py"
MIN_HERDR=0.9.5
DEFAULT_REPO=antoinebonin/herdr-claude-usage

GITHUB=""
KEY="prefix+u"
STATUSLINE=ask

step() { printf '\n==> %s\n' "$1"; }
# Message traduit : msg CLÉ [nom=valeur ...] (voir i18n.py)
msg() { python3 "$DIR/i18n.py" "$@"; }
die() { msg error "message=$1" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "python3 not found" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --github)
      case "${2:-}" in
        ""|-*) GITHUB=$DEFAULT_REPO; shift ;;
        *) GITHUB=$2; shift 2 ;;
      esac ;;
    --key) [ -n "${2:-}" ] || { msg key_expected >&2; exit 2; }; KEY=$2; shift 2 ;;
    --no-key) KEY=""; shift ;;
    --statusline) STATUSLINE=yes; shift ;;
    --no-statusline) STATUSLINE=no; shift ;;
    -h|--help) msg install_help; exit 0 ;;
    *) msg unknown_option "option=$1" >&2; exit 2 ;;
  esac
done

# --- 1. Prérequis --------------------------------------------------------
step "$(msg step_prerequisites)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || die "$(msg python_too_old "found=$(python3 -V 2>&1)")"
command -v "$HERDR" >/dev/null 2>&1 || die "$(msg herdr_missing)"
HV=$("$HERDR" --version 2>/dev/null | awk '{print $2}')
python3 - "$HV" "$MIN_HERDR" <<'EOF' || die "$(msg herdr_too_old "wanted=$MIN_HERDR" "found=${HV:-?}")"
import sys
v = lambda s: tuple(int(x) for x in s.split("-")[0].split("."))
sys.exit(0 if sys.argv[1] and v(sys.argv[1]) >= v(sys.argv[2]) else 1)
EOF
echo "  herdr $HV, $(python3 -V 2>&1)"

# --- 2. Plugin -----------------------------------------------------------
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

if [ -n "$GITHUB" ]; then
  step "$(msg step_github "repo=$GITHUB")"
  [ "$SOURCE" = "local" ] && "$HERDR" plugin unlink claude-usage >/dev/null && msg old_link_removed
  if [ "$SOURCE" = "github" ]; then
    "$HERDR" plugin update claude-usage --yes
  else
    "$HERDR" plugin install "$GITHUB" --yes
  fi
  # Copie stable du tap : le dossier géré par Herdr change à chaque mise à jour.
  mkdir -p "$DATA"
  cp "$DIR/statusline_tap.py" "$DIR/i18n.py" "$DATA/"
  TAP="$DATA/statusline_tap.py"
elif [ "$SOURCE" = "github" ]; then
  step "$(msg step_keep_github)"
  msg update_hint
  mkdir -p "$DATA"
  cp "$DIR/statusline_tap.py" "$DIR/i18n.py" "$DATA/"
  TAP="$DATA/statusline_tap.py"
else
  step "$(msg step_link "dir=$DIR")"
  "$HERDR" plugin link "$DIR" >/dev/null
  msg linked
  TAP="$DIR/statusline_tap.py"
fi

# --- 3. config.toml de Herdr --------------------------------------------
step "$(msg step_config "path=$CONFIG")"
DEFAULTS=$(mktemp)
trap 'rm -f "$DEFAULTS"' EXIT
"$HERDR" --default-config >"$DEFAULTS" 2>/dev/null || true
set +e
if [ -n "$KEY" ]; then
  python3 "$HELPER" herdr-config-merge --config "$CONFIG" --key "$KEY" --default-keys "$DEFAULTS"
else
  python3 "$HELPER" herdr-config-merge --config "$CONFIG" --no-key --default-keys "$DEFAULTS"
fi
RC=$?
set -e
[ $RC -eq 2 ] && die "$(msg merge_failed)"

# --- 4. Rechargement + space --------------------------------------------
step "$(msg step_reload)"
if "$HERDR" status server 2>/dev/null | grep -q '^status: running'; then
  "$HERDR" server reload-config | python3 -c '
import json, sys
r = json.load(sys.stdin).get("result", {})
print(sys.argv[1] + ":", r.get("status"))
for d in r.get("diagnostics") or []:
    print(sys.argv[2], d)
' "$(msg reloaded)" "$(msg diagnostic)"
  python3 "$DIR/claude_usage.py" ensure-space >/dev/null && msg space_ready
else
  msg server_stopped
fi

# --- 5. Status line Claude Code (optionnel) -----------------------------
step "$(msg step_statusline)"
STATE=$(python3 "$HELPER" statusline-status --settings "$SETTINGS" 2>/dev/null || echo error)
if [ "$STATE" = "tap" ]; then
  msg already_set
elif [ "$STATE" = "error" ]; then
  msg unreadable "path=$SETTINGS"
else
  if [ "$STATUSLINE" = ask ]; then
    STATUSLINE=no
    if [ -t 0 ] && [ -t 1 ]; then
      if [ "$STATE" = "other" ]; then
        printf '%s ' "$(msg ask_chain)"
      else
        printf '%s ' "$(msg ask_add "path=$SETTINGS")"
      fi
      read -r ANSWER || ANSWER=""
      case "$ANSWER" in o|O|oui|y|Y|yes|s|S|si|sí) STATUSLINE=yes ;; esac
    else
      msg not_interactive
    fi
  fi
  if [ "$STATUSLINE" = yes ]; then
    python3 "$HELPER" statusline-set --settings "$SETTINGS" --tap "$TAP" || true
  else
    msg not_set
  fi
fi

if [ $RC -eq 3 ]; then
  printf '\n%s\n' "$(msg done_with_action)"
else
  printf '\n%s\n' "$(msg done)"
fi
if [ -n "$KEY" ] && [ $RC -eq 0 ]; then
  msg hint_key "key=$KEY"
else
  msg hint_no_key
fi
exit 0
