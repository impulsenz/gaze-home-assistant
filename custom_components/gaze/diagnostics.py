"""What helps to find out why something doesn't work. Nothing private: no address, key, name or picture."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.const import CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant

from .const import CONF_FINGERPRINT, CONF_PHONES
from .coordinator import GazeConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: GazeConfigEntry
) -> dict[str, Any]:
    """The state of the connection, and what GAZE has, by number."""
    server = entry.runtime_data
    return {
        "gaze": server.data.version,
        "answers": server.last_update_success,
        "live_connection": server.link.connected,
        "checks_certificate": entry.data[CONF_VERIFY_SSL],
        "knows_certificate": CONF_FINGERPRINT in entry.data,
        "options": {
            **entry.options,
            CONF_PHONES: len(entry.options.get(CONF_PHONES, [])),
        },
        "cameras": [
            {
                "enabled": c.get("enabled"),
                "low_resolution": c.get("has_sub"),
                "recorder": (c.get("recorder") or {}).get("state"),
                "codec": ((c.get("info") or {}).get("main") or {}).get("codec"),
                "live_video": bool(server.data.streams.get(id_)),
                "not_shown": server.without_video(id_),
            }
            for id_, c in server.data.cameras.items()
        ],
        "cameras_kept_back": server.missing,
        "groups": [len(g["cameras"]) for g in server.data.groups.values()],
        "entities": Counter(d.kind for d in server.link.described.values()),
    }
