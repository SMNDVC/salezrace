# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo.exceptions import UserError, ValidationError

from .common import BASE_TIME, SalezRaceCase


class TestRacerCreation(SalezRaceCase):
    def test_racer_no_defaults_to_zero(self):
        racer = self.make_racer(1)
        self.assertEqual(racer.racer_no, 0)

    def test_racer_no_string_is_coerced_to_int(self):
        racer = self.make_racer(1, racer_no="7")
        self.assertEqual(racer.racer_no, 7)

    def test_negative_racer_no_rejected(self):
        with self.assertRaises(ValidationError):
            self.make_racer(1, racer_no=-1)

    def test_non_integer_racer_no_rejected(self):
        with self.assertRaises(ValidationError):
            self.make_racer(1, racer_no="abc")

    def test_multiple_unassigned_zero_numbers_allowed(self):
        racers = self.Racer.create([self.racer_vals(i) for i in range(1, 6)])
        self.assertEqual(racers.mapped("racer_no"), [0, 0, 0, 0, 0])

    def test_duplicate_positive_number_rejected_on_create(self):
        self.make_racer(1, racer_no=5)
        with self.assertRaises(ValidationError):
            self.make_racer(2, racer_no=5)

    def test_duplicate_positive_number_rejected_in_same_batch(self):
        with self.assertRaises(ValidationError):
            self.Racer.create([
                self.racer_vals(1, racer_no=9),
                self.racer_vals(2, racer_no=9),
            ])

    def test_duplicate_positive_number_rejected_on_write(self):
        self.make_racer(1, racer_no=5)
        other = self.make_racer(2, racer_no=6)
        with self.assertRaises(ValidationError):
            other.write({"racer_no": 5})

    def test_display_name_format(self):
        racer = self.make_racer(1, first_name="John", last_name="Doe", racer_no=42)
        self.assertEqual(racer.name_get()[0][1], "John Doe (#42)")

    def test_search_key_with_number(self):
        racer = self.make_racer(1, first_name="John", last_name="Doe", age=25,
                                gender="male", racer_no=7)
        self.assertEqual(racer.search_key, "John, Doe, 25, Male, #7")

    def test_search_key_without_number(self):
        racer = self.make_racer(1, first_name="Jane", last_name="Roe", age=30,
                                gender="female")
        self.assertEqual(racer.search_key, "Jane, Roe, 30, Female, no racer number")

    def test_search_key_recomputes_on_change(self):
        racer = self.make_racer(1, racer_no=3)
        racer.write({"racer_no": 8, "first_name": "Zed"})
        self.assertIn("Zed", racer.search_key)
        self.assertIn("#8", racer.search_key)

    def test_name_search_by_number(self):
        racer = self.make_racer(1, first_name="Alpha", last_name="Bravo", racer_no=77)
        results = self.Racer.name_search("77")
        self.assertIn(racer.id, [r[0] for r in results])

    def test_name_search_by_name(self):
        racer = self.make_racer(1, first_name="Xylophone", last_name="Q", racer_no=1)
        results = self.Racer.name_search("Xylo")
        self.assertIn(racer.id, [r[0] for r in results])


class TestCategory(SalezRaceCase):
    CASES = [
        (3, "U6"), (5, "U6"),
        (6, "6"), (9, "6"),
        (10, "10"), (13, "10"),
        (14, "14"), (17, "14"),
        (18, "18"), (29, "18"),
        (30, "30"), (39, "30"),
        (40, "40"), (49, "40"),
        (50, "50"), (70, "50"),
    ]

    def test_male_categories_all_boundaries(self):
        for age, bucket in self.CASES:
            racer = self.make_racer(age, age=age, gender="male")
            self.assertEqual(racer.category, f"M{bucket}",
                             f"age {age} male should be M{bucket}")

    def test_female_categories_all_boundaries(self):
        for age, bucket in self.CASES:
            racer = self.make_racer(age, age=age, gender="female")
            self.assertEqual(racer.category, f"F{bucket}",
                             f"age {age} female should be F{bucket}")

    def test_category_recomputes_on_age_change(self):
        racer = self.make_racer(1, age=8, gender="male")
        self.assertEqual(racer.category, "M6")
        racer.write({"age": 40})
        self.assertEqual(racer.category, "M40")

    def test_category_recomputes_on_gender_change(self):
        racer = self.make_racer(1, age=20, gender="male")
        racer.write({"gender": "female"})
        self.assertEqual(racer.category, "F18")

    def test_age_zero_has_no_category(self):
        # Documents current behavior: age 0 is falsy -> no category.
        racer = self.make_racer(1, age=0)
        self.assertFalse(racer.category)

    def test_bucket_code_auto_suggested_and_customizable(self):
        Bucket = self.env["salezrace.age.bucket"]
        self.assertEqual(Bucket.suggest_code(0, 5), "U6")
        self.assertEqual(Bucket.suggest_code(30, 39), "30")
        self.assertEqual(Bucket.suggest_code(50, False), "50")
        # Custom override on an existing bucket recomputes racer categories.
        b30 = Bucket.search([("code", "=", "30")], limit=1)
        self.assertTrue(b30)
        b30.write({"code": "THIRTIES"})
        racer = self.make_racer(900, age=35, gender="male")
        self.assertEqual(racer.category, "MTHIRTIES")
        b30.write({"code": "30"})
        self.assertEqual(racer.category, "M30")


class TestNumbering(SalezRaceCase):
    def test_assign_number_sequential_from_max(self):
        self.make_racer(1, racer_no=10)
        unnumbered = self.Racer.create([self.racer_vals(i) for i in range(2, 5)])
        unnumbered.action_assign_number()
        self.assertEqual(sorted(unnumbered.mapped("racer_no")), [11, 12, 13])

    def test_assign_number_skips_already_numbered(self):
        numbered = self.make_racer(1, racer_no=4)
        batch = numbered | self.make_racer(2)
        batch.action_assign_number()
        self.assertEqual(numbered.racer_no, 4)
        self.assertEqual((batch - numbered).racer_no, 5)

    def test_assign_number_noop_on_all_numbered(self):
        racer = self.make_racer(1, racer_no=1)
        racer.action_assign_number()
        self.assertEqual(racer.racer_no, 1)

    def test_assign_smallest_fills_gaps(self):
        self.make_racer(1, racer_no=1)
        self.make_racer(2, racer_no=3)
        self.make_racer(3, racer_no=5)
        newcomers = self.Racer.create([self.racer_vals(i) for i in range(4, 8)])
        newcomers.action_assign_smallest_numbers()
        self.assertEqual(sorted(newcomers.mapped("racer_no")), [2, 4, 6, 7])

    def test_assign_smallest_deterministic_by_id(self):
        newcomers = self.Racer.create([self.racer_vals(i) for i in range(1, 4)])
        newcomers.action_assign_smallest_numbers()
        by_id = newcomers.sorted("id")
        self.assertEqual(by_id.mapped("racer_no"), [1, 2, 3])

    def test_assign_number_respects_manual_high_number(self):
        self.make_racer(1, racer_no=500)
        racer = self.make_racer(2)
        racer.action_assign_number()
        self.assertEqual(racer.racer_no, 501)

    def test_assign_smallest_ignores_manual_high_number_gap(self):
        self.make_racer(1, racer_no=500)
        racer = self.make_racer(2)
        racer.action_assign_smallest_numbers()
        self.assertEqual(racer.racer_no, 1)


class TestLifecycle(SalezRaceCase):
    def test_start_requires_number(self):
        racer = self.make_racer(1)
        with self.assertRaises(UserError):
            racer.action_start()

    def test_start_sets_time(self):
        racer = self.make_racer(1, racer_no=1)
        racer.action_start()
        self.assertTrue(racer.start_time)

    def test_double_start_rejected(self):
        racer = self.make_racer(1, racer_no=1)
        racer.action_start()
        with self.assertRaises(UserError):
            racer.action_start()

    def test_finish_requires_start(self):
        racer = self.make_racer(1, racer_no=1)
        with self.assertRaises(UserError):
            racer.action_finish_now()

    def test_finish_sets_time_and_final_time(self):
        racer = self.make_racer(1, racer_no=1)
        racer.action_start()
        racer.action_finish_now()
        self.assertTrue(racer.finish_time)
        self.assertTrue(racer.final_time)

    def test_double_finish_rejected(self):
        racer = self.make_racer(1, racer_no=1)
        racer.action_start()
        racer.action_finish_now()
        with self.assertRaises(UserError):
            racer.action_finish_now()

    def test_final_time_format(self):
        racer = self.make_finished_racer(1, racer_no=1, duration_seconds=90)
        self.assertEqual(racer.final_time, "01:30")

    def test_final_time_longer_race(self):
        racer = self.make_finished_racer(1, racer_no=1, duration_seconds=25 * 60 + 7)
        self.assertEqual(racer.final_time, "25:07")

    def test_final_time_empty_without_finish(self):
        racer = self.make_racer(1, racer_no=1)
        racer.write({"start_time": BASE_TIME})
        self.assertFalse(racer.final_time)

    def test_final_time_empty_when_finish_before_start(self):
        racer = self.make_racer(1, racer_no=1)
        racer.write({
            "start_time": BASE_TIME,
            "finish_time": BASE_TIME - timedelta(seconds=10),
        })
        self.assertFalse(racer.final_time)

    def test_final_time_subtracts_valid_pause(self):
        racer = self.make_finished_racer(1, racer_no=1, duration_seconds=600)
        self.PauseLog.create({
            "racer_id": racer.id,
            "checkpoint_id": self.cp1.id,
            "start_time": BASE_TIME + timedelta(seconds=100),
            "end_time": BASE_TIME + timedelta(seconds=145),
        })
        self.assertEqual(racer.total_pause_time, 45)
        self.assertEqual(racer.final_time, "09:15")

    def test_revert_finish_clears_final_time(self):
        racer = self.make_finished_racer(1, racer_no=1, duration_seconds=60)
        racer.write({"finish_time": False})
        self.assertFalse(racer.final_time)
