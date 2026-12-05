"""Heuristics for possible local save data inside Proton prefixes."""

from __future__ import annotations

import os
from pathlib import Path

from steamreclaim.models import SaveRisk

# Paths relative to drive_c/users/steamuser that often hold saves
SAVE_ROOTS = (
    "AppData/Local",
    "AppData/LocalLow",
    "AppData/Roaming",
    "Documents",
    "Saved Games",
)

# Names Steam/Wine create that are not game saves
IGNORE_NAMES = frozenset(
    {
        "Microsoft",
        "Temp",
        "Temporary Internet Files",
        "History",
        "cache",
        "Cache",
        "Code Cache",
        "GPUCache",
        "ShaderCache",
        "CrashDumps",
        "Packages",
        "INetCache",
        "INetCookies",
        "Wine",
        "winetricks",
        ".adobe",
        ".macromedia",
    }
)

SAVE_EXTENSIONS = frozenset(
    {
        ".sav",
        ".save",
        ".ess",
        ".skse",
        ".fos",
        ".lsf",
        ".vdf",
        ".db",
        ".dat",
        ".bin",
        ".json",
        ".xml",
        ".profile",
        ".user",
        ".goc",
        ".sl2",
        ".co2",
    }
)


def assess_prefix_saves(compatdata_dir: Path) -> tuple[SaveRisk, list[str]]:
    """Return save risk and human-readable notes for a Proton prefix."""
    steamuser = compatdata_dir / "pfx" / "drive_c" / "users" / "steamuser"
    if not steamuser.is_dir():
        alt = compatdata_dir / "pfx" / "drive_c" / "users"
        if not alt.is_dir():
            return SaveRisk.NONE, []
        candidates = [p for p in alt.iterdir() if p.is_dir()]
        if not candidates:
            return SaveRisk.NONE, []
        steamuser = candidates[0]

    notes: list[str] = []
    hits = 0

    for rel in SAVE_ROOTS:
        root = steamuser / rel
        if not root.is_dir():
            continue
        for child in _interesting_children(root):
            hits += 1
            if len(notes) < 8:
                try:
                    notes.append(str(child.relative_to(steamuser)))
                except ValueError:
                    notes.append(str(child))
            if hits >= 20:
                break
        if hits >= 20:
            break

    if hits == 0:
        return SaveRisk.NONE, []
    return SaveRisk.POSSIBLE, notes


def _interesting_children(root: Path) -> list[Path]:
    found: list[Path] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return found

    for entry in entries:
        name = entry.name
        if name in IGNORE_NAMES or name.startswith("."):
            continue
        try:
            if entry.is_symlink():
                continue
            if entry.is_file():
                if (
                    entry.suffix.lower() in SAVE_EXTENSIONS
                    or entry.stat().st_size > 0
                ):
                    found.append(entry)
            elif entry.is_dir() and _dir_has_files(entry):
                found.append(entry)
        except OSError:
            continue
    return found


def _dir_has_files(path: Path) -> bool:
    for _, dirnames, filenames in os.walk(path, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_NAMES]
        if filenames:
            return True
    return False
