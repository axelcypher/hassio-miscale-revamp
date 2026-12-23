import contextlib
import json
import unittest

from addon import BOB, MARY, SCALE, V2, AddOnEnded, AddOnTest, bug, event, person, v1, v2


class Packets(AddOnTest):
    async def test_packets_recorded_from_real_scales(self):
        # from the tests of https://github.com/theengs/decoder
        await self.start(person("Ann", 50, 70), person("Bob", 70, 100), person("Cid", 130, 150))
        await self.weigh(*map(bytes.fromhex, (
            "223e30e607020e10293a",        # without electrodes: 61.75 kg
            "0224e607020e10293a00009a38",  # with electrodes: 72.45 kg, impedance not measured yet
            "0226e607020e10293af7019a38",  # 72.45 kg, 503 Ohm
            "a37233e607020e10293a",        # 131.7 lb, after stepping off
            "0326e607020e10293af701f136",  # 140.65 lb, 503 Ohm
        )))
        self.assertEqual(self.weights(), [("Ann", 61.75, "kg"), ("Bob", 72.45, "kg"), ("Bob", 72.45, "kg"),
                                          ("Cid", 131.7, "lbs"), ("Cid", 140.65, "lbs")])
        self.assertEqual([values.get("impedance") for values in self.of("Bob") + self.of("Cid")], [None, 503, None, 503])

    async def test_one_weighing_gives_the_weight_at_once_and_the_body_values_with_the_impedance(self):
        await self.start()
        await self.weigh(v2(31.2, stable=False), v2(74.8, stable=False), v2(72.45), v2(72.45), v2(72.45, 503),
                         v2(72.45, 503), v2(72.45, 503, removed=True))
        first, second = self.of("Bob")
        at_once = {"weight": 72.45, "weight_unit": "kg", "bmi": 22.36, "basal_metabolism": 1558.5, "visceral_fat": 9.62}
        body = {"lean_body_mass": 59.71, "body_fat": 18.69, "water": 55.78, "bone_mass": 3.0, "muscle_mass": 55.91,
                "protein": 21.39, "body_type": "Balanced", "metabolic_age": 25, "impedance": 503}
        self.assertEqual(list(first), [*at_once, "timestamp"])
        self.assertValues(first, **at_once)
        self.assertEqual(list(second), [*at_once, *body, "timestamp"])
        self.assertValues(second, **at_once, **body)

    async def test_the_scale_without_electrodes_only_gives_what_needs_no_impedance(self):
        await self.start()
        await self.weigh(v1(60.1, stable=False), v1(72.45), v1(72.45, removed=True))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])
        self.assertNotIn("body_fat", self.of("Bob")[0])

    async def test_pounds_and_jin_are_converted_for_the_body_values_only(self):
        await self.start(person("Bob", 130, 170))
        await self.weigh(v1(159.72, "lbs", removed=True), v1(144.9, "jin", removed=True), v2(159.73, unit="lbs"))
        self.assertEqual(self.weights(), [("Bob", 159.72, "lbs"), ("Bob", 144.9, "jin"), ("Bob", 159.73, "lbs")])
        self.assertEqual([values["bmi"] for values in self.of("Bob")], [22.36] * 3)

    @bug("HM-7: the scale without electrodes, set to pounds or jin: the settled weight is ignored while standing on it")
    async def test_settled_pounds(self):
        await self.start(person("Bob", 130, 170))
        await self.weigh(bytes.fromhex("237233e607020e10293a"), v1(144.9, "jin"))
        self.assertEqual(self.weights(), [("Bob", 131.7, "lbs"), ("Bob", 144.9, "jin")])

    @bug("HM-7: the scale without electrodes, set to pounds or jin: values that still move are published")
    async def test_moving_pounds(self):
        await self.start(person("Bob", 130, 170))
        await self.weigh(v1(135.5, "lbs", stable=False), v1(141.1, "jin", stable=False))
        self.assertEqual(self.weights(), [])

    async def test_things_on_the_scale_are_nobody(self):
        await self.start(person("Tom", 1, 30))
        await self.weigh(*map(bytes.fromhex, ("0624e607020e10293a0000f00a", "0724e607020e10293a0000f00a",
                                              "62f00ae607020e10293a", "63f00ae607020e10293a")))
        self.assertEqual(self.weights(), [])

    async def test_other_devices_are_ignored(self):
        await self.start()
        await self.weigh(v2(72.45), address="AA:BB:CC:00:11:23")
        self.assertEqual(self.weights(), [])

    async def test_the_address_may_be_written_either_way(self):
        await self.start(MISCALE_MAC="aa:bb:cc:00:11:22")
        await self.weigh(v2(72.45))
        await self.home.advertise(v2(73.45), address="aa:bb:cc:00:11:22")
        await self.weigh()
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg"), ("Bob", 73.45, "kg")])

    async def test_broken_packets_are_skipped(self):
        await self.start()
        for service_data in ({}, None, {V2: ""}, {V2: "0226e6"}, {V2: "no hex"}, {V2: None},
                             {"0000180f-0000-1000-8000-00805f9b34fb": "64"}):
            await self.home.advertise(b"", service_data=service_data)
        await self.weigh(v2(72.45))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])
        self.assertEqual(self.home.subscriptions, 1)

    async def test_other_messages_of_home_assistant_are_skipped(self):
        await self.start()
        for message in (event(remove=[{"address": SCALE}]), {"id": 1, "type": "pong"}):
            await self.home.send(message)
        await self.weigh(v2(72.45))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])
        self.assertEqual(self.home.subscriptions, 1)

    @bug("HM-5: two measurements with the same sum of weight and impedance count as one")
    async def test_same_sum(self):
        await self.start()
        await self.weigh(v2(72.45, 480), v2(73.45, 479))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg"), ("Bob", 73.45, "kg")])

    @bug("HM-5: the same weight again the next day is no new measurement")
    async def test_same_weight_later(self):
        await self.start()
        await self.home.advertise(v2(72.45, day=1))
        await self.weigh(v2(72.45, day=2), ago=-24 * 3600)
        self.assertEqual(len(self.of("Bob")), 2)


class People(AddOnTest):
    async def test_the_weight_decides_who_it_is(self):
        await self.start()
        await self.weigh(v2(64.95, 540), v2(65.05, 503), v2(45.05), v2(89.95))
        self.assertEqual([name for name, *_ in self.weights()], ["Mary", "Bob", "Mary", "Bob"])

    async def test_every_person_is_calculated_with_their_own_data(self):
        await self.start()
        await self.weigh(v2(58.3, 540))
        self.assertValues(self.of("Mary")[0], weight=58.3, bmi=21.41, basal_metabolism=1071.96, visceral_fat=1.0,
                          lean_body_mass=49.05, body_fat=28.3, water=49.19, bone_mass=2.38, muscle_mass=39.42,
                          protein=18.42, body_type="Balanced-skinny", metabolic_age=37, impedance=540)

    async def test_of_two_people_with_the_same_range_the_first_gets_it(self):
        await self.start(BOB, person("Ben", 60, 80), MARY)
        await self.weigh(v2(72.45), v2(62.45))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg"), ("Ben", 62.45, "kg")])

    async def test_a_weight_that_fits_nobody_goes_to_nobody(self):
        await self.start()
        await self.weigh(v2(44.95), v2(95), v2(40, 503), v2(72.45))
        self.assertEqual(self.weights(), [("Bob", 72.45, "kg")])

    @bug("HM-1: a weight that fits nobody is dropped without a word")
    async def test_nobody_is_reported(self):
        await self.start()
        await self.weigh(v2(95))
        await self.stop()
        self.assertRegex(self.log, "(?i)no .*(user|person)")

    @bug("HM-1: a weight exactly on the limit between two people belongs to neither")
    async def test_on_the_limit(self):
        await self.start()
        await self.weigh(v2(65))
        self.assertEqual(len(self.weights()), 1)

    async def reported(self, someone, *packets):
        """True if the log names the person, at the start or when they are weighed."""
        with contextlib.suppress(AddOnEnded):
            await self.start(someone)
            await self.weigh(*packets)
        await self.stop()
        return someone["NAME"] in self.log

    @bug("HM-1: a date of birth that cannot be read stops all values of the person without a word")
    async def test_date_of_birth(self):
        self.assertTrue(await self.reported(person("Ada", 45, 65, DOB="01.01.1990"), v2(58.3), v2(58.3, 540)))

    @bug("HM-1: SEX other than male or female stops the body values of the person without a word")
    async def test_sex(self):
        self.assertTrue(await self.reported(person("Ada", 45, 65, sex="f"), v2(58.3), v2(58.3, 540)))

    @bug("HM-1: SEX other than male or female is calculated as male until the impedance is there")
    async def test_wrong_values(self):
        with contextlib.suppress(AddOnEnded):
            await self.start(person("Ada", 45, 65, sex="f", height=165, age=52))
            await self.weigh(v2(58.3))
        for values in self.of("Ada"):
            self.assertValues(values, basal_metabolism=1071.96)

    @bug("HM-1: below 10 kg there is not even a weight, though the example options have a baby from 1 to 20 kg")
    async def test_baby(self):
        await self.start(person("Baby Sally", 1, 20, sex="female", height=50, age=1))
        await self.weigh(v2(8.5))
        self.assertEqual(self.weights(), [("Baby Sally", 8.5, "kg")])

    async def test_impossible_values_do_not_stop_the_add_on(self):
        await self.start(person("Tom", 1, 20), person("Tim", 200, 300), person("Old", 100, 110, age=120), BOB)
        await self.weigh(v2(8.5), v2(201), v2(105), v2(72.45, 3001), v2(73.45, 503))
        self.assertEqual(self.of("Bob")[-1]["impedance"], 503)

    async def test_capital_letters_in_sex_do_not_matter(self):
        await self.start(person("Mary", 45, 65, sex="Female", height=165, age=52))
        await self.weigh(v2(58.3, 540))
        self.assertValues(self.of("Mary")[0], body_fat=28.3)


class Messages(AddOnTest):
    async def test_go_to_the_broker_with_the_login_and_stay_there(self):
        await self.start()
        await self.weigh(v2(72.45))
        message = self.broker.messages[0]
        self.assertEqual((message.topic, message.retain, message.login),
                         ("miscale/Bob/weight", True, ("user", "mqtt-password")))

    async def test_do_not_stay_if_retain_is_off(self):
        await self.start(MQTT_RETAIN=False)
        await self.weigh(v2(72.45))
        self.assertFalse(self.broker.messages[0].retain)

    async def test_go_to_the_topic_with_the_chosen_prefix(self):
        await self.start(MQTT_PREFIX="bath/scale")
        await self.home.advertise(v2(72.45))
        await self.until(lambda: self.broker.messages)
        self.assertEqual(self.broker.messages[0].topic, "bath/scale/Bob/weight")
        self.assertEqual(json.loads(self.broker.messages[0].payload)["weight"], 72.45)


if __name__ == "__main__":
    unittest.main()
