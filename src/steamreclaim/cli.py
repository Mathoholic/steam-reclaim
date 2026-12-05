"""Command-line interface for Steam Reclaim."""

from __future__ import annotations

import argparse
import json
import sys

from steamreclaim import __version__
from steamreclaim.cleaner import clean_entries
from steamreclaim.models import EntryKind, SaveRisk
from steamreclaim.scanner import scan
from steamreclaim.size import format_bytes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="steam-reclaim",
        description=(
            "Find and remove orphaned Steam Proton prefixes and shader "
            "caches left after uninstalling games."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    parser.add_argument(
        "--steam-root",
        help="Path to Steam installation (auto-detected by default)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON summary",
    )
    parser.add_argument(
        "--no-sizes",
        action="store_true",
        help="Skip directory size calculation (faster)",
    )
    parser.add_argument(
        "--orphans-only",
        action="store_true",
        help="Only list reclaimable orphans",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Delete reclaimable orphans (dry-run unless --yes)",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Actually delete when used with --clean (otherwise dry-run)",
    )
    parser.add_argument(
        "--allow-possible-saves",
        action="store_true",
        help="Allow deleting compatdata folders that may contain local saves",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch the graphical interface",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.gui:
        try:
            from steamreclaim.gui import main as gui_main
        except ModuleNotFoundError as exc:
            if exc.name in {"gi", "gi.repository"} or (
                exc.name and exc.name.startswith("gi")
            ):
                print(
                    "GUI needs PyGObject (gi) from your system packages.\n"
                    "Install:\n"
                    "  sudo apt install python3-gi python3-gi-cairo "
                    "gir1.2-gtk-4.0 gir1.2-adw-1\n"
                    "Then recreate the venv so it can see system packages:\n"
                    "  rm -rf .venv && python3 -m venv --system-site-packages .venv\n"
                    "  source .venv/bin/activate && pip install -e .",
                    file=sys.stderr,
                )
                return 1
            raise
        return gui_main([sys.argv[0]], steam_root=args.steam_root)

    result = scan(
        args.steam_root,
        compute_sizes=not args.no_sizes,
        check_saves=True,
    )

    if result.errors and result.steam_root is None:
        for err in result.errors:
            print(err, file=sys.stderr)
        return 2

    entries = (
        result.reclaimable_entries
        if args.orphans_only or args.clean
        else result.entries
    )

    if args.json:
        payload = {
            "steam_root": result.steam_root,
            "reclaimable_bytes": result.reclaimable_bytes,
            "errors": result.errors,
            "entries": [
                {
                    "appid": e.appid,
                    "kind": e.kind.value,
                    "path": e.path,
                    "size_bytes": e.size_bytes,
                    "name": e.display_name,
                    "orphan": e.orphan,
                    "reclaimable": e.reclaimable,
                    "save_risk": e.save_risk.value,
                    "save_notes": e.save_notes,
                }
                for e in entries
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        _print_human(result, entries)

    if not args.clean:
        return 0

    targets = result.reclaimable_entries
    if not targets:
        print("Nothing reclaimable.")
        return 0

    # Safe default: --clean is dry-run; --clean --yes deletes
    dry_run = not args.yes
    if dry_run:
        print()
        print(
            "Dry-run only. Re-run with: steam-reclaim --clean --yes"
        )

    if args.yes and not args.allow_possible_saves and any(
        t.save_risk == SaveRisk.POSSIBLE for t in targets
    ):
        print(
            "Note: prefixes with possible local saves will be skipped "
            "unless you also pass --allow-possible-saves."
        )

    clean = clean_entries(
        targets,
        dry_run=dry_run,
        allow_possible_saves=args.allow_possible_saves,
    )
    verb = "Would free" if clean.dry_run else "Freed"
    print()
    print(
        f"{verb} {format_bytes(clean.bytes_freed)} "
        f"across {len(clean.deleted)} paths"
    )
    for path in clean.deleted:
        prefix = "DRY" if clean.dry_run else "DEL"
        print(f"  [{prefix}] {path}")
    for path in clean.skipped:
        print(f"  [SKIP] {path}")
    for err in clean.errors:
        print(f"  [ERR] {err}", file=sys.stderr)
    return 1 if clean.errors else 0


def _print_human(result, entries) -> None:
    print(f"Steam root: {result.steam_root or '(not found)'}")
    print(f"Libraries: {len(result.libraries)}")
    for lib in result.libraries:
        print(f"  - {lib.path}")
    print()
    reclaimable = [e for e in entries if e.reclaimable]
    print(
        f"Reclaimable: {len(reclaimable)} items, "
        f"{format_bytes(sum(e.size_bytes for e in reclaimable))}"
    )
    print()
    if not entries:
        print("No compatdata/shadercache folders found.")
        return

    for entry in entries:
        tag = "ORPHAN" if entry.reclaimable else "KEEP"
        kind = "prefix" if entry.kind == EntryKind.COMPATDATA else "shaders"
        risk = ""
        if entry.save_risk == SaveRisk.POSSIBLE:
            risk = " [possible saves]"
        print(
            f"[{tag}] {format_bytes(entry.size_bytes):>10}  "
            f"{kind:<7}  {entry.display_name} ({entry.appid}){risk}"
        )
        print(f"         {entry.path}")

    for err in result.errors:
        print(f"warning: {err}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
