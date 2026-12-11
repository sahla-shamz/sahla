# -*- coding: utf-8 -*-
from odoo import fields, models


class CylloStoreConsent(models.Model):
    """Record of an administrator accepting the notice for one install."""
    _name = 'cyllo.store.consent'
    _description = 'Cyllo Store Install Consent'
    _order = 'id desc'

    user_id = fields.Many2one('res.users', readonly=True)
    app_name = fields.Char(readonly=True)
    technical_name = fields.Char(readonly=True)
    app_version = fields.Char(readonly=True)
    notice_version = fields.Char(readonly=True)
    mode = fields.Char(readonly=True)
    folder = fields.Char(readonly=True)
    notice_text = fields.Text(readonly=True)
