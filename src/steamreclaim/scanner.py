"""Scan Steam libraries for reclaimable compatdata and shadercache folders."""

from __future__ import annotations

from pathlib import Path

from steamreclaim.models import (
    EntryKind,
    ReclaimEntry,
    SaveRisk,
    ScanResult,
    SteamLibrary,
)
from steamreclaim.paths import (
    discover_steam_root,
    is_non_steam_appid,
    is_protected_appid,
    load_libraries,
    shortcuts_appids,
)
from steamreclaim.names import fetch_store_names
from steamreclaim.saves import assess_prefix_saves
from steamreclaim.size import dir_size_bytes
from steamreclaim.vdf import parse_file


def scan(
    steam_root: str | Path | None = None,
    *,
    compute_sizes: bool = True,
    check_saves: bool = True,
    resolve_names: bool = True,
) -> ScanResult:
    root = discover_steam_root(steam_root)
    errors: list[str] = []
    if root is None:
        if steam_root:
            tried = str(Path(steam_root).expanduser())
            msg = (
                f"No Steam library at “{tried}”. "
                "Choose the folder that contains a steamapps/ directory "
                "(for example ~/.local/share/Steam)."
            )
        else:
            msg = (
                "Steam installation not found. Browse to your Steam root "
                "(the folder that contains steamapps/), or set "
                "STEAM_RECLAIM_ROOT."
            )
        return ScanResult(
            steam_root=None,
            libraries=[],
            entries=[],
            errors=[msg],
        )

    libraries = load_libraries(root)
    if not libraries:
        errors.append(f"No Steam libraries discovered under {root}")

    installed = _installed_appids(libraries, errors)
    names = _game_names(libraries, errors)
    non_steam = shortcuts_appids(root)
    # Also treat high-bit appids as non-Steam even if shortcuts parse failed
    entries: list[ReclaimEntry] = []

    for library in libraries:
        lib_path = Path(library.path)
        steamapps = _steamapps_dir(lib_path)
        if steamapps is None:
            continue
        for kind, folder_name in (
            (EntryKind.COMPATDATA, "compatdata"),
            (EntryKind.SHADERCACHE, "shadercache"),
        ):
            folder = steamapps / folder_name
            if not folder.is_dir():
                continue
            try:
                children = list(folder.iterdir())
            except OSError as exc:
                errors.append(f"Cannot read {folder}: {exc}")
                continue
            for child in children:
                if not child.is_dir() or child.is_symlink():
                    continue
                appid = child.name
                if not appid.isdigit():
                    continue

                installed_flag = appid in installed
                runtime = is_protected_appid(appid)
                non_steam_flag = appid in non_steam or is_non_steam_appid(appid)
                orphan = (
                    not installed_flag and not runtime and not non_steam_flag
                )

                entry = ReclaimEntry(
                    appid=appid,
                    kind=kind,
                    path=str(child),
                    game_name=names.get(appid, ""),
                    installed=installed_flag,
                    is_runtime=runtime,
                    is_non_steam=non_steam_flag,
                    orphan=orphan,
                    save_risk=SaveRisk.NONE,
                )

                if compute_sizes:
                    entry.size_bytes = dir_size_bytes(child)

                if (
                    check_saves
                    and kind == EntryKind.COMPATDATA
                    and orphan
                ):
                    risk, notes = assess_prefix_saves(child)
                    entry.save_risk = risk
                    entry.save_notes = notes
                elif kind == EntryKind.SHADERCACHE:
                    entry.save_risk = SaveRisk.NONE

                entries.append(entry)

    if resolve_names:
        missing = [
            e.appid
            for e in entries
            if e.reclaimable and not e.game_name and e.appid.isdigit()
        ]
        unique_missing: list[str] = []
        seen: set[str] = set()
        for appid in missing:
            if appid not in seen:
                seen.add(appid)
                unique_missing.append(appid)
        if unique_missing:
            fetched = fetch_store_names(unique_missing)
            if fetched:
                for entry in entries:
                    if not entry.game_name and entry.appid in fetched:
                        entry.game_name = fetched[entry.appid]

    entries.sort(
        key=lambda e: (not e.reclaimable, -e.size_bytes, e.display_name.lower())
    )
    return ScanResult(
        steam_root=str(root),
        libraries=libraries,
        entries=entries,
        errors=errors,
    )


def _steamapps_dir(library_path: Path) -> Path | None:
    direct = library_path / "steamapps"
    if direct.is_dir():
        return direct
    # library path might already be steamapps
    if library_path.name == "steamapps" and library_path.is_dir():
        return library_path
    return None


def _installed_appids(
    libraries: list[SteamLibrary], errors: list[str]
) -> set[str]:
    installed: set[str] = set()
    for library in libraries:
        steamapps = _steamapps_dir(Path(library.path))
        if steamapps is None:
            continue
        try:
            manifests = list(steamapps.glob("appmanifest_*.acf"))
        except OSError as exc:
            errors.append(f"Cannot list manifests in {steamapps}: {exc}")
            continue
        for manifest in manifests:
            stem = manifest.stem  # appmanifest_123
            if stem.startswith("appmanifest_"):
                appid = stem.removeprefix("appmanifest_")
                if appid.isdigit():
                    installed.add(appid)
            # Also parse inside for safety
            try:
                data = parse_file(str(manifest))
            except (OSError, ValueError):
                continue
            state = data.get("AppState") or {}
            if isinstance(state, dict):
                mid = str(state.get("appid") or state.get("AppID") or "")
                if mid.isdigit():
                    installed.add(mid)
    return installed


def _game_names(
    libraries: list[SteamLibrary], errors: list[str]
) -> dict[str, str]:
    names: dict[str, str] = {}
    for library in libraries:
        steamapps = _steamapps_dir(Path(library.path))
        if steamapps is None:
            continue
        try:
            manifests = list(steamapps.glob("appmanifest_*.acf"))
        except OSError as exc:
            errors.append(f"Cannot read names from {steamapps}: {exc}")
            continue
        for manifest in manifests:
            try:
                data = parse_file(str(manifest))
            except (OSError, ValueError):
                continue
            state = data.get("AppState") or {}
            if not isinstance(state, dict):
                continue
            appid = str(state.get("appid") or state.get("AppID") or "")
            name = str(state.get("name") or state.get("Name") or "")
            if appid.isdigit() and name:
                names[appid] = name

    # Also pull leftover names from steamapps/common is impossible without manifests;
    # orphans often have no manifest — leave as Unknown unless we find userdata
    return names
