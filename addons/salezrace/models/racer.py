# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import List, Tuple

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.osv import expression
from datetime import timedelta 

class SalezRaceRacer(models.Model):
    """Racer registration model."""

    _name = "salezrace.racer"
    _description = "SalezRace Racer"
    _order = "id desc"  # newest first so new inline rows show on top

    first_name: fields.Char = fields.Char(required=True)
    last_name: fields.Char = fields.Char(required=True)
    age: fields.Integer = fields.Integer(required=True)
    gender: fields.Selection = fields.Selection(
        selection=[("male", "Male"), ("female", "Female")], required=True
    )

    # Internal: forces category recompute after manager edits age buckets in configuration.
    bucket_config_revision = fields.Integer(
        default=0,
        index=True,
    )
    # 0 = unassigned; positive integers are real race numbers
    racer_no: fields.Integer = fields.Integer(
        default=0,
        index=True,
        copy=False,
        help="0 means unassigned; use 'Assign Number' to get the next available number.",
    )
    start_time: fields.Datetime = fields.Datetime(readonly=True)
    finish_time: fields.Datetime = fields.Datetime(readonly=True)
    final_time: fields.Char = fields.Char(
        string="Final Time",
        compute="_compute_final_time",
        store=True,
        help="Computed as finish_time - start_time in mm:ss.",
    )
    # Catalog Many2one = Odoo-native autocomplete on Registration.
    # Char `email` stays for imports/tests and is kept in sync with email_id.
    email_id = fields.Many2one(
        "salezrace.email",
        string="Contact Address (Email)",
        ondelete="set null",
        index=True,
    )
    email = fields.Char()
    search_key = fields.Char(
        string="Search Key",
        compute="_compute_search_key",
        store=True,
        index=True,
        help="Concatenation of First, Last, Age, Gender, and Racer No for easier searching",
    )

    @api.depends("first_name", "last_name", "age", "gender", "racer_no")
    def _compute_search_key(self):
        for rec in self:
            parts = []
            if rec.first_name:
                parts.append(rec.first_name.strip())
            if rec.last_name:
                parts.append(rec.last_name.strip())
            if rec.age:
                parts.append(str(rec.age))
            if rec.gender:
                parts.append(dict(rec._fields["gender"].selection).get(rec.gender, rec.gender))
            if rec.racer_no and rec.racer_no > 0:
                parts.append(f"#{rec.racer_no}")
            else:
                parts.append("no racer number")
            rec.search_key = ", ".join(parts) if parts else ""
        # NOTE: we allow multiple 0s, so we DO NOT put a SQL unique constraint on racer_no.
        # Uniqueness for positive numbers is enforced in Python below.
        _sql_constraints = [
            ("racer_no_unique", "unique(racer_no)", "Racer number must be unique."),
        ]


    # Dynamic Selection built from age-bucket codes (M/F + code).
    # Must stay Selection/Many2one for the Registration searchpanel.
    category = fields.Selection(
        selection="_selection_category",
        string="Category",
        compute="_compute_category",
        store=True,
        index=True,
        help="Computed race category (M/F + bucket code) from age and gender.",
    )

    @api.model
    def _selection_category(self):
        """Category options = M/F × current age-bucket codes (plus any stored leftovers)."""
        config = self.env["salezrace.race.config"].sudo().get_active()
        codes = []
        if config and config.age_bucket_ids:
            codes = [c for c in config.age_bucket_ids.sorted("sequence").mapped("code") if c]
        else:
            AgeBucket = self.env["salezrace.age.bucket"].sudo()
            for age_from, age_to in [
                (0, 5), (6, 9), (10, 13), (14, 17),
                (18, 29), (30, 39), (40, 49), (50, None),
            ]:
                codes.append(AgeBucket.suggest_code(age_from, age_to))

        opts = []
        seen = set()
        for code in codes:
            for prefix in ("M", "F"):
                key = f"{prefix}{code}"
                if key not in seen:
                    opts.append((key, key))
                    seen.add(key)

        # Keep orphan stored values selectable so history still displays.
        self.env.cr.execute(
            """
            SELECT 1 FROM information_schema.tables
             WHERE table_schema = 'public' AND table_name = 'salezrace_racer'
            """
        )
        if self.env.cr.fetchone():
            self.env.cr.execute(
                """
                SELECT DISTINCT category
                  FROM salezrace_racer
                 WHERE category IS NOT NULL AND category != ''
                """
            )
            for (cat,) in self.env.cr.fetchall():
                if cat not in seen:
                    opts.append((cat, cat))
                    seen.add(cat)
        return opts

    @api.depends("age", "gender", "bucket_config_revision")
    def _compute_category(self):
        config = self.env["salezrace.race.config"].sudo().get_active()
        buckets = (
            config.age_bucket_ids.sorted("sequence")
            if config
            else self.env["salezrace.age.bucket"]
        )

        def bucket_code(age: int) -> str | None:
            if age is None:
                return None
            if not buckets:
                AgeBucket = self.env["salezrace.age.bucket"]
                defaults = [
                    (0, 5), (6, 9), (10, 13), (14, 17),
                    (18, 29), (30, 39), (40, 49), (50, None),
                ]
                for age_from, age_to in defaults:
                    if age_to is None:
                        if age >= age_from:
                            return AgeBucket.suggest_code(age_from, age_to)
                    elif age_from <= age <= age_to:
                        return AgeBucket.suggest_code(age_from, age_to)
                return None

            for b in buckets:
                age_to = b.age_to
                if age_to not in (None, False, 0):
                    if b.age_from <= age <= age_to:
                        return b.code
                else:
                    if age >= b.age_from:
                        return b.code
            return None

        for rec in self:
            if not rec.age or not rec.gender:
                rec.category = False
                continue

            b = bucket_code(rec.age)
            if not b:
                rec.category = False
                continue

            prefix = "M" if rec.gender == "male" else "F"
            rec.category = f"{prefix}{b}"

    # -----------------------
    # CRUD
    # -----------------------
    @api.model
    def _sync_email_vals(self, vals: dict) -> None:
        """Keep email Char and email_id Many2one aligned."""
        if "email_id" in vals:
            email_id = vals.get("email_id")
            if email_id:
                email_rec = self.env["salezrace.email"].browse(email_id)
                vals["email"] = email_rec.email or False
            else:
                vals["email"] = False
        elif "email" in vals and "email_id" not in vals:
            email_str = vals.get("email")
            if email_str:
                vals["email_id"] = self.env["salezrace.email"].get_or_create(email_str).id
            else:
                vals["email_id"] = False

    @api.model_create_multi
    def create(self, vals_list: List[dict]) -> "SalezRaceRacer":
        """Create racers with validation:
        - Default racer_no to 0 if not provided.
        - Allow multiple 0s.
        - Validate integer and non-negative.
        """
        for vals in vals_list:
            self._sync_email_vals(vals)
            if "racer_no" not in vals or vals.get("racer_no") in (None, ""):
                vals["racer_no"] = 0
            try:
                vals["racer_no"] = int(vals["racer_no"])
            except (TypeError, ValueError):
                raise ValidationError(_("Racer number must be an integer."))
            if vals["racer_no"] < 0:
                raise ValidationError(_("Racer number cannot be negative."))
        recs = super().create(vals_list)
        recs._check_racer_no_unique_nonzero()
        return recs

    def write(self, vals: dict) -> bool:
        self._sync_email_vals(vals)
        res = super().write(vals)
        self._check_racer_no_unique_nonzero()
        return res

    def unlink(self) -> bool:
        # No bus notifications anymore; just delete.
        return super().unlink()

    def name_search(self, name="", args=None, operator="ilike", limit=100):
        args = args or []
        if not name:
            recs = self.search(args, limit=limit)
            return recs.name_get()

        domain_parts = [
            ("first_name", operator, name),
            ("last_name", operator, name),
        ]
        if name.isdigit():
            domain_parts.append(("racer_no", "=", int(name)))

        or_domain = []
        for i, cond in enumerate(domain_parts):
            if i:
                or_domain = ["|"] + or_domain
            or_domain += [cond]

        recs = self.search(expression.AND([args, or_domain]), limit=limit)
        return recs.name_get()

    # -----------------------
    # Constraints
    # -----------------------
    @api.constrains("racer_no")
    def _check_racer_no_unique_nonzero(self) -> None:
        """Ensure that for racer_no > 0, the number is unique. Allow multiple 0s."""
        for rec in self:
            if rec.racer_no and rec.racer_no > 0:
                dup = self.search_count([("id", "!=", rec.id), ("racer_no", "=", rec.racer_no)])
                if dup:
                    raise ValidationError(_("Racer number %s is already used.") % rec.racer_no)

    # -----------------------
    # Computations
    # -----------------------
    @api.depends("start_time", "finish_time", "total_pause_time")
    def _compute_final_time(self) -> None:
        """Compute mm:ss from finish_time - start_time."""
        for rec in self:
            rec.final_time = False
            if rec.start_time and rec.finish_time and rec.finish_time >= rec.start_time:
                delta = fields.Datetime.to_datetime(rec.finish_time) - fields.Datetime.to_datetime(rec.start_time)
                total_seconds = int(delta.total_seconds() - rec.total_pause_time)
                minutes, seconds = divmod(total_seconds, 60)
                rec.final_time = f"{minutes:02d}:{seconds:02d}"

    @api.depends("first_name", "last_name", "racer_no")
    def _compute_display_name(self) -> None:
        """Compute display name as 'First Last (#<racer_no>)'."""
        for rec in self:
            number = rec.racer_no if rec.racer_no is not None else "?"
            rec.display_name = f"{(rec.first_name or '').strip()} {(rec.last_name or '').strip()} (#{number})".strip()

    # -----------------------
    # Helpers for numbering
    # -----------------------
    @api.model
    def _next_racer_no_locked(self) -> int:
        """
        Return max(racer_no) + 1 while holding a table-level lock to serialize
        concurrent assignments. This respects manual assignments naturally.
        """
        # Serialize concurrent "next number" computations
        self.env.cr.execute("LOCK TABLE salezrace_racer IN SHARE ROW EXCLUSIVE MODE")
        self.env.cr.execute("SELECT COALESCE(MAX(racer_no), 0) FROM salezrace_racer")
        current_max = self.env.cr.fetchone()[0] or 0
        return int(current_max) + 1

    # -----------------------
    # Actions
    # -----------------------
    def action_start(self) -> None:
        """Record the start time as the current server time.

        :raises UserError: if start_time is already set or racer_no is 0.
        """
        self.ensure_one()
        if self.racer_no == 0:
            raise UserError(_("Cannot start a racer with number 0. Please assign a number first."))
        if self.start_time:
            raise UserError(_("This racer has already started."))
        self.write({"start_time": fields.Datetime.now()})
        # Notify the kiosk + other Start screens that this racer is now on-track.
        self.env["salezrace.kiosk"]._sendone(
            {
                "type": "started",
                "racer_id": self.id,
                "racer_no": self.racer_no,
                "start_time": fields.Datetime.to_string(self.start_time),
            }
        )

    def action_finish_now(self) -> None:
        """Mark this racer as finished at server time 'now'."""
        self.ensure_one()
        if not self.start_time:
            raise UserError(_("This racer has not started yet."))
        if self.finish_time:
            raise UserError(_("This racer already has a finish time."))
        self.write({"finish_time": fields.Datetime.now()})

    def action_assign_number(self) -> None:
        """
        Assign the next available sequential number to records that have racer_no == 0.
        - Works in batch if multiple records are selected.
        - Atomic and robust against concurrent assignments.
        - Manual numbers are respected (we always compute from MAX in DB).
        """
        records = self.sorted("id")
        if not records:
            return

        to_assign = records.filtered(lambda r: not r.racer_no)
        if not to_assign:
            # Nothing to do (all already numbered)
            return

        # Single savepoint & table lock; compute once and assign consecutively.
        with self.env.cr.savepoint():
            base = self._next_racer_no_locked()
            next_no = base
            for rec in to_assign:
                rec.write({"racer_no": next_no})
                next_no += 1

    # -----------------------
    # Display helpers
    # -----------------------
    def name_get(self) -> List[Tuple[int, str]]:
        """Return display names matching the UI requirement."""
        result: List[Tuple[int, str]] = []
        for rec in self:
            number = rec.racer_no if rec.racer_no is not None else "?"
            name = f"{(rec.first_name or '').strip()} {(rec.last_name or '').strip()} (#{number})".strip()
            result.append((rec.id, name))
        return result

    def action_open_time_wizard(self):
        """Open the manager wizard for editing start/finish times."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Edit Times"),
            "res_model": "salezrace.racer.time.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_racer_id": self.id,
                "default_start_time": self.start_time,
                "default_finish_time": self.finish_time,
            },
        }

    def action_assign_smallest_numbers(self):
        """
        Assign the smallest positive unused integer to each selected racer that
        does not have a number yet (0 or False). Existing numbers are preserved.
        Fills gaps (1,2,3,...) and is deterministic (processes by id).

        Usage (from UI): select rows in the list view → Action ▸ Assign Numbers.
        """
        # Work only on unnumbered records; deterministic order
        to_fill = self.filtered(lambda r: not r.racer_no or r.racer_no <= 0).sorted(key=lambda r: r.id)
        if not to_fill:
            return True

        cr = self.env.cr
        # Lock the set of used numbers so concurrent actions won't collide
        cr.execute("""
            SELECT racer_no
              FROM salezrace_racer
             WHERE racer_no IS NOT NULL AND racer_no > 0
             FOR UPDATE
        """)
        used = {row[0] for row in cr.fetchall()}

        # Find the smallest free number and assign it, updating the set as we go
        next_candidate = 1
        for rec in to_fill:
            while next_candidate in used:
                next_candidate += 1
            rec.write({"racer_no": next_candidate})
            used.add(next_candidate)
            next_candidate += 1

        return True

    pause_log_ids = fields.One2many(
        "salezrace.pause.log", "racer_id", string="Pause Logs"
    )
    active_pause_log_id = fields.Many2one(
        "salezrace.pause.log",
        compute="_compute_active_pause_log_id",
        string="Active Pause Log",
    )

    active_pause_start_time = fields.Datetime(
        related="active_pause_log_id.start_time",
        string="Active Pause Start Time",
    )

    active_pause_checkpoint_name = fields.Char(
        related="active_pause_log_id.checkpoint_id.name",
        string="Active Pause Checkpoint Name",
    )

    active_pause_user_id = fields.Many2one(
        related="active_pause_log_id.user_id",
        string="Active Pause User",
    )

    total_pause_time = fields.Float(
        string="Total Pause (s)",
        compute="_compute_total_pause_time",
        store=True,
    )

    

    @api.depends("pause_log_ids.is_invalid", "pause_log_ids.start_time", "pause_log_ids.end_time")
    def _compute_total_pause_time(self):
        for racer in self:
            racer.total_pause_time = sum(racer.pause_log_ids.filtered(lambda log: not log.is_invalid).mapped("duration"))

    @api.depends("pause_log_ids.start_time", "pause_log_ids.end_time")
    def _compute_active_pause_log_id(self):
        for racer in self:
            active_log = racer.pause_log_ids.filtered(
                lambda log: log.start_time and not log.end_time
            )
            racer.active_pause_log_id = active_log[:1]

    def action_pause_start(self, checkpoint_id):
        self.ensure_one()
        if self.active_pause_log_id:
            raise UserError(_("This racer already has an active pause."))
        
        self.env["salezrace.pause.log"].create({
            "racer_id": self.id,
            "checkpoint_id": checkpoint_id,
            "start_time": fields.Datetime.now(),
        })
        return self._get_racer_pause_state()

    def action_pause_end(self):
        self.ensure_one()
        if not self.active_pause_log_id:
            raise UserError(_("This racer has no active pause to end."))
        
        if self.active_pause_log_id.user_id != self.env.user:
            raise UserError(_("Only the person that started the pause can end it."))

        self.active_pause_log_id.write({"end_time": fields.Datetime.now()})
        return self._get_racer_pause_state()

    def action_pause_revert(self):
        self.ensure_one()
        if not self.active_pause_log_id:
            raise UserError(_("This racer has no active pause to revert."))

        if self.active_pause_log_id.user_id != self.env.user:
            raise UserError(_("Only the person that started the pause can revert it."))

        self.active_pause_log_id.unlink()
        return self._get_racer_pause_state()

    def action_invalidate_logs(self, checkpoint_id):
        self.ensure_one()
        pause_logs = self.env["salezrace.pause.log"].search([
            ("racer_id", "=", self.id),
            ("checkpoint_id", "=", checkpoint_id),
        ])
        pause_logs.write({"is_invalid": True})
        return True

    def action_custom_time(self, checkpoint_id, custom_time):
        self.ensure_one()
        self.action_invalidate_logs(checkpoint_id)
        now = fields.Datetime.now()
        self.env["salezrace.pause.log"].create({
            "racer_id": self.id,
            "checkpoint_id": checkpoint_id,
            "start_time": now,
            "end_time": now + timedelta(seconds=custom_time),
            "is_custom": True,
        })
        return True

    def _get_racer_pause_state(self):
        self.ensure_one()
        return {
            "id": self.id,
            "racer_no": self.racer_no,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "active_pause_log_id": self.active_pause_log_id.id,
            "total_pause_time": self.total_pause_time,
        }

    def action_show_pause_logs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Pause Logs"),
            "res_model": "salezrace.pause.log",
            "view_mode": "tree,form",
            "domain": [("racer_id", "=", self.id)],
            "target": "new",
        }

    @api.model
    def get_dashboard_data(self):
        racers = self.search([
            ("finish_time", "!=", False),
            ("final_time", "!=", False)
        ], order="final_time asc")

        top3_ids = racers[:3].ids

        category_groups = {}
        for racer in racers:
            rank = top3_ids.index(racer.id) + 1 if racer.id in top3_ids else 0
            if racer.category not in category_groups:
                category_groups[racer.category] = []
            
            if len(category_groups[racer.category]) < 3:
                racer_data = racer.read(["age", "first_name", "last_name", "final_time"])[0]
                racer_data['overall_rank'] = rank
                category_groups[racer.category].append(racer_data)

        # Pair order + age labels come from config age buckets (by sequence).
        config = self.env["salezrace.race.config"].sudo().get_active()
        buckets = (
            config.age_bucket_ids.sorted("sequence")
            if config
            else self.env["salezrace.age.bucket"]
        )
        if buckets:
            category_pair_order = [
                (f"M{b.code}", f"F{b.code}") for b in buckets
            ]
            category_ages = {b.code: b.dashboard_label for b in buckets}
        else:
            # Fallback if config has no buckets yet
            AgeBucket = self.env["salezrace.age.bucket"]
            defaults = [
                (0, 5), (6, 9), (10, 13), (14, 17),
                (18, 29), (30, 39), (40, 49), (50, None),
            ]
            category_pair_order = []
            category_ages = {}
            for age_from, age_to in defaults:
                code = AgeBucket.suggest_code(age_from, age_to)
                category_pair_order.append((f"M{code}", f"F{code}"))
                category_ages[code] = AgeBucket.suggest_dashboard_label(age_from, age_to)

        category_pairs = []
        for male_cat, female_cat in category_pair_order:
            male_racers = category_groups.get(male_cat, [])
            female_racers = category_groups.get(female_cat, [])

            while len(male_racers) < 3:
                male_racers.append({})
            while len(female_racers) < 3:
                female_racers.append({})

            # Strip the gender prefix: M18 → 18, MU6 → U6, F50 → 50
            bucket_code = male_cat[1:] if male_cat else ""
            category_pairs.append({
                "male": {
                    "category": male_cat,
                    "racers": male_racers,
                    "age_range": category_ages.get(bucket_code, ""),
                },
                "female": {
                    "category": female_cat,
                    "racers": female_racers,
                    "age_range": category_ages.get(bucket_code, ""),
                },
            })

        return category_pairs