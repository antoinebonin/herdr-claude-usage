# Changelog

## Non publié

- Installation par un agent : mode géré par Herdr par défaut, et clone placé dans un
  dossier fixe sans poser la question.

## 0.6.0

- Prévision d'atteinte des limites du plan au rythme actuel : tableau de bord, barre
  latérale (session 5 h) et texte des alertes.

## 0.5.0

- Alertes quand une limite du plan franchit un seuil réglable (`alerts`) : notification
  Herdr et repère `⚠` dans la barre latérale. Commande `test-alert`.

## 0.4.1

- Un worktree à chemin relatif (`worktree.useRelativePaths`) est rattaché à son dépôt principal.
- Tests lancés par GitHub Actions sur Linux et macOS.

## 0.4.0

- `INSTALL_AGENT.md` : installation guidée par un agent, qui pose les questions avant d'agir.
- Interface en anglais, français et espagnol, selon la locale du système ou la préférence
  de l'utilisateur (`language` dans la config, `CLAUDE_USAGE_LANG`). Sans langue reconnue,
  l'interface est en anglais.

## 0.3.1

- `install.sh` / `uninstall.sh` conservent les droits et les liens symboliques de
  `settings.json` et `config.toml`.
- Les caractères de contrôle issus des transcripts ne sont plus affichés ni envoyés à Herdr.
- Le plugin ne ferme plus que les panes qu'il a ouverts, y compris à la désinstallation.

## 0.3.0

- `install.sh` / `uninstall.sh` idempotents : prérequis, `herdr plugin link` (ou
  `herdr plugin install` avec `--github`), fusion de `config.toml` par blocs balisés avec
  sauvegarde et détection des conflits, rechargement, tap de status line sur demande.
- Plus aucun chemin propre à une machine : tout est relatif au dossier du plugin ou à `$HOME`.
- Sous-commande `remove-space`, tests unitaires (`python3 -m unittest discover -s tests`).

## 0.2.0

- Space « ✻ Claude » en tête de la barre latérale (startup hook), avec valeurs courtes
  `$cu_limits`, `$cu_today`, `$cu_top`.
- Vue des tokens par dépôt git (aujourd'hui / 7 jours / 30 jours).

## 0.1.0

- Première version : segment de barre d'onglets, tableau de bord en popup, lecture
  incrémentale des transcripts, coût estimé, limites du plan via le tap de status line.
