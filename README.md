# Steam Reclaim

**Free disk space from leftover Steam Proton prefixes and shader caches on Linux.**

<p align="center">
  <img src="data/screenshots/01-landing.png" alt="Landing page with detected Steam libraries" width="720">
</p>
<p align="center">
  <img src="data/screenshots/02-results.png" alt="Results list of reclaimable leftovers" width="720">
</p>

When you uninstall a Steam game, Steam often leaves behind:

- `steamapps/compatdata/<id>` — Proton/Wine prefix (fake Windows drive)
- `steamapps/shadercache/<id>` — compiled GPU shaders

Those folders are named by numbers, grow quietly, and can waste **many gigabytes**. Steam Reclaim finds them, shows real sizes, warns about possible local saves, and deletes only what you confirm.

## Features

- Auto-detects native and Flatpak Steam installs
- Scans all libraries from `libraryfolders.vdf`
- Labels leftovers as reclaimable orphans vs keep (installed / runtime / Non-Steam)
- Shader caches treated as safe; Proton prefixes checked for possible saves
- GUI: review list + confirmed delete (no Dry-run button)
- CLI: dry-run by default until `--yes`
- GTK4 + libadwaita GUI with About dialog and keyboard shortcuts
- Flatpak-ready packaging metadata + app icon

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

## Flatpak (local)

App ID: `io.github.Mathoholic.steam-reclaim`.

```bash
# One-time tooling
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install -y --user flathub org.flatpak.Builder org.gnome.Platform//49 org.gnome.Sdk//49

# Build + install from this repo
flatpak run org.flatpak.Builder --user --install --force-clean --disable-rofiles-fuse \
  .flatpak-build flatpak/io.github.Mathoholic.steam-reclaim.yml

# Run (also searchable in the app grid after install)
flatpak run io.github.Mathoholic.steam-reclaim
```

CLI inside the Flatpak:

```bash
flatpak run --command=steam-reclaim io.github.Mathoholic.steam-reclaim --steam-root ~/.var/app/com.valvesoftware.Steam/.local/share/Steam
```

Flathub: see [`FLATHUB.md`](FLATHUB.md) and the submission manifest under [`flatpak/flathub/`](flatpak/flathub/).

Repo: [github.com/Mathoholic/steam-reclaim](https://github.com/Mathoholic/steam-reclaim)

## License

GPL-3.0-or-later — same family as ProtonPlus / Lutris / Heroic utilities.
