from pathlib import Path

from steamreclaim.cleaner import clean_entries
from steamreclaim.models import EntryKind, SaveRisk
from steamreclaim.scanner import scan
from steamreclaim.size import format_bytes


def test_scan_finds_orphans(steam_root: Path):
    result = scan(steam_root)
    assert result.steam_root == str(steam_root.resolve())

    by_id = {(e.appid, e.kind): e for e in result.entries}

    assert ( "570", EntryKind.COMPATDATA) in by_id
    assert not by_id[("570", EntryKind.COMPATDATA)].reclaimable

    assert ("228980", EntryKind.COMPATDATA) in by_id
    assert not by_id[("228980", EntryKind.COMPATDATA)].reclaimable

    shaders = by_id[("999001", EntryKind.SHADERCACHE)]
    assert shaders.reclaimable
    assert shaders.size_bytes >= 4096
    assert shaders.save_risk == SaveRisk.NONE

    risky = by_id[("999002", EntryKind.COMPATDATA)]
    assert risky.reclaimable
    assert risky.save_risk == SaveRisk.POSSIBLE

    safe_prefix = by_id[("999003", EntryKind.COMPATDATA)]
    assert safe_prefix.reclaimable
    assert safe_prefix.save_risk == SaveRisk.NONE

    non_steam = by_id[(str(0x80000001), EntryKind.COMPATDATA)]
    assert not non_steam.reclaimable


def test_clean_dry_run_and_delete(steam_root: Path):
    result = scan(steam_root)
    orphans = result.reclaimable_entries
    assert orphans

    plan = clean_entries(orphans, dry_run=True, allow_possible_saves=False)
    assert plan.dry_run
    assert plan.bytes_freed > 0
    # risky save prefix skipped
    assert any("999002" in s for s in plan.skipped)

    deleted = clean_entries(
        [e for e in orphans if e.appid != "999002"],
        dry_run=False,
        allow_possible_saves=False,
    )
    assert not deleted.dry_run
    assert deleted.deleted
    for path in deleted.deleted:
        assert not Path(path).exists()


def test_format_bytes():
    assert format_bytes(512) == "512 B"
    assert "KiB" in format_bytes(2048)
