# Steam Reclaim

**Free disk space from leftover Steam Proton prefixes and shader caches on Linux.**

When you uninstall a Steam game, Steam often leaves behind:

- `steamapps/compatdata/<id>` — Proton/Wine prefix (fake Windows drive)
- `steamapps/shadercache/<id>` — compiled GPU shaders

Those folders are named by numbers, grow quietly, and can waste **many gigabytes**. Steam Reclaim finds them, shows real sizes, warns about possible local saves, and deletes only what you confirm.

## Features

- Auto-detects native and Flatpak Steam installs
- Scans all libraries from `libraryfolders.vdf`
- Labels leftovers as reclaimable orphans vs keep (installed / runtime / Non-Steam)
- Shader caches treated as safe; Proton prefixes checked for possible saves
- **Dry-run by default** (CLI and GUI)
- GTK4 + libadwaita GUI
- Flatpak-ready packaging metadata

## Quick start

```bash
# From this repo — use --system-site-packages so the GUI can import system gi/GTK
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e .

# GUI also needs (Debian/Ubuntu):
# sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1

# List leftovers (auto-detect Steam)
steam-reclaim

# Or point at a Steam root
steam-reclaim --steam-root ~/.local/share/Steam

# Dry-run cleanup plan
steam-reclaim --clean

# Actually delete safe orphans (skips possible-save prefixes unless allowed)
steam-reclaim --clean --yes
steam-reclaim --clean --yes --allow-possible-saves

# GUI — pick a detected Steam library, review leftovers, then Delete selected…
steam-reclaim --gui
# or open a library directly
steam-reclaim --gui --steam-root ~/.local/share/Steam
```

The GUI uses a landing page of detected Steam installs (no path typing required). The results list is the non-destructive preview; **Delete selected…** asks for a specific confirmation. CLI `--clean` without `--yes` remains a dry-run for scripts.

## Safety

| Data | Default |
|------|---------|
| Installed games | Never deleted |
| Steam runtimes / redistributables | Never deleted |
| Non-Steam shortcuts (high-bit AppIDs) | Never deleted |
| Orphan shader caches | Selectable / deletable |
| Orphan Proton prefixes | Selectable; **skipped** if save-like files found unless you opt in |
| CLI `--clean` without `--yes` | Dry-run only |

Always quit Steam before deleting prefixes.

## Development

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Flatpak (preview)

See [`flatpak/io.github.Mathoholic.SteamReclaim.yml`](flatpak/io.github.Mathoholic.SteamReclaim.yml) for a draft manifest. App ID: `io.github.Mathoholic.SteamReclaim`.

Repo: [github.com/Mathoholic/steam-reclaim](https://github.com/Mathoholic/steam-reclaim)

## License

GPL-3.0-or-later — same family as ProtonPlus / Lutris / Heroic utilities.
