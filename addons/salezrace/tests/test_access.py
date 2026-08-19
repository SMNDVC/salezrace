# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError

from .common import SalezRaceCase


class TestAccessRights(SalezRaceCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.racer = cls.make_racer(1, racer_no=1)

    # ------------- Registration -------------
    def test_registration_can_create_read_write(self):
        Racer = self.Racer.with_user(self.user_registration)
        racer = Racer.create(self.racer_vals(2))
        self.assertTrue(racer.exists())
        racer.write({"first_name": "Edited"})
        self.assertEqual(racer.first_name, "Edited")
        self.assertTrue(Racer.search([]))

    def test_registration_cannot_unlink(self):
        with self.assertRaises(AccessError):
            self.racer.with_user(self.user_registration).unlink()

    def test_registration_cannot_access_pause_logs(self):
        with self.assertRaises(AccessError):
            self.PauseLog.with_user(self.user_registration).search([])

    def test_registration_cannot_access_checkpoints(self):
        with self.assertRaises(AccessError):
            self.Checkpoint.with_user(self.user_registration).search([])

    def test_registration_cannot_access_time_wizard(self):
        with self.assertRaises(AccessError):
            self.TimeWizard.with_user(self.user_registration).create({
                "racer_id": self.racer.id,
            })

    # ------------- Start/Finish -------------
    def test_start_finish_can_read_and_write(self):
        racer = self.racer.with_user(self.user_start_finish)
        racer.action_start()
        self.assertTrue(racer.start_time)
        racer.action_finish_now()
        self.assertTrue(racer.finish_time)

    def test_start_finish_cannot_create(self):
        with self.assertRaises(AccessError):
            self.Racer.with_user(self.user_start_finish).create(self.racer_vals(3))

    def test_start_finish_cannot_unlink(self):
        with self.assertRaises(AccessError):
            self.racer.with_user(self.user_start_finish).unlink()

    def test_start_finish_cannot_access_finish_log_model(self):
        with self.assertRaises(AccessError):
            self.FinishLog.with_user(self.user_start_finish).search([])

    # ------------- Pause -------------
    def test_pause_can_run_pause_workflow(self):
        self.racer.write({"start_time": "2026-08-19 08:00:00"})
        racer = self.racer.with_user(self.user_pause_a)
        racer.action_pause_start(self.cp1.id)
        self.assertTrue(racer.active_pause_log_id)
        racer.action_pause_end()

    def test_pause_can_read_checkpoints_but_not_write(self):
        Checkpoint = self.Checkpoint.with_user(self.user_pause_a)
        self.assertTrue(Checkpoint.search([]))
        with self.assertRaises(AccessError):
            self.cp1.with_user(self.user_pause_a).write({"name": "X"})

    def test_pause_cannot_create_racers(self):
        with self.assertRaises(AccessError):
            self.Racer.with_user(self.user_pause_a).create(self.racer_vals(4))

    def test_pause_cannot_unlink_racers(self):
        with self.assertRaises(AccessError):
            self.racer.with_user(self.user_pause_a).unlink()

    # ------------- Manager -------------
    def test_manager_full_crud_on_racer(self):
        Racer = self.Racer.with_user(self.user_manager)
        racer = Racer.create(self.racer_vals(5))
        racer.write({"first_name": "Boss"})
        racer.unlink()
        self.assertFalse(racer.exists())

    def test_manager_full_crud_on_checkpoint(self):
        Checkpoint = self.Checkpoint.with_user(self.user_manager)
        cp = Checkpoint.create({"name": "Extra", "sequence": 99})
        cp.write({"name": "Extra2"})
        cp.unlink()

    def test_manager_can_use_time_wizard(self):
        wizard = self.TimeWizard.with_user(self.user_manager).create({
            "racer_id": self.racer.id,
            "start_time": "2026-08-19 08:00:00",
            "finish_time": "2026-08-19 08:20:00",
        })
        wizard.action_apply()
        self.assertEqual(self.racer.final_time, "20:00")

    def test_manager_can_access_pause_and_finish_logs(self):
        self.PauseLog.with_user(self.user_manager).search([])
        self.FinishLog.with_user(self.user_manager).search([])

    # ------------- Group wiring -------------
    def test_manager_group_is_standalone(self):
        manager = self.env.ref("salezrace.group_salezrace_manager")
        salezrace_groups = (
            self.env.ref("salezrace.group_salezrace_registration")
            | self.env.ref("salezrace.group_salezrace_start_finish")
            | self.env.ref("salezrace.group_salezrace_pause")
        )
        self.assertFalse(manager.implied_ids & salezrace_groups)

    def test_all_groups_share_category(self):
        category = self.env.ref("salezrace.module_category_salezrace")
        for xmlid in ("group_salezrace_registration", "group_salezrace_start_finish",
                      "group_salezrace_pause", "group_salezrace_manager"):
            self.assertEqual(self.env.ref(f"salezrace.{xmlid}").category_id, category)

    def test_role_field_removed_from_users(self):
        self.assertNotIn("salezrace_role", self.env["res.users"]._fields)
