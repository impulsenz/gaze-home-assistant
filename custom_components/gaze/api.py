"""Talks to a GAZE server."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import quote

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=20)
# Every kind of alert GAZE has (without a list it would send its recordings too).
ALERTS = (
    "motion,other,face,plate,sound,vehicle,person,car,truck,motorcycle,"
    "bicycle,dog,cat,package"
)


class GazeError(Exception):
    """GAZE can't be reached, or its answer makes no sense."""


class GazeAuthError(GazeError):
    """The token isn't valid (any more)."""


class GazeForbidden(GazeError):
    """The token's account may not do this."""


class GazeNotFound(GazeError):
    """GAZE doesn't have this."""


class GazeClient:
    """One GAZE server."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        token: str,
        verify_ssl: bool,
    ) -> None:
        """Remember how to reach it."""
        self._session = session
        self.host = host
        # (An IPv6 address stands in brackets.)
        self.url_host = f"[{host}]" if ":" in host else host
        self.base = f"https://{self.url_host}:{port}"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._ssl = verify_ssl

    async def open(
        self,
        path: str,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        timeout: aiohttp.ClientTimeout = TIMEOUT,
    ) -> aiohttp.ClientResponse:
        """Ask for a path. The caller closes the answer."""
        try:
            res = await self._session.get(
                f"{self.base}{path}",
                params=params,
                headers={**(headers or {}), **self._headers},
                ssl=self._ssl,
                timeout=timeout,
                # (The token goes to this address and nowhere else.)
                allow_redirects=False,
            )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GazeError(f"GAZE doesn't answer: {err}") from err
        if res.status in (200, 206):
            return res
        res.close()
        if res.status == 401:
            raise GazeAuthError("GAZE doesn't accept the token")
        if res.status == 403:
            raise GazeForbidden("the token's account may not do this")
        if res.status == 404:
            raise GazeNotFound(path)
        raise GazeError(f"GAZE answered {res.status}")

    async def _json(self, path: str, params: dict[str, str] | None = None) -> Any:
        res = await self.open(path, params)
        try:
            return await res.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise GazeError(f"GAZE's answer can't be read: {err}") from err
        finally:
            res.close()

    async def status(self) -> dict[str, Any]:
        """Its cameras and how they are doing."""
        status = await self._json("/api/status")
        if not isinstance(status, dict) or "cameras" not in status:
            raise GazeError("this isn't a GAZE server")
        return status

    async def streams(self) -> dict[str, Any]:
        """The addresses of the live video streams (administrators only)."""
        return await self._json("/api/streams")

    async def picture(self, camera: str, sub: bool) -> bytes:
        """The newest picture of a camera."""
        res = await self.open(
            f"/live/{part(camera)}/frame.jpg", {"q": "sub" if sub else "main"}
        )
        try:
            return await res.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GazeError(f"no picture: {err}") from err
        finally:
            res.close()

    async def alerts(
        self, camera: str, start: datetime, end: datetime, limit: int, alert: str = ""
    ) -> list[dict[str, Any]]:
        """The alerts of a camera ("": of all) in a time, newest first."""
        items = await self._json(
            "/api/recordings",
            {
                "cameras": camera,
                "from": start.isoformat(),
                "to": end.isoformat(),
                "types": ALERTS,
                "events": alert,
                "limit": str(limit),
            },
        )
        return [i for i in items if i.get("event")]


def part(value: str) -> str:
    """One part of an address: nothing in it can lead elsewhere."""
    return quote(value, safe="") if value.strip(".") else "_"
