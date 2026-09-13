# -*- coding: utf-8 -*-
from __future__ import annotations

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class SalezRaceRaceConfig(models.Model):
    _name = "salezrace.race.config"
    _description = "SalezRace Configuration"

    name = fields.Char(required=True, default="SalezRace Configuration")
    revision = fields.Integer(default=1)

    countdown_seconds = fields.Integer(
        default=5,
        required=True,
        help="Kiosk start countdown length in seconds (1-60).",
    )

    age_bucket_ids = fields.One2many(
        "salezrace.age.bucket",
        "config_id",
        string="Age Buckets",
        copy=False,
        help="Defines age buckets used to compute racer categories (MU6/M6/... FU6/F6/...).",
    )
    checkpoint_ids = fields.One2many(
        "salezrace.checkpoint",
        "config_id",
        string="Checkpoints",
        copy=False,
    )

    @api.model
    def get_active(self):
        """Return active (singleton) config.

        We keep it simple for now: first record wins. Default is seeded at install/upgrade.
        """
        return self.search([], limit=1)

    @api.model
    def action_open_config(self):
        """Open the singleton configuration form. Create it if missing."""
        rec = self.get_active()
        if not rec:
            rec = self.create({"name": "Default"})
        view = self.env.ref("salezrace.view_salezrace_race_config_form")
        return {
            "type": "ir.actions.act_window",
            "name": _("Configuration"),
            "res_model": self._name,
            "res_id": rec.id,
            "view_mode": "form",
            "view_id": view.id,
            "target": "current",
        }

    @api.constrains("countdown_seconds")
    def _check_countdown_seconds(self):
        for rec in self:
            if rec.countdown_seconds < 1 or rec.countdown_seconds > 60:
                raise ValidationError(_("Countdown must be between 1 and 60 seconds."))

    def _bump_racer_category_revision(self) -> None:
        """Force recompute of stored `salezrace.racer.category` after bucket edit."""
        self.ensure_one()
        new_revision = (self.revision or 0) + 1
        self.write({"revision": new_revision})
        self.env["salezrace.racer"].search([]).write(
            {"bucket_config_revision": new_revision}
        )


class SalezRaceAgeBucket(models.Model):
    _name = "salezrace.age.bucket"
    _description = "SalezRace Age Bucket"
    _order = "config_id, sequence"

    code = fields.Selection(
        selection=[
            ("U6", "U6"),
            ("6", "6"),
            ("10", "10"),
            ("14", "14"),
            ("18", "18"),
            ("31", "31"),
            ("45", "45"),
        ],
        required=True,
        readonly=False,
        help="Bucket code used to compose categories (M/F + code).",
    )
    sequence = fields.Integer(default=10)
    age_from = fields.Integer(required=True, default=0)
    age_to = fields.Integer(
        required=False,
        help="Inclusive upper bound. Leave empty for open-ended (e.g. 45+).",
    )
    dashboard_label = fields.Char(
        required=True,
        help="Label shown on the dashboard (e.g. '< 6', '18-30', '45+').",
    )

    config_id = fields.Many2one(
        "salezrace.race.config",
        required=True,
        ondelete="cascade",
        index=True,
        default=lambda self: self.env["salezrace.race.config"].get_active().id,
    )

    _sql_constraints = [
        ("age_bucket_code_uniq_per_config", "unique(config_id, code)", "Bucket code must be unique per config."),
    ]

    @api.constrains("age_from", "age_to", "code")
    def _check_age_range(self):
        for rec in self:
            # Odoo Integer fields can come in as 0 when left empty from XML/forms.
            # Treat 0 like empty for open-ended buckets.
            if rec.age_to not in (None, False, 0):
                if rec.age_to < rec.age_from:
                    raise ValidationError(_("age_to must be >= age_from."))

    @api.model
    def create(self, vals):
        rec = super().create(vals)
        rec.config_id._bump_racer_category_revision()
        return rec

    def write(self, vals):
        res = super().write(vals)
        if any(k in vals for k in ("sequence", "age_from", "age_to", "dashboard_label", "code", "config_id")):
            self.config_id._bump_racer_category_revision()
        return res

    def unlink(self):
        configs = self.mapped("config_id")
        res = super().unlink()
        configs._bump_racer_category_revision()
        return res

