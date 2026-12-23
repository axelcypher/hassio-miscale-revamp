"""The formulas. The expected values come from a second implementation of the same formulas (MiScaleLib of openScale)
or are worked out by hand."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "mi-scale/src"))
from body_scales import bodyScales
from Xiaomi_Scale_Body_Metrics import bodyMetrics


def values(sex, age, height, weight, impedance):
    body = bodyMetrics(weight, height, age, sex, impedance)
    return {"fat": body.getFatPercentage(), "water": body.getWaterPercentage(), "bone": body.getBoneMass(),
            "muscle": body.getMuscleMass(), "visceral": body.getVisceralFat(), "protein": body.getProteinPercentage(),
            "metabolism": body.getBMR(), "metabolic age": body.getMetabolicAge()}


class Formulas(unittest.TestCase):
    def check(self, body, **expected):
        found = values(*body)
        for name, value in expected.items():
            self.assertAlmostEqual(found[name.replace("_", " ")], value, delta=0.006, msg=f"{name} of {body}")

    def test_men(self):
        self.check(("male", 30, 180, 72.45, 503), fat=18.69, water=55.78, bone=3.0, muscle=55.91, visceral=9.62,
                   protein=21.39, metabolism=1558.5, metabolic_age=24.68)
        # below 61 kg the body counts as a little fatter
        self.check(("male", 45, 175, 60, 520), fat=14.43, water=58.7, bone=2.66, muscle=48.68, visceral=6.88,
                   protein=22.43, metabolism=1241.79, metabolic_age=24.16)
        self.check(("male", 45, 175, 61, 520), fat=13.59)

    def test_women(self):
        self.check(("female", 52, 165, 58.3, 540), fat=28.3, water=49.19, bone=2.38, muscle=39.42, visceral=1,
                   protein=18.42, metabolism=1071.96, metabolic_age=37.46)
        # above 60 kg, below 50 kg and taller than 160 cm
        self.check(("female", 60, 160, 110, 420), fat=50.03, visceral=16.08)
        self.check(("female", 35, 158, 48, 600), fat=25.69, water=50.98)
        self.check(("female", 35, 168, 48, 600), fat=16.99, water=56.94)

    def test_a_woman_counts_differently_from_fifty(self):
        self.check(("female", 49, 170, 64, 450), fat=32.15, water=48.45)
        self.check(("female", 50, 170, 64, 450), fat=29.14, water=50.59)

    def test_results_stay_within_their_limits(self):
        # like the app of the maker: beyond some limits follows a fixed value, 5000 kcal for example
        self.check(("male", 25, 190, 199, 400), metabolism=5000, bone=8, muscle=120, visceral=21.4,
                   metabolic_age=80)
        self.check(("female", 30, 150, 150, 500), fat=57.55, water=35, protein=5)
        self.check(("female", 30, 120, 200, 500), fat=75)
        self.check(("male", 20, 210, 60, 300), fat=5, water=73.5, visceral=1, metabolic_age=15)

    def test_body_mass_index(self):
        for weight, height, index in ((72.45, 180, 22.36), (12, 50, 48), (15, 160, 10), (190, 140, 90)):
            self.assertAlmostEqual(bodyMetrics(weight, height, 30, "male", 0).getBMI(), index, delta=0.006)


class BodyType(unittest.TestCase):
    """0 to 2: much fat, 3 to 5: normal, 6 to 8: little. In each group few, normal and many muscles."""

    def test_fat_and_muscles_decide(self):
        for sex, *bodies in (("female", (30, 150, 50, 900), (16, 150, 60, 700), (16, 150, 70, 300), (16, 150, 50, 700),
                              (16, 150, 50, 400), (16, 158, 60, 400), (16, 150, 45, 500), (16, 150, 45, 300), (16, 175, 55, 300)),
                             ("male", (45, 150, 50, 900), (16, 150, 60, 700), (16, 150, 70, 300), (16, 150, 50, 900),
                              (16, 150, 55, 300), (16, 150, 65, 300), (16, 150, 45, 700), (16, 150, 45, 300))):
            for expected, (age, height, weight, impedance) in enumerate(bodies):
                self.assertEqual(bodyMetrics(weight, height, age, sex, impedance).getBodyType(), expected, (sex, expected))

    def test_the_limits_for_fat_grow_with_the_age(self):
        for ages, men, women in (((14, 15), (16, 25), (27, 36)), ((16, 17), (16, 25), (28, 37)), ((18, 39), (17, 22), (28, 35)),
                                 ((40, 59), (18, 23), (29, 36)), ((60, 99), (20, 25), (30, 37))):
            for age in ages:
                for sex, (low, high) in (("male", men), ("female", women)):
                    self.assertEqual(tuple(bodyScales(age, 170, sex, 70).getFatPercentageScale()[1:3]), (low, high), (sex, age))

    def test_the_limits_for_muscles_depend_on_the_height(self):
        for sex, height, limits in (("male", 159, [38.5, 46.6]), ("male", 160, [44, 52.5]), ("male", 170, [49.4, 59.5]),
                                    ("female", 149, [29.1, 34.8]), ("female", 150, [32.9, 37.6]), ("female", 160, [36.5, 42.6])):
            self.assertEqual(bodyScales(30, height, sex, 70).getMuscleMassScale(), limits, (sex, height))


if __name__ == "__main__":
    unittest.main()
