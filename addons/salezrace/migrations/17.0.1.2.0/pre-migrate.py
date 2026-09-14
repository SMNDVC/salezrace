# -*- coding: utf-8 -*-
"""Drop Selection metadata before Char conversion.

``salezrace.racer.category`` and ``salezrace.age.bucket.code`` used to be
Selections. Odoo 17 crashes in ``_process_end`` when removing leftover
``ir.model.fields.selection`` rows after the field type becomes Char
(``'Char' object has no attribute 'ondelete'``). Clear them first.
"""


def migrate(cr, version):
    cr.execute(
        """
        DELETE FROM ir_model_fields_selection
         WHERE field_id IN (
            SELECT id FROM ir_model_fields
             WHERE (model = 'salezrace.racer' AND name = 'category')
                OR (model = 'salezrace.age.bucket' AND name = 'code')
         )
        """
    )
