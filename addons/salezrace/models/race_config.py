# -*- coding: utf-8 -*-
from __future__ import annotations

import re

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
        help="Defines age buckets used to compute racer categories (M/F + bucket code).",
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
    _rec_name = "code"

    code = fields.Char(
        required=True,
        index=True,
        help="Bucket code used to compose categories (M/F + code). "
             "Auto-suggested from age range; override anytime.",
    )
    sequence = fields.Integer(default=10)
    age_from = fields.Integer(required=True, default=0)
    age_to = fields.Integer(
        required=False,
        help="Inclusive upper bound. Leave empty for open-ended (e.g. 50+).",
    )
    dashboard_label = fields.Char(
        required=True,
        help="Label shown on the dashboard (e.g. '< 6', '18-29', '50+').",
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

    @api.model
    def suggest_code(self, age_from, age_to):
        """Derive a bucket code from the age range.

        Rules:
        - Open lower bound (age_from <= 0) + closed upper → ``U{age_to+1}`` (e.g. 0-5 → U6)
        - Otherwise → ``str(age_from)`` (e.g. 18-29 → 18, 50+ → 50)
        """
        age_from = int(age_from or 0)
        age_to = age_to if age_to not in (None, False, "") else None
        if age_to is not None:
            age_to = int(age_to)

        if age_from <= 0:
            if age_to is not None and age_to > 0:
                return f"U{age_to + 1}"
            return "U0"
        return str(age_from)

    @api.model
    def suggest_dashboard_label(self, age_from, age_to):
        """Derive a human label from the age range."""
        age_from = int(age_from or 0)
        age_to = age_to if age_to not in (None, False, "") else None
        if age_to is not None:
            age_to = int(age_to)

        if age_from <= 0:
            if age_to is not None:
                return f"< {age_to + 1}"
            return "< ?"
        if age_to in (None, False, 0):
            return f"{age_from}+"
        return f"{age_from}-{age_to}"

    @api.onchange("age_from", "age_to")
    def _onchange_ages_suggest_code_and_label(self):
        """Suggest code + label when ages change; only fill empty code/label."""
        suggested = self.suggest_code(self.age_from, self.age_to)
        if not self.code:
            self.code = suggested
        if not self.dashboard_label:
            self.dashboard_label = self.suggest_dashboard_label(self.age_from, self.age_to)

    @api.constrains("age_from", "age_to", "code")
    def _check_age_range(self):
        for rec in self:
            # Odoo Integer fields can come in as 0 when left empty from XML/forms.
            # Treat 0 like empty for open-ended buckets.
            if rec.age_to not in (None, False, 0):
                if rec.age_to < rec.age_from:
                    raise ValidationError(_("age_to must be >= age_from."))
            code = (rec.code or "").strip()
            if not code:
                raise ValidationError(_("Bucket code is required."))
            if not re.match(r"^[A-Za-z0-9]+$", code):
                raise ValidationError(
                    _("Bucket code must be alphanumeric (got %r).") % code
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("code"):
                vals["code"] = self.suggest_code(
                    vals.get("age_from", 0), vals.get("age_to")
                )
            if not vals.get("dashboard_label"):
                vals["dashboard_label"] = self.suggest_dashboard_label(
                    vals.get("age_from", 0), vals.get("age_to")
                )
            if vals.get("code"):
                vals["code"] = str(vals["code"]).strip()
        recs = super().create(vals_list)
        for config in recs.mapped("config_id"):
            config._bump_racer_category_revision()
        return recs

    def write(self, vals):
        if "code" in vals and vals["code"]:
            vals = dict(vals, code=str(vals["code"]).strip())
        res = super().write(vals)
        if any(
            k in vals
            for k in ("sequence", "age_from", "age_to", "dashboard_label", "code", "config_id")
        ):
            self.mapped("config_id")._bump_racer_category_revision()
        return res

    def unlink(self):
        configs = self.mapped("config_id")
        res = super().unlink()
        configs._bump_racer_category_revision()
        return res
