"""GTK4 + libadwaita GUI for Steam Reclaim."""

from __future__ import annotations

import os
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gio", "2.0")

from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from steamreclaim.cleaner import clean_entries  # noqa: E402
from steamreclaim.models import EntryKind, ReclaimEntry, SaveRisk, ScanResult  # noqa: E402
from steamreclaim.scanner import scan  # noqa: E402
from steamreclaim.size import format_bytes  # noqa: E402


class EntryRow(Adw.ActionRow):
    def __init__(self, entry: ReclaimEntry):
        super().__init__()
        self.entry = entry
        self.check = Gtk.CheckButton()
        self.check.set_active(
            entry.reclaimable and entry.save_risk != SaveRisk.POSSIBLE
        )
        self.check.set_sensitive(entry.reclaimable)
        self.add_prefix(self.check)

        kind = (
            "Proton prefix"
            if entry.kind == EntryKind.COMPATDATA
            else "Shader cache"
        )
        self.set_title(entry.display_name)
        subtitle = (
            f"{kind} · {format_bytes(entry.size_bytes)} · app {entry.appid}"
        )
        if entry.save_risk == SaveRisk.POSSIBLE:
            subtitle += " · possible local saves"
        self.set_subtitle(subtitle)

        if entry.save_risk == SaveRisk.POSSIBLE:
            icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
            self.add_suffix(icon)


class SteamReclaimWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, steam_root: str | None = None):
        super().__init__(application=app, title="Steam Reclaim")
        self.set_default_size(780, 560)
        self._rows: list[EntryRow] = []
        self._result: ScanResult | None = None

        initial = (
            steam_root
            or os.environ.get("STEAM_RECLAIM_ROOT")
            or ""
        )

        self._status = Gtk.Label(
            label="Set a Steam root (or leave blank to auto-detect), then Scan."
        )
        self._status.set_xalign(0)
        self._status.set_wrap(True)
        self._status.add_css_class("dim-label")

        self._path = Gtk.Entry()
        self._path.set_placeholder_text(
            "Steam root — blank = auto-detect, or path to .test-steam"
        )
        self._path.set_hexpand(True)
        if initial:
            self._path.set_text(initial)

        browse_btn = Gtk.Button(label="Browse…")
        browse_btn.connect("clicked", self._on_browse)

        path_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        path_row.append(self._path)
        path_row.append(browse_btn)

        self._list = Gtk.ListBox()
        self._list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._list.add_css_class("boxed-list")

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_child(self._list)

        self._allow_saves = Gtk.CheckButton(
            label="Allow deleting prefixes that may contain local saves"
        )

        scan_btn = Gtk.Button(label="Scan")
        scan_btn.add_css_class("suggested-action")
        scan_btn.connect("clicked", self._on_scan)

        clean_btn = Gtk.Button(label="Delete selected")
        clean_btn.add_css_class("destructive-action")
        clean_btn.connect("clicked", self._on_clean)

        select_btn = Gtk.Button(label="Select safe orphans")
        select_btn.connect("clicked", self._on_select_safe)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.append(scan_btn)
        buttons.append(select_btn)
        buttons.append(clean_btn)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.append(self._status)
        content.append(path_row)
        content.append(scroll)
        content.append(self._allow_saves)
        content.append(buttons)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        toolbar.set_content(content)

        toast = Adw.ToastOverlay()
        toast.set_child(toolbar)
        self._toast = toast
        self.set_content(toast)

        if initial:
            GLib.idle_add(self._on_scan, scan_btn)

    def _steam_root(self) -> str | None:
        text = self._path.get_text().strip()
        return text or None

    def _on_browse(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Select Steam root folder")

        def on_chosen(dlg: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                folder = dlg.select_folder_finish(result)
            except GLib.Error:
                return
            if folder is None:
                return
            path = folder.get_path()
            if path:
                self._path.set_text(path)

        dialog.select_folder(self, None, on_chosen)

    def _on_scan(self, _button: Gtk.Button) -> None:
        self._status.set_label("Scanning…")
        self._set_busy(True)
        root = self._steam_root()

        def worker() -> None:
            result = scan(root, compute_sizes=True, check_saves=True)
            GLib.idle_add(self._apply_scan, result)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_scan(self, result: ScanResult) -> bool:
        self._set_busy(False)
        self._result = result
        while child := self._list.get_first_child():
            self._list.remove(child)
        self._rows.clear()

        if result.steam_root is None:
            self._status.set_label(
                result.errors[0]
                if result.errors
                else "Steam not found."
            )
            return False

        if not self._path.get_text().strip():
            self._path.set_text(result.steam_root)

        orphans = result.reclaimable_entries
        self._status.set_label(
            f"Steam: {result.steam_root} · "
            f"{len(orphans)} reclaimable · "
            f"{format_bytes(result.reclaimable_bytes)}"
        )

        if not orphans:
            row = Adw.ActionRow()
            row.set_title("No orphaned prefixes or shader caches found")
            row.set_subtitle("Installed game data is left alone.")
            self._list.append(row)
            return False

        for entry in orphans:
            row = EntryRow(entry)
            self._rows.append(row)
            self._list.append(row)
        return False

    def _on_select_safe(self, _button: Gtk.Button) -> None:
        for row in self._rows:
            safe = (
                row.entry.reclaimable
                and row.entry.save_risk != SaveRisk.POSSIBLE
            )
            row.check.set_active(safe)

    def _selected_entries(self) -> list[ReclaimEntry]:
        return [row.entry for row in self._rows if row.check.get_active()]

    def _on_clean(self, _button: Gtk.Button) -> None:
        selected = self._selected_entries()
        if not selected:
            self._toast.add_toast(Adw.Toast.new("Nothing selected"))
            return

        total = format_bytes(sum(e.size_bytes for e in selected))
        dialog = Adw.AlertDialog(
            heading="Delete selected leftovers?",
            body=(
                f"This will permanently remove {len(selected)} folders "
                f"({total}). Shader caches are safe to delete. Proton "
                "prefixes may contain unsynced saves if warned."
            ),
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("dry", "Dry-run")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance(
            "delete", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_default_response("dry")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_clean_response, selected)
        dialog.present(self)

    def _on_clean_response(
        self,
        _dialog: Adw.AlertDialog,
        response: str,
        selected: list[ReclaimEntry],
    ) -> None:
        if response not in {"dry", "delete"}:
            return
        dry_run = response == "dry"
        allow = self._allow_saves.get_active()
        result = clean_entries(
            selected, dry_run=dry_run, allow_possible_saves=allow
        )
        verb = "Would free" if dry_run else "Freed"
        msg = (
            f"{verb} {format_bytes(result.bytes_freed)} "
            f"({len(result.deleted)} deleted, {len(result.skipped)} skipped)"
        )
        self._toast.add_toast(Adw.Toast.new(msg))
        if not dry_run:
            self._on_scan(_button=Gtk.Button())

    def _set_busy(self, busy: bool) -> None:
        self.set_sensitive(not busy)


class SteamReclaimApp(Adw.Application):
    def __init__(self, steam_root: str | None = None):
        super().__init__(application_id="io.github.Mathoholic.SteamReclaim")
        self.steam_root = steam_root
        self.window: SteamReclaimWindow | None = None

    def do_activate(self) -> None:  # noqa: N802
        if self.window is None:
            self.window = SteamReclaimWindow(self, steam_root=self.steam_root)
        self.window.present()


def main(
    argv: list[str] | None = None, steam_root: str | None = None
) -> int:
    app = SteamReclaimApp(steam_root=steam_root)
    # GApplication parses argv; strip our CLI flags like --gui
    if argv is None:
        argv = [sys.argv[0]]
    return app.run(argv)


if __name__ == "__main__":
    root = None
    args = sys.argv[1:]
    if "--steam-root" in args:
        i = args.index("--steam-root")
        if i + 1 < len(args):
            root = args[i + 1]
    raise SystemExit(main([sys.argv[0]], steam_root=root))
