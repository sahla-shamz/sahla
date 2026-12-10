# -*- coding: utf-8 -*-
from odoo import fields, models


class CylloStoreInstallLog(models.Model):
    """One row per accepted install: who installed what, where and how it
    ended. Written on its own database cursor, so a failed install is kept."""
    _name = 'cyllo.store.install.log'
    _description = 'Cyllo Store Install Log'
    _order = 'id desc'

    technical_name = fields.Char(readonly=True)
    app_name = fields.Char(readonly=True)
    version = fields.Char(readonly=True)
    remote_id = fields.Integer(readonly=True)
    user_id = fields.Many2one('res.users', readonly=True)
    mode = fields.Selection([('data_dir', 'Data directory'),
                             ('custom', 'Custom folder'),
                             ('manual', 'Manual')], readonly=True)
    folder = fields.Char(readonly=True)
    source_url = fields.Char(readonly=True)
    state = fields.Selection([('started', 'Started'), ('done', 'Done'),
                              ('failed', 'Failed'), ('manual', 'Package handed over')],
                             readonly=True)
    created = fields.Text(string='Folders created', readonly=True)
    skipped = fields.Text(string='Already on the server (not copied)', readonly=True)
    message = fields.Text(readonly=True)
