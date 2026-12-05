"""Best-effort game name lookup for orphan AppIDs."""

from __future__ import annotations

import json
import urllib.error
import urllib.request


def fetch_store_names(appids: list[str], *, timeout: float = 2.5) -> dict[str, str]:
    """Resolve names via Steam Store API. Failures are ignored."""
    names: dict[str, str] = {}
    for appid in appids:
        if not appid.isdigit() or appid in names:
            continue
        # Skip clearly synthetic / non-store ids used in tests
        if appid.startswith("999") or int(appid) >= 0x80000000:
            continue
        url = (
            "https://store.steampowered.com/api/appdetails"
            f"?appids={appid}&filters=basic"
        )
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            continue
        entry = payload.get(appid) if isinstance(payload, dict) else None
        if not isinstance(entry, dict) or not entry.get("success"):
            continue
        data = entry.get("data") or {}
        name = data.get("name")
        if isinstance(name, str) and name.strip():
            names[appid] = name.strip()
    return names
