import asyncio
import json
import logging
import re
import ssl
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from addon import BOB, MARY, SCALE, TOKEN, AddOnTest, Broker, bug, person, v1, v2


class Start(AddOnTest):
    async def ends(self, *people, **options):
        """Starts the add-on, waits for its end and returns the exit code."""
        self.log = ""
        await self.start(*people, wait=False, **options)
        await asyncio.wait_for(self.reading, 10)
        return await self.process.wait()

    async def test_ends_with_a_reason_when_something_important_is_missing(self):
        for option, reason in (("MISCALE_MAC", "MAC Address not provided"), ("MQTT_HOST", "MQTT Host not provided")):
            self.assertNotEqual(await self.ends(**{option: None}), 0)
            self.assertIn(reason, self.log)
        self.assertNotEqual(await self.ends(environment={"TEST_OPTIONS": "/missing.json"}), 0)
        self.assertIn("options.json file missing", self.log)
        await self.ends(environment={"SUPERVISOR_TOKEN": ""})
        self.assertIn("SUPERVISOR_TOKEN is missing", self.log)
        self.assertEqual(self.home.subscriptions, 0)

    async def test_ends_when_the_limits_of_a_person_are_mixed_up(self):
        self.assertNotEqual(await self.ends(BOB, person("Mary", 65, 45)), 0)
        self.assertIn("GT can not be larger than LT", self.log)

    @bug("HM-9: the message about mixed up limits does not say whose they are")
    async def test_whose_limits(self):
        await self.ends(BOB, person("Mary", 65, 45))
        self.assertIn("Mary", self.log)

    async def test_works_with_the_required_options_only(self):
        broker = Broker()
        await broker.open("127.0.0.2", 1883)
        self.addAsyncCleanup(broker.close)
        await self.start(BOB, MQTT_HOST="127.0.0.2", **dict.fromkeys((
            "MQTT_PREFIX", "MQTT_USERNAME", "MQTT_PASSWORD", "MQTT_PORT", "MQTT_RETAIN", "MQTT_DISCOVERY",
            "MQTT_DISCOVERY_PREFIX", "MQTT_TLS_CACERTS", "MQTT_TLS_INSECURE", "DEBUG_LEVEL")))
        await self.home.advertise(v2(72.45))
        await self.until(lambda: len(broker.messages) == 3)
        self.assertEqual([(message.topic, message.retain) for message in broker.messages],
                         [("homeassistant/sensor/miscale/Bob/config", True), ("homeassistant/sensor/miscale/Last/config", True),
                          ("miscale/Bob/weight", True)])

    async def test_the_port_may_be_text(self):
        await self.start(MQTT_PORT=str(self.broker.port))
        await self.weigh(v2(72.45))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])


class Discovery(AddOnTest):
    async def announced(self, *people, **options):
        await self.start(*people, MQTT_DISCOVERY=True, **options)
        return self.broker.messages[:len(people)]

    async def test_every_person_gets_a_sensor_for_the_weight(self):
        messages = await self.announced(BOB, MARY, MQTT_RETAIN=False)
        self.assertEqual([message.topic for message in messages],
                         ["homeassistant/sensor/miscale/Bob/config", "homeassistant/sensor/miscale/Mary/config"])
        self.assertTrue(all(message.retain for message in messages))  # Home Assistant may start later
        await self.home.advertise(v2(72.45))
        await self.until(lambda: self.of("Bob"))
        sensor = json.loads(messages[0].payload)
        self.assertEqual((sensor["name"], sensor["state_class"]), ("Bob Weight", "measurement"))
        self.assertEqual(sensor["value_template"].replace(" ", ""), "{{value_json.weight}}")
        self.assertEqual({sensor["state_topic"], sensor["json_attributes_topic"]}, {self.broker.messages[-1].topic})

    async def test_uses_the_chosen_prefixes(self):
        message, = await self.announced(BOB, MQTT_PREFIX="bath", MQTT_DISCOVERY_PREFIX="ha")
        self.assertEqual(message.topic, "ha/sensor/bath/Bob/config")
        self.assertEqual(json.loads(message.payload)["state_topic"], "bath/Bob/weight")

    async def test_can_be_turned_off(self):
        await self.start(MQTT_DISCOVERY=False)
        await self.weigh(v2(72.45))
        self.assertEqual(self.broker.messages[0].topic, "miscale/Bob/weight")

    @bug("HM-6: Home Assistant ignores the sensor of a person whose name has a space or an umlaut")
    async def test_topic(self):
        for message in await self.announced(person("Baby Sally", 1, 20), person("Jörg", 70, 90)):
            # what Home Assistant accepts: homeassistant/components/mqtt/discovery.py, TOPIC_MATCHER
            self.assertRegex(message.topic, r"^homeassistant/sensor/([a-zA-Z0-9_-]+/)?[a-zA-Z0-9_-]+/config$")

    @bug("HM-6: a quotation mark in the name breaks the message")
    async def test_quotation_mark(self):
        message, = await self.announced(person('Bob "B"', 70, 90))
        self.assertEqual(json.loads(message.payload)["name"], 'Bob "B" Weight')


class Connection(AddOnTest):
    async def test_a_wrong_token_gets_nothing_and_is_tried_again(self):
        await self.start(wait=False, environment={"SUPERVISOR_TOKEN": "wrong"})
        await self.until(lambda: self.home.refused > 1 and "authentication failed" in self.log)
        self.assertEqual(self.home.subscriptions, 0)

    async def test_waits_for_home_assistant_and_its_bluetooth(self):
        await self.home.close()
        self.home.knows_bluetooth = False
        await self.start(wait=False)
        await self.until(lambda: "connection failed" in self.log)
        await self.home.open(self.home.port)
        await self.until(lambda: self.home.refused)
        self.home.knows_bluetooth = True
        await self.until(lambda: self.home.subscriptions)
        await self.weigh(v2(72.45))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])

    async def test_goes_on_after_a_restart_of_home_assistant_without_repeating_the_last_weight(self):
        await self.start()
        await self.home.advertise(v2(72.45, 503))
        await self.until(lambda: self.of("Bob"))
        await self.home.disconnect()
        await self.until(lambda: self.home.subscriptions == 2)
        await self.weigh(v2(73.45, 503))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg"), ("Bob", 73.45, "kg")])

    async def test_the_message_has_the_time_of_the_weighing(self):
        await self.start(environment={"TZ": "UTC0"})
        await self.weigh(v2(72.45), v1(73.45))
        for values in self.of("Bob"):
            self.assertAlmostEqual(datetime.fromisoformat(values["timestamp"]).timestamp(), time.time(), delta=5)

    @bug("HM-3: the time is off by the time zone")
    async def test_time_zone(self):
        await self.start(environment={"TZ": "CET-1CEST,M3.5.0,M10.5.0/3"})
        await self.weigh(v2(72.45))
        self.assertAlmostEqual(datetime.fromisoformat(self.of("Bob")[0]["timestamp"]).timestamp(), time.time(), delta=5)

    @bug("HM-3: after a restart of the add-on the last weight is published again as if it were new")
    async def test_old_weight(self):
        await self.home.advertise(v2(72.45, 503), ago=7200)
        await self.start(environment={"TZ": "UTC0"})
        await self.weigh()
        for values in self.of("Bob"):
            self.assertAlmostEqual(datetime.fromisoformat(values["timestamp"]).timestamp(), time.time() - 7200, delta=60)


class BrokerTrouble(AddOnTest):
    async def test_a_broker_that_is_away_does_not_stop_the_add_on(self):
        await self.start()
        self.broker.refuse = True
        await self.home.advertise(v2(72.45))
        await self.until(lambda: "Could not publish" in self.log)
        self.broker.refuse = False
        await self.weigh(v2(73.45))
        self.assertIn(("Bob", 73.45, "kg"), self.weights())

    @bug("HM-2: a weight is lost if the broker is away for a moment, though the scale repeats it")
    async def test_lost_weight(self):
        await self.start()
        self.broker.refuse = True
        await self.home.advertise(v2(72.45, 503))
        await self.until(lambda: self.broker.refused)
        self.broker.refuse = False
        await self.weigh(v2(72.45, 503), v2(72.45, 503), v2(72.45, 503, removed=True))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])

    @bug("HM-2: the add-on ends if the broker is not ready when it starts")
    async def test_broker_starts_later(self):
        self.broker.refuse = True
        await self.start(wait=False, MQTT_DISCOVERY=True)
        await self.until(lambda: self.broker.refused)
        self.broker.refuse = False
        await self.until(lambda: self.home.subscriptions)


class Encryption(AddOnTest):
    async def broker_with_certificate(self, name):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        key, certificate = (str(Path(folder.name, file)) for file in ("key.pem", "cert.pem"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-days", "2", "-subj", "/CN=broker", "-addext", f"subjectAltName={name}", "-keyout", key,
                        "-out", certificate], check=True, capture_output=True)
        logging.getLogger("asyncio").setLevel(logging.CRITICAL)  # no word about refused certificates
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        await self.broker.close()
        await self.broker.open(ssl=context)
        return certificate

    async def test_is_used_with_a_certificate_authority(self):
        await self.start(MQTT_TLS_CACERTS=await self.broker_with_certificate("IP:127.0.0.1"))
        await self.weigh(v2(72.45))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])

    async def test_a_certificate_for_another_name_gets_nothing(self):
        await self.start(MQTT_TLS_CACERTS=await self.broker_with_certificate("DNS:other.example"))
        await self.home.advertise(v2(72.45))
        await self.until(lambda: "Could not publish" in self.log)
        self.assertEqual(self.broker.messages, [])

    @bug("HM-8: MQTT_TLS_INSECURE only counts for the first message after the start")
    async def test_insecure(self):
        await self.start(MQTT_TLS_CACERTS=await self.broker_with_certificate("DNS:other.example"), MQTT_TLS_INSECURE=True)
        await self.home.advertise(v2(72.45), v2(73.45))
        await self.until(lambda: len(self.broker.messages) == 2 or "Could not publish" in self.log)
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg"), ("Bob", 73.45, "kg")])


class Log(AddOnTest):
    async def test_shows_no_values_with_the_shipped_level(self):
        await self.start(DEBUG_LEVEL="error")
        await self.weigh(v2(72.45, 503))
        await self.stop()
        self.assertNotRegex(self.log, r"72\.45|body_fat|Bob")

    @bug("HM-4: without DEBUG_LEVEL, or with a typing error in it, all values of the body are in the log")
    async def test_shows_no_values_by_mistake(self):
        for level in (None, "eror"):
            await self.start(DEBUG_LEVEL=level)
            await self.weigh(v2(72.45, 503))
            await self.stop()
            self.assertNotRegex(self.log, r"72\.45|body_fat")

    async def test_never_shows_password_and_token(self):
        await self.start(DEBUG_LEVEL="debug", MQTT_DISCOVERY=True)
        self.broker.refuse = True
        await self.home.advertise(v2(72.45))
        await self.until(lambda: "Could not publish" in self.log)
        await self.stop()
        self.assertIn(f"MISCALE_MAC read from config: {SCALE}", self.log)
        for secret in ("mqtt-password", TOKEN):
            self.assertNotIn(secret, self.log)

    async def test_the_level_may_be_written_either_way_and_the_start_shows_the_version(self):
        await self.start(DEBUG_LEVEL=" Info ", environment={"ADDON_VERSION": "9.8.7"})
        await self.until(lambda: "Initialization completed" in self.log)
        self.assertRegex(self.log, r"\(INFO\) Starting Xiaomi mi Scale v9\.8\.7")
        self.assertNotIn("(DEBUG)", self.log)
        self.assertEqual(len(re.findall("Starting Xiaomi", self.log)), 1)


if __name__ == "__main__":
    unittest.main()
