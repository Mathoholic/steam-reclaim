from pathlib import Path

from steamreclaim.paths import label_for_steam_root, list_steam_candidates


def test_label_for_flatpak_path():
    path = Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam"
    assert label_for_steam_root(path) == "Flatpak Steam"


def test_label_for_snap_path():
    path = Path.home() / "snap/steam/common/.local/share/Steam"
    assert label_for_steam_root(path) == "Snap Steam"


def test_list_steam_candidates_includes_fake(steam_root: Path, monkeypatch):
    monkeypatch.setenv("STEAM_RECLAIM_ROOT", str(steam_root))
    found = list_steam_candidates()
    paths = {c.path for c in found}
    assert str(steam_root.resolve()) in paths
