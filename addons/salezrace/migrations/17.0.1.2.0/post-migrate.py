# -*- coding: utf-8 -*-
"""Reshape adult age buckets and free the bucket code field.

- 18-30 → 18-29
- 31-44 + 45+ → 30-39, 40-49, 50+
- ``code`` is now a free Char (was a fixed Selection); existing values stay.
"""


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID
    from odoo.modules.registry import Registry

    registry = Registry(cr.dbname)
    env = api.Environment(cr, SUPERUSER_ID, {})

    Config = env["salezrace.race.config"]
    Bucket = env["salezrace.age.bucket"]
    Imd = env["ir.model.data"]

    config = Config.get_active()
    if not config:
        return

    def by_xmlid(name):
        return env.ref(f"salezrace.{name}", raise_if_not_found=False)

    def by_code(code):
        return Bucket.search(
            [("config_id", "=", config.id), ("code", "=", code)], limit=1
        )

    def ensure_xmlid(name, record):
        existing = Imd.search(
            [("module", "=", "salezrace"), ("name", "=", name)], limit=1
        )
        if existing:
            existing.write({
                "model": "salezrace.age.bucket",
                "res_id": record.id,
                "noupdate": True,
            })
        else:
            Imd.create({
                "module": "salezrace",
                "name": name,
                "model": "salezrace.age.bucket",
                "res_id": record.id,
                "noupdate": True,
            })

    # --- 18-30 → 18-29 ----------------------------------------------------
    b18 = by_xmlid("age_bucket_18") or by_code("18")
    if b18:
        b18.write({
            "age_from": 18,
            "age_to": 29,
            "dashboard_label": "18-29",
            "code": "18",
            "sequence": 5,
        })

    # Drop legacy adult buckets (and any prior migration leftovers).
    Bucket.search([
        ("config_id", "=", config.id),
        ("code", "in", ["31", "45", "30", "40", "50"]),
    ]).unlink()
    # Orphan XML-ids for removed seeds.
    Imd.search([
        ("module", "=", "salezrace"),
        ("name", "in", ["age_bucket_31", "age_bucket_45"]),
    ]).unlink()

    specs = [
        ("age_bucket_30", 6, "30", 30, 39, "30-39"),
        ("age_bucket_40", 7, "40", 40, 49, "40-49"),
        ("age_bucket_50", 8, "50", 50, False, "50+"),
    ]
    for xmlid, seq, code, age_from, age_to, label in specs:
        rec = by_xmlid(xmlid) or by_code(code)
        vals = {
            "config_id": config.id,
            "sequence": seq,
            "code": code,
            "age_from": age_from,
            "age_to": age_to or False,
            "dashboard_label": label,
        }
        if rec:
            rec.write(vals)
        else:
            rec = Bucket.create(vals)
        ensure_xmlid(xmlid, rec)

    config._bump_racer_category_revision()
