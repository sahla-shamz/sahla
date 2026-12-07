# -*- coding: utf-8 -*-
import uuid

from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    cyllo_oauth_uuid = fields.Char(
        string="Cyllo OAuth ID", copy=False, readonly=True, index=True,
        help="Stable id sent as user_id. Customer databases store it as oauth_uid.")

    _sql_constraints = [
        ("cyllo_oauth_uuid_unique", "unique(cyllo_oauth_uuid)", "Duplicate OAuth id."),
    ]

    def _get_cyllo_oauth_uuid(self):
        self.ensure_one()
        if not self.cyllo_oauth_uuid:
            self.sudo().cyllo_oauth_uuid = str(uuid.uuid4())
        return self.cyllo_oauth_uuid
