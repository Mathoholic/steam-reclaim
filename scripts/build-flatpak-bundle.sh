#!/usr/bin/env bash
# Build a single-file Flatpak bundle for GitHub Releases.
#
# Usage (from anywhere):
#   ./scripts/build-flatpak-bundle.sh
#
# Env:
#   OUT_DIR   — output directory (default: <repo>/dist)
#   BUILD_DIR — flatpak-builder state (default: <repo>/.flatpak-bundle-build)
#   REPO_DIR  — ostree repo used for bundling (default: <repo>/.flatpak-bundle-repo)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ID="io.github.Mathoholic.steam-reclaim"
MANIFEST="$ROOT/flatpak/${APP_ID}.yml"
OUT_DIR="${OUT_DIR:-$ROOT/dist}"
BUILD_DIR="${BUILD_DIR:-$ROOT/.flatpak-bundle-build}"
REPO_DIR="${REPO_DIR:-$ROOT/.flatpak-bundle-repo}"

if [[ ! -f "$MANIFEST" ]]; then
  echo "error: missing manifest: $MANIFEST" >&2
  exit 1
fi

if ! command -v flatpak >/dev/null 2>&1; then
  echo "error: flatpak is required" >&2
  exit 1
fi

# Prefer an exact tag when cutting a release; otherwise describe HEAD.
if git -C "$ROOT" describe --tags --exact-match >/dev/null 2>&1; then
  VERSION="$(git -C "$ROOT" describe --tags --exact-match)"
else
  VERSION="$(git -C "$ROOT" describe --tags --always --dirty)"
  echo "warning: not on an exact tag (version=$VERSION); release builds should be tagged" >&2
fi

# Strip leading v for AppStream-style names in filenames when present
SAFE_VERSION="${VERSION#v}"

mkdir -p "$OUT_DIR"

# Cursor/agent shells may point CCACHE_DIR at a missing sandbox path; that
# breaks bubblewrap. Drop cache env if the directory is not usable.
if [[ -n "${CCACHE_DIR:-}" && ! -d "${CCACHE_DIR}" ]]; then
  unset CCACHE_DIR
fi

flatpak remote-add --user --if-not-exists flathub \
  https://dl.flathub.org/repo/flathub.flatpakrepo

echo "==> Building $APP_ID ($VERSION)"
# Use org.flatpak.Builder when available (matches README); fall back to host flatpak-builder.
BUILDER=(--user --force-clean --disable-rofiles-fuse --install-deps-from=flathub --repo="$REPO_DIR" "$BUILD_DIR" "$MANIFEST")
if flatpak info --user org.flatpak.Builder >/dev/null 2>&1 \
  || flatpak info org.flatpak.Builder >/dev/null 2>&1; then
  env -u CCACHE_DIR flatpak run org.flatpak.Builder "${BUILDER[@]}"
elif command -v flatpak-builder >/dev/null 2>&1; then
  env -u CCACHE_DIR flatpak-builder "${BUILDER[@]}"
else
  echo "error: install org.flatpak.Builder or flatpak-builder" >&2
  exit 1
fi

VERSIONED_BUNDLE="$OUT_DIR/${APP_ID}-${SAFE_VERSION}.flatpak"
STABLE_BUNDLE="$OUT_DIR/${APP_ID}.flatpak"

echo "==> Exporting bundle"
flatpak build-bundle "$REPO_DIR" "$VERSIONED_BUNDLE" "$APP_ID"
cp -f "$VERSIONED_BUNDLE" "$STABLE_BUNDLE"

echo "Wrote:"
echo "  $VERSIONED_BUNDLE"
echo "  $STABLE_BUNDLE"
ls -lh "$VERSIONED_BUNDLE" "$STABLE_BUNDLE"
