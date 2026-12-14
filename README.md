# claude-usage — Herdr plugin

A plugin for [Herdr](https://herdr.dev) that shows your **Claude Code** token usage,
broken down by git repository, along with how much of your Claude plan limits you have
used (5-hour window, week).

- A **"✻ Claude"** space at the very top of the sidebar, for a quick glance;
- one click on it: token details **by repository** (today / 7 days / 30 days);
- `prefix+u`: a full dashboard in a popup.

Everything is computed **locally** from Claude Code's files: no network calls, no
credentials read, no dependencies (Python standard library only).

The interface is available in English, French and Spanish (see [Language](#language)).

## Quick start

**With an agent**: give it this instruction, and it will ask you the relevant questions
before installing ([INSTALL_AGENT.md](INSTALL_AGENT.md), written in French; the agent
answers in your language).

```text
Install this plugin by following https://raw.githubusercontent.com/antoinebonin/herdr-claude-usage/main/INSTALL_AGENT.md
```

**By hand**:

```sh
git clone https://github.com/antoinebonin/herdr-claude-usage.git
cd herdr-claude-usage
./install.sh
```

That's it: the "✻ Claude" space appears at the top of the sidebar. The script also
offers (without forcing it) to hook into Claude Code's status line, so that the limit
percentages are always up to date.

Update: `git pull && ./install.sh`. Uninstall: `./uninstall.sh`.

### Requirements

- Herdr **0.9.5** or newer;
- Python **3.11** or newer (`python3`); the plugin itself runs from 3.9, but the
  installer and the plugin's configuration file need `tomllib`;
- Claude Code (the transcripts in `~/.claude/projects`);
- Linux or macOS.

## Preview

In the sidebar (sample data):

```
 ✻ Claude
   5h 34% · 7d 12%
   today 18.4M · $9.12
   ▸ my-api 61%
 ◦ my-api
   main
 ◦ showcase-site
```

When you select the "✻ Claude" space:

```
 ✻ Claude Code — tokens by repository   upd 14:32:05
 5h 34% · 7d 12%  │  today 18.4M · $9.12  │  5h reset 17:00

 Today  3 repo(s)
 Repository          Req.    Input   Output  Cache wr  Cache rd    Total    Cost*
 my-api               142      310    61.2k      402k     10.6M    11.1M    $5.48
 showcase-site         88      176    40.3k      233k      6.0M     6.3M    $3.11
 ~/notes ·             21       44     6.1k     31.0k      980k     1.0M    $0.53
 Total                251      530     108k      666k     17.6M    18.4M    $9.12

 7 days  5 repo(s)
 …
 · = folder outside git.  Sorted by tokens.  * cost estimated at public API prices.
```

The dashboard (`prefix+u`) adds the limit bars with their reset time, the current 5-hour
block (tokens, cost, $/h rate), a breakdown by model and a per-day histogram. `r`
refreshes, `q` or `Esc` closes.

## Alerts

When a plan limit (5-hour session, week) crosses a threshold, the plugin sends a Herdr
notification and adds `⚠` next to the percentage in the sidebar. Set your own thresholds
in the [configuration](#configuration):

```toml
alerts = [80, 95]     # for every limit (default); [] turns alerts off
alert_sound = true
```

or one limit at a time (a table goes at the end of the file, after the plain keys):

```toml
[alerts]
five_hour = [90]
seven_day = [70, 90]
seven_day_opus = []   # no alert for this one
```

Herdr notifications are **off by default**. Turn them on in Herdr's `config.toml`, then
check with `python3 claude_usage.py test-alert`:

```toml
[ui.toast]
delivery = "herdr"    # or "terminal", "system"
```

Each threshold is reported once per limit window. Alerts are sent by the "✻ Claude"
space, so it has to be open, and they rely on the limit readings described in
[How it works](#how-it-works): with the status line tap they are up to date.

## Forecast

Under each limit, the dashboard says where the current pace leads: either
`limit reached around 16:40`, when that happens before the reset, or `~62% at reset`.
When the 5-hour session is on track to run out, the sidebar shows the time too
(`5h 72% →16:40`), and alerts mention it.

- **5-hour session**: pace of the last hour, from readings saved while the space or the
  dashboard is open; with less than 15 minutes of history, the average since the window
  started.
- **Weekly limits**: average since the window started (nights and breaks included),
  shown after the first day.

It is an extrapolation, not a promise. Nothing is shown when the reading is older than
`stale_limits_minutes`, so the status line tap helps a lot here.

## Language

The interface (space, sidebar, dashboard, status line, installer) is available in
English, French and Spanish. The language is chosen in this order:

1. the `CLAUDE_USAGE_LANG` environment variable (`en`, `fr`, `es`);
2. the `language` key of the [configuration](#configuration) (`auto` by default);
3. the system locale (`LC_ALL`, `LC_MESSAGES`, `LANG`); on macOS, when no locale is set,
   the language from System Settings;
4. English.

After changing it, apply it to the space with
`python3 claude_usage.py remove-space && python3 claude_usage.py ensure-space`.
The action and pane titles declared in `herdr-plugin.toml` remain in French.

Translations live in `i18n.py`, one entry per message: `(English, French, Spanish)`.

## How it works

- **Tokens**: read from `~/.claude/projects/**/*.jsonl` (sub-agents included), from the
  `message.usage` field of responses, deduplicated by `message.id` + `requestId`. Reads
  are incremental (only new lines), and files older than 30 days are ignored. Cache:
  `~/.cache/herdr-claude-usage/`.
- **By repository**: each response's working directory is resolved to the root of its
  git repository; a worktree is counted with its main repository. Folders outside git
  are shown with their path from `~` and marked `·`.
- **Cost**: an *estimate* at Anthropic's public API prices (input, output, cache writes
  and reads, per model). It is not the price of a Pro / Max subscription, but an API
  equivalent, handy for comparisons.
- **Plan limits**: the most recent reading of
  1. the status line *tap* (`statusline_tap.py`), which saves the `rate_limits` field
     that Claude Code passes to its status line (updated on every response);
  2. Claude Code's local cache (`cachedUsageUtilization` in `~/.claude.json`, refreshed
     by `/usage`; only this key is read).

  A reading whose window has already reset is ignored (value unknown).
- **Space**: a dedicated Herdr workspace, kept at the top by a plugin *startup hook*.
  Its single pane shows the per-repository view and publishes the short sidebar values
  (workspace metadata `$cu_limits`, `$cu_today`, `$cu_top`).

## What `install.sh` does

1. checks the requirements;
2. registers the plugin with Herdr (`herdr plugin link` on this folder);
3. adds two marked blocks (`# >>> claude-usage … # <<< claude-usage <<<`) to
   `~/.config/herdr/config.toml`, **after backing it up**
   (`config.toml.bak-claude-usage-<date>`):
   - the `$cu_*` sidebar rows (`[ui.sidebar.spaces] rows`, keeping Herdr's default
     rows);
   - the `prefix+u` shortcut to the dashboard.

   Nothing is duplicated if it is already there. If you have already customised these
   settings, or the shortcut is taken, your config is left untouched: the script shows
   what to add by hand;
4. reloads the config and creates the space;
5. offers (a y/N question, never by default) to hook the tap into the `statusLine` of
   `~/.claude/settings.json`, after backing it up. An existing status line is kept: the
   tap goes in front of it with `--chain` and passes it the same data.

Options: `--key <shortcut>`, `--no-key`, `--statusline`, `--no-statusline`,
`--github [antoinebonin/herdr-claude-usage]`. The script is safe to run again.

### Herdr-managed installation

Herdr can also install a plugin straight from GitHub (`herdr plugin install`), in a
folder it manages and updates itself (`herdr plugin update`). To use that while still
adding the settings above:

```sh
./install.sh --github     # = herdr plugin install antoinebonin/herdr-claude-usage
```

The status line tap is then copied to `~/.local/share/herdr-claude-usage/`, because the
Herdr-managed folder changes with every update.

## Configuration

Optional. Copy `config.example.toml` to
`$(herdr plugin config-dir claude-usage)/config.toml` and adjust: language, space name
and position, refresh interval, cost display, retention, price overrides. If you rename
the space (`space_label`), rename the existing workspace too.

Optional segment at the top right of the tab bar (`[ui]` in `config.toml`):

```toml
tab_bar_right = [
  { type = "command", command = "python3 /path/to/herdr-claude-usage/claude_usage.py segment", interval_seconds = 30, timeout_seconds = 10 },
]
```

## Useful commands

```sh
python3 claude_usage.py repos         # per-repository view, rendered once
python3 claude_usage.py report        # dashboard, rendered once
python3 claude_usage.py json          # raw aggregates
python3 claude_usage.py ensure-space  # recreate / repair the space
python3 claude_usage.py test-alert    # try a notification
herdr plugin action list --plugin claude-usage
herdr plugin log list --plugin claude-usage
```

Tests: `python3 -m unittest discover -s tests`

## Uninstalling

```sh
./uninstall.sh            # closes the space, removes the plugin and the marked blocks
./uninstall.sh --purge    # + deletes the cache
```

The script asks before removing the status line tap (your original status line is then
restored); use `--statusline` / `--keep-statusline` to skip the question. Backups are
made before every change.

## Privacy

The plugin makes no network calls and reads no credentials
(`~/.claude/.credentials.json` is never opened). In `~/.claude.json`, only the
`cachedUsageUtilization` key is read. The status line tap saves only the `rate_limits`
field. The data stays in `~/.cache/herdr-claude-usage/`.

## Limitations

- Clicking the space is Herdr's normal selection: it shows the space's pane (Herdr does
  not let a plugin open a popup on a sidebar click).
- The space is a real workspace: it takes number 1 in the numbering.
- Costs are estimates; prices are in `claude_usage.py` and can be overridden in the
  config.
- Some of Claude Code's internal calls are not written to the transcripts: totals may be
  slightly lower than those shown by Claude Code.

## License

MIT — see [LICENSE](LICENSE).
