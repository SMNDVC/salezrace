# -*- coding: utf-8 -*-
from odoo import api, fields, models


class SalezRaceEmail(models.Model):
    """Reusable contact emails for Registration Many2one autocomplete.

    Odoo has no Char-field suggestions-from-other-rows; Many2one is the
    standard autocomplete pattern.
    """

    _name = "salezrace.email"
    _description = "SalezRace Contact Email"
    _rec_name = "email"
    _order = "email"

    email = fields.Char(required=True, index=True)

    _sql_constraints = [
        (
            "salezrace_email_uniq",
            "unique(email)",
            "This email is already in the catalog.",
        ),
    ]

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        """Prefer emails that *start* with the typed text; mid-string matches after."""
        args = args or []
        domain = list(args)
        if name:
            domain = [("email", operator, name)] + domain

        # Fetch a wider set so we can re-rank prefix vs mid-string, then cut to limit.
        fetch_limit = (limit or 100) * 5 if name else limit
        recs = self.search(domain, limit=fetch_limit)

        if name:
            needle = name.lower()
            prefix = [r for r in recs if (r.email or "").lower().startswith(needle)]
            prefix_ids = {r.id for r in prefix}
            mid = [r for r in recs if r.id not in prefix_ids]
            prefix.sort(key=lambda r: (r.email or "").lower())
            mid.sort(key=lambda r: (r.email or "").lower())
            ordered_ids = [r.id for r in (prefix + mid)]
        else:
            ordered_ids = recs.ids

        if limit:
            ordered_ids = ordered_ids[:limit]
        return [(rec.id, rec.display_name) for rec in self.browse(ordered_ids)]

    @api.model
    def get_or_create(self, email_str):
        email_str = (email_str or "").strip()
        if not email_str:
            return self.browse()
        rec = self.search([("email", "=ilike", email_str)], limit=1)
        if rec:
            # Keep a single canonical casing (first seen).
            return rec
        return self.create({"email": email_str})

    @api.model
    def migrate_from_racer_emails(self):
        """Link existing racer.email Char values into the catalog."""
        Racer = self.env["salezrace.racer"]
        racers = Racer.search([("email", "!=", False), ("email_id", "=", False)])
        for racer in racers:
            racer.email_id = self.get_or_create(racer.email)
