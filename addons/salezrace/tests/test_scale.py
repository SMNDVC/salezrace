# -*- coding: utf-8 -*-
"""Full-race simulation at double the expected load (400 racers)."""
from datetime import timedelta

from odoo.exceptions import ValidationError

from .common import BASE_TIME, SalezRaceCase

RACER_COUNT = 400
# Ages cycle through every bucket; gender flips every full age cycle so
# all 16 categories are represented.
AGES = [3, 7, 11, 15, 20, 35, 45, 55]
ALL_CATEGORIES = [
    "MU6", "M6", "M10", "M14", "M18", "M30", "M40", "M50",
    "FU6", "F6", "F10", "F14", "F18", "F30", "F40", "F50",
]


class TestScale400(SalezRaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        n_ages = len(AGES)
        vals_list = [
            cls.racer_vals(
                i,
                age=AGES[i % n_ages],
                gender="male" if (i // n_ages) % 2 == 0 else "female",
            )
            for i in range(RACER_COUNT)
        ]
        cls.racers = cls.Racer.create(vals_list)

    def _run_race(self):
        """Assign numbers, start everyone, finish with distinct durations."""
        self.racers.action_assign_smallest_numbers()
        self.racers.write({"start_time": BASE_TIME})
        for i, racer in enumerate(self.racers.sorted("id")):
            racer.write({
                "finish_time": BASE_TIME + timedelta(seconds=900 + i),
            })

    def test_batch_creation(self):
        self.assertEqual(len(self.racers), RACER_COUNT)
        self.assertEqual(set(self.racers.mapped("racer_no")), {0})

    def test_all_categories_represented(self):
        self.assertEqual(set(self.racers.mapped("category")), set(ALL_CATEGORIES))

    def test_number_assignment_unique_and_complete(self):
        self.racers.action_assign_smallest_numbers()
        numbers = self.racers.mapped("racer_no")
        self.assertEqual(sorted(numbers), list(range(1, RACER_COUNT + 1)))
        # Deterministic: ordered by id
        self.assertEqual(self.racers.sorted("id").mapped("racer_no"),
                         list(range(1, RACER_COUNT + 1)))

    def test_sequential_assignment_continues_after_400(self):
        self.racers.action_assign_smallest_numbers()
        latecomers = self.Racer.create(
            [self.racer_vals(1000 + i) for i in range(10)]
        )
        latecomers.action_assign_number()
        self.assertEqual(sorted(latecomers.mapped("racer_no")),
                         list(range(RACER_COUNT + 1, RACER_COUNT + 11)))

    def test_duplicate_number_rejected_at_scale(self):
        self.racers.action_assign_smallest_numbers()
        with self.assertRaises(ValidationError):
            self.make_racer(9999, racer_no=200)

    def test_name_search_by_number_at_scale(self):
        self.racers.action_assign_smallest_numbers()
        target = self.racers.filtered(lambda r: r.racer_no == 250)
        results = self.Racer.name_search("250")
        self.assertIn(target.id, [r[0] for r in results])

    def test_full_race_every_racer_gets_final_time(self):
        self._run_race()
        self.assertTrue(all(self.racers.mapped("final_time")))
        by_id = self.racers.sorted("id")
        self.assertEqual(by_id[0].final_time, "15:00")   # 900 s
        self.assertEqual(by_id[59].final_time, "15:59")  # 959 s
        self.assertEqual(by_id[60].final_time, "16:00")  # 960 s
        self.assertEqual(by_id[-1].final_time, "21:39")  # 1299 s

    def test_dashboard_at_scale(self):
        self._run_race()
        pairs = self.Racer.get_dashboard_data()
        self.assertEqual(len(pairs), 8)

        all_rows = []
        for pair in pairs:
            for side in ("male", "female"):
                rows = pair[side]["racers"]
                self.assertEqual(len(rows), 3)
                # Every category has >= 3 finishers at this load: no padding
                self.assertTrue(all(rows))
                times = [r["final_time"] for r in rows]
                self.assertEqual(times, sorted(times))
                all_rows.extend(rows)

        # The three fastest overall carry ranks 1..3, everyone else 0.
        ranked = sorted(
            (r for r in all_rows if r["overall_rank"]),
            key=lambda r: r["overall_rank"],
        )
        self.assertEqual([r["overall_rank"] for r in ranked], [1, 2, 3])
        self.assertEqual([r["final_time"] for r in ranked],
                         ["15:00", "15:01", "15:02"])

    def test_pauses_at_scale_recompute_final_times(self):
        self._run_race()
        by_id = self.racers.sorted("id")
        paused = by_id[:50]
        self.PauseLog.create([
            {
                "racer_id": racer.id,
                "checkpoint_id": self.cp1.id,
                "start_time": BASE_TIME + timedelta(seconds=60),
                "end_time": BASE_TIME + timedelta(seconds=120),
            }
            for racer in paused
        ])
        self.assertEqual(set(paused.mapped("total_pause_time")), {60.0})
        self.assertEqual(by_id[0].final_time, "14:00")   # 900 - 60
        self.assertEqual(by_id[49].final_time, "14:49")  # 949 - 60
        self.assertEqual(by_id[50].final_time, "15:50")  # 950, untouched
