# -*- coding: utf-8 -*-
"""Property-style invariants that must hold regardless of dataset shape.

Where the golden-fixture test pins one exact scenario, these tests hammer the
same code paths with randomized-but-reproducible datasets to catch behavior
drift that a single-scenario snapshot would miss.
"""
import random
from datetime import timedelta

from odoo.exceptions import ValidationError

from .common import BASE_TIME, SalezRaceCase

AGE_BUCKETS = [
    (0, 5, "U6"), (6, 9, "6"), (10, 13, "10"), (14, 17, "14"),
    (18, 29, "18"), (30, 39, "30"), (40, 49, "40"), (50, 120, "50"),
]


def _expected_bucket(age):
    for lo, hi, code in AGE_BUCKETS:
        if lo <= age <= hi:
            return code
    return "45"


class TestNumberingInvariants(SalezRaceCase):
    def test_smallest_fill_is_smallest_free_positive(self):
        rng = random.Random(42)
        # Seed with random reserved numbers
        reserved = rng.sample(range(1, 60), 20)
        for i, n in enumerate(reserved):
            self.make_racer(i, racer_no=n)
        # Add 15 unnumbered
        newcomers = self.Racer.create(
            [self.racer_vals(1000 + i) for i in range(15)]
        )
        newcomers.action_assign_smallest_numbers()

        assigned = sorted(newcomers.mapped("racer_no"))
        # Every assigned number is positive and not in reserved
        self.assertTrue(all(n > 0 for n in assigned))
        self.assertFalse(set(assigned) & set(reserved))
        # And is the 15 smallest positive integers not in reserved
        pool = [n for n in range(1, 200) if n not in set(reserved)][:15]
        self.assertEqual(assigned, pool)

    def test_smallest_fill_is_deterministic_by_id(self):
        newcomers = self.Racer.create(
            [self.racer_vals(i) for i in range(30)]
        )
        newcomers.action_assign_smallest_numbers()
        by_id = newcomers.sorted("id")
        self.assertEqual(by_id.mapped("racer_no"), list(range(1, 31)))

    def test_next_max_never_reassigns_existing(self):
        self.make_racer(1, racer_no=100)
        newcomers = self.Racer.create(
            [self.racer_vals(i) for i in range(5)]
        )
        newcomers.action_assign_number()
        nums = sorted(newcomers.mapped("racer_no"))
        self.assertEqual(nums, [101, 102, 103, 104, 105])

    def test_positive_numbers_globally_unique(self):
        # brute force check across many creations
        rng = random.Random(7)
        numbers = rng.sample(range(1, 500), 200)
        self.Racer.create(
            [self.racer_vals(i, racer_no=n) for i, n in enumerate(numbers)]
        )
        # any duplicate must raise
        with self.assertRaises(ValidationError):
            self.make_racer(9999, racer_no=numbers[0])


class TestCategoryInvariants(SalezRaceCase):
    def test_all_ages_0_to_100_bucket_correctly(self):
        # Create one per age × gender and check computed category
        for age in range(0, 101):
            for gender in ("male", "female"):
                r = self.make_racer(age * 2 + (0 if gender == "male" else 1),
                                    age=age, gender=gender)
                if age == 0:
                    # Documented: age 0 is falsy → no category
                    self.assertFalse(
                        r.category,
                        "age 0 should have no category, got %r" % r.category,
                    )
                else:
                    prefix = "M" if gender == "male" else "F"
                    expected = prefix + _expected_bucket(age)
                    self.assertEqual(
                        r.category, expected,
                        "age %d %s -> %r (expected %s)" % (
                            age, gender, r.category, expected,
                        ),
                    )


class TestFinalTimeInvariants(SalezRaceCase):
    def test_random_durations_render_mm_ss_and_subtract_pauses(self):
        rng = random.Random(19)
        specs = []
        for i in range(50):
            dur = rng.randint(60, 5000)  # 1..83 min
            pause_valid = rng.randint(0, min(dur - 1, 500))
            pause_invalid = rng.randint(0, 500)  # ignored
            specs.append((i, dur, pause_valid, pause_invalid))

        for i, dur, valid, invalid in specs:
            racer = self.make_finished_racer(
                i, racer_no=i + 1, duration_seconds=dur,
            )
            if valid:
                self.PauseLog.create({
                    "racer_id": racer.id, "checkpoint_id": self.cp1.id,
                    "start_time": BASE_TIME,
                    "end_time": BASE_TIME + timedelta(seconds=valid),
                })
            if invalid:
                self.PauseLog.create({
                    "racer_id": racer.id, "checkpoint_id": self.cp2.id,
                    "start_time": BASE_TIME,
                    "end_time": BASE_TIME + timedelta(seconds=invalid),
                    "is_invalid": True,
                })
            net = dur - valid
            expected = "%02d:%02d" % divmod(net, 60)
            self.assertEqual(
                racer.final_time, expected,
                "dur=%d valid_pause=%d invalid_pause=%d -> %r (expected %s)"
                % (dur, valid, invalid, racer.final_time, expected),
            )
            self.assertEqual(racer.total_pause_time, valid)


class TestDashboardInvariants(SalezRaceCase):
    def test_ordering_ascending_within_each_category(self):
        # Give each category 6 finishers with random durations
        rng = random.Random(3)
        seq = 0
        for prefix in ("M", "F"):
            gender = "male" if prefix == "M" else "female"
            for lo, hi, _code in AGE_BUCKETS:
                age = lo if lo > 0 else 3
                for _ in range(6):
                    seq += 1
                    self.make_finished_racer(
                        seq, racer_no=seq,
                        duration_seconds=rng.randint(900, 3600),
                        age=age, gender=gender,
                    )
        pairs = self.Racer.get_dashboard_data()
        self.assertEqual(len(pairs), 8)
        for pair in pairs:
            for side in ("male", "female"):
                rows = [r for r in pair[side]["racers"] if r]
                self.assertEqual(len(rows), 3)
                times = [r["final_time"] for r in rows]
                self.assertEqual(times, sorted(times),
                                 "not sorted: %s" % times)

    def test_only_finished_racers_appear(self):
        started_not_finished = self.make_racer(
            1, racer_no=1, age=25, gender="male",
        )
        started_not_finished.write({"start_time": BASE_TIME})
        finished = self.make_finished_racer(
            2, racer_no=2, duration_seconds=600, age=25, gender="male",
        )
        pairs = self.Racer.get_dashboard_data()
        names = [
            row.get("first_name")
            for pair in pairs
            for side in ("male", "female")
            for row in pair[side]["racers"]
            if row
        ]
        self.assertIn(finished.first_name, names)
        self.assertNotIn(started_not_finished.first_name, names)

    def test_overall_top3_annotation_is_exclusive(self):
        # Build 5 finishers in one category
        for i in range(5):
            self.make_finished_racer(
                i, racer_no=i + 1,
                duration_seconds=600 + i * 5,
                age=25, gender="male",
            )
        pairs = self.Racer.get_dashboard_data()
        ranks = [r.get("overall_rank")
                 for pair in pairs
                 for side in ("male", "female")
                 for r in pair[side]["racers"]
                 if r]
        # Exactly 1,2,3 as top ranks; everything else 0
        self.assertEqual(sorted([r for r in ranks if r]), [1, 2, 3])
        self.assertEqual(len(ranks) - 3, ranks.count(0))
