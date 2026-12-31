"""Constants of the GAZE integration."""

from datetime import timedelta
from typing import Any, Final

DOMAIN: Final = "gaze"
DEFAULT_PORT = 8443
SCAN_INTERVAL = timedelta(seconds=15)
# The first GAZE that offers live video streams, and the first that tells everything else.
STREAMS_SINCE = "1.0.73"
LINK_SINCE = "1.0.74"

# The certificate GAZE had when it was connected (SHA-256): it has to stay the same.
CONF_FINGERPRINT = "fingerprint"

# What can be chosen under "Configure".
CONF_PHONES = "phones"
CONF_SIDEBAR = "sidebar"
CONF_GRID_QUALITY = "grid_quality"
CONF_OPEN_QUALITY = "open_quality"
CONF_SHOW = "show"
SD, HD = "sd", "hd"
SHOW = ["states", "alerts", "statistics", "system"]
DEFAULTS: dict[str, Any] = {
    CONF_PHONES: [],
    CONF_SIDEBAR: True,
    CONF_GRID_QUALITY: SD,
    CONF_OPEN_QUALITY: HD,
    CONF_SHOW: SHOW,
}
