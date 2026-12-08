# Flathub submission checklist

**Status:** paused. Ship to users via
[GitHub Releases](https://github.com/Mathoholic/steam-reclaim/releases)
(`.flatpak` bundle) until there is longer real-world use / history.

App ID: `io.github.Mathoholic.steam-reclaim`  
Upstream: https://github.com/Mathoholic/steam-reclaim  
Submission manifest (copy this file into the Flathub PR):  
`flatpak/flathub/io.github.Mathoholic.steam-reclaim.yml`

Flathub policy: **you** must open the submission PR yourself. Do not have an AI agent open or reply on that PR.

## 1. Confirm the release tag

```bash
git fetch --tags
git show v0.1.0 --stat
```

Rebuild the Flathub manifest against that tag if the commit hash changes:

```bash
# after tagging, set tag + commit in flatpak/flathub/io.github.Mathoholic.steam-reclaim.yml
```

## 2. Lint locally

```bash
flatpak run --command=flatpak-builder-lint org.flatpak.Builder \
  manifest flatpak/flathub/io.github.Mathoholic.steam-reclaim.yml

flatpak run --command=flatpak-builder-lint org.flatpak.Builder \
  appstream data/io.github.Mathoholic.steam-reclaim.metainfo.xml
```

Optional full build from the git sources (same as Flathub):

```bash
flatpak run org.flatpak.Builder --user --force-clean --disable-rofiles-fuse \
  --install-deps-from=flathub \
  .flatpak-build-flathub flatpak/flathub/io.github.Mathoholic.steam-reclaim.yml
```

## 3. Permission notes (paste into the PR)

| Permission | Why |
|---|---|
| `xdg-data/Steam` / `~/.steam` | Native Steam library roots |
| `~/.var/app/com.valvesoftware.Steam` | Flatpak Steam data (not covered by home) |
| `~/snap/steam` | Snap Steam data |
| Wayland / X11 / IPC / DRI | Standard GUI |

Folder pickers use the portal; broad `--filesystem=home` is intentionally avoided.

## 4. Generative AI disclosure (required)

Disclose in the PR body, for example:

> Parts of the application were developed with AI assistance (Cursor), including portions of the GTK UI, packaging metadata drafts, and tests. I reviewed and take responsibility for the submitted code. The Flathub manifest was reviewed and finalized by me before submission.

## 5. Open the Flathub PR (manual)

```bash
gh repo fork --clone flathub/flathub
cd flathub
git checkout --track origin/new-pr
git checkout -b add-steam-reclaim new-pr
cp /path/to/steam-reclaim/flatpak/flathub/io.github.Mathoholic.steam-reclaim.yml \
  ./io.github.Mathoholic.steam-reclaim.yml
git add io.github.Mathoholic.steam-reclaim.yml
git commit -m "Add io.github.Mathoholic.steam-reclaim"
git push -u origin HEAD
gh pr create --base new-pr --title "Add io.github.Mathoholic.steam-reclaim"
```

Fill the PR template. Attach a short Linux desktop demo video.  
When reviewers are ready: comment `bot, build`.

Docs: https://docs.flathub.org/docs/for-app-authors/submission
