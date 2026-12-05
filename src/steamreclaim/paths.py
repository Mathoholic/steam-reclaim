"""Discover Steam install roots and library folders."""

from __future__ import annotations

import os
from pathlib import Path

from steamreclaim.models import SteamLibrary
from steamreclaim.vdf import parse_file

# Common Steam roots on Linux (native + Flatpak)
CANDIDATE_ROOTS = (
    Path.home() / ".local" / "share" / "Steam",
    Path.home() / ".steam" / "steam",
    Path.home() / ".steam" / "root",
    Path.home()
    / ".var"
    / "app"
    / "com.valvesoftware.Steam"
    / ".local"
    / "share"
    / "Steam",
    Path.home()
    / ".var"
    / "app"
    / "com.valvesoftware.Steam"
    / ".steam"
    / "steam",
)

# Built-in / runtime AppIDs that must never be cleaned
PROTECTED_APPIDS = frozenset(
    {
        "0",
        "228980",  # Steamworks Common Redistributables
        "1070560",  # Steam Linux Runtime - Soldier
        "1391110",  # Steam Linux Runtime - Sniper
        "1628350",  # Steam Linux Runtime - Scout?
        "1493710",  # Proton Experimental (tool)
        "2180100",  # Steam Linux Runtime 3.0 (sniper-ish)
    }
)


def discover_steam_root(explicit: str | Path | None = None) -> Path | None:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / "steamapps" / "libraryfolders.vdf").is_file() or (
            root / "config" / "libraryfolders.vdf"
        ).is_file():
            return root
        if (root / "steamapps").is_dir():
            return root
        return None

    env = os.environ.get("STEAM_RECLAIM_ROOT") or os.environ.get("SteamPath")
    if env:
        found = discover_steam_root(env)
        if found:
            return found

    for candidate in CANDIDATE_ROOTS:
        if not candidate.exists():
            continue
        # Prefer resolved real path (handles .steam/steam symlink)
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        if (resolved / "steamapps").is_dir() or (
            resolved / "config" / "libraryfolders.vdf"
        ).is_file():
            return resolved
    return None


def libraryfolders_vdf(steam_root: Path) -> Path | None:
    for rel in (
        Path("steamapps") / "libraryfolders.vdf",
        Path("config") / "libraryfolders.vdf",
    ):
        path = steam_root / rel
        if path.is_file():
            return path
    return None


def load_libraries(steam_root: Path) -> list[SteamLibrary]:
    libraries: list[SteamLibrary] = []
    seen: set[str] = set()

    def add(path: Path, label: str = "") -> None:
        try:
            resolved = str(path.expanduser().resolve())
        except OSError:
            resolved = str(path)
        if resolved in seen:
            return
        if not Path(resolved).is_dir():
            return
        seen.add(resolved)
        libraries.append(SteamLibrary(path=resolved, label=label))

    # Always include the root steamapps parent as a library candidate
    add(steam_root, label="Steam root")

    vdf_path = libraryfolders_vdf(steam_root)
    if vdf_path is None:
        return libraries

    try:
        data = parse_file(str(vdf_path))
    except (OSError, ValueError):
        return libraries

    root = data.get("libraryfolders") or data.get("LibraryFolders") or {}
    if not isinstance(root, dict):
        return libraries

    for key, value in root.items():
        if key in {"contentstatsid", "TimeNextStatsReport"}:
            continue
        if isinstance(value, str):
            # Old format: "1" " /path/to/library "
            add(Path(value), label=f"library {key}")
            continue
        if isinstance(value, dict):
            path_value = value.get("path") or value.get("Path")
            if isinstance(path_value, str) and path_value:
                add(Path(path_value), label=f"library {key}")

    return libraries


def shortcuts_appids(steam_root: Path) -> set[str]:
    """AppIDs for Non-Steam shortcuts (must not be treated as orphans)."""
    appids: set[str] = set()
    userdata = steam_root / "userdata"
    if not userdata.is_dir():
        return appids
    for user_dir in userdata.iterdir():
        shortcuts = user_dir / "config" / "shortcuts.vdf"
        if not shortcuts.is_file():
            continue
        # shortcuts.vdf is binary VDF — use AppID bit heuristic from folder names later.
        # Also try a best-effort text scan for "appid" fields if present.
        try:
            raw = shortcuts.read_bytes()
        except OSError:
            continue
        # Binary VDF often contains little-endian appid dwords; fall back to high-bit rule
        # in the scanner. Here we only recover text-ish ids if any.
        text = raw.decode("utf-8", errors="ignore")
        for token in text.replace("\x00", " ").split():
            if token.isdigit() and len(token) >= 5:
                appids.add(token)
    return appids


def is_non_steam_appid(appid: str) -> bool:
    """Steam generates Non-Steam shortcut IDs with the high bit set."""
    try:
        value = int(appid)
    except ValueError:
        return False
    return value >= 0x80000000


def is_protected_appid(appid: str) -> bool:
    if appid in PROTECTED_APPIDS:
        return True
    # Proton / compatibility tool ranges commonly kept under steamapps/common
    name_hints = appid.lower()
    return name_hints.startswith("proton")
