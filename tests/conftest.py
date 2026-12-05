from __future__ import annotations

from pathlib import Path

import pytest


FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "fake-steam"


@pytest.fixture
def steam_root(tmp_path: Path) -> Path:
    """Build a temporary Steam tree with installed + orphan leftovers."""
    root = tmp_path / "Steam"
    steamapps = root / "steamapps"
    steamapps.mkdir(parents=True)

    # libraryfolders with absolute path
    vdf = (
        '"libraryfolders"\n{\n\t"0"\n\t{\n'
        f'\t\t"path"\t\t"{root}"\n'
        '\t\t"label"\t\t"Main"\n'
        "\t}\n}\n"
    )
    (steamapps / "libraryfolders.vdf").write_text(vdf, encoding="utf-8")

    (steamapps / "appmanifest_570.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"570"\n\t"name"\t\t"Dota 2"\n}\n',
        encoding="utf-8",
    )
    (steamapps / "appmanifest_228980.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"228980"\n'
        '\t"name"\t\t"Steamworks Common Redistributables"\n}\n',
        encoding="utf-8",
    )

    # Installed game prefix (KEEP)
    dota = steamapps / "compatdata" / "570" / "pfx" / "drive_c" / "users" / "steamuser"
    dota.mkdir(parents=True)
    (dota / "Documents").mkdir()
    (dota / "Documents" / "readme.txt").write_text("installed", encoding="utf-8")

    # Runtime (KEEP)
    runtime = steamapps / "compatdata" / "228980"
    runtime.mkdir(parents=True)
    (runtime / "marker").write_text("runtime", encoding="utf-8")

    # Orphan shader cache (safe reclaim)
    shaders = steamapps / "shadercache" / "999001"
    shaders.mkdir(parents=True)
    (shaders / "cache.bin").write_bytes(b"x" * 4096)

    # Orphan prefix with possible saves
    orphan = (
        steamapps
        / "compatdata"
        / "999002"
        / "pfx"
        / "drive_c"
        / "users"
        / "steamuser"
        / "AppData"
        / "Local"
        / "CoolGame"
    )
    orphan.mkdir(parents=True)
    (orphan / "save1.sav").write_bytes(b"save-data" * 100)

    # Orphan empty-ish prefix (no saves)
    empty = steamapps / "compatdata" / "999003" / "pfx" / "drive_c" / "windows"
    empty.mkdir(parents=True)
    (empty / "notepad.exe").write_bytes(b"fake")

    # Non-Steam shortcut high-bit appid (KEEP)
    non_steam = steamapps / "compatdata" / str(0x80000001)
    non_steam.mkdir(parents=True)
    (non_steam / "keep").write_text("shortcut", encoding="utf-8")

    return root
