"""A stand-in GAZE: https with a certificate it made itself, like the real one."""

import asyncio
from collections.abc import AsyncGenerator
from datetime import timedelta
import ssl

from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gaze.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

TOKEN = "gaze_good"
VIDEO = bytes(range(256)) * 8


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration."""


class Gaze:
    """The stand-in: what it has, and what it was asked."""

    def __init__(self) -> None:
        """Two cameras: one with a sub-stream, one with H.265."""
        self.port = 0
        self.token = TOKEN
        self.admin = True
        self.old = False
        self.sharing = True
        self.limited = None
        self.asked: list[str] = []
        self.cameras = [
            camera("front", "Front door", True, "h264"),
            camera("yard", "Yard", False, "hevc"),
        ]
        self.items = []
        self.groups = [{"id": "g1", "name": "Outside", "cameras": ["yard", "front"]}]
        self.tiles = []
        self.video_ready = False
        self.boxes = []
        self.latest = None
        # The open line: what is said at its start, and what was heard.
        self.entities = ENTITIES
        self.lines: list[web.WebSocketResponse] = []
        self.heard: list[dict] = []

    def app(self) -> web.Application:
        """Its pages."""

        @web.middleware
        async def signed_in(request: web.Request, handler):
            self.asked.append(request.path_qs)
            if request.headers.get("Authorization") != f"Bearer {self.token}":
                return web.json_response({"error": "please sign in"}, status=401)
            return await handler(request)

        async def status(request: web.Request):
            desk = request.query.get("device") == "desktop"
            return web.json_response(
                {
                    "name": "Home GAZE",
                    "version": "1.0.74",
                    "cameras": self.cameras,
                    "dashboard": {
                        "groups": self.groups,
                        "tiles": self.tiles if desk else [],
                    },
                    "update": self.latest,
                }
            )

        async def streams(_):
            if self.old:
                raise web.HTTPNotFound
            if not self.admin:
                raise web.HTTPForbidden
            cams = [
                {
                    "id": c["id"],
                    "name": c["name"],
                    "main": f"{c['id']}/k1",
                    "sub": f"{c['id']}/k1/sub" if c["has_sub"] else None,
                }
                for c in self.cameras
            ]
            return web.json_response(
                {
                    "enabled": self.sharing,
                    "port": 8554,
                    "cameras": cams,
                    "limited": self.limited,
                }
            )

        async def recordings(request: web.Request):
            q = request.query
            found = [
                i
                for i in self.items
                if (not q["cameras"] or i["camera"] == q["cameras"])
                and (not q["events"] or i["event"]["id"] == q["events"])
            ]
            return web.json_response(found)

        async def file(request: web.Request):
            if request.match_info["name"] == "missing.jpg":
                raise web.HTTPNotFound
            want = request.http_range
            if want.start is None:
                return web.Response(
                    body=VIDEO,
                    content_type="video/mp4",
                    headers={"Accept-Ranges": "bytes"},
                )
            piece = VIDEO[want.start : want.stop]
            return web.Response(
                status=206,
                body=piece,
                content_type="video/mp4",
                headers={
                    "Content-Range": f"bytes {want.start}-{want.start + len(piece) - 1}/{len(VIDEO)}"
                },
            )

        async def boxes(request: web.Request):
            if not self.boxes:
                return web.Response(status=403)
            return web.json_response({request.query["cameras"]: self.boxes})

        async def small(_):
            if not self.video_ready:
                return web.Response(status=425)
            return web.Response(body=VIDEO, content_type="video/mp4")

        async def frame(request: web.Request):
            return web.Response(
                body=b"jpeg " + request.query["q"].encode(), content_type="image/jpeg"
            )

        async def home(request: web.Request):
            if self.old:
                raise web.HTTPNotFound
            line = web.WebSocketResponse()
            await line.prepare(request)
            await line.send_json({"entities": self.entities})
            self.lines.append(line)
            async for msg in line:
                self.heard.append(msg.json())
            self.lines.remove(line)
            return line

        async def overview(request: web.Request):
            return web.Response(
                body=b"all " + request.query["cams"].encode(), content_type="image/jpeg"
            )

        app = web.Application(middlewares=[signed_in])
        app.router.add_get("/api/status", status)
        app.router.add_get("/api/streams", streams)
        app.router.add_get("/api/home/ws", home)
        app.router.add_get("/api/live/boxes", boxes)
        app.router.add_get("/overview.jpg", overview)
        app.router.add_get("/api/recordings", recordings)
        app.router.add_get("/media/{cam}/events/{name}", file)
        app.router.add_get("/media/{cam}/alert/{alert}", small)
        app.router.add_get("/media/{cam}/play/{kind}/{name}", file)
        app.router.add_get("/live/{cam}/frame.jpg", frame)
        return app

    async def say(self, hass: HomeAssistant, *messages: dict) -> None:
        """Send something over the open line, and have it heard."""
        for msg in messages:
            await self.lines[-1].send_json(msg)
        await settled(hass)


async def settled(hass: HomeAssistant) -> None:
    """What was sent over a real connection has arrived."""
    for _ in range(5):
        await asyncio.sleep(0.01)
        await hass.async_block_till_done()


def thing(kind: str, camera: str, key: str, name: str, **config) -> dict:
    """Something GAZE has, as it describes it."""
    at = f"gaze/{camera or 'x'}/{key}"
    return {
        "kind": kind,
        "camera": camera,
        "key": key,
        "config": {"name": name, "state_topic": at, **config},
    }


def acts(kind: str, camera: str, key: str, name: str, **config) -> dict:
    """The same, for something that can be done."""
    at = f"gaze/{camera or 'x'}/{key}"
    return thing(kind, camera, key, name, command_topic=f"{at}/set", **config)


ENTITIES = [
    thing("binary_sensor", "front", "motion", "Motion", device_class="motion"),
    thing("sensor", "front", "person_count", "Person count"),
    acts("switch", "front", "private", "Private"),
    acts("siren", "front", "siren", "Siren"),
    acts("button", "front", "ptz_left", "Turn left", payload_press="left"),
    acts("text", "front", "say", "Say", max=200),
    acts("select", "", "mode", "Mode", options=["home", "away", "night"]),
]


def camera(id_: str, name: str, sub: bool, codec: str) -> dict:
    """A camera, as GAZE's status has it."""
    return {
        "id": id_,
        "name": name,
        "enabled": True,
        "has_sub": sub,
        "recorder": {"state": "recording"},
        "info": {"main": {"codec": codec}, "sub": None},
    }


def alert(cam: str, id_: str, at, labels=("person",), clip: bool = True) -> dict:
    """An alert, as GAZE lists it."""
    play = (
        {"kind": "clip", "name": f"{id_}.mp4", "offset": 0.0}
        if clip
        else {"kind": "recording", "name": "long file.mp4", "offset": 61.5}
    )
    return {
        "kind": "event",
        "camera": cam,
        "camera_name": cam.capitalize(),
        "start": at.isoformat(),
        "end": (at + timedelta(seconds=20)).isoformat(),
        "event": {
            "id": id_,
            "labels": [{"label": x} for x in labels],
            "thumb": f"{id_}.jpg",
        },
        "play": play,
    }


def own_certificate(folder) -> ssl.SSLContext:
    """A certificate that nobody vouches for."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "GAZE")])
    now = dt_util.utcnow()
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=9000))
        .not_valid_after(now + timedelta(days=9000))
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    (folder / "c.pem").write_bytes(
        cert.public_bytes(pem)
        + key.private_bytes(
            pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(folder / "c.pem")
    return context


@pytest.fixture
async def gaze(
    hass: HomeAssistant, socket_enabled: None, tmp_path
) -> AsyncGenerator[Gaze]:
    """The stand-in, running."""
    server = Gaze()
    runner = web.AppRunner(server.app(), shutdown_timeout=0.2)
    await runner.setup()
    context = await hass.async_add_executor_job(own_certificate, tmp_path)
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=context)
    await site.start()
    server.port = runner.addresses[0][1]
    yield server
    await runner.cleanup()


@pytest.fixture
async def entry(hass: HomeAssistant, gaze: Gaze) -> MockConfigEntry:
    """Home Assistant, connected to it."""
    return await connect(hass, gaze)


async def connect(hass: HomeAssistant, gaze: Gaze) -> MockConfigEntry:
    """Connect Home Assistant to it."""
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Home GAZE",
        data={
            "host": "127.0.0.1",
            "port": gaze.port,
            "token": TOKEN,
            "verify_ssl": False,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settled(hass)
    return entry
