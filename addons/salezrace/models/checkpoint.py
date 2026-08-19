# -*- coding: utf-8 -*-
from odoo import fields, models

class SalezRaceCheckpoint(models.Model):
    _name = "salezrace.checkpoint"
    _description = "SalezRace Checkpoint"
    _order = "sequence"

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)

    config_id = fields.Many2one(
        "salezrace.race.config",
        string="Configuration",
        ondelete="set null",
        index=True,
        default=lambda self: self.env["salezrace.race.config"].get_active().id,
    )
