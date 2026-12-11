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

while [ $# -gt 0 ]; do
  case "$1" in
    --github)
      case "${2:-}" in
        ""|-*) GITHUB=$DEFAULT_REPO; shift ;;
        *) GITHUB=$2; shift 2 ;;
      esac ;;
    --key) KEY=${2:?--key attend un raccourci}; shift 2 ;;
    --no-key) KEY=""; shift ;;
    --statusline) STATUSLINE=yes; shift ;;
    --no-statusline) STATUSLINE=no; shift ;;
    -h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
    *) echo "Option inconnue : $1 (voir --help)" >&2; exit 2 ;;
  esac
done

step() { printf '\n==> %s\n' "$1"; }
die() { printf 'Erreur : %s\n' "$1" >&2; exit 1; }

# --- 1. Prérequis --------------------------------------------------------
step "Prérequis"
command -v python3 >/dev/null 2>&1 || die "python3 introuvable"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
  || die "Python 3.11 ou plus récent requis (trouvé : $(python3 -V 2>&1))"
command -v "$HERDR" >/dev/null 2>&1 || die "herdr introuvable (https://herdr.dev)"
HV=$("$HERDR" --version 2>/dev/null | awk '{print $2}')
python3 - "$HV" "$MIN_HERDR" <<'EOF' || die "herdr $MIN_HERDR ou plus récent requis (trouvé : ${HV:-?})"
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
  step "Installation gérée par Herdr depuis GitHub ($GITHUB)"
  [ "$SOURCE" = "local" ] && "$HERDR" plugin unlink claude-usage >/dev/null && echo "  ancien lien local retiré"
  if [ "$SOURCE" = "github" ]; then
    "$HERDR" plugin update claude-usage --yes
  else
    "$HERDR" plugin install "$GITHUB" --yes
  fi
  # Copie stable du tap : le dossier géré par Herdr change à chaque mise à jour.
  mkdir -p "$DATA"
  cp "$DIR/statusline_tap.py" "$DATA/statusline_tap.py"
  TAP="$DATA/statusline_tap.py"
elif [ "$SOURCE" = "github" ]; then
  step "Plugin déjà installé depuis GitHub : on ne le remplace pas par ce dossier"
  echo "  (mise à jour : herdr plugin update claude-usage)"
  mkdir -p "$DATA"
  cp "$DIR/statusline_tap.py" "$DATA/statusline_tap.py"
  TAP="$DATA/statusline_tap.py"
else
  step "Lien du plugin ($DIR)"
  "$HERDR" plugin link "$DIR" >/dev/null
  echo "  claude-usage lié"
  TAP="$DIR/statusline_tap.py"
fi

# --- 3. config.toml de Herdr --------------------------------------------
step "Configuration Herdr ($CONFIG)"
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
[ $RC -eq 2 ] && die "config.toml n'a pas pu être fusionné (voir ci-dessus)"

# --- 4. Rechargement + space --------------------------------------------
step "Rechargement"
if "$HERDR" status server 2>/dev/null | grep -q '^status: running'; then
  "$HERDR" server reload-config | python3 -c '
import json, sys
r = json.load(sys.stdin).get("result", {})
print("  config rechargée :", r.get("status"))
for d in r.get("diagnostics") or []:
    print("  diagnostic :", d)
'
  python3 "$DIR/claude_usage.py" ensure-space >/dev/null && echo "  space « ✻ Claude » prêt (en tête de la barre latérale)"
else
  echo "  serveur Herdr arrêté : tout sera pris en compte au prochain lancement de herdr"
fi

# --- 5. Status line Claude Code (optionnel) -----------------------------
step "Status line Claude Code (limites 5h / 7j à jour)"
STATE=$(python3 "$HELPER" statusline-status --settings "$SETTINGS" 2>/dev/null || echo error)
if [ "$STATE" = "tap" ]; then
  echo "  déjà configurée"
elif [ "$STATE" = "error" ]; then
  echo "  $SETTINGS illisible : ignoré"
else
  if [ "$STATUSLINE" = ask ]; then
    STATUSLINE=no
    if [ -t 0 ] && [ -t 1 ]; then
      if [ "$STATE" = "other" ]; then
        printf '  Brancher le tap devant votre status line actuelle (elle reste affichée) ? [o/N] '
      else
        printf '  Ajouter le tap comme status line de Claude Code (%s) ? [o/N] ' "$SETTINGS"
      fi
      read -r ANSWER || ANSWER=""
      case "$ANSWER" in o|O|oui|y|Y|yes) STATUSLINE=yes ;; esac
    else
      echo "  non interactif : ignoré (relancez avec --statusline pour l'activer)"
    fi
  fi
  if [ "$STATUSLINE" = yes ]; then
    python3 "$HELPER" statusline-set --settings "$SETTINGS" --tap "$TAP" || true
  else
    echo "  non configurée"
  fi
fi

if [ $RC -eq 3 ]; then
  printf '\nInstallation terminée, avec une action manuelle à faire (voir ATTENTION ci-dessus).\n'
else
  printf '\nInstallation terminée.\n'
fi
if [ -n "$KEY" ] && [ $RC -eq 0 ]; then
  echo "Tableau de bord : $KEY ; tokens par dépôt : cliquez sur le space « ✻ Claude »."
else
  echo "Tableau de bord : herdr plugin action invoke claude-usage.dashboard ; tokens par dépôt : space « ✻ Claude »."
fi
exit 0
