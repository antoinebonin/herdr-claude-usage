#!/usr/bin/env python3
"""Traductions de claude-usage : anglais, français, espagnol (stdlib only).

Choix de la langue, du plus prioritaire au moins prioritaire :
  1. variable d'environnement CLAUDE_USAGE_LANG ;
  2. clé `language` du config.toml du plugin (Python 3.11+) ;
  3. locale du système : LC_ALL, LC_MESSAGES puis LANG ; sur macOS, à défaut de
     locale, la première langue des Réglages système ;
  4. anglais.
"auto" (ou vide) aux niveaux 1 et 2 passe au niveau suivant.

En ligne de commande (scripts shell) : python3 i18n.py CLÉ [nom=valeur ...]
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None

LANGUAGES = ("en", "fr", "es")
FALLBACK = "en"

# clé : (anglais, français, espagnol)
MESSAGES = {
    # Dates, durées
    "weekdays": ("Mon Tue Wed Thu Fri Sat Sun",
                 "lun. mar. mer. jeu. ven. sam. dim.",
                 "lun. mar. mié. jue. vie. sáb. dom."),
    "date_format": ("%m/%d", "%d/%m", "%d/%m"),
    "duration_days": ("{d}d{h:02d}h", "{d}j{h:02d}h", "{d}d{h:02d}h"),
    "age_unknown": ("unknown age", "âge inconnu", "antigüedad desconocida"),
    "age_now": ("just now", "à l'instant", "ahora mismo"),
    "age_ago": ("{duration} ago", "il y a {duration}", "hace {duration}"),

    # Valeurs courtes (barre latérale, segment, status line)
    "week_short": ("7d", "7j", "7d"),
    "today_short": ("today", "auj.", "hoy"),
    "last7_short": ("week", "sem.", "sem."),
    "block_short": ("block", "bloc", "bloque"),

    # Tableau de bord
    "report_title": ("✻ Claude Code — usage", "✻ Claude Code — consommation", "✻ Claude Code — consumo"),
    "updated": ("upd {time}", "maj {time}", "act. {time}"),
    "plan_limits": ("Plan limits", "Limites du plan", "Límites del plan"),
    "old_measure": ("  (old reading)", "  (ancienne mesure)", "  (medida antigua)"),
    "source": ("source: {source}, read {age}", "source : {source}, mesure {age}", "fuente: {source}, medida {age}"),
    "limit_five_hour": ("5h session", "Session 5h", "Sesión 5h"),
    "limit_seven_day": ("7d weekly", "Hebdo 7j", "Semanal 7d"),
    "limit_seven_day_opus": ("Weekly Opus", "Hebdo Opus", "Semanal Opus"),
    "limit_seven_day_sonnet": ("Weekly Sonnet", "Hebdo Sonnet", "Semanal Sonnet"),
    "reset_in": ("resets {when} (in {duration})", "reset {when} (dans {duration})",
                 "reinicio {when} (en {duration})"),
    "expired": ("Last reading expired (window reset since): current value unknown.",
                "Dernière mesure expirée (fenêtre réinitialisée depuis) : valeur actuelle inconnue.",
                "Última medida caducada (ventana reiniciada desde entonces): valor actual desconocido."),
    "no_measure": ("No local reading available.", "Aucune mesure locale disponible.",
                   "No hay ninguna medida local."),
    "refresh_hint": ("To update it: /usage in Claude Code, or enable statusline_tap.py (see README).",
                     "Pour l'actualiser : /usage dans Claude Code, ou activer statusline_tap.py (voir README).",
                     "Para actualizarla: /usage en Claude Code, o active statusline_tap.py (ver README)."),
    "current_block": ("Current block", "Bloc en cours", "Bloque actual"),
    "block_plan": ("plan's 5h window", "fenêtre 5h du plan", "ventana de 5h del plan"),
    "block_estimated": ("estimated 5h block", "bloc 5h estimé", "bloque de 5h estimado"),
    "remaining": ("{duration} left", "reste {duration}", "quedan {duration}"),
    "block_totals": ("{tokens} tokens · {requests} requests · output {output}",
                     "{tokens} tokens · {requests} requêtes · sortie {output}",
                     "{tokens} tokens · {requests} peticiones · salida {output}"),
    "block_cost": (" · {cost} · rate {rate}/h", " · {cost} · rythme {rate}/h", " · {cost} · ritmo {rate}/h"),
    "block_idle": ("  no activity in the last 5 hours", "  aucune activité dans les 5 dernières heures",
                   "  sin actividad en las últimas 5 horas"),
    # En-têtes de colonnes : 9 caractères au plus.
    "col_requests": ("Requests", "Requêtes", "Pet."),
    "col_req": ("Req.", "Req.", "Pet."),
    "col_input": ("Input", "Entrée", "Entrada"),
    "col_output": ("Output", "Sortie", "Salida"),
    "col_cache_write": ("Cache wr", "Cache écr", "Caché esc"),
    "col_cache_read": ("Cache rd", "Cache lu", "Caché lec"),
    "col_total": ("Total", "Total", "Total"),
    "col_cost": ("Cost*", "Coût*", "Coste*"),
    "period": ("Period", "Période", "Periodo"),
    "today": ("Today", "Aujourd'hui", "Hoy"),
    "days7": ("7 days", "7 jours", "7 días"),
    "days30": ("30 days", "30 jours", "30 días"),
    "by_model": (" By model (7 days)", " Par modèle (7 jours)", " Por modelo (7 días)"),
    "by_day": (" By day (7 days)", " Par jour (7 jours)", " Por día (7 días)"),
    "by_repo": (" By repository (7 days, top 6, by tokens)", " Par dépôt (7 jours, top 6, par tokens)",
                " Por repositorio (7 días, top 6, por tokens)"),
    "non_git": ("(not git)", "(hors git)", "(sin git)"),
    "cost_note": (" * Cost estimated at public API prices (API equivalent), not a subscription bill.",
                  " * Coût estimé au tarif public de l'API (équivalent API), pas la facture d'un abonnement.",
                  " * Coste estimado con las tarifas públicas de la API (equivalente), no la factura de una suscripción."),
    "unpriced": ("   {count} requests over 30 days use a model with no known price (not counted).",
                 "   {count} requêtes sur 30 j avec un modèle sans tarif connu (non comptées).",
                 "   {count} peticiones en 30 días con un modelo sin tarifa conocida (no contadas)."),
    "cache_stats": (" Tokens deduplicated per message; {entries} requests cached, {files} transcripts tracked.",
                    " Tokens dédupliqués par message ; {entries} requêtes en cache, {files} transcripts suivis.",
                    " Tokens sin duplicados por mensaje; {entries} peticiones en caché, {files} transcripciones seguidas."),
    "footer_dashboard": (" r: refresh   q / Esc: close", " r : rafraîchir   q / Échap : fermer",
                         " r: actualizar   q / Esc: cerrar"),

    # Space (vue par dépôt)
    "repos_title": ("✻ Claude Code — tokens by repository", "✻ Claude Code — tokens par dépôt",
                    "✻ Claude Code — tokens por repositorio"),
    "reset_5h": ("5h reset {when}", "reset 5h {when}", "reinicio 5h {when}"),
    "limits_unknown": ("plan limits unknown", "limites du plan inconnues", "límites del plan desconocidos"),
    "repo_count": ("  {count} repo(s)", "  {count} dépôt(s)", "  {count} repo(s)"),
    "repository": ("Repository", "Dépôt", "Repositorio"),
    "others": ("… {count} more", "… {count} autres", "… {count} más"),
    "no_activity": ("   no activity", "   aucune activité", "   sin actividad"),
    "repos_note": (" · = folder outside git.  Sorted by tokens.", " · = dossier hors dépôt git.  Tri par tokens.",
                   " · = carpeta fuera de git.  Orden por tokens."),
    "repos_note_cost": ("  * cost estimated at public API prices.", "  * coût estimé au tarif API public.",
                        "  * coste estimado con tarifas públicas."),
    "footer_space": (" r: refresh   (to close the space: close the workspace)",
                     " r : rafraîchir   (fermer le space : fermer le workspace)",
                     " r: actualizar   (para cerrar el space: cierre el workspace)"),

    # Commandes
    "usage": ("Usage: claude_usage.py segment|dashboard|report|json|refresh|open-dashboard|"
              "space|repos|ensure-space|focus-space|remove-space|test-alert",
              "Usage : claude_usage.py segment|dashboard|report|json|refresh|open-dashboard|"
              "space|repos|ensure-space|focus-space|remove-space|test-alert",
              "Uso: claude_usage.py segment|dashboard|report|json|refresh|open-dashboard|"
              "space|repos|ensure-space|focus-space|remove-space|test-alert"),
    "config_ignored": ("config ignored ({path}): {error}", "config ignorée ({path}): {error}",
                       "configuración ignorada ({path}): {error}"),
    "unknown_language": ("unknown language '{value}' (expected auto, en, fr or es)",
                         "langue « {value} » inconnue (attendu : auto, en, fr ou es)",
                         "idioma «{value}» desconocido (se esperaba auto, en, fr o es)"),
    "refreshed": ("{entries} requests, {files} transcripts, {ms:.0f} ms",
                  "{entries} requêtes, {files} transcripts, {ms:.0f} ms",
                  "{entries} peticiones, {files} transcripciones, {ms:.0f} ms"),
    "space_closed": ("  space {id} closed", "  space {id} fermé", "  space {id} cerrado"),
    "space_kept": ("  space {id} kept: it has panes the plugin does not recognise (close it by hand if needed)",
                   "  space {id} conservé : il contient des panes que le plugin ne reconnaît pas "
                   "(à fermer à la main si besoin)",
                   "  space {id} conservado: contiene panes que el plugin no reconoce "
                   "(ciérrelo a mano si hace falta)"),

    # Alertes
    "alert_title": ("Claude: {label} at {pct}%", "Claude : {label} à {pct} %", "Claude: {label} al {pct} %"),
    "alert_body": ("Alert threshold of {threshold}% reached", "Seuil d'alerte de {threshold} % atteint",
                   "Umbral de alerta del {threshold} % alcanzado"),
    "alert_invalid": ("invalid alert setting ignored: {value}", "réglage d'alerte invalide ignoré : {value}",
                      "ajuste de alerta no válido, se ignora: {value}"),
    "alert_test_title": ("Claude: test alert", "Claude : alerte d'essai", "Claude: alerta de prueba"),
    "alert_test_body": ("Plan limit alerts will look like this.", "Les alertes de limites ressembleront à ceci.",
                        "Así se verán las alertas de límites."),
    "alert_shown": ("Notification shown.", "Notification affichée.", "Notificación mostrada."),
    "alert_not_shown": ("Notification not shown (reason: {reason}).", "Notification non affichée (raison : {reason}).",
                        "Notificación no mostrada (motivo: {reason})."),
    "alert_enable_hint": ('Enable them in Herdr\'s config.toml:\n  [ui.toast]\n  delivery = "herdr"  # or "terminal", "system"',
                          'Activez-les dans le config.toml de Herdr :\n  [ui.toast]\n  delivery = "herdr"  # ou "terminal", "system"',
                          'Actívelas en el config.toml de Herdr:\n  [ui.toast]\n  delivery = "herdr"  # o "terminal", "system"'),

    # Prévision
    "forecast_hit": ("limit reached around {when}", "limite atteinte vers {when}", "límite alcanzado hacia {when}"),
    "forecast_at_reset": ("~{pct}% at reset", "~{pct} % au reset", "~{pct} % al reinicio"),

    # setup_helper.py
    "backup": ("  backup: {path}", "  sauvegarde : {path}", "  copia de seguridad: {path}"),
    "need_tomllib": ("Python 3.11+ is required to edit config.toml (tomllib module).",
                     "Python 3.11+ requis pour modifier config.toml (module tomllib).",
                     "Se necesita Python 3.11+ para modificar config.toml (módulo tomllib)."),
    "rows_present": ("sidebar: $cu_* rows already there, nothing to do",
                     "barre latérale : lignes $cu_* déjà présentes, rien à faire",
                     "barra lateral: las líneas $cu_* ya están, nada que hacer"),
    "rows_custom": ("sidebar: you already customised [ui.sidebar.spaces] rows.\n  Add these three lines by hand:",
                    "barre latérale : vous avez déjà personnalisé [ui.sidebar.spaces] rows.\n"
                    "  Ajoutez-y ces trois lignes à la main :",
                    "barra lateral: ya ha personalizado [ui.sidebar.spaces] rows.\n"
                    "  Añada estas tres líneas a mano:"),
    "rows_added_existing": ("sidebar: rows added to your [ui.sidebar.spaces]",
                            "barre latérale : lignes ajoutées dans votre [ui.sidebar.spaces]",
                            "barra lateral: líneas añadidas a su [ui.sidebar.spaces]"),
    "rows_inline": ("sidebar: [ui.sidebar.spaces] is written in a form the installer does not edit "
                    "(dotted keys / inline table).\n  Add by hand:",
                    "barre latérale : [ui.sidebar.spaces] est défini sous une forme que l'installateur "
                    "ne modifie pas (clés pointées / table en ligne).\n  Ajoutez à la main :",
                    "barra lateral: [ui.sidebar.spaces] está definido de una forma que el instalador "
                    "no modifica (claves con puntos / tabla en línea).\n  Añada a mano:"),
    "rows_added": ("sidebar: [ui.sidebar.spaces] added", "barre latérale : [ui.sidebar.spaces] ajouté",
                   "barra lateral: [ui.sidebar.spaces] añadido"),
    "key_present": ("shortcut: already there, nothing to do", "raccourci : déjà présent, rien à faire",
                    "atajo: ya está, nada que hacer"),
    "key_taken": ("shortcut: '{key}' is already used; run again with --key <other> or --no-key.",
                  "raccourci : « {key} » est déjà utilisé ; relancez avec --key <autre> ou --no-key.",
                  "atajo: «{key}» ya está en uso; vuelva a ejecutar con --key <otro> o --no-key."),
    "key_inline": ("shortcut: keys.command is defined inline; add this item by hand: {item}",
                   "raccourci : keys.command est défini en ligne ; ajoutez à la main un élément {item}",
                   "atajo: keys.command está definido en línea; añada a mano el elemento {item}"),
    "key_added": ("shortcut: {key} → dashboard", "raccourci : {key} → tableau de bord",
                  "atajo: {key} → panel"),
    "config_unchanged_error": ("  config.toml not modified: {error}", "  config.toml non modifié : {error}",
                               "  config.toml no modificado: {error}"),
    "entries_present": ("claude-usage entries already in place, nothing to do",
                        "entrées claude-usage déjà en place, rien à faire",
                        "las entradas de claude-usage ya están, nada que hacer"),
    "warning": ("  WARNING {message}", "  ATTENTION {message}", "  ATENCIÓN {message}"),
    "updated_file": ("  {path} updated", "  {path} mis à jour", "  {path} actualizado"),
    "unchanged_file": ("  {path} unchanged", "  {path} inchangé", "  {path} sin cambios"),
    "missing_file": ("  {path} missing, nothing to do", "  {path} absent, rien à faire",
                     "  {path} no existe, nada que hacer"),
    "blocks_removed": ("  claude-usage blocks removed from {path}", "  blocs claude-usage retirés de {path}",
                       "  bloques de claude-usage retirados de {path}"),
    "no_blocks": ("  no claude-usage marked block in config.toml",
                  "  aucun bloc balisé claude-usage dans config.toml",
                  "  no hay ningún bloque marcado de claude-usage en config.toml"),
    "leftovers": ("  WARNING: references added by hand are still there (remove them if needed): {names}",
                  "  ATTENTION : références ajoutées à la main encore présentes (à retirer si besoin) : {names}",
                  "  ATENCIÓN: quedan referencias añadidas a mano (retírelas si hace falta): {names}"),
    "settings_not_object": ("settings.json is not a JSON object", "settings.json n'est pas un objet JSON",
                            "settings.json no es un objeto JSON"),
    "tap_present": ("statusLine: tap already set up, nothing to do", "statusLine : tap déjà configuré, rien à faire",
                    "statusLine: el tap ya está configurado, nada que hacer"),
    "tap_added": ("statusLine: tap added", "statusLine : tap ajouté", "statusLine: tap añadido"),
    "tap_chained": ("statusLine: tap added in front of your existing status line (--chain)",
                    "statusLine : tap ajouté devant votre status line existante (--chain)",
                    "statusLine: tap añadido delante de su status line actual (--chain)"),
    "statusline_unsupported": ("existing statusLine of an unsupported type; set up the tap by hand",
                               "statusLine existant d'un type non géré ; configurez le tap à la main",
                               "statusLine existente de un tipo no admitido; configure el tap a mano"),
    "tap_absent": ("statusLine: no claude-usage tap, nothing to do",
                   "statusLine : pas de tap claude-usage, rien à faire",
                   "statusLine: no hay tap de claude-usage, nada que hacer"),
    "tap_restored": ("statusLine: original status line restored", "statusLine : status line d'origine restaurée",
                     "statusLine: status line original restaurada"),
    "tap_removed": ("statusLine: tap removed", "statusLine : tap retiré", "statusLine: tap retirado"),
    "settings_unchanged_error": ("  settings.json not modified: {error}", "  settings.json non modifié : {error}",
                                 "  settings.json no modificado: {error}"),

    # install.sh / uninstall.sh
    "install_help": (
        "Installs (or updates) the claude-usage Herdr plugin. Safe to run again.\n\n"
        "  ./install.sh                       links this folder (herdr plugin link)\n"
        "  ./install.sh --github [OWNER/REPO] install managed by Herdr (herdr plugin install)\n\n"
        "Options:\n"
        "  --key KEY          dashboard shortcut (default: prefix+u)\n"
        "  --no-key           add no shortcut\n"
        "  --statusline       set up the Claude Code status line tap without asking\n"
        "  --no-statusline    do not offer the status line tap\n"
        "  -h, --help         this help",
        "Installe (ou met à jour) le plugin Herdr claude-usage. Relançable sans risque.\n\n"
        "  ./install.sh                       lie ce dossier (herdr plugin link)\n"
        "  ./install.sh --github [OWNER/REPO] installation gérée par Herdr (herdr plugin install)\n\n"
        "Options :\n"
        "  --key KEY          raccourci du tableau de bord (défaut : prefix+u)\n"
        "  --no-key           ne pas ajouter de raccourci\n"
        "  --statusline       configurer le tap de status line Claude Code sans poser la question\n"
        "  --no-statusline    ne pas proposer le tap de status line\n"
        "  -h, --help         cette aide",
        "Instala (o actualiza) el plugin de Herdr claude-usage. Se puede volver a ejecutar sin riesgo.\n\n"
        "  ./install.sh                       enlaza esta carpeta (herdr plugin link)\n"
        "  ./install.sh --github [OWNER/REPO] instalación gestionada por Herdr (herdr plugin install)\n\n"
        "Opciones:\n"
        "  --key KEY          atajo del panel (por defecto: prefix+u)\n"
        "  --no-key           no añadir ningún atajo\n"
        "  --statusline       configurar el tap de status line de Claude Code sin preguntar\n"
        "  --no-statusline    no proponer el tap de status line\n"
        "  -h, --help         esta ayuda"),
    "uninstall_help": (
        "Uninstalls the claude-usage Herdr plugin. Safe to run again.\n\n"
        "Options:\n"
        "  --statusline       also remove the Claude Code status line tap without asking\n"
        "  --keep-statusline  leave the status line alone\n"
        "  --purge            also delete the cache (~/.cache/herdr-claude-usage) and the tap copy\n"
        "  -h, --help         this help",
        "Désinstalle le plugin Herdr claude-usage. Relançable sans risque.\n\n"
        "Options :\n"
        "  --statusline       retirer aussi le tap de la status line Claude Code sans poser la question\n"
        "  --keep-statusline  ne pas toucher à la status line\n"
        "  --purge            supprimer aussi le cache (~/.cache/herdr-claude-usage) et la copie du tap\n"
        "  -h, --help         cette aide",
        "Desinstala el plugin de Herdr claude-usage. Se puede volver a ejecutar sin riesgo.\n\n"
        "Opciones:\n"
        "  --statusline       retirar también el tap de la status line de Claude Code sin preguntar\n"
        "  --keep-statusline  no tocar la status line\n"
        "  --purge            borrar también la caché (~/.cache/herdr-claude-usage) y la copia del tap\n"
        "  -h, --help         esta ayuda"),
    "unknown_option": ("Unknown option: {option} (see --help)", "Option inconnue : {option} (voir --help)",
                       "Opción desconocida: {option} (ver --help)"),
    "error": ("Error: {message}", "Erreur : {message}", "Error: {message}"),
    "key_expected": ("--key expects a shortcut", "--key attend un raccourci", "--key espera un atajo"),
    "step_prerequisites": ("Prerequisites", "Prérequis", "Requisitos"),
    "python_missing": ("python3 not found", "python3 introuvable", "python3 no encontrado"),
    "python_too_old": ("Python 3.11 or newer required (found: {found})",
                       "Python 3.11 ou plus récent requis (trouvé : {found})",
                       "Se necesita Python 3.11 o posterior (encontrado: {found})"),
    "herdr_missing": ("herdr not found (https://herdr.dev)", "herdr introuvable (https://herdr.dev)",
                      "herdr no encontrado (https://herdr.dev)"),
    "herdr_too_old": ("herdr {wanted} or newer required (found: {found})",
                      "herdr {wanted} ou plus récent requis (trouvé : {found})",
                      "se necesita herdr {wanted} o posterior (encontrado: {found})"),
    "step_github": ("Install managed by Herdr from GitHub ({repo})",
                    "Installation gérée par Herdr depuis GitHub ({repo})",
                    "Instalación gestionada por Herdr desde GitHub ({repo})"),
    "old_link_removed": ("  old local link removed", "  ancien lien local retiré",
                         "  enlace local antiguo retirado"),
    "step_keep_github": ("Plugin already installed from GitHub: not replaced by this folder",
                         "Plugin déjà installé depuis GitHub : on ne le remplace pas par ce dossier",
                         "Plugin ya instalado desde GitHub: no se sustituye por esta carpeta"),
    "update_hint": ("  (to update: herdr plugin update claude-usage)",
                    "  (mise à jour : herdr plugin update claude-usage)",
                    "  (para actualizar: herdr plugin update claude-usage)"),
    "step_link": ("Linking the plugin ({dir})", "Lien du plugin ({dir})", "Enlace del plugin ({dir})"),
    "linked": ("  claude-usage linked", "  claude-usage lié", "  claude-usage enlazado"),
    "step_config": ("Herdr configuration ({path})", "Configuration Herdr ({path})",
                    "Configuración de Herdr ({path})"),
    "merge_failed": ("config.toml could not be merged (see above)",
                     "config.toml n'a pas pu être fusionné (voir ci-dessus)",
                     "no se pudo combinar config.toml (ver arriba)"),
    "step_reload": ("Reload", "Rechargement", "Recarga"),
    "reloaded": ("  config reloaded", "  config rechargée", "  configuración recargada"),
    "diagnostic": ("  diagnostic:", "  diagnostic :", "  diagnóstico:"),
    "space_ready": ("  '✻ Claude' space ready (top of the sidebar)",
                    "  space « ✻ Claude » prêt (en tête de la barre latérale)",
                    "  space «✻ Claude» listo (arriba en la barra lateral)"),
    "server_stopped": ("  Herdr server stopped: everything applies the next time herdr starts",
                       "  serveur Herdr arrêté : tout sera pris en compte au prochain lancement de herdr",
                       "  servidor de Herdr parado: todo se aplicará la próxima vez que arranque herdr"),
    "step_statusline": ("Claude Code status line (up-to-date 5h / 7d limits)",
                        "Status line Claude Code (limites 5h / 7j à jour)",
                        "Status line de Claude Code (límites 5h / 7d al día)"),
    "already_set": ("  already set up", "  déjà configurée", "  ya configurada"),
    "unreadable": ("  {path} unreadable: skipped", "  {path} illisible : ignoré", "  {path} ilegible: se omite"),
    "ask_chain": ("  Put the tap in front of your current status line (it stays visible)? [y/N]",
                  "  Brancher le tap devant votre status line actuelle (elle reste affichée) ? [o/N]",
                  "  ¿Poner el tap delante de su status line actual (seguirá visible)? [s/N]"),
    "ask_add": ("  Add the tap as Claude Code's status line ({path})? [y/N]",
                "  Ajouter le tap comme status line de Claude Code ({path}) ? [o/N]",
                "  ¿Añadir el tap como status line de Claude Code ({path})? [s/N]"),
    "not_interactive": ("  not interactive: skipped (run again with --statusline to enable it)",
                        "  non interactif : ignoré (relancez avec --statusline pour l'activer)",
                        "  no interactivo: se omite (vuelva a ejecutar con --statusline para activarlo)"),
    "not_set": ("  not set up", "  non configurée", "  no configurada"),
    "done_with_action": ("Installation done, with one manual step left (see WARNING above).",
                         "Installation terminée, avec une action manuelle à faire (voir ATTENTION ci-dessus).",
                         "Instalación terminada, queda un paso manual (ver ATENCIÓN arriba)."),
    "done": ("Installation done.", "Installation terminée.", "Instalación terminada."),
    "hint_key": ("Dashboard: {key}; tokens by repository: click the '✻ Claude' space.",
                 "Tableau de bord : {key} ; tokens par dépôt : cliquez sur le space « ✻ Claude ».",
                 "Panel: {key}; tokens por repositorio: haga clic en el space «✻ Claude»."),
    "hint_no_key": ("Dashboard: herdr plugin action invoke claude-usage.dashboard; tokens by repository: "
                    "'✻ Claude' space.",
                    "Tableau de bord : herdr plugin action invoke claude-usage.dashboard ; tokens par dépôt : "
                    "space « ✻ Claude ».",
                    "Panel: herdr plugin action invoke claude-usage.dashboard; tokens por repositorio: "
                    "space «✻ Claude»."),
    "step_space": ("'✻ Claude' space", "Space « ✻ Claude »", "Space «✻ Claude»"),
    "space_close_failed": ("  could not close the space (close it by hand)",
                           "  impossible de fermer le space (fermez-le à la main)",
                           "  no se pudo cerrar el space (ciérrelo a mano)"),
    "space_server_stopped": ("  Herdr server stopped: close the '✻ Claude' workspace next time if it is still there",
                             "  serveur Herdr arrêté : fermez le workspace « ✻ Claude » au prochain lancement "
                             "s'il reste",
                             "  servidor de Herdr parado: cierre el workspace «✻ Claude» la próxima vez si sigue ahí"),
    "not_installed": ("  not installed", "  non installé", "  no instalado"),
    "uninstalled": ("  uninstalled", "  désinstallé", "  desinstalado"),
    "unlinked": ("  link removed (files kept)", "  lien retiré (fichiers conservés)",
                 "  enlace retirado (archivos conservados)"),
    "step_statusline_short": ("Claude Code status line", "Status line Claude Code", "Status line de Claude Code"),
    "no_tap": ("  no claude-usage tap: nothing to do", "  pas de tap claude-usage : rien à faire",
               "  no hay tap de claude-usage: nada que hacer"),
    "ask_remove": ("  Remove the tap from the status line (the original one is restored)? [y/N]",
                   "  Retirer le tap de la status line (la status line d'origine est restaurée) ? [o/N]",
                   "  ¿Retirar el tap de la status line (se restaura la original)? [s/N]"),
    "kept_hint": ("  not interactive: kept (run again with --statusline to remove it)",
                  "  non interactif : conservée (relancez avec --statusline pour la retirer)",
                  "  no interactivo: se conserva (vuelva a ejecutar con --statusline para retirarla)"),
    "kept": ("  kept", "  conservée", "  conservada"),
    "step_purge": ("Purge", "Purge", "Purga"),
    "cache_removed": ("  cache deleted: {path}", "  cache supprimé : {path}", "  caché borrada: {path}"),
    "tap_copy_kept": ("  tap copy kept (the status line still uses it): {path}",
                      "  copie du tap conservée (la status line l'utilise encore) : {path}",
                      "  copia del tap conservada (la status line todavía la usa): {path}"),
    "removed": ("  deleted: {path}", "  supprimé : {path}", "  borrado: {path}"),
    "uninstall_done": ("Uninstall done.", "Désinstallation terminée.", "Desinstalación terminada."),
}

_current = None


def config_paths() -> list[Path]:
    """Emplacements possibles du config.toml du plugin, par priorité."""
    paths = []
    if os.environ.get("CLAUDE_USAGE_CONFIG"):
        paths.append(Path(os.environ["CLAUDE_USAGE_CONFIG"]).expanduser())
    if os.environ.get("HERDR_PLUGIN_CONFIG_DIR"):
        paths.append(Path(os.environ["HERDR_PLUGIN_CONFIG_DIR"]) / "config.toml")
    # Emplacement créé par `herdr plugin link` (= `herdr plugin config-dir claude-usage`),
    # utilisé quand le script tourne hors plugin (segment, status line, installateur).
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    paths.append(xdg / "herdr" / "plugins" / "config" / "claude-usage" / "config.toml")
    return paths


def normalize(value) -> str | None:
    """« fr_FR.UTF-8 », « es-ES », « EN » -> code géré, sinon None."""
    code = str(value or "").strip().lower().replace("-", "_").split(".")[0].split("_")[0]
    return code if code in LANGUAGES else None


def _configured() -> str:
    if tomllib is None:
        return ""
    for p in config_paths():
        if p.is_file():
            try:
                with open(p, "rb") as fh:
                    return str(tomllib.load(fh).get("language") or "")
            except (OSError, ValueError):  # signalé par load_config
                return ""
    return ""


def system_language() -> str:
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var)
        if value:
            if value.split(".")[0] in ("C", "POSIX"):
                break  # locale neutre : ne dit rien de la langue de l'utilisateur
            return normalize(value) or FALLBACK
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"],
                                 capture_output=True, text=True, timeout=2).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        first = out.strip("() \n").split(",")[0].strip().strip('"')
        return normalize(first) or FALLBACK
    return FALLBACK


def detect(preference: str | None = None) -> str:
    """Langue à utiliser. `preference` remplace la lecture du config.toml."""
    for value in (os.environ.get("CLAUDE_USAGE_LANG"),
                  _configured() if preference is None else preference):
        if not value or str(value).lower() == "auto":
            continue
        code = normalize(value)
        if code:
            return code
        lang = system_language()
        message = MESSAGES["unknown_language"][LANGUAGES.index(lang)]
        print("claude-usage: " + message.format(value=value), file=sys.stderr)
        return lang
    return system_language()


def use(preference: str | None = None) -> str:
    global _current
    _current = detect(preference)
    return _current


def t(key: str, /, **values) -> str:
    text = MESSAGES[key][LANGUAGES.index(_current or use())]
    return text.format(**values) if values else text


if __name__ == "__main__":
    print(t(sys.argv[1], **dict(a.split("=", 1) for a in sys.argv[2:])))
