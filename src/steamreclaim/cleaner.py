"""Delete reclaimable entries with dry-run safety."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from steamreclaim.models import ReclaimEntry, SaveRisk


@dataclass
class CleanResult:
    deleted: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    bytes_freed: int = 0
    dry_run: bool = True


def clean_entries(
    entries: list[ReclaimEntry],
    *,
    dry_run: bool = True,
    allow_possible_saves: bool = False,
) -> CleanResult:
    result = CleanResult(dry_run=dry_run)
    for entry in entries:
        if not entry.reclaimable:
            result.skipped.append(
                f"{entry.path} (not reclaimable: installed/runtime/non-Steam)"
            )
            continue
        if (
            entry.save_risk == SaveRisk.POSSIBLE
            and not allow_possible_saves
        ):
            result.skipped.append(
                f"{entry.path} (possible local saves — pass "
                "--allow-possible-saves or uncheck save warning)"
            )
            continue

        if dry_run:
            result.deleted.append(entry.path)
            result.bytes_freed += entry.size_bytes
            continue

        path = Path(entry.path)
        try:
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
            result.deleted.append(entry.path)
            result.bytes_freed += entry.size_bytes
        except OSError as exc:
            result.errors.append(f"{entry.path}: {exc}")
    return result
