# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError

from .common import BASE_TIME, SalezRaceCase


class TestPause(SalezRaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.racer = cls.make_racer(1, racer_no=1)
        cls.racer.write({"start_time": BASE_TIME})

    def test_pause_start_creates_active_log(self):
        self.racer.action_pause_start(self.cp1.id)
        log = self.racer.active_pause_log_id
        self.assertTrue(log)
        self.assertEqual(log.checkpoint_id, self.cp1)
        self.assertTrue(log.start_time)
        self.assertFalse(log.end_time)
        self.assertEqual(log.user_id, self.env.user)

    def test_double_pause_start_rejected(self):
        self.racer.action_pause_start(self.cp1.id)
        with self.assertRaises(UserError):
            self.racer.action_pause_start(self.cp2.id)

    def test_pause_end_sets_end_time_and_duration(self):
        self.racer.action_pause_start(self.cp1.id)
        log = self.racer.active_pause_log_id
        log.write({"start_time": fields.Datetime.now() - timedelta(seconds=30)})
        self.racer.action_pause_end()
        self.assertTrue(log.end_time)
        self.assertFalse(self.racer.active_pause_log_id)
        self.assertGreaterEqual(log.duration, 30)

    def test_pause_end_without_active_rejected(self):
        with self.assertRaises(UserError):
            self.racer.action_pause_end()

    def test_pause_revert_deletes_log(self):
        self.racer.action_pause_start(self.cp1.id)
        log_id = self.racer.active_pause_log_id.id
        self.racer.action_pause_revert()
        self.assertFalse(self.PauseLog.browse(log_id).exists())
        self.assertFalse(self.racer.active_pause_log_id)

    def test_pause_revert_without_active_rejected(self):
        with self.assertRaises(UserError):
            self.racer.action_pause_revert()

    def test_only_starter_can_end_pause(self):
        racer_a = self.racer.with_user(self.user_pause_a)
        racer_a.action_pause_start(self.cp1.id)
        with self.assertRaises(UserError):
            self.racer.with_user(self.user_pause_b).action_pause_end()
        racer_a.action_pause_end()
        self.assertFalse(self.racer.active_pause_log_id)

    def test_only_starter_can_revert_pause(self):
        racer_a = self.racer.with_user(self.user_pause_a)
        racer_a.action_pause_start(self.cp1.id)
        with self.assertRaises(UserError):
            self.racer.with_user(self.user_pause_b).action_pause_revert()
        racer_a.action_pause_revert()

    def test_pause_state_payload(self):
        state = self.racer.action_pause_start(self.cp1.id)
        self.assertEqual(state["id"], self.racer.id)
        self.assertEqual(state["racer_no"], 1)
        self.assertTrue(state["active_pause_log_id"])

    def test_total_pause_time_sums_multiple_checkpoints(self):
        for cp, seconds in [(self.cp1, 20), (self.cp2, 40)]:
            self.PauseLog.create({
                "racer_id": self.racer.id,
                "checkpoint_id": cp.id,
                "start_time": BASE_TIME,
                "end_time": BASE_TIME + timedelta(seconds=seconds),
            })
        self.assertEqual(self.racer.total_pause_time, 60)

    def test_total_pause_time_ignores_invalid_logs(self):
        self.PauseLog.create({
            "racer_id": self.racer.id,
            "checkpoint_id": self.cp1.id,
            "start_time": BASE_TIME,
            "end_time": BASE_TIME + timedelta(seconds=50),
            "is_invalid": True,
        })
        self.assertEqual(self.racer.total_pause_time, 0)

    def test_open_pause_contributes_zero_duration(self):
        self.racer.action_pause_start(self.cp1.id)
        self.assertEqual(self.racer.active_pause_log_id.duration, 0)
        self.assertEqual(self.racer.total_pause_time, 0)

    def test_invalidate_logs_only_for_checkpoint(self):
        log1 = self.PauseLog.create({
            "racer_id": self.racer.id,
            "checkpoint_id": self.cp1.id,
            "start_time": BASE_TIME,
            "end_time": BASE_TIME + timedelta(seconds=10),
        })
        log2 = self.PauseLog.create({
            "racer_id": self.racer.id,
            "checkpoint_id": self.cp2.id,
            "start_time": BASE_TIME,
            "end_time": BASE_TIME + timedelta(seconds=10),
        })
        self.racer.action_invalidate_logs(self.cp1.id)
        self.assertTrue(log1.is_invalid)
        self.assertFalse(log2.is_invalid)

    def test_custom_time_supersedes_checkpoint_logs(self):
        self.PauseLog.create({
            "racer_id": self.racer.id,
            "checkpoint_id": self.cp1.id,
            "start_time": BASE_TIME,
            "end_time": BASE_TIME + timedelta(seconds=100),
        })
        self.racer.action_custom_time(self.cp1.id, 33)
        logs = self.PauseLog.search([("racer_id", "=", self.racer.id)])
        custom = logs.filtered("is_custom")
        self.assertEqual(len(custom), 1)
        self.assertEqual(custom.duration, 33)
        self.assertTrue((logs - custom).mapped("is_invalid"))
        self.assertEqual(self.racer.total_pause_time, 33)

    def test_cron_removes_stale_open_pauses_only(self):
        now = fields.Datetime.now()
        stale_open = self.PauseLog.create({
            "racer_id": self.racer.id,
            "checkpoint_id": self.cp1.id,
            "start_time": now - timedelta(minutes=5),
        })
        fresh_open = self.PauseLog.create({
            "racer_id": self.racer.id,
            "checkpoint_id": self.cp2.id,
            "start_time": now,
        })
        old_closed = self.PauseLog.create({
            "racer_id": self.racer.id,
            "checkpoint_id": self.cp1.id,
            "start_time": now - timedelta(minutes=10),
            "end_time": now - timedelta(minutes=9),
        })
        self.PauseLog._cron_revert_old_pauses()
        self.assertFalse(stale_open.exists())
        self.assertTrue(fresh_open.exists())
        self.assertTrue(old_closed.exists())

    def test_show_pause_logs_action_domain(self):
        action = self.racer.action_show_pause_logs()
        self.assertEqual(action["res_model"], "salezrace.pause.log")
        self.assertIn(("racer_id", "=", self.racer.id), action["domain"])
