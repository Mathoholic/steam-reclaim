#!/usr/bin/env python3
"""Capture landing + results screenshots for README / AppStream.

Requires a graphical session. From the repo root:

  STEAM_ROOT=.test-steam .venv/bin/python scripts/capture-screenshots.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import steamreclaim.gui as gui_mod  # noqa: E402
from steamreclaim.gui import (  # noqa: E402
    APP_ID,
    SteamReclaimWindow,
    _ensure_icon_search_path,
)
from steamreclaim.models import SteamLibrary  # noqa: E402

OUT = ROOT / "data" / "screenshots"
STEAM_ROOT = os.environ.get("STEAM_ROOT", str(ROOT / ".test-steam"))


def _grab(win: Gtk.Window, path: Path) -> bool:
    w = win.get_width()
    h = win.get_height()
    if w < 64 or h < 64:
        return False
    paintable = Gtk.WidgetPaintable.new(win)
    snapshot = Gtk.Snapshot()
    paintable.snapshot(snapshot, float(w), float(h))
    node = snapshot.to_node()
    if node is None:
        return False
    native = win.get_native()
    renderer = native.get_renderer() if native is not None else None
    if renderer is None:
        return False
    texture = renderer.render_texture(node, None)
    if texture is None:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    texture.save_to_png(str(path))
    print(f"wrote {path} ({w}x{h})")
    return True


class CaptureApp(Adw.Application):
    """Separate app-id so capture does not fight a running Steam Reclaim."""

    def __init__(self) -> None:
        super().__init__(application_id=f"{APP_ID}.Screenshot")
        self.window: SteamReclaimWindow | None = None

    def do_startup(self) -> None:  # noqa: N802
        Adw.Application.do_startup(self)
        _ensure_icon_search_path()

    def do_activate(self) -> None:  # noqa: N802
        if self.window is None:
            self.window = SteamReclaimWindow(self, steam_root=None)
        self.window.present()


def main() -> int:
    steam = str(Path(STEAM_ROOT).expanduser().resolve())
    # Prefer a populated landing list for docs even when using .test-steam
    if (Path(steam) / "steamapps").is_dir():
        demo = [
            SteamLibrary(path=steam, label="Steam"),
        ]
        gui_mod.list_steam_candidates = lambda: demo  # type: ignore[assignment]

    app = CaptureApp()
    state = {"phase": "landing", "tries": 0}

    def tick() -> bool:
        win = app.window
        if win is None:
            return True
        state["tries"] += 1
        if state["tries"] > 100:
            print("timed out waiting for UI", file=sys.stderr)
            app.quit()
            return False

        if state["phase"] == "landing":
            if not _grab(win, OUT / "01-landing.png"):
                return True
            if not (Path(steam) / "steamapps").is_dir():
                print("no steamapps under", steam, file=sys.stderr)
                app.quit()
                return False
            win._open_library(steam)
            state["phase"] = "results"
            state["tries"] = 0
            return True

        if state["phase"] == "results":
            if win._scanning:
                return True
            if win._nav.get_visible_page() is win._landing_page:
                return True
            if not _grab(win, OUT / "02-results.png"):
                return True
            app.quit()
            return False

        return False

    def on_activate(_app: Adw.Application) -> None:
        GLib.timeout_add(400, tick)

    app.connect("activate", on_activate)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
