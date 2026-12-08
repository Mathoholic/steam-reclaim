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

## Install (recommended)

Download the latest **`.flatpak`** from
[Releases](https://github.com/Mathoholic/steam-reclaim/releases), then:

```bash
# One-time: Flathub remote (for the GNOME runtime)
flatpak remote-add --user --if-not-exists flathub \
  https://dl.flathub.org/repo/flathub.flatpakrepo

# Install the downloaded bundle (adjust the path if needed)
flatpak install --user ./io.github.Mathoholic.steam-reclaim.flatpak

# Run — also searchable as “Steam Reclaim” in your app menu
flatpak run io.github.Mathoholic.steam-reclaim
```

CLI inside the Flatpak:

```bash
flatpak run --command=steam-reclaim io.github.Mathoholic.steam-reclaim
```

**Flathub:** store listing is paused for now. Use GitHub Releases above.

## Features

- Auto-detects native and Flatpak Steam installs
- Scans all libraries from `libraryfolders.vdf`
- Labels leftovers as reclaimable orphans vs keep (installed / runtime / Non-Steam)
- Shader caches treated as safe; Proton prefixes checked for possible saves
- GUI: review list + confirmed delete (no Dry-run button)
- CLI: dry-run by default until `--yes`
- GTK4 + libadwaita GUI with About dialog and keyboard shortcuts
- Flatpak packaging + GitHub Release bundles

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

## From source (developers)

```bash
# Use --system-site-packages so the GUI can import system gi/GTK
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e .

# GUI also needs (Debian/Ubuntu):
# sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1

steam-reclaim                 # list leftovers
steam-reclaim --clean         # dry-run plan
steam-reclaim --clean --yes   # delete safe orphans
steam-reclaim --gui
```

### Local Flatpak build

App ID: `io.github.Mathoholic.steam-reclaim`.

```bash
flatpak remote-add --user --if-not-exists flathub \
  https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install -y --user flathub org.flatpak.Builder \
  org.gnome.Platform//49 org.gnome.Sdk//49

# Install into your user Flatpak remotes from this repo
flatpak run org.flatpak.Builder --user --install --force-clean --disable-rofiles-fuse \
  .flatpak-build flatpak/io.github.Mathoholic.steam-reclaim.yml

# Or produce a Release-style .flatpak bundle
./scripts/build-flatpak-bundle.sh
```

To cut a release locally (then attach the bundle with `gh release create` /
`gh release upload`):

```bash
git tag -a v0.1.x -m "Steam Reclaim v0.1.x"
./scripts/build-flatpak-bundle.sh
gh release create v0.1.x dist/io.github.Mathoholic.steam-reclaim.flatpak \
  dist/io.github.Mathoholic.steam-reclaim-0.1.x.flatpak --latest
```

CI workflow: `.github/workflows/release-flatpak.yml` (re-enable once Actions runners start jobs on this repo).

## Development

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Flathub notes (paused): [`FLATHUB.md`](FLATHUB.md).

Repo: [github.com/Mathoholic/steam-reclaim](https://github.com/Mathoholic/steam-reclaim)

## License

GPL-3.0-or-later — same family as ProtonPlus / Lutris / Heroic utilities.
