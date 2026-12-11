# Changelog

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
