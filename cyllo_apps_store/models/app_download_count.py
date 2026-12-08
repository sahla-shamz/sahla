# -*- coding: utf-8 -*-
from odoo import fields, models


class AppDownloadCount(models.TransientModel):
    """ To count number of downloads."""
    _name = "app.download.count"
    _description = "Count Number of Downloads"
    _transient_max_hours = 8

    user_ip_address = fields.Char(string="Ip Address", help="User's IP address.")
    app_id = fields.Many2one('cyllo.apps', automatic=True, ondelete='cascade')
    user_id = fields.Many2one('res.users', string='User', ondelete='set null')
