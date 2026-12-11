# claude-usage — plugin Herdr

Plugin pour [Herdr](https://herdr.dev) qui affiche votre consommation de tokens
**Claude Code**, ventilée par dépôt git, et l'utilisation des limites de votre plan
Claude (fenêtre de 5 h, semaine).

- Un space **« ✻ Claude »** tout en haut de la barre latérale, pour un coup d'œil ;
- un clic dessus : le détail des tokens **par dépôt** (aujourd'hui / 7 jours / 30 jours) ;
- `prefix+u` : un tableau de bord complet en popup.

Tout est calculé **localement** à partir des fichiers de Claude Code : aucun appel
réseau, aucun identifiant lu, aucune dépendance (Python standard).

## Démarrage rapide

```sh
git clone https://github.com/antoinebonin/herdr-claude-usage.git
cd herdr-claude-usage
./install.sh
```

C'est tout : le space « ✻ Claude » apparaît en tête de la barre latérale. Le script
propose aussi (sans l'imposer) de brancher la status line de Claude Code pour avoir des
pourcentages de limites toujours à jour.

Mise à jour : `git pull && ./install.sh`. Désinstallation : `./uninstall.sh`.

### Prérequis

- Herdr **0.9.5** ou plus récent ;
- Python **3.11** ou plus récent (`python3`) ; le plugin lui-même tourne dès 3.9,
  mais l'installateur et le fichier de configuration du plugin ont besoin de `tomllib` ;
- Claude Code (les transcripts de `~/.claude/projects`) ;
- Linux ou macOS.

## Aperçu

Dans la barre latérale (données d'exemple) :

```
 ✻ Claude
   5h 34% · 7j 12%
   auj. 18.4M · $9.12
   ▸ mon-api 61%
 ◦ mon-api
   main
 ◦ site-vitrine
```

En sélectionnant le space « ✻ Claude » :

```
 ✻ Claude Code — tokens par dépôt   maj 14:32:05
 5h 34% · 7j 12%  │  auj. 18.4M · $9.12  │  reset 5h 17:00

 Aujourd'hui  3 dépôt(s)
 Dépôt               Req.   Entrée   Sortie  Cache écr  Cache lu    Total    Coût*
 mon-api              142      310    61.2k       402k     10.6M    11.1M    $5.48
 site-vitrine          88      176    40.3k       233k      6.0M     6.3M    $3.11
 ~/notes ·             21       44     6.1k      31.0k      980k     1.0M    $0.53
 Total                251      530     108k       666k     17.6M    18.4M    $9.12

 7 jours  5 dépôt(s)
 …
 · = dossier hors dépôt git.  Tri par tokens.  * coût estimé au tarif API public.
```

Le tableau de bord (`prefix+u`) ajoute les barres de limites avec l'heure de reset,
le bloc de 5 h en cours (tokens, coût, rythme $/h), le détail par modèle et un
histogramme par jour. `r` rafraîchit, `q` ou `Échap` ferme.

## Fonctionnement

- **Tokens** : lus dans `~/.claude/projects/**/*.jsonl` (sous-agents compris), champ
  `message.usage` des réponses, dédupliquées par `message.id` + `requestId`. Lecture
  incrémentale (seules les nouvelles lignes sont lues), fichiers de plus de 30 jours
  ignorés. Cache : `~/.cache/herdr-claude-usage/`.
- **Par dépôt** : le répertoire de travail de chaque réponse est ramené à la racine de
  son dépôt git ; un worktree est rattaché à son dépôt principal. Les dossiers hors git
  sont affichés avec leur chemin depuis `~` et marqués `·`.
- **Coût** : *estimation* au tarif public de l'API Anthropic (entrée, sortie, écriture et
  lecture de cache, par modèle). Ce n'est pas le prix d'un abonnement Pro / Max, mais
  un équivalent API, pratique pour comparer.
- **Limites du plan** : la mesure la plus récente entre
  1. le *tap* de status line (`statusline_tap.py`), qui enregistre le champ
     `rate_limits` que Claude Code transmet à sa status line (à jour à chaque réponse) ;
  2. le cache local de Claude Code (`cachedUsageUtilization` dans `~/.claude.json`,
     rafraîchi par `/usage` ; seule cette clé est lue).

  Une mesure dont la fenêtre est déjà réinitialisée est ignorée (valeur inconnue).
- **Space** : un workspace Herdr dédié, gardé en tête par un *startup hook* du plugin.
  Son unique pane affiche la vue par dépôt et publie les valeurs courtes de la barre
  latérale (métadonnées de workspace `$cu_limits`, `$cu_today`, `$cu_top`).

## Ce que fait `install.sh`

1. vérifie les prérequis ;
2. enregistre le plugin auprès de Herdr (`herdr plugin link` sur ce dossier) ;
3. ajoute à `~/.config/herdr/config.toml`, **après sauvegarde**
   (`config.toml.bak-claude-usage-<date>`), deux blocs balisés
   `# >>> claude-usage … # <<< claude-usage <<<` :
   - les lignes `$cu_*` de la barre latérale (`[ui.sidebar.spaces] rows`, en gardant
     les lignes par défaut de Herdr) ;
   - le raccourci `prefix+u` vers le tableau de bord.

   Rien n'est dupliqué si c'est déjà présent. Si vous avez déjà personnalisé ces
   réglages ou si le raccourci est pris, votre config n'est pas modifiée : le script
   affiche ce qu'il faut ajouter à la main ;
4. recharge la config et crée le space ;
5. propose (question o/N, jamais d'office) de brancher le tap dans la `statusLine` de
   `~/.claude/settings.json`, après sauvegarde. Une status line existante est conservée :
   le tap s'insère devant avec `--chain` et lui transmet les mêmes données.

Options : `--key <raccourci>`, `--no-key`, `--statusline`, `--no-statusline`,
`--github [antoinebonin/herdr-claude-usage]`. Le script est relançable sans risque.

### Installation gérée par Herdr

Herdr sait aussi installer un plugin directement depuis GitHub
(`herdr plugin install`), dans un dossier qu'il gère et met à jour lui-même
(`herdr plugin update`). Pour l'utiliser tout en ajoutant les réglages ci-dessus :

```sh
./install.sh --github     # = herdr plugin install antoinebonin/herdr-claude-usage
```

Le tap de status line est alors copié dans `~/.local/share/herdr-claude-usage/`,
car le dossier géré par Herdr change à chaque mise à jour.

## Configuration

Facultative. Copiez `config.example.toml` vers
`$(herdr plugin config-dir claude-usage)/config.toml` et ajustez : nom et position du
space, rafraîchissement, affichage du coût, rétention, surcharges de tarifs. Si vous
renommez le space (`space_label`), renommez aussi le workspace existant.

Segment optionnel en haut à droite de la barre d'onglets (`[ui]` de `config.toml`) :

```toml
tab_bar_right = [
  { type = "command", command = "python3 /chemin/vers/herdr-claude-usage/claude_usage.py segment", interval_seconds = 30, timeout_seconds = 10 },
]
```

## Commandes utiles

```sh
python3 claude_usage.py repos         # vue par dépôt, rendue une fois
python3 claude_usage.py report        # tableau de bord, rendu une fois
python3 claude_usage.py json          # agrégats bruts
python3 claude_usage.py ensure-space  # recrée / répare le space
herdr plugin action list --plugin claude-usage
herdr plugin log list --plugin claude-usage
```

Tests : `python3 -m unittest discover -s tests`

## Désinstallation

```sh
./uninstall.sh            # ferme le space, retire le plugin et les blocs balisés
./uninstall.sh --purge    # + supprime le cache
```

Le script demande avant de retirer le tap de status line (votre status line d'origine
est alors restaurée) ; `--statusline` / `--keep-statusline` pour ne pas être interrogé.
Des sauvegardes sont faites avant chaque modification.

## Confidentialité

Le plugin ne fait aucun appel réseau et ne lit aucun identifiant
(`~/.claude/.credentials.json` n'est jamais ouvert). Dans `~/.claude.json`, seule la
clé `cachedUsageUtilization` est lue. Le tap de status line n'enregistre que le champ
`rate_limits`. Les données restent dans `~/.cache/herdr-claude-usage/`.

## Limites

- Le clic sur le space est la sélection normale de Herdr : il affiche le pane du space
  (Herdr ne permet pas à un plugin d'ouvrir un popup au clic dans la barre latérale).
- Le space est un vrai workspace : il prend le numéro 1 dans la numérotation.
- Les coûts sont des estimations ; les tarifs sont dans `claude_usage.py` et
  surchargeables dans la config.
- Une partie des appels internes de Claude Code n'est pas écrite dans les transcripts :
  les totaux peuvent être légèrement inférieurs à ceux affichés par Claude Code.

## Licence

MIT — voir [LICENSE](LICENSE).
