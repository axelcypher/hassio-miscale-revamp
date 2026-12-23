"""A weighing from end to end: packets of the scale go in through a stand-in for Home Assistant's websocket, the
messages of the add-on come out at a small MQTT broker.

python3 -B -m unittest discover -s tests    needs the packages from mi-scale/src/requirements.txt and openssl
"""
import asyncio
import json
import os
import struct
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

from aiohttp import web

SCALE = "AA:BB:CC:00:11:22"
TOKEN = "token-of-the-supervisor"
V1, V2 = ("0000181d-0000-1000-8000-00805f9b34fb", "0000181b-0000-1000-8000-00805f9b34fb")


def person(name, gt, lt, sex="male", height=180, age=30, **changes):
    born = date.today() - timedelta(days=round(age * 365.25))
    return {"NAME": name, "SEX": sex, "GT": gt, "LT": lt, "HEIGHT": height, "DOB": born.isoformat(), **changes}


BOB, MARY = person("Bob", 65, 90), person("Mary", 45, 65, sex="female", height=165, age=52)
LAST = person("Last", 190, 199)  # see AddOnTest.weigh


def v1(weight, unit="kg", stable=True, removed=False):
    """Packet of the scale without electrodes: flags, weight, date and time."""
    flags = {"kg": 0x02, "lbs": 0x03, "jin": 0x12}[unit] | stable << 5 | removed << 7
    return struct.pack("<BHHBBBBB", flags, raw(weight, unit), 2026, 12, 1, 7, 30, 0)


def v2(weight, impedance=None, unit="kg", stable=True, removed=False, day=1):
    """Packet of the body composition scale: unit, flags, date and time, impedance, weight."""
    flags = 0x04 | (impedance is not None) << 1 | stable << 5 | removed << 7
    return struct.pack("<BBHBBBBBHH", {"kg": 0x02, "lbs": 0x03}[unit], flags, 2026, 12, day, 7, 30, 0,
                       impedance or 0, raw(weight, unit))


def raw(weight, unit):
    return round(weight * (200 if unit == "kg" else 100))


def event(**content):
    return {"id": 1, "type": "event", "event": content}


def bug(text):
    """A known bug: the test says how it should be. It has to fail until the bug is fixed, then this line goes."""
    def mark(test):
        test.__doc__ = f"BUG {text}"
        return unittest.expectedFailure(test)
    return mark


class HomeAssistant:
    """The websocket API as far as the add-on uses it: sign-in, then the Bluetooth advertisements."""

    def __init__(self):
        self.refused, self.subscriptions, self.knows_bluetooth = 0, 0, True
        self.sockets, self.last_seen = [], {}

    async def open(self, port=0):
        app = web.Application()
        app.router.add_get("/core/websocket", self.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", port).start()
        self.port = self.runner.addresses[0][1]

    async def close(self):
        await self.disconnect()
        await self.runner.cleanup()

    async def disconnect(self):
        for socket in [*self.sockets]:
            await socket.close()

    async def handle(self, request):
        socket = web.WebSocketResponse()
        await socket.prepare(request)
        await socket.send_json({"type": "auth_required", "ha_version": "2026.12.3"})
        if await socket.receive_json() != {"type": "auth", "access_token": TOKEN}:
            self.refused += 1
            await socket.send_json({"type": "auth_invalid", "message": "Invalid access token or password"})
            return socket
        await socket.send_json({"type": "auth_ok", "ha_version": "2026.12.3"})
        command = await socket.receive_json()
        known = self.knows_bluetooth and command["type"] == "bluetooth/subscribe_advertisements"
        await socket.send_json({"id": command["id"], "type": "result", "success": known})
        if known and self.last_seen:  # as Home Assistant does for every new subscriber
            await socket.send_json(event(add=[*self.last_seen.values()]))
        self.sockets.append(socket)
        self.subscriptions += known
        self.refused += not known
        async for _ in socket:
            pass
        self.sockets.remove(socket)
        return socket

    async def send(self, message):
        for socket in self.sockets:
            await socket.send_json(message)

    async def advertise(self, *packets, address=SCALE, ago=0, **changes):
        adverts = [{
            "name": "MIBFS", "address": address, "rssi": -60, "manufacturer_data": {}, "service_uuids": [],
            "service_data": {V1 if len(packet) == 10 else V2: packet.hex()}, "source": "AA:BB:CC:FF:FF:FF",
            "connectable": True, "time": time.time() - ago, "tx_power": None, **changes,
        } for packet in packets]
        self.last_seen.update((address, advert) for advert in adverts)
        await self.send(event(add=adverts))


class Message(NamedTuple):
    topic: str
    payload: str
    retain: bool
    login: tuple


class Broker:
    """An MQTT broker that only takes messages and remembers them."""

    def __init__(self):
        self.messages, self.refuse, self.refused = [], False, 0

    async def open(self, host="127.0.0.1", port=0, **options):
        self.server = await asyncio.start_server(self.handle, host, port, **options)
        self.port = self.server.sockets[0].getsockname()[1]

    async def close(self):
        self.server.close()

    async def handle(self, reader, writer):
        try:
            while True:
                kind = (await reader.readexactly(1))[0]
                length = shift = 0
                more = True
                while more:
                    byte = (await reader.readexactly(1))[0]
                    length, shift, more = length | (byte & 127) << shift, shift + 7, byte > 127
                body = await reader.readexactly(length)
                if kind >> 4 == 1:  # CONNECT: ten bytes of settings, client id, user name, password
                    _, *login = self.texts(body[10:])
                    self.refused += self.refuse
                    writer.write(bytes([0x20, 2, 0, 3 if self.refuse else 0]))
                elif kind >> 4 == 3:  # PUBLISH: topic, number of the message (only with QoS), message
                    end = 2 + int.from_bytes(body[:2])
                    if kind & 6:
                        writer.write(b"\x40\x02" + body[end:end + 2])
                    self.messages.append(Message(body[2:end].decode(), body[end + (2 if kind & 6 else 0):].decode(),
                                                 bool(kind & 1), tuple(login)))
        except (asyncio.IncompleteReadError, ConnectionError):
            writer.close()

    @staticmethod
    def texts(data):
        while data:
            end = 2 + int.from_bytes(data[:2])
            yield data[2:end].decode()
            data = data[end:]


class AddOnEnded(AssertionError):
    pass


class AddOnTest(unittest.IsolatedAsyncioTestCase):
    maxDiff = None

    async def asyncSetUp(self):
        self.home, self.broker = HomeAssistant(), Broker()
        self.log = ""
        for service in (self.home, self.broker):
            await service.open()
            self.addAsyncCleanup(service.close)

    async def start(self, *people, wait=True, environment=None, **options):
        """Starts the add-on with these people and options and waits until it listens. An option set to None is missing."""
        options = {"MISCALE_MAC": SCALE, "MQTT_HOST": "127.0.0.1", "MQTT_PORT": self.broker.port, "MQTT_PREFIX": "miscale",
                   "MQTT_USERNAME": "user", "MQTT_PASSWORD": "mqtt-password", "MQTT_RETAIN": True, "MQTT_DISCOVERY": False,
                   "MQTT_DISCOVERY_PREFIX": "homeassistant", "MQTT_TLS_CACERTS": "Path to CA Cert File",
                   "MQTT_TLS_INSECURE": False, "DEBUG_LEVEL": "warning", "USERS": [*(people or (BOB, MARY)), LAST], **options}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file = Path(folder.name, "options.json")
        file.write_text(json.dumps({name: value for name, value in options.items() if value is not None}))
        self.process = await asyncio.create_subprocess_exec(
            sys.executable, "-u", "-B", str(Path(__file__).with_name("run.py")),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, "SUPERVISOR_TOKEN": TOKEN, "TEST_OPTIONS": str(file), "TEST_SUPERVISOR": f"ws://127.0.0.1:{self.home.port}/",
                 **(environment or {})})
        self.reading = asyncio.create_task(self.read(self.process))
        self.addAsyncCleanup(self.stop)
        if wait:
            count = self.home.subscriptions
            await self.until(lambda: self.home.subscriptions > count)

    async def read(self, process):
        async for line in process.stdout:
            self.log += line.decode()

    async def stop(self):
        if self.process.returncode is None:
            self.process.kill()
        await self.reading
        return await self.process.wait()

    async def until(self, condition, seconds=10):
        end = time.monotonic() + seconds
        while not condition():
            if self.reading.done():
                raise AddOnEnded(self.log)
            if time.monotonic() > end:
                self.fail(f"waited in vain\n{self.log}")
            await asyncio.sleep(0.01)

    async def weigh(self, *packets, **changes):
        """Sends the packets, then a last weighing: once that has arrived, all others are done as well."""
        await self.home.advertise(*packets, **changes)
        count = len(self.of("Last"))
        await self.home.advertise(v2(195 + count % 2, day=count % 28 + 1))
        await self.until(lambda: len(self.of("Last")) > count)

    def of(self, name, prefix="miscale"):
        """The values published for a person."""
        return [json.loads(message.payload) for message in self.broker.messages
                if message.topic == f"{prefix}/{name}/weight"]

    def assertValues(self, values, **expected):
        """Compares values of the body. The last digit depends on how the age is calculated from the date of birth."""
        for name, value in expected.items():
            if isinstance(value, float):
                self.assertAlmostEqual(values[name], value, delta=0.3 if name == "basal_metabolism" else 0.02, msg=name)
            else:
                self.assertEqual(values[name], value, name)

    def weights(self):
        """Who got which weight, without the last weighings."""
        found = [(message.topic.split("/")[1], json.loads(message.payload)) for message in self.broker.messages
                 if message.topic.endswith("/weight") and not message.topic.endswith("/Last/weight")]
        return [(name, values["weight"], values["weight_unit"]) for name, values in found]
