# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2026-TODAY Cyllo(<https://www.cyllo.com>)
#    Author: Cyllo(<https://www.cyllo.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
from datetime import timedelta

from odoo import fields, models


class CylloAuthHandoff(models.Model):
    _name = "cyllo.auth.handoff"
    _description = "Cyllo Auth Handoff"
    _order = "create_date desc"
    _rec_name = "jti"

    jti = fields.Char(required=True, index=True, copy=False)
    user_id = fields.Many2one("res.users", required=True, ondelete="cascade")
    audience = fields.Selection(
        [("nextjs", "Next.js"), ("odoo", "Odoo")],
        required=True,
        index=True,
    )
    state = fields.Selection(
        [
            ("issued", "Issued"),
            ("consumed", "Consumed"),
            ("expired", "Expired"),
            ("revoked", "Revoked"),
        ],
        default="issued",
        required=True,
        index=True,
    )
    expires_at = fields.Datetime(required=True, index=True)
    consumed_at = fields.Datetime()
    return_to = fields.Char()
    target_url = fields.Char()

    _sql_constraints = [
        ("cyllo_auth_handoff_jti_unique", "unique(jti)", "The handoff token id must be unique."),
    ]

    def action_mark_consumed(self):
        self.filtered(lambda rec: rec.state == "issued").write({
            "state": "consumed",
            "consumed_at": fields.Datetime.now(),
        })

    def action_mark_revoked(self):
        self.filtered(lambda rec: rec.state == "issued").write({"state": "revoked"})

    def _cron_expire_handoffs(self):
        now = fields.Datetime.now()
        self.search([
            ("state", "=", "issued"),
            ("expires_at", "<", now),
        ]).write({"state": "expired"})
        self.search([
            ("create_date", "<", now - timedelta(days=30)),
        ]).unlink()
