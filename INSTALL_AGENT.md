# Installation guidée de claude-usage (instructions pour un agent)

Ce document s'adresse à un agent de code (Claude Code ou autre) à qui une personne a
demandé d'installer le plugin Herdr **claude-usage**. Il affiche la consommation de
tokens Claude Code par dépôt git, ainsi que les limites du plan (5 h, 7 jours).

Dépôt : <https://github.com/antoinebonin/herdr-claude-usage>

## Règles

- **Parle la langue de la personne**, même si ce document est en français.
- **Pose les questions avant d'agir.** Utilise ton outil de questions si tu en as un,
  sinon pose-les dans la conversation et attends la réponse. Ne devine pas à sa place.
- N'installe aucun prérequis (Python, Herdr, git) sans son accord.
- Ne modifie à la main ni `config.toml` de Herdr ni `settings.json` de Claude Code
  quand `install.sh` sait le faire : il sauvegarde et détecte les conflits.
- Ne lis jamais `~/.claude/.credentials.json`. N'affiche pas en entier `settings.json`
  ou `~/.claude.json`, qui peuvent contenir des secrets.
- Rapporte fidèlement les erreurs et les lignes d'avertissement du script
  (`ATTENTION`, `WARNING`, `ATENCIÓN`).

## 1. Vérifier l'environnement (lecture seule)

```sh
uname -s                              # Linux ou Darwin
python3 --version                     # 3.11 ou plus récent
herdr --version                       # 0.9.5 ou plus récent
git --version
ls -d "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects"   # transcripts Claude Code
herdr plugin list --json              # claude-usage déjà installé ?
ls "${XDG_CONFIG_HOME:-$HOME/.config}/herdr/plugins/config/claude-usage/config.toml"
```

- Autre système que Linux ou macOS : arrête-toi et explique pourquoi.
- Prérequis manquant ou trop ancien : dis lequel et demande comment procéder. Si
  `herdr` n'est pas dans le `PATH`, demande son chemin et exporte `HERDR_BIN_PATH`.
- Pas de dossier `projects` : l'installation reste possible, les vues seront vides
  tant que Claude Code n'aura pas été utilisé.
- Plugin déjà installé : propose une **mise à jour**. S'il est lié à un clone local
  (`source.kind` vaut `local`), propose de passer en mode géré par Herdr.

## 2. Poser les questions

Pose-les en une ou deux fois. La première option de chaque ligne est le choix par défaut.

| # | Question | Choix |
|---|----------|-------|
| 1 | Langue de l'interface ? | `auto` (suit le système), `fr`, `en`, `es` |
| 2 | Mode d'installation ? | **Géré par Herdr** (`--github`, mise à jour par `herdr plugin update`) ou **lien** vers le clone local (mise à jour par `git pull`) |
| 3 | Raccourci du tableau de bord ? | `prefix+u`, un autre, ou aucun |
| 4 | Brancher le tap de status line de Claude Code ? | Oui : limites 5 h / 7 j à jour à chaque réponse, modifie `settings.json` (sauvegardé, la status line actuelle reste affichée). Non : limites rafraîchies seulement par `/usage` |
| 5 | Afficher le coût estimé ? | Oui, non. C'est un équivalent au tarif de l'API, pas la facture d'un abonnement |
| 6 | Position du space « ✻ Claude » ? | En tête de la barre latérale (`top`), ou laissé là où la personne le place (`keep`) |
| 7 | À partir de quels pourcentages des limites être alerté ? | `80` et `95`, d'autres seuils (par limite si souhaité), ou aucune alerte |

Avant de lancer quoi que ce soit, récapitule ce qui sera créé ou modifié et demande
confirmation : le clone, le plugin Herdr, `~/.config/herdr/config.toml` (lignes de la
barre latérale et raccourci), le space, la configuration du plugin et, si la réponse 4
est oui, `settings.json`.

## 3. Installer

### Cloner

L'installateur se lance depuis un clone du dépôt. **Ne demande pas où le placer** :

```sh
DIR="${XDG_DATA_HOME:-$HOME/.local/share}/herdr-claude-usage-repo"
[ -d "$DIR/.git" ] || git clone https://github.com/antoinebonin/herdr-claude-usage.git "$DIR"
git -C "$DIR" pull --ff-only
cd "$DIR"
```

Si le plugin est déjà lié à un autre clone (chemin donné par `herdr plugin list --json`),
utilise celui-là. Si `git pull` échoue (modifications locales, par exemple), demande quoi
faire ; n'écrase rien. Ce dossier doit rester en place : il sert à désinstaller.

### Écrire les préférences (avant le script)

Seulement si une réponse diffère du défaut (questions 1, 5, 6, 7). Fichier :
`${XDG_CONFIG_HOME:-$HOME/.config}/herdr/plugins/config/claude-usage/config.toml`
(crée le dossier au besoin).

```toml
language = "es"          # auto, en, fr, es
show_cost = false
space_position = "keep"  # top, keep
alerts = [70, 90]        # [] : aucune alerte
```

N'écris que les clés utiles. Si le fichier existe, modifie seulement ces clés et
conserve le reste. Toutes les options sont décrites dans `config.example.toml`.

### Lancer l'installateur

```sh
./install.sh --github [--key <raccourci> | --no-key] (--statusline | --no-statusline)
```

Retire `--github` seulement si la personne a choisi le mode lien.
Passe toujours `--statusline` ou `--no-statusline` selon la réponse 4 : le script ne
posera alors aucune question.

Si la personne veut des alertes, les notifications Herdr doivent être actives
(elles sont désactivées par défaut, et ce réglage vaut aussi pour les autres
notifications de Herdr). Demande son accord et le mode voulu (`herdr`, `terminal` ou
`system`), sauvegarde `~/.config/herdr/config.toml`, puis ajoute ou modifie seulement
`delivery` dans `[ui.toast]` et lance `herdr server reload-config`. Vérifie avec
`python3 claude_usage.py test-alert`.

## 4. Traiter les avertissements

Le script peut réussir tout en laissant une action manuelle.

- **Raccourci déjà pris** : demande un autre raccourci et relance avec `--key`.
- **Barre latérale déjà personnalisée** : montre les lignes `$cu_*` affichées par le
  script et propose de les ajouter à `[ui.sidebar.spaces] rows`. Avec l'accord de la
  personne, sauvegarde `config.toml`, ajoute ces lignes sans rien retirer, puis lance
  `herdr server reload-config`.
- **Status line d'un type non géré** : laisse `settings.json` tel quel et signale-le.

## 5. Vérifier

```sh
herdr plugin list --json     # claude-usage présent
python3 claude_usage.py repos
```

Si le serveur Herdr tourne et que le plugin était déjà installé, recrée le space pour
prendre en compte la nouvelle version et les préférences :

```sh
python3 claude_usage.py remove-space && python3 claude_usage.py ensure-space
```

Si le serveur est arrêté, le space sera créé au prochain lancement de Herdr.

## 6. Conclure

Résume en quelques lignes, dans la langue de la personne :

- ce qui a été installé ou modifié, avec les chemins des sauvegardes affichés ;
- comment s'en servir : clic sur le space « ✻ Claude », raccourci du tableau de bord ;
- comment mettre à jour : `herdr plugin update claude-usage` (mode géré) ou
  `git pull && ./install.sh` depuis le clone (mode lien) ;
- où se trouve le clone, et comment désinstaller depuis ce dossier : `./uninstall.sh` (`--purge` pour supprimer aussi le cache) ;
- ce qui reste à faire à la main, le cas échéant.
