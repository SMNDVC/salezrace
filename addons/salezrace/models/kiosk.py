# -*- coding: utf-8 -*-
"""Kiosk broadcast helpers.

Server-side entry points invoked by the operator's Start client action to
push events onto the ``salezrace.kiosk`` bus channel. The iPad kiosk client
action subscribes to that channel and reacts locally.

All payloads share a ``type`` discriminator; see the plan for the contract.
"""
from __future__ import annotations

from odoo import api, fields, models


CHANNEL = "salezrace.kiosk"
NOTIF_TYPE = "salezrace.kiosk"

RACER_FIELDS = (
    "id",
    "racer_no",
    "first_name",
    "last_name",
    "age",
    "gender",
    "category",
    "start_time",
)


class SalezRaceKiosk(models.AbstractModel):
    _name = "salezrace.kiosk"
    _description = "SalezRace Kiosk Broadcaster"

    # --- internal helpers -------------------------------------------------
    @api.model
    def _sendone(self, payload: dict) -> None:
        """Push one message on the kiosk channel."""
        self.env["bus.bus"]._sendone(CHANNEL, NOTIF_TYPE, payload)

    @api.model
    def _racer_summary(self, racer_id: int) -> dict | None:
        if not racer_id:
            return None
        # sudo: the kiosk broadcaster is a shared read of one racer summary,
        # independent of the calling operator's ACLs on race.config.
        racer = self.env["salezrace.racer"].sudo().browse(int(racer_id)).exists()
        if not racer:
            return None
        data = racer.read(list(RACER_FIELDS))[0]
        # Serialize datetime for the client.
        if data.get("start_time"):
            data["start_time"] = fields.Datetime.to_string(data["start_time"])
        return data

    # --- public broadcast API --------------------------------------------
    @api.model
    def broadcast_select(self, racer_id):
        summary = self._racer_summary(racer_id)
        if not summary:
            self._sendone({"type": "clear"})
            return True
        self._sendone({"type": "select", "racer": summary})
        return True

    @api.model
    def broadcast_clear(self):
        self._sendone({"type": "clear"})
        return True

    @api.model
    def broadcast_countdown(self, racer_id):
        summary = self._racer_summary(racer_id)
        if not summary:
            return False
        config = self.env["salezrace.race.config"].sudo().get_active()
        seconds = int(config.countdown_seconds) if config else 5
        self._sendone(
            {
                "type": "countdown",
                "racer_id": summary["id"],
                "racer": summary,
                "seconds": seconds,
                "server_ts": fields.Datetime.to_string(fields.Datetime.now()),
            }
        )
        return True

    @api.model
    def broadcast_cancel(self):
        self._sendone({"type": "cancel"})
        return True

    @api.model
    def get_countdown_seconds(self) -> int:
        """Return configured kiosk countdown length (default 5)."""
        config = self.env["salezrace.race.config"].sudo().get_active()
        return int(config.countdown_seconds) if config else 5
