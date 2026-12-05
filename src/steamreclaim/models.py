from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class EntryKind(str, Enum):
    COMPATDATA = "compatdata"
    SHADERCACHE = "shadercache"


class SaveRisk(str, Enum):
    NONE = "none"  # shader cache, or empty prefix
    POSSIBLE = "possible"  # save-like files found
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SteamLibrary:
    path: str
    label: str = ""


@dataclass
class ReclaimEntry:
    appid: str
    kind: EntryKind
    path: str
    size_bytes: int = 0
    game_name: str = ""
    installed: bool = False
    is_runtime: bool = False
    is_non_steam: bool = False
    orphan: bool = False
    save_risk: SaveRisk = SaveRisk.UNKNOWN
    save_notes: list[str] = field(default_factory=list)

    @property
    def reclaimable(self) -> bool:
        return (
            self.orphan
            and not self.is_runtime
            and not self.is_non_steam
            and not self.installed
        )

    @property
    def display_name(self) -> str:
        if self.game_name:
            return self.game_name
        if self.is_non_steam:
            return "Non-Steam shortcut"
        if self.is_runtime:
            return "Steam runtime"
        if self.kind == EntryKind.SHADERCACHE:
            return "Orphan shader cache" if self.orphan else "Shader cache"
        if self.orphan:
            return "Orphan Proton prefix"
        return f"App {self.appid}"


@dataclass
class ScanResult:
    steam_root: str | None
    libraries: list[SteamLibrary]
    entries: list[ReclaimEntry]
    errors: list[str] = field(default_factory=list)

    @property
    def reclaimable_entries(self) -> list[ReclaimEntry]:
        return [e for e in self.entries if e.reclaimable]

    @property
    def reclaimable_bytes(self) -> int:
        return sum(e.size_bytes for e in self.reclaimable_entries)
