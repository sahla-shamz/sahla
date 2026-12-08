# -*- coding: utf-8 -*-
from odoo import fields, models


class FeaturedApp(models.Model):
    """For featured App"""
    _name = "featured.app"
    _description = "Featured App"
    _order = "sequence"
    _rec_name = 'app_id'

    app_id = fields.Many2one('cyllo.apps')
    thumbnail_image = fields.Image(related='app_id.thumbnail_image', readonly=False)
    sequence = fields.Integer(help="Generates sequence")
