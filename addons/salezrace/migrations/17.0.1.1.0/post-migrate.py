# -*- coding: utf-8 -*-
def migrate(cr, version):
    from odoo import api, SUPERUSER_ID
    from odoo.modules.registry import Registry

    registry = Registry(cr.dbname)
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["salezrace.email"].migrate_from_racer_emails()
