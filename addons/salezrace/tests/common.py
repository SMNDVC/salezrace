# -*- coding: utf-8 -*-
from datetime import datetime, timedelta

from odoo.tests import TransactionCase

BASE_TIME = datetime(2026, 8, 19, 8, 0, 0)


class SalezRaceCase(TransactionCase):
    """Shared fixtures: models, checkpoints, and one user per role."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Racer = cls.env["salezrace.racer"]
        cls.PauseLog = cls.env["salezrace.pause.log"]
        cls.Checkpoint = cls.env["salezrace.checkpoint"]
        cls.FinishLog = cls.env["salezrace.finish.log"]
        cls.TimeWizard = cls.env["salezrace.racer.time.wizard"]

        cls.cp1 = cls.env.ref("salezrace.salezrace_checkpoint_1")
        cls.cp2 = cls.env.ref("salezrace.salezrace_checkpoint_2")

        Users = cls.env["res.users"].with_context(no_reset_password=True)
        internal = cls.env.ref("base.group_user")

        def make_user(login, group_xmlid):
            return Users.create({
                "name": login,
                "login": login,
                "groups_id": [(6, 0, [internal.id, cls.env.ref(group_xmlid).id])],
            })

        cls.user_registration = make_user("reg_user", "salezrace.group_salezrace_registration")
        cls.user_start_finish = make_user("sf_user", "salezrace.group_salezrace_start_finish")
        cls.user_pause_a = make_user("pause_user_a", "salezrace.group_salezrace_pause")
        cls.user_pause_b = make_user("pause_user_b", "salezrace.group_salezrace_pause")
        cls.user_manager = make_user("mgr_user", "salezrace.group_salezrace_manager")

    @classmethod
    def racer_vals(cls, i=1, **overrides):
        vals = {
            "first_name": f"First{i}",
            "last_name": f"Last{i}",
            "age": 25,
            "gender": "male",
        }
        vals.update(overrides)
        return vals

    @classmethod
    def make_racer(cls, i=1, **overrides):
        return cls.Racer.create(cls.racer_vals(i, **overrides))

    @classmethod
    def make_finished_racer(cls, i, racer_no, duration_seconds, age=25, gender="male"):
        """Racer with start/finish set so final_time == duration (no pauses)."""
        racer = cls.make_racer(i, racer_no=racer_no, age=age, gender=gender)
        racer.write({
            "start_time": BASE_TIME,
            "finish_time": BASE_TIME + timedelta(seconds=duration_seconds),
        })
        return racer
