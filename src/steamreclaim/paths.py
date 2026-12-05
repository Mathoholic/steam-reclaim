"""Discover Steam install roots and library folders."""

from __future__ import annotations

import os
from pathlib import Path

from steamreclaim.models import SteamLibrary
from steamreclaim.vdf import parse_file

# Common Steam roots on Linux (native + Flatpak + Snap)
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
    # Ubuntu Software / Snap Steam
    Path.home() / "snap" / "steam" / "common" / ".local" / "share" / "Steam",
    Path.home() / "snap" / "steam" / "common" / ".steam" / "steam",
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
        "4183110",  # Steam Linux Runtime 4.0
    }
)


def _is_steam_root(path: Path) -> bool:
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        resolved = path.expanduser()
    return (resolved / "steamapps").is_dir() or (
        resolved / "config" / "libraryfolders.vdf"
    ).is_file()


def label_for_steam_root(path: Path) -> str:
    text = str(path)
    if "com.valvesoftware.Steam" in text:
        return "Flatpak Steam"
    if "/snap/steam/" in text or text.startswith(str(Path.home() / "snap" / "steam")):
        return "Snap Steam"
    if "/.steam/" in text or text.endswith("/.steam/steam"):
        return "Steam (symlink)"
    return "Steam"


def list_steam_candidates() -> list[SteamLibrary]:
    """Return distinct existing Steam roots suitable for a landing-page list."""
    found: list[SteamLibrary] = []
    seen: set[str] = set()

    def add(path: Path, label: str = "") -> None:
        if not _is_steam_root(path):
            return
        try:
            resolved = str(path.expanduser().resolve())
        except OSError:
            resolved = str(path.expanduser())
        if resolved in seen:
            return
        seen.add(resolved)
        found.append(
            SteamLibrary(
                path=resolved,
                label=label or label_for_steam_root(Path(resolved)),
            )
        )

    env = os.environ.get("STEAM_RECLAIM_ROOT") or os.environ.get("SteamPath")
    if env:
        add(Path(env), label="Steam (configured)")

    for candidate in CANDIDATE_ROOTS:
        if candidate.exists():
            add(candidate)

    return found


def discover_steam_root(explicit: str | Path | None = None) -> Path | None:
    if explicit:
        root = Path(explicit).expanduser()
        try:
            root = root.resolve()
        except OSError:
            pass
        return root if _is_steam_root(root) else None

    candidates = list_steam_candidates()
    if not candidates:
        return None
    return Path(candidates[0].path)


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
