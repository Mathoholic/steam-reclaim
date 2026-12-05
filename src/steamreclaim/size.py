"""Directory size calculation that does not follow dangerous symlinks."""

from __future__ import annotations

import os
from pathlib import Path


def dir_size_bytes(path: Path) -> int:
    """Sum file sizes under path without following directory symlinks.

    Proton prefixes contain dosdevices symlinks (e.g. z: -> /) that must not
    be traversed into the host filesystem.
    """
    total = 0
    root = Path(path)
    if not root.exists():
        return 0

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # Drop symlink directories so walk does not enter them
        real_dirs: list[str] = []
        for name in dirnames:
            full = Path(dirpath) / name
            try:
                if full.is_symlink():
                    # Count the symlink node itself, do not descend
                    try:
                        total += full.lstat().st_size
                    except OSError:
                        pass
                    continue
            except OSError:
                continue
            real_dirs.append(name)
        dirnames[:] = real_dirs

        for name in filenames:
            full = Path(dirpath) / name
            try:
                st = full.lstat()
            except OSError:
                continue
            total += st.st_size
    return total


def format_bytes(num: int) -> str:
    step = 1024.0
    value = float(num)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(value) < step or unit == "TiB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= step
    return f"{num} B"
