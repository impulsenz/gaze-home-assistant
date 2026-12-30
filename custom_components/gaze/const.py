"""Constants of the GAZE integration."""

from datetime import timedelta

DOMAIN = "gaze"
DEFAULT_PORT = 8443
SCAN_INTERVAL = timedelta(seconds=15)
# The first GAZE that offers live video streams.
STREAMS_SINCE = "1.0.73"
