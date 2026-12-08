# -*- coding: utf-8 -*-
from odoo import api, fields, models


class AppCategory(models.Model):
    """Create App category"""
    _name = "app.category"
    _description = "App Category"
    _parent_name = "parent_id"
    _parent_store = True
    _rec_name = 'complete_name'
    _order = 'complete_name'

    name = fields.Char(required=True)
    complete_name = fields.Char(compute='_compute_complete_name', recursive=True, store=True)
    parent_id = fields.Many2one('app.category', string='Parent Category',
                                index=True, ondelete='cascade')
    parent_path = fields.Char(string='Path', index=True, unaccent=False)
    child_ids = fields.One2many('app.category', 'parent_id', string='Child Categories')

    @api.depends('name', 'parent_id.complete_name')
    def _compute_complete_name(self):
        """Get complete category name"""
        for category in self:
            if category.parent_id:
                category.complete_name = '%s/%s' % (
                    category.parent_id.complete_name, category.name)
            else:
                category.complete_name = category.name
