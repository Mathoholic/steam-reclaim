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

from steamreclaim import __version__  # noqa: E402
from steamreclaim.cleaner import clean_entries  # noqa: E402
from steamreclaim.models import (  # noqa: E402
    EntryKind,
    ReclaimEntry,
    SaveRisk,
    ScanResult,
)
from steamreclaim.paths import list_steam_candidates  # noqa: E402
from steamreclaim.scanner import scan  # noqa: E402
from steamreclaim.size import format_bytes  # noqa: E402

APP_ID = "io.github.Mathoholic.steam-reclaim"
APP_NAME = "Steam Reclaim"
WEBSITE = "https://github.com/Mathoholic/steam-reclaim"
ISSUE_URL = f"{WEBSITE}/issues"


def _ensure_icon_search_path() -> None:
    """Make bundled hicolor icons visible during editable / source runs."""
    from gi.repository import Gdk

    display = Gdk.Display.get_default()
    if display is None:
        return
    theme = Gtk.IconTheme.get_for_display(display)
    here = Path(__file__).resolve()
    # src/steamreclaim/gui.py → <repo>/data/icons
    candidate = here.parents[2] / "data" / "icons"
    if candidate.is_dir():
        theme.add_search_path(str(candidate))


def _short_path(path: str) -> str:
    try:
        home = str(Path.home())
        if path.startswith(home + os.sep) or path == home:
            return "~" + path[len(home) :]
    except OSError:
        pass
    return path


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
            self.set_subtitle(f"Locked · possible local saves · {entry.appid}")
            lock = Gtk.Image.new_from_icon_name("system-lock-screen-symbolic")
            lock.set_tooltip_text("Unlock with Allow saves")
            self.add_prefix(lock)
            self.check.set_sensitive(False)
            self.add_suffix(self.check)
        else:
            self.check.set_sensitive(entry.reclaimable)
            self.add_prefix(self.check)
            self.set_title(entry.display_name)
            self.set_subtitle(f"{kind} · {entry.appid}")

        open_btn = Gtk.Button.new_from_icon_name("folder-open-symbolic")
        open_btn.add_css_class("flat")
        open_btn.set_tooltip_text("Open folder")
        open_btn.set_valign(Gtk.Align.CENTER)
        open_btn.connect(
            "clicked",
            lambda *_: Gio.AppInfo.launch_default_for_uri(
                f"file://{entry.path}", None
            ),
        )
        self.add_suffix(open_btn)

    def set_allow_risky(self, allow: bool) -> None:
        if not self._risky:
            return
        self.check.set_sensitive(allow)
        if allow:
            self.remove_css_class("dim-label")
            self.set_subtitle(
                f"Proton prefix · possible saves · {self.entry.appid}"
            )
        else:
            self.add_css_class("dim-label")
            self.set_subtitle(
                f"Locked · possible local saves · {self.entry.appid}"
            )
            self.check.set_active(False)
        self._on_toggle()


class SteamReclaimWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, steam_root: str | None = None):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(840, 640)
        self.set_icon_name(APP_ID)
        self._rows: list[EntryRow] = []
        self._all_orphans: list[ReclaimEntry] = []
        self._result: ScanResult | None = None
        self._steam_root_path = steam_root or ""
        self._filter = "all"  # all | safe | locked
        self._scanning = False
        self._results_added = False
        self._candidate_rows: list[Adw.ActionRow] = []

        self._nav = Adw.NavigationView()
        self._landing_page = self._build_landing_page()
        self._results_page = self._build_results_page()
        self._nav.add(self._landing_page)

        toast = Adw.ToastOverlay()
        toast.set_child(self._nav)
        self._toast = toast
        self.set_content(toast)

        self._refresh_landing()

        # Deep-link: valid steam root opens results immediately
        if steam_root:
            root = Path(steam_root).expanduser()
            if (root / "steamapps").is_dir():
                GLib.idle_add(self._open_library, str(root.resolve()))

    def _make_menu_button(self) -> Gtk.MenuButton:
        menu = Gio.Menu()
        menu.append("Keyboard Shortcuts", "app.shortcuts")
        menu.append("About Steam Reclaim", "app.about")
        menu.append("Quit", "app.quit")
        button = Gtk.MenuButton(
            icon_name="open-menu-symbolic",
            tooltip_text="Main menu",
            menu_model=menu,
        )
        return button

    # --- Landing ---------------------------------------------------------

    def _build_landing_page(self) -> Adw.NavigationPage:
        header = Adw.HeaderBar()
        header.set_title_widget(
            Adw.WindowTitle(
                title=APP_NAME,
                subtitle="Free leftover Proton data",
            )
        )
        header.pack_end(self._make_menu_button())

        self._landing_group = Adw.PreferencesGroup()
        self._landing_group.set_title("Steam libraries")
        self._landing_group.set_description(
            "Choose a detected install. Scanning never deletes anything."
        )

        self._browse_row = Adw.ActionRow()
        self._browse_row.set_title("Other location…")
        self._browse_row.set_subtitle("Pick a folder that contains steamapps/")
        self._browse_row.set_activatable(True)
        self._browse_row.add_prefix(
            Gtk.Image.new_from_icon_name("folder-open-symbolic")
        )
        self._browse_row.connect(
            "activated", lambda *_: self._on_browse_other()
        )

        self._landing_status = Adw.StatusPage(
            icon_name=f"{APP_ID}-symbolic",
            title="No Steam install found",
            description=(
                "Install Steam, or browse to the folder that contains "
                "steamapps/."
            ),
        )
        status_btn = Gtk.Button(label="Browse for Steam folder")
        status_btn.add_css_class("pill")
        status_btn.add_css_class("suggested-action")
        status_btn.set_halign(Gtk.Align.CENTER)
        status_btn.connect("clicked", lambda *_: self._on_browse_other())
        self._landing_status.set_child(status_btn)

        self._landing_stack = Gtk.Stack()
        self._landing_stack.add_named(self._landing_status, "empty")
        page = Adw.PreferencesPage()
        page.add(self._landing_group)
        other = Adw.PreferencesGroup()
        other.add(self._browse_row)
        page.add(other)
        scroll = Gtk.ScrolledWindow(child=page, vexpand=True, hexpand=True)
        self._landing_stack.add_named(scroll, "list")
        self._landing_page_widget = page

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self._landing_stack)

        page = Adw.NavigationPage(child=toolbar, title="Steam Reclaim")
        page.set_tag("landing")
        return page

    def _refresh_landing(self) -> None:
        # PreferencesGroup's first child is an internal GtkBox — never
        # remove via get_first_child(). Only remove rows we added.
        for row in self._candidate_rows:
            self._landing_group.remove(row)
        self._candidate_rows.clear()

        candidates = list_steam_candidates()
        if not candidates:
            self._landing_stack.set_visible_child_name("empty")
            return

        self._landing_stack.set_visible_child_name("list")
        for lib in candidates:
            row = Adw.ActionRow()
            row.set_title(lib.label or "Steam")
            row.set_subtitle(_short_path(lib.path))
            row.set_activatable(True)
            row.add_prefix(
                Gtk.Image.new_from_icon_name("applications-games-symbolic")
            )
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            path = lib.path
            row.connect("activated", lambda _r, p=path: self._open_library(p))
            self._landing_group.add(row)
            self._candidate_rows.append(row)

    def _on_browse_other(self, *_args) -> None:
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
            if not (Path(path) / "steamapps").is_dir():
                self._toast.add_toast(
                    Adw.Toast.new(
                        "That folder has no steamapps/. Pick the Steam root."
                    )
                )
                return
            self._open_library(path)

        dialog.select_folder(self, None, on_chosen)

    # --- Results ---------------------------------------------------------

    def _build_results_page(self) -> Adw.NavigationPage:
        header = Adw.HeaderBar()
        self._results_title = Adw.WindowTitle(
            title="Results", subtitle="Reclaimable leftovers"
        )
        header.set_title_widget(self._results_title)

        refresh = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh.set_tooltip_text("Scan again")
        refresh.connect("clicked", lambda *_: self._rescan())
        header.pack_start(refresh)

        select_safe = Gtk.Button(label="Select safe")
        select_safe.add_css_class("flat")
        select_safe.connect("clicked", self._on_select_safe)
        header.pack_end(self._make_menu_button())
        header.pack_end(select_safe)

        self._banner = Adw.Banner()
        self._banner.set_revealed(False)
        self._banner.set_button_label("Allow saves")
        self._banner.connect(
            "button-clicked", lambda *_: self._allow_saves.set_active(True)
        )

        self._summary = Gtk.Label(label="")
        self._summary.set_xalign(0)
        self._summary.add_css_class("title-4")
        self._summary.set_wrap(True)

        self._detail = Gtk.Label(label="")
        self._detail.set_xalign(0)
        self._detail.add_css_class("dim-label")
        self._detail.set_wrap(True)

        # Filter chips
        self._filter_all = Gtk.ToggleButton(label="All", active=True)
        self._filter_safe = Gtk.ToggleButton(label="Safe")
        self._filter_locked = Gtk.ToggleButton(label="Locked")
        self._filter_safe.set_group(self._filter_all)
        self._filter_locked.set_group(self._filter_all)
        for btn, name in (
            (self._filter_all, "all"),
            (self._filter_safe, "safe"),
            (self._filter_locked, "locked"),
        ):
            btn.connect(
                "toggled",
                lambda b, n=name: self._on_filter(n) if b.get_active() else None,
            )

        filters = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        filters.append(self._filter_all)
        filters.append(self._filter_safe)
        filters.append(self._filter_locked)

        self._list = Gtk.ListBox()
        self._list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._list.add_css_class("boxed-list")

        self._results_status = Adw.StatusPage(
            icon_name="emblem-ok-symbolic",
            title="Nothing to reclaim",
            description="No orphaned prefixes or shader caches found.",
        )

        self._results_stack = Gtk.Stack()
        self._results_stack.add_named(self._results_status, "empty")
        scroll = Gtk.ScrolledWindow(child=self._list, vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._results_stack.add_named(scroll, "list")

        self._spinner = Gtk.Spinner()
        self._scan_label = Gtk.Label(label="Scanning…")
        scan_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER
        )
        scan_box.set_halign(Gtk.Align.CENTER)
        scan_box.append(self._spinner)
        scan_box.append(self._scan_label)
        self._results_stack.add_named(scan_box, "scanning")

        self._allow_saves = Gtk.CheckButton(
            label="Allow selecting prefixes that may contain local saves"
        )
        self._allow_saves.connect("toggled", self._on_allow_saves)
        self._allow_saves.set_visible(False)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_top(12)
        body.set_margin_bottom(12)
        body.set_margin_start(16)
        body.set_margin_end(16)
        body.append(self._summary)
        body.append(self._detail)
        body.append(filters)
        body.append(self._results_stack)
        body.append(self._allow_saves)

        clamp = Adw.Clamp(maximum_size=900, child=body)
        clamp.set_vexpand(True)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        mid.append(self._banner)
        mid.append(clamp)

        self._selection = Gtk.Label(label="Selected: 0 · 0 B")
        self._selection.add_css_class("dim-label")

        self._delete_btn = Gtk.Button(label="Delete selected…")
        self._delete_btn.add_css_class("destructive-action")
        self._delete_btn.set_sensitive(False)
        self._delete_btn.connect("clicked", self._on_delete)

        tip = Gtk.Label(label="Quit Steam before deleting.")
        tip.add_css_class("caption")
        tip.add_css_class("dim-label")

        action_bar = Gtk.ActionBar()
        action_bar.pack_start(self._selection)
        action_bar.pack_end(self._delete_btn)
        action_bar.pack_end(tip)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(mid)
        toolbar.add_bottom_bar(action_bar)

        page = Adw.NavigationPage(child=toolbar, title="Results")
        page.set_tag("results")
        return page

    def _open_library(self, path: str) -> bool:
        self._steam_root_path = path
        if getattr(self, "_results_added", False) is False:
            self._nav.add(self._results_page)
            self._results_added = True
        self._nav.push(self._results_page)
        self._rescan()
        return False

    def _rescan(self) -> None:
        if not self._steam_root_path or self._scanning:
            return
        self._scanning = True
        self._results_stack.set_visible_child_name("scanning")
        self._spinner.start()
        self._delete_btn.set_sensitive(False)
        self._banner.set_revealed(False)
        self._allow_saves.set_visible(False)
        self._results_title.set_subtitle(_short_path(self._steam_root_path))
        self._summary.set_label("Scanning…")
        self._detail.set_label("Looking for leftover Proton data")
        root = self._steam_root_path

        def worker() -> None:
            result = scan(root, compute_sizes=True, check_saves=True)
            GLib.idle_add(self._apply_scan, result)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_scan(self, result: ScanResult) -> bool:
        self._scanning = False
        self._spinner.stop()
        self._result = result

        if result.steam_root is None:
            self._summary.set_label("Steam library not found")
            self._detail.set_label(
                result.errors[0] if result.errors else "Go back and pick another folder."
            )
            self._results_stack.set_visible_child_name("empty")
            self._results_status.set_icon_name("dialog-warning-symbolic")
            self._results_status.set_title("Can't scan this location")
            self._results_status.set_description(
                result.errors[0] if result.errors else "Choose a Steam root."
            )
            self._update_selection()
            return False

        self._steam_root_path = result.steam_root
        self._all_orphans = result.reclaimable_entries
        orphans = self._all_orphans
        locked = sum(1 for e in orphans if e.save_risk == SaveRisk.POSSIBLE)
        safe_bytes = sum(
            e.size_bytes for e in orphans if e.save_risk != SaveRisk.POSSIBLE
        )

        self._results_title.set_title("Reclaimable leftovers")
        self._results_title.set_subtitle(_short_path(result.steam_root))
        self._summary.set_label(
            f"{len(orphans)} reclaimable · {format_bytes(result.reclaimable_bytes)}"
        )
        self._detail.set_label(
            f"{format_bytes(safe_bytes)} safe without unlocking save prefixes"
        )

        has_locked = locked > 0
        self._allow_saves.set_visible(has_locked)
        if has_locked and not self._allow_saves.get_active():
            self._banner.set_revealed(True)
            self._banner.set_title(
                f"{locked} prefix(es) locked — may contain local saves"
            )
        else:
            self._banner.set_revealed(False)

        self._rebuild_list()
        return False

    def _rebuild_list(self) -> None:
        while child := self._list.get_first_child():
            self._list.remove(child)
        self._rows.clear()

        orphans = self._filtered_orphans()
        if not orphans:
            self._results_stack.set_visible_child_name("empty")
            if self._all_orphans:
                self._results_status.set_icon_name("edit-find-symbolic")
                self._results_status.set_title("No items in this filter")
                self._results_status.set_description(
                    "Try All or another filter."
                )
            else:
                self._results_status.set_icon_name("emblem-ok-symbolic")
                self._results_status.set_title("Nothing to reclaim")
                self._results_status.set_description(
                    "No orphaned prefixes or shader caches found."
                )
            self._update_selection()
            return

        self._results_stack.set_visible_child_name("list")
        allow = self._allow_saves.get_active()
        for entry in orphans:
            row = EntryRow(entry, on_toggle=self._update_selection)
            row.set_allow_risky(allow)
            self._rows.append(row)
            self._list.append(row)
        self._update_selection()

    def _filtered_orphans(self) -> list[ReclaimEntry]:
        if self._filter == "safe":
            return [
                e
                for e in self._all_orphans
                if e.save_risk != SaveRisk.POSSIBLE
            ]
        if self._filter == "locked":
            return [
                e
                for e in self._all_orphans
                if e.save_risk == SaveRisk.POSSIBLE
            ]
        return list(self._all_orphans)

    def _on_filter(self, name: str) -> None:
        self._filter = name
        self._rebuild_list()

    def _on_allow_saves(self, button: Gtk.CheckButton) -> None:
        allow = button.get_active()
        for row in self._rows:
            row.set_allow_risky(allow)
        if allow:
            self._banner.set_revealed(False)
        elif self._result:
            locked = sum(
                1
                for e in self._all_orphans
                if e.save_risk == SaveRisk.POSSIBLE
            )
            if locked:
                self._banner.set_revealed(True)
                self._banner.set_title(
                    f"{locked} prefix(es) locked — may contain local saves"
                )

    def _on_select_safe(self, *_args) -> None:
        for row in self._rows:
            safe = (
                row.entry.reclaimable
                and row.entry.save_risk != SaveRisk.POSSIBLE
            )
            row.check.set_active(safe)
        self._update_selection()
        self._toast.add_toast(Adw.Toast.new("Selected safe items only"))

    def _selected(self) -> list[ReclaimEntry]:
        return [row.entry for row in self._rows if row.check.get_active()]

    def _update_selection(self) -> None:
        selected = self._selected()
        total = sum(e.size_bytes for e in selected)
        self._selection.set_label(
            f"Selected: {len(selected)} · {format_bytes(total)}"
        )
        self._delete_btn.set_sensitive(bool(selected) and not self._scanning)

    def _on_delete(self, *_args) -> None:
        selected = self._selected()
        if not selected:
            self._toast.add_toast(Adw.Toast.new("Nothing selected"))
            return

        total = format_bytes(sum(e.size_bytes for e in selected))
        lines = []
        for entry in selected[:6]:
            kind = (
                "prefix"
                if entry.kind == EntryKind.COMPATDATA
                else "shaders"
            )
            lines.append(
                f"• {entry.display_name} ({kind}, {format_bytes(entry.size_bytes)})"
            )
        if len(selected) > 6:
            lines.append(f"• …and {len(selected) - 6} more")

        risky = any(e.save_risk == SaveRisk.POSSIBLE for e in selected)
        body = (
            f"Permanently remove {len(selected)} items ({total})?\n\n"
            + "\n".join(lines)
            + "\n\nQuit Steam first. This cannot be undone."
        )
        if risky:
            body += "\n\nIncludes prefixes that may contain local saves."

        dialog = Adw.AlertDialog(
            heading="Delete selected leftovers?",
            body=body,
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete permanently")
        dialog.set_response_appearance(
            "delete", Adw.ResponseAppearance.DESTRUCTIVE
        )
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_delete_response, selected)
        dialog.present(self)

    def _on_delete_response(
        self,
        _dialog: Adw.AlertDialog,
        response: str,
        selected: list[ReclaimEntry],
    ) -> None:
        if response != "delete":
            return
        result = clean_entries(
            selected,
            dry_run=False,
            allow_possible_saves=self._allow_saves.get_active(),
        )
        item_word = "item" if len(result.deleted) == 1 else "items"
        self._toast.add_toast(
            Adw.Toast.new(
                f"Freed {format_bytes(result.bytes_freed)} "
                f"from {len(result.deleted)} {item_word}"
            )
        )
        self._rescan()


class SteamReclaimApp(Adw.Application):
    def __init__(self, steam_root: str | None = None):
        super().__init__(application_id=APP_ID)
        self.steam_root = steam_root
        self.window: SteamReclaimWindow | None = None

    def do_startup(self) -> None:  # noqa: N802
        Adw.Application.do_startup(self)
        _ensure_icon_search_path()
        self._install_actions()

    def do_activate(self) -> None:  # noqa: N802
        if self.window is None:
            self.window = SteamReclaimWindow(self, steam_root=self.steam_root)
        self.window.present()

    def _install_actions(self) -> None:
        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", self._on_about)
        self.add_action(about)

        shortcuts = Gio.SimpleAction.new("shortcuts", None)
        shortcuts.connect("activate", self._on_shortcuts)
        self.add_action(shortcuts)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)

        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("app.shortcuts", ["<Control>question"])

    def _on_about(self, *_args) -> None:
        dialog = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            developer_name="Mathoholic",
            version=__version__,
            website=WEBSITE,
            issue_url=ISSUE_URL,
            license_type=Gtk.License.GPL_3_0,
            comments=(
                "Free disk space from leftover Steam Proton prefixes "
                "and shader caches."
            ),
        )
        dialog.set_developers(["Mathoholic"])
        dialog.add_link("Source Code", WEBSITE)
        parent = self.window if self.window is not None else None
        dialog.present(parent)

    def _on_shortcuts(self, *_args) -> None:
        dialog = Adw.ShortcutsDialog()
        general = Adw.ShortcutsSection(title="General")
        general.add(
            Adw.ShortcutsItem(title="Keyboard Shortcuts", accelerator="<Control>question")
        )
        general.add(Adw.ShortcutsItem(title="Quit", accelerator="<Control>q"))
        dialog.add(general)

        library = Adw.ShortcutsSection(title="Library")
        library.add(
            Adw.ShortcutsItem(
                title="Open main menu",
                accelerator="F10",
            )
        )
        dialog.add(library)

        parent = self.window if self.window is not None else None
        dialog.present(parent)


def main(
    argv: list[str] | None = None, steam_root: str | None = None
) -> int:
    _ensure_icon_search_path()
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
