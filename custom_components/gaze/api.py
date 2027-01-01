"""Talks to a GAZE server."""

from __future__ import annotations

import asyncio
from datetime import datetime
import hashlib
from typing import Any
from urllib.parse import quote

import aiohttp

from homeassistant.util.ssl import get_default_no_verify_context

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


class GazeCertificateError(GazeError):
    """Its certificate isn't the one it had when it was connected."""


class GazeForbidden(GazeError):
    """The token's account may not do this."""


class GazeNotFound(GazeError):
    """GAZE doesn't have this."""


class GazeNotYet(GazeError):
    """It will have this in a while."""


async def fingerprint(host: str, port: int) -> str:
    """The SHA-256 of the certificate that GAZE answers with."""
    try:
        async with asyncio.timeout(15):
            _, writer = await asyncio.open_connection(
                host, port, ssl=get_default_no_verify_context()
            )
    except (OSError, TimeoutError) as err:
        raise GazeError(f"GAZE doesn't answer: {err}") from err
    try:
        cert = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    finally:
        writer.close()
    return hashlib.sha256(cert).hexdigest()


class GazeClient:
    """One GAZE server."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        token: str,
        verify_ssl: bool,
        fingerprint: str | None = None,
    ) -> None:
        """Remember how to reach it.

        GAZE makes its certificate by itself, so nobody vouches for it. It has to be the
        one it had when it was connected (`fingerprint`): the token goes to nobody else.
        """
        self._session = session
        self.host = host
        # (An IPv6 address stands in brackets.)
        self.url_host = f"[{host}]" if ":" in host else host
        self.base = f"https://{self.url_host}:{port}"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._ssl: bool | aiohttp.Fingerprint = verify_ssl
        if not verify_ssl and fingerprint:
            self._ssl = aiohttp.Fingerprint(bytes.fromhex(fingerprint))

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
        except aiohttp.ServerFingerprintMismatch as err:
            raise GazeCertificateError("GAZE has another certificate") from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GazeError(f"GAZE doesn't answer: {err}") from err
        if res.status in (200, 206):
            return res
        res.close()
        raise refused(res.status, path)

    async def listen(self) -> aiohttp.ClientWebSocketResponse:
        """The web socket on which GAZE tells everything, and is told what to do."""
        path = "/api/home/ws"
        try:
            return await self._session.ws_connect(
                f"{self.base}{path}",
                headers=self._headers,
                ssl=self._ssl,
                heartbeat=30,
                max_msg_size=32 * 1024 * 1024,
            )
        except aiohttp.ServerFingerprintMismatch as err:
            raise GazeCertificateError("GAZE has another certificate") from err
        except aiohttp.WSServerHandshakeError as err:
            raise refused(err.status, path) from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GazeError(f"GAZE doesn't answer: {err}") from err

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
        # (GAZE keeps the arrangement of its Live page for each kind of device: a computer's.)
        status = await self._json("/api/status", {"device": "desktop"})
        if not isinstance(status, dict) or "cameras" not in status:
            raise GazeError("this isn't a GAZE server")
        return status

    async def streams(self) -> dict[str, Any]:
        """The addresses of the live video streams (administrators only)."""
        return await self._json("/api/streams")

    async def picture(self, camera: str, sub: bool) -> bytes:
        """The newest picture of a camera."""
        return await self.bytes(
            f"/live/{part(camera)}/frame.jpg", {"q": "sub" if sub else "main"}
        )

    async def boxes(self, cameras: list[str]) -> dict[str, list[dict[str, Any]]]:
        """What the AI sees on these cameras now, and where (GAZE 1.0.77)."""
        return await self._json("/api/live/boxes", {"cameras": ",".join(cameras)})

    async def phone_video(self, camera: str, alert: str) -> bytes:
        """An alert's video, small enough for a notification (GAZE 1.0.76)."""
        # (GAZE may have to make it smaller first.)
        return await self.bytes(
            f"/media/{part(camera)}/alert/{part(alert)}",
            timeout=aiohttp.ClientTimeout(total=300),
        )

    async def bytes(
        self,
        path: str,
        params: dict[str, str] | None = None,
        timeout: aiohttp.ClientTimeout = TIMEOUT,
    ) -> bytes:
        """A whole file: a picture."""
        res = await self.open(path, params, timeout=timeout)
        try:
            return await res.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GazeError(f"it didn't arrive: {err}") from err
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


def refused(status: int, path: str) -> GazeError:
    """What an answer that isn't one means."""
    if status == 401:
        return GazeAuthError("GAZE doesn't accept the token")
    if status == 403:
        return GazeForbidden("the token's account may not do this")
    if status == 404:
        return GazeNotFound(path)
    if status == 425:
        return GazeNotYet(path)
    return GazeError(f"GAZE answered {status}")


def part(value: str) -> str:
    """One part of an address: nothing in it can lead elsewhere."""
    return quote(value, safe="") if value.strip(".") else "_"
