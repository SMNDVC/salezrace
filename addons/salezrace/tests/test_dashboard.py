# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError

from .common import BASE_TIME, SalezRaceCase

PAIR_ORDER = [
    ("MU6", "FU6"), ("M6", "F6"), ("M10", "F10"), ("M14", "F14"),
    ("M18", "F18"), ("M30", "F30"), ("M40", "F40"), ("M50", "F50"),
]


class TestDashboard(SalezRaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # M18: five finishers, 20:00 .. 24:00 (the three fastest overall)
        cls.m18 = [
            cls.make_finished_racer(i, racer_no=i, duration_seconds=(20 + i - 1) * 60,
                                    age=20, gender="male")
            for i in range(1, 6)
        ]
        # F30: two finishers, slower (age 35 falls in 30-39)
        cls.f30 = [
            cls.make_finished_racer(10 + i, racer_no=10 + i,
                                    duration_seconds=(30 + i) * 60,
                                    age=35, gender="female")
            for i in range(1, 3)
        ]
        # A racer who started but never finished must not appear
        cls.dnf = cls.make_racer(99, racer_no=99, age=20, gender="male")
        cls.dnf.write({"start_time": BASE_TIME})

    def test_structure_has_all_eight_pairs(self):
        pairs = self.Racer.get_dashboard_data()
        self.assertEqual(len(pairs), 8)
        for pair, (male_cat, female_cat) in zip(pairs, PAIR_ORDER):
            self.assertEqual(pair["male"]["category"], male_cat)
            self.assertEqual(pair["female"]["category"], female_cat)
            self.assertEqual(len(pair["male"]["racers"]), 3)
            self.assertEqual(len(pair["female"]["racers"]), 3)

    def test_age_range_labels(self):
        pairs = self.Racer.get_dashboard_data()
        self.assertEqual(pairs[4]["male"]["age_range"], "18-29")
        self.assertEqual(pairs[5]["female"]["age_range"], "30-39")
        self.assertEqual(pairs[6]["male"]["age_range"], "40-49")
        self.assertEqual(pairs[7]["female"]["age_range"], "50+")
        self.assertEqual(pairs[0]["male"]["age_range"], "< 6")

    def test_top3_per_category_fastest_first(self):
        pairs = self.Racer.get_dashboard_data()
        m18_rows = pairs[4]["male"]["racers"]
        self.assertEqual([r["final_time"] for r in m18_rows],
                         ["20:00", "21:00", "22:00"])

    def test_partial_category_padded_with_empty_rows(self):
        pairs = self.Racer.get_dashboard_data()
        f30_rows = pairs[5]["female"]["racers"]
        self.assertEqual([r.get("final_time") for r in f30_rows[:2]],
                         ["31:00", "32:00"])
        self.assertEqual(f30_rows[2], {})

    def test_overall_top3_annotated(self):
        pairs = self.Racer.get_dashboard_data()
        m18_rows = pairs[4]["male"]["racers"]
        self.assertEqual([r["overall_rank"] for r in m18_rows], [1, 2, 3])
        f30_rows = pairs[5]["female"]["racers"]
        self.assertEqual([r["overall_rank"] for r in f30_rows[:2]], [0, 0])

    def test_unfinished_racers_excluded(self):
        pairs = self.Racer.get_dashboard_data()
        all_names = [
            r.get("first_name")
            for pair in pairs
            for side in ("male", "female")
            for r in pair[side]["racers"]
            if r
        ]
        self.assertNotIn(self.dnf.first_name, all_names)


class TestFinishLog(SalezRaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.racer = cls.make_racer(1, racer_no=7)
        cls.racer.write({"start_time": BASE_TIME})

    def test_log_now_creates_row_with_time(self):
        log_id = self.FinishLog.action_log_now()
        log = self.FinishLog.browse(log_id)
        self.assertTrue(log.time)
        self.assertFalse(log.assigned)

    def test_racer_resolved_from_number(self):
        log = self.FinishLog.create({"time": fields.Datetime.now(),
                                     "racer_no_input": 7})
        self.assertEqual(log.racer_id, self.racer)
        self.assertEqual(log.first_name, self.racer.first_name)

    def test_unknown_number_resolves_to_nothing(self):
        log = self.FinishLog.create({"time": fields.Datetime.now(),
                                     "racer_no_input": 12345})
        self.assertFalse(log.racer_id)

    def test_assign_sets_finish_time_from_log(self):
        stamp = BASE_TIME + timedelta(minutes=18)
        log = self.FinishLog.create({"time": stamp, "racer_no_input": 7})
        log.action_assign()
        self.assertEqual(self.racer.finish_time, stamp)
        self.assertTrue(log.assigned)
        self.assertTrue(log.assigned_time)
        self.assertEqual(self.racer.final_time, "18:00")

    def test_assign_without_racer_rejected(self):
        log = self.FinishLog.create({"time": fields.Datetime.now()})
        with self.assertRaises(UserError):
            log.action_assign()

    def test_assign_to_already_finished_racer_rejected(self):
        self.racer.write({"finish_time": BASE_TIME + timedelta(minutes=20)})
        log = self.FinishLog.create({"time": fields.Datetime.now(),
                                     "racer_no_input": 7})
        with self.assertRaises(UserError):
            log.action_assign()


class TestTimeWizard(SalezRaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.racer = cls.make_racer(1, racer_no=1)

    def test_apply_writes_both_times(self):
        wizard = self.TimeWizard.create({
            "racer_id": self.racer.id,
            "start_time": BASE_TIME,
            "finish_time": BASE_TIME + timedelta(minutes=12, seconds=34),
        })
        wizard.action_apply()
        self.assertEqual(self.racer.start_time, BASE_TIME)
        self.assertEqual(self.racer.final_time, "12:34")

    def test_apply_can_clear_times(self):
        self.racer.write({
            "start_time": BASE_TIME,
            "finish_time": BASE_TIME + timedelta(minutes=5),
        })
        wizard = self.TimeWizard.create({"racer_id": self.racer.id})
        wizard.action_apply()
        self.assertFalse(self.racer.start_time)
        self.assertFalse(self.racer.finish_time)
        self.assertFalse(self.racer.final_time)

    def test_wizard_preview_matches_racer_computation(self):
        wizard = self.TimeWizard.create({
            "racer_id": self.racer.id,
            "start_time": BASE_TIME,
            "finish_time": BASE_TIME + timedelta(minutes=7, seconds=5),
        })
        self.assertEqual(wizard.final_time, "07:05")

    def test_open_time_wizard_action_defaults(self):
        self.racer.write({"start_time": BASE_TIME})
        action = self.racer.action_open_time_wizard()
        self.assertEqual(action["res_model"], "salezrace.racer.time.wizard")
        self.assertEqual(action["context"]["default_racer_id"], self.racer.id)
