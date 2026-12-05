"""GTK4 + libadwaita GUI for Steam Reclaim."""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gio", "2.0")

from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from steamreclaim.cleaner import clean_entries  # noqa: E402
from steamreclaim.models import EntryKind, ReclaimEntry, SaveRisk, ScanResult  # noqa: E402
from steamreclaim.scanner import scan  # noqa: E402
from steamreclaim.size import format_bytes  # noqa: E402


def _short_path(path: str) -> str:
    try:
        home = str(Path.home())
        if path.startswith(home + os.sep) or path == home:
            return "~" + path[len(home) :]
    except OSError:
        pass
    return path


def _looks_like_steam_root(path: str | None) -> bool:
    if not path:
        return False
    root = Path(path).expanduser()
    return (root / "steamapps").is_dir() or (
        root / "config" / "libraryfolders.vdf"
    ).is_file()


class EntryRow(Adw.ActionRow):
    def __init__(self, entry: ReclaimEntry, on_toggle):
        super().__init__()
        self.entry = entry
        self._on_toggle = on_toggle
        self._risky = entry.save_risk == SaveRisk.POSSIBLE

        kind = (
            "Proton prefix"
            if entry.kind == EntryKind.COMPATDATA
            else "Shader cache"
        )

        self.check = Gtk.CheckButton()
        self.check.set_active(entry.reclaimable and not self._risky)
        self.check.connect("toggled", lambda *_: self._on_toggle())

        size = Gtk.Label(label=format_bytes(entry.size_bytes))
        size.add_css_class("dim-label")
        self.add_suffix(size)

        if self._risky:
            self.add_css_class("dim-label")
            self.set_title(entry.display_name)
            self.set_subtitle(
                f"Locked · may contain local saves · AppID {entry.appid}"
            )
            lock = Gtk.Image.new_from_icon_name("system-lock-screen-symbolic")
            lock.set_tooltip_text(
                "Enable “Allow selecting prefixes…” below to unlock"
            )
            self.add_prefix(lock)
            self.check.set_sensitive(False)
            self.add_suffix(self.check)
            badge = Gtk.Label(label="Possible saves")
            badge.add_css_class("warning")
            badge.add_css_class("caption")
            self.add_suffix(badge)
        else:
            self.check.set_sensitive(entry.reclaimable)
            self.add_prefix(self.check)
            self.set_title(entry.display_name)
            self.set_subtitle(f"{kind} · AppID {entry.appid}")

        open_btn = Gtk.Button.new_from_icon_name("folder-open-symbolic")
        open_btn.add_css_class("flat")
        open_btn.set_tooltip_text("Open folder")
        open_btn.set_valign(Gtk.Align.CENTER)
        open_btn.connect("clicked", self._open_folder)
        self.add_suffix(open_btn)

    def _open_folder(self, _button: Gtk.Button) -> None:
        Gio.AppInfo.launch_default_for_uri(f"file://{self.entry.path}", None)

    def set_allow_risky(self, allow: bool) -> None:
        if not self._risky:
            return
        self.check.set_sensitive(allow)
        if allow:
            self.remove_css_class("dim-label")
            self.set_subtitle(
                f"Proton prefix · may contain saves · AppID {self.entry.appid}"
            )
        else:
            self.add_css_class("dim-label")
            self.set_subtitle(
                f"Locked · may contain local saves · AppID {self.entry.appid}"
            )
            self.check.set_active(False)
        self._on_toggle()


class SteamReclaimWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, steam_root: str | None = None):
        super().__init__(application=app, title="Steam Reclaim")
        self.set_default_size(820, 620)
        self._rows: list[EntryRow] = []
        self._result: ScanResult | None = None
        self._full_steam_path = ""
        self._banner_mode = "none"  # none | missing | saves

        initial = steam_root or os.environ.get("STEAM_RECLAIM_ROOT") or ""

        header = Adw.HeaderBar()
        header.set_title_widget(
            Adw.WindowTitle(
                title="Steam Reclaim",
                subtitle="Free leftover Proton data",
            )
        )
        self._scan_btn = Gtk.Button(label="Scan")
        self._scan_btn.add_css_class("suggested-action")
        self._scan_btn.connect("clicked", self._on_scan)
        header.pack_start(self._scan_btn)

        self._select_btn = Gtk.Button(label="Select safe")
        self._select_btn.add_css_class("flat")
        self._select_btn.connect("clicked", self._on_select_safe)
        header.pack_end(self._select_btn)

        self._banner = Adw.Banner()
        self._banner.set_revealed(False)
        self._banner.connect("button-clicked", self._on_banner_clicked)

        self._summary = Gtk.Label(
            label="Find leftover Proton prefixes and shader caches"
        )
        self._summary.set_xalign(0)
        self._summary.set_wrap(True)
        self._summary.add_css_class("title-4")

        self._detail = Gtk.Label(
            label=(
                "Pick the Steam folder that contains steamapps/, or leave "
                "blank to auto-detect."
            )
        )
        self._detail.set_xalign(0)
        self._detail.set_wrap(True)
        self._detail.add_css_class("dim-label")

        self._path = Gtk.Entry()
        self._path.set_placeholder_text(
            "e.g. ~/.local/share/Steam  (must contain steamapps/)"
        )
        self._path.set_hexpand(True)
        if initial:
            self._set_path_display(initial)

        browse_btn = Gtk.Button(label="Browse")
        browse_btn.add_css_class("suggested-action")
        browse_btn.connect("clicked", self._on_browse)

        path_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        path_box.append(self._path)
        path_box.append(browse_btn)

        path_group = Adw.PreferencesGroup()
        path_group.set_title("Steam library")
        path_group.set_description(
            "Native: ~/.local/share/Steam · "
            "Flatpak: ~/.var/app/com.valvesoftware.Steam/.local/share/Steam"
        )

        path_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        path_wrap.append(path_group)
        path_wrap.append(path_box)

        self._list = Gtk.ListBox()
        self._list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._list.add_css_class("boxed-list")

        self._status = Adw.StatusPage()
        self._status.set_icon_name("folder-saved-search-symbolic")
        self._status.set_title("No Steam library selected")
        self._status.set_description(
            "Browse to the folder that contains steamapps/, then click Scan."
        )
        status_btn = Gtk.Button(label="Browse for Steam folder")
        status_btn.add_css_class("suggested-action")
        status_btn.set_halign(Gtk.Align.CENTER)
        status_btn.connect("clicked", self._on_browse)
        self._status.set_child(status_btn)

        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        self._stack.add_named(self._status, "status")
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(140)
        scroll.set_max_content_height(340)
        scroll.set_propagate_natural_height(True)
        scroll.set_child(self._list)
        self._stack.add_named(scroll, "list")
        self._stack.set_visible_child_name("status")

        results_label = Gtk.Label(label="Reclaimable leftovers")
        results_label.set_xalign(0)
        results_label.add_css_class("heading")

        self._allow_saves = Gtk.CheckButton(
            label="Allow selecting prefixes that may contain local saves"
        )
        self._allow_saves.connect("toggled", self._on_allow_saves_toggled)
        self._allow_saves.set_visible(False)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(16)
        content.set_margin_end(16)
        content.append(self._summary)
        content.append(self._detail)
        content.append(path_wrap)
        content.append(results_label)
        content.append(self._stack)
        content.append(self._allow_saves)

        clamp = Adw.Clamp(maximum_size=900)
        clamp.set_child(content)
        clamp.set_vexpand(True)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        mid.append(self._banner)
        mid.append(clamp)

        self._selection = Gtk.Label(label="Selected: 0 · 0 B")
        self._selection.set_xalign(0)
        self._selection.add_css_class("dim-label")

        self._dry_btn = Gtk.Button(label="Dry-run")
        self._dry_btn.set_tooltip_text("Preview deletes — nothing is removed")
        self._dry_btn.connect("clicked", lambda b: self._on_clean(b, dry_run=True))

        self._delete_btn = Gtk.Button(label="Delete")
        self._delete_btn.add_css_class("destructive-action")
        self._delete_btn.connect(
            "clicked", lambda b: self._on_clean(b, dry_run=False)
        )

        tip = Gtk.Label(label="Quit Steam before deleting prefixes.")
        tip.add_css_class("caption")
        tip.add_css_class("dim-label")

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_margin_top(8)
        actions.set_margin_bottom(8)
        actions.set_margin_start(16)
        actions.set_margin_end(16)
        actions.append(self._selection)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions.append(spacer)
        actions.append(tip)
        actions.append(self._dry_btn)
        actions.append(self._delete_btn)

        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        bottom.append(Gtk.Separator())
        bottom.append(actions)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(mid)
        toolbar.add_bottom_bar(bottom)

        toast = Adw.ToastOverlay()
        toast.set_child(toolbar)
        self._toast = toast
        self.set_content(toast)

        self._set_actions_enabled(False)
        self._update_selection_summary()

        # Only auto-scan when the path already looks like Steam
        if initial and _looks_like_steam_root(str(Path(initial).expanduser())):
            GLib.idle_add(self._on_scan, self._scan_btn)
        elif initial:
            GLib.idle_add(self._show_bad_path_hint, initial)

    def _show_bad_path_hint(self, path: str) -> bool:
        self._set_path_display(path)
        self._show_missing_steam(
            f"“{_short_path(str(Path(path).expanduser()))}” does not look like "
            "a Steam root (no steamapps/ folder)."
        )
        return False

    def _set_path_display(self, path: str) -> None:
        self._full_steam_path = path
        self._path.set_text(_short_path(path))
        self._path.set_tooltip_text(path)

    def _steam_root(self) -> str | None:
        text = self._path.get_text().strip()
        if not text:
            return None
        if text.startswith("~/"):
            return str(Path.home() / text[2:])
        if text.startswith("~"):
            return str(Path.home())
        if self._full_steam_path and _short_path(self._full_steam_path) == text:
            return self._full_steam_path
        return text

    def _set_actions_enabled(self, enabled: bool) -> None:
        self._select_btn.set_sensitive(enabled)
        self._dry_btn.set_sensitive(enabled)
        self._delete_btn.set_sensitive(enabled)

    def _clear_list(self) -> None:
        while child := self._list.get_first_child():
            self._list.remove(child)
        self._rows.clear()

    def _show_missing_steam(self, detail: str) -> None:
        self._summary.set_label("Steam library not found")
        self._detail.set_label(detail)
        self._allow_saves.set_visible(False)
        self._set_actions_enabled(False)
        self._clear_list()
        self._stack.set_visible_child_name("status")
        self._status.set_icon_name("dialog-warning-symbolic")
        self._status.set_title("Choose a Steam folder")
        self._status.set_description(
            "Select the install root that contains steamapps/. "
            "Examples: ~/.local/share/Steam or the Flatpak Steam data directory."
        )
        self._banner_mode = "missing"
        self._banner.set_revealed(True)
        self._banner.set_title("This path is not a Steam library")
        self._banner.set_button_label("Browse…")
        self._update_selection_summary()

    def _show_empty_ok(self) -> None:
        self._stack.set_visible_child_name("status")
        self._status.set_icon_name("emblem-ok-symbolic")
        self._status.set_title("Nothing to reclaim")
        self._status.set_description(
            "No orphaned Proton prefixes or shader caches were found."
        )
        # Replace CTA with a simple rescan hint via invisible child clear
        self._status.set_child(None)

    def _on_browse(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Select Steam root (contains steamapps/)")

        def on_chosen(dlg: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                folder = dlg.select_folder_finish(result)
            except GLib.Error:
                return
            if folder is None:
                return
            path = folder.get_path()
            if not path:
                return
            self._set_path_display(path)
            if _looks_like_steam_root(path):
                self._on_scan(self._scan_btn)
            else:
                self._show_missing_steam(
                    f"“{_short_path(path)}” has no steamapps/ folder. "
                    "Pick the Steam root, not a random project directory."
                )

        dialog.select_folder(self, None, on_chosen)

    def _on_banner_clicked(self, _banner: Adw.Banner) -> None:
        if self._banner_mode == "missing":
            self._on_browse(Gtk.Button())
        elif self._banner_mode == "saves":
            self._allow_saves.set_active(True)

    def _on_allow_saves_toggled(self, button: Gtk.CheckButton) -> None:
        allow = button.get_active()
        for row in self._rows:
            row.set_allow_risky(allow)
        self._refresh_banner()

    def _refresh_banner(self) -> None:
        if not self._result or self._result.steam_root is None:
            return
        risky = sum(
            1
            for e in self._result.reclaimable_entries
            if e.save_risk == SaveRisk.POSSIBLE
        )
        if risky and not self._allow_saves.get_active():
            self._banner_mode = "saves"
            self._banner.set_revealed(True)
            self._banner.set_title(
                f"{risky} prefix(es) locked — may contain local saves"
            )
            self._banner.set_button_label("Allow saves")
        else:
            self._banner_mode = "none"
            self._banner.set_revealed(False)
            self._banner.set_button_label("")

    def _update_selection_summary(self) -> None:
        selected = self._selected_entries()
        total = sum(e.size_bytes for e in selected)
        self._selection.set_label(
            f"Selected: {len(selected)} · {format_bytes(total)}"
        )

    def _on_scan(self, _button: Gtk.Button) -> None:
        self._summary.set_label("Scanning…")
        self._detail.set_label("Looking for leftover Proton data…")
        self._banner.set_revealed(False)
        self._banner_mode = "none"
        self._set_busy(True)
        root = self._steam_root()

        def worker() -> None:
            result = scan(root, compute_sizes=True, check_saves=True)
            GLib.idle_add(self._apply_scan, result)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_scan(self, result: ScanResult) -> bool:
        self._set_busy(False)
        self._result = result
        self._clear_list()

        if result.steam_root is None:
            detail = (
                result.errors[0]
                if result.errors
                else "Browse to a folder that contains steamapps/."
            )
            self._show_missing_steam(detail)
            return False

        self._set_path_display(result.steam_root)
        orphans = result.reclaimable_entries
        safe_bytes = sum(
            e.size_bytes for e in orphans if e.save_risk != SaveRisk.POSSIBLE
        )

        self._summary.set_label(
            f"{len(orphans)} reclaimable · {format_bytes(result.reclaimable_bytes)}"
        )
        self._detail.set_label(
            f"{_short_path(result.steam_root)} — "
            f"{format_bytes(safe_bytes)} safe without save opt-in"
        )
        self._allow_saves.set_visible(True)
        self._set_actions_enabled(True)
        self._refresh_banner()

        if not orphans:
            self._show_empty_ok()
            self._set_actions_enabled(False)
            self._update_selection_summary()
            return False

        self._stack.set_visible_child_name("list")
        for entry in orphans:
            row = EntryRow(entry, on_toggle=self._update_selection_summary)
            row.set_allow_risky(self._allow_saves.get_active())
            self._rows.append(row)
            self._list.append(row)
        self._update_selection_summary()
        return False

    def _on_select_safe(self, _button: Gtk.Button) -> None:
        if not self._rows:
            self._toast.add_toast(Adw.Toast.new("Scan a Steam library first"))
            return
        for row in self._rows:
            safe = (
                row.entry.reclaimable
                and row.entry.save_risk != SaveRisk.POSSIBLE
            )
            row.check.set_active(safe)
        self._update_selection_summary()
        self._toast.add_toast(Adw.Toast.new("Selected safe items only"))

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
            item_word = "item" if len(result.deleted) == 1 else "items"
            msg = (
                f"Dry-run: would free {format_bytes(result.bytes_freed)} "
                f"from {len(result.deleted)} {item_word}"
            )
            if result.skipped:
                msg += f" ({len(result.skipped)} skipped)"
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
            body += (
                "\n\nSelection includes prefixes that may contain local saves."
            )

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
        item_word = "item" if len(result.deleted) == 1 else "items"
        msg = (
            f"Freed {format_bytes(result.bytes_freed)} "
            f"from {len(result.deleted)} {item_word}"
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
