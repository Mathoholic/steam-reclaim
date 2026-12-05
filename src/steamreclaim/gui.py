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
        risky = entry.save_risk == SaveRisk.POSSIBLE

        self.check = Gtk.CheckButton()
        self.check.set_active(entry.reclaimable and not risky)
        self.check.set_sensitive(entry.reclaimable)
        self.add_prefix(self.check)

        kind = (
            "Proton prefix"
            if entry.kind == EntryKind.COMPATDATA
            else "Shader cache"
        )
        self.set_title(entry.display_name)
        self.set_subtitle(
            f"{kind} · {format_bytes(entry.size_bytes)} · AppID {entry.appid}"
        )

        size = Gtk.Label(label=format_bytes(entry.size_bytes))
        size.add_css_class("dim-label")
        self.add_suffix(size)

        if risky:
            badge = Gtk.Label(label="Possible saves")
            badge.add_css_class("warning")
            badge.add_css_class("caption")
            badge.set_tooltip_text(
                "This Proton prefix may contain local save files. "
                "Enable the option below before selecting it."
            )
            self.add_suffix(badge)
            icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
            icon.set_tooltip_text("Possible local saves")
            self.add_suffix(icon)

    def set_allow_risky(self, allow: bool) -> None:
        risky = self.entry.save_risk == SaveRisk.POSSIBLE
        if not risky:
            return
        self.check.set_sensitive(allow)
        if not allow:
            self.check.set_active(False)


class SteamReclaimWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, steam_root: str | None = None):
        super().__init__(application=app, title="Steam Reclaim")
        self.set_default_size(820, 600)
        self._rows: list[EntryRow] = []
        self._result: ScanResult | None = None

        initial = steam_root or os.environ.get("STEAM_RECLAIM_ROOT") or ""

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(
            title="Steam Reclaim",
            subtitle="Free leftover Proton prefixes and shader caches",
        ))

        self._banner = Adw.Banner()
        self._banner.set_revealed(False)

        self._summary = Gtk.Label(
            label="Choose your Steam folder, then scan for reclaimable leftovers."
        )
        self._summary.set_xalign(0)
        self._summary.set_wrap(True)
        self._summary.add_css_class("title-4")

        self._detail = Gtk.Label(
            label="Leave the path blank to auto-detect a normal or Flatpak Steam install."
        )
        self._detail.set_xalign(0)
        self._detail.set_wrap(True)
        self._detail.add_css_class("dim-label")

        self._path = Adw.EntryRow(title="Steam root")
        self._path.set_tooltip_text(
            "Folder that contains steamapps/ (e.g. ~/.local/share/Steam)"
        )
        if initial:
            self._path.set_text(initial)

        browse_btn = Gtk.Button(label="Browse")
        browse_btn.set_valign(Gtk.Align.CENTER)
        browse_btn.add_css_class("flat")
        browse_btn.connect("clicked", self._on_browse)
        self._path.add_suffix(browse_btn)

        path_group = Adw.PreferencesGroup()
        path_group.set_title("Steam library")
        path_group.set_description(
            "Point at the Steam install that owns your games."
        )
        path_group.add(self._path)

        self._list = Gtk.ListBox()
        self._list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._list.add_css_class("boxed-list")

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(self._list)

        results_group = Adw.PreferencesGroup()
        results_group.set_title("Reclaimable leftovers")
        results_group.set_description(
            "Shader caches are safe. Prefixes marked “Possible saves” need an extra opt-in."
        )

        self._allow_saves = Gtk.CheckButton(
            label="Allow selecting prefixes that may contain local saves"
        )
        self._allow_saves.connect("toggled", self._on_allow_saves_toggled)

        scan_btn = Gtk.Button(label="Scan")
        scan_btn.add_css_class("suggested-action")
        scan_btn.connect("clicked", self._on_scan)

        select_btn = Gtk.Button(label="Select safe only")
        select_btn.connect("clicked", self._on_select_safe)

        dry_btn = Gtk.Button(label="Dry-run selected")
        dry_btn.set_tooltip_text("Show what would be deleted — nothing is removed")
        dry_btn.connect("clicked", lambda b: self._on_clean(b, dry_run=True))

        delete_btn = Gtk.Button(label="Delete selected")
        delete_btn.add_css_class("destructive-action")
        delete_btn.set_tooltip_text("Permanently delete selected folders")
        delete_btn.connect("clicked", lambda b: self._on_clean(b, dry_run=False))

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.append(scan_btn)
        buttons.append(select_btn)
        buttons.append(dry_btn)
        buttons.append(delete_btn)

        hint = Gtk.Label(
            label="Tip: use Dry-run first. Quit Steam before deleting prefixes."
        )
        hint.set_xalign(0)
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(12)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.append(self._summary)
        content.append(self._detail)
        content.append(path_group)
        content.append(results_group)
        content.append(scroll)
        content.append(self._allow_saves)
        content.append(buttons)
        content.append(hint)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(900)
        clamp.set_child(content)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.append(self._banner)
        outer.append(clamp)
        # Make clamp expand
        clamp.set_vexpand(True)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(outer)

        toast = Adw.ToastOverlay()
        toast.set_child(toolbar)
        self._toast = toast
        self.set_content(toast)

        self._scan_btn = scan_btn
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

    def _on_allow_saves_toggled(self, button: Gtk.CheckButton) -> None:
        allow = button.get_active()
        for row in self._rows:
            row.set_allow_risky(allow)
        if allow:
            self._banner.set_revealed(True)
            self._banner.set_title(
                "Save warning enabled — double-check prefixes before deleting."
            )
        elif self._result:
            risky = sum(
                1
                for e in self._result.reclaimable_entries
                if e.save_risk == SaveRisk.POSSIBLE
            )
            if risky:
                self._banner.set_revealed(True)
                self._banner.set_title(
                    f"{risky} item(s) may contain local saves and stay locked until you opt in."
                )
            else:
                self._banner.set_revealed(False)

    def _on_scan(self, _button: Gtk.Button) -> None:
        self._summary.set_label("Scanning…")
        self._detail.set_label("Reading Steam libraries and measuring folder sizes.")
        self._banner.set_revealed(False)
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
            self._summary.set_label("Steam installation not found")
            self._detail.set_label(
                result.errors[0]
                if result.errors
                else "Browse to a folder that contains steamapps/."
            )
            self._banner.set_revealed(True)
            self._banner.set_title(
                "Set the Steam root path above, then click Scan."
            )
            return False

        if not self._path.get_text().strip():
            self._path.set_text(result.steam_root)

        orphans = result.reclaimable_entries
        risky = sum(1 for e in orphans if e.save_risk == SaveRisk.POSSIBLE)
        safe_bytes = sum(
            e.size_bytes for e in orphans if e.save_risk != SaveRisk.POSSIBLE
        )

        self._summary.set_label(
            f"{len(orphans)} reclaimable · {format_bytes(result.reclaimable_bytes)}"
        )
        self._detail.set_label(
            f"{result.steam_root} — "
            f"{format_bytes(safe_bytes)} looks safe to remove without the save opt-in."
        )

        if risky and not self._allow_saves.get_active():
            self._banner.set_revealed(True)
            self._banner.set_title(
                f"{risky} item(s) may contain local saves and stay locked until you opt in."
            )
        else:
            self._banner.set_revealed(False)

        if not orphans:
            row = Adw.ActionRow()
            row.set_title("Nothing to reclaim")
            row.set_subtitle("No orphaned prefixes or shader caches were found.")
            self._list.append(row)
            return False

        for entry in orphans:
            row = EntryRow(entry)
            row.set_allow_risky(self._allow_saves.get_active())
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
        self._toast.add_toast(Adw.Toast.new("Selected safe orphans only"))

    def _selected_entries(self) -> list[ReclaimEntry]:
        return [row.entry for row in self._rows if row.check.get_active()]

    def _on_clean(self, _button: Gtk.Button, *, dry_run: bool) -> None:
        selected = self._selected_entries()
        if not selected:
            self._toast.add_toast(Adw.Toast.new("Nothing selected"))
            return

        total = format_bytes(sum(e.size_bytes for e in selected))
        if dry_run:
            result = clean_entries(
                selected,
                dry_run=True,
                allow_possible_saves=self._allow_saves.get_active(),
            )
            msg = (
                f"Dry-run: would free {format_bytes(result.bytes_freed)} "
                f"({len(result.deleted)} paths, {len(result.skipped)} skipped)"
            )
            self._toast.add_toast(Adw.Toast.new(msg))
            return

        risky_selected = any(
            e.save_risk == SaveRisk.POSSIBLE for e in selected
        )
        body = (
            f"Permanently remove {len(selected)} folders ({total})?\n\n"
            "Quit Steam first. This cannot be undone."
        )
        if risky_selected:
            body += "\n\nSelection includes prefixes that may contain local saves."

        dialog = Adw.AlertDialog(
            heading="Delete selected leftovers?",
            body=body,
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("dry", "Dry-run instead")
        dialog.add_response("delete", "Delete permanently")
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
        if response == "dry":
            self._on_clean(Gtk.Button(), dry_run=True)
            return
        if response != "delete":
            return
        result = clean_entries(
            selected,
            dry_run=False,
            allow_possible_saves=self._allow_saves.get_active(),
        )
        msg = (
            f"Freed {format_bytes(result.bytes_freed)} "
            f"({len(result.deleted)} deleted, {len(result.skipped)} skipped)"
        )
        self._toast.add_toast(Adw.Toast.new(msg))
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
