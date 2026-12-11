# -*- coding: utf-8 -*-
#############################################################################
#
#    Cyllo Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cyllo(<https://www.cyllo.com>)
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
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class TourPackagePreset(models.Model):
    """
    A named combination of customization choices (option lines) for a package.
    Displayed on the booking wizard as a one-click button (e.g. 'Luxury Pack').
    """
    _name = 'tour.package.preset'
    _description = 'Tour Package Customization Preset'
    _order = 'sequence, id'

    name = fields.Char(
        string='Preset Name', required=True, translate=True,
        help="e.g. 'Budget Pack', 'Luxury Upgrade', 'Adventure Bundle'",
    )
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(default=True)
    package_id = fields.Many2one(
        'tour.package', string='Tour Package',
        required=True, ondelete='cascade',
    )
    description = fields.Char(
        string='Short Description', translate=True,
        help="Displayed under the preset button on the booking page.",
    )
    badge_color = fields.Selection([
        ('primary', 'Blue'),
        ('success', 'Green'),
        ('warning', 'Yellow'),
        ('danger', 'Red'),
        ('info', 'Teal'),
        ('dark', 'Dark'),
    ], string='Badge Color', default='primary',
        help="Visual theme of the preset button on the website.",
    )
    line_ids = fields.Many2many(
        'tour.package.option.line',
        'tour_preset_option_line_rel',
        'preset_id', 'line_id',
        string='Included Choices',
    )
    extra_price = fields.Monetary(
        string='Total Extra Price',
        currency_field='currency_id',
        compute='_compute_extra_price',
        store=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='package_id.currency_id',
        readonly=True,
    )

    @api.depends('line_ids.price_extra')
    def _compute_extra_price(self):
        for preset in self:
            preset.extra_price = sum(preset.line_ids.mapped('price_extra'))

    @api.constrains('package_id', 'line_ids')
    def _check_lines_belong_to_package(self):
        for preset in self:
            for line in preset.line_ids:
                if line.option_id.package_id != preset.package_id:
                    raise ValidationError(_(
                        'Choice "%s" does not belong to package "%s".',
                        line.name, preset.package_id.name,
                    ))

    @api.constrains('line_ids')
    def _check_one_line_per_option(self):
        """Ensure the preset does not pick two choices from the same option group."""
        for preset in self:
            seen_options = {}
            for line in preset.line_ids:
                if line.option_id.id in seen_options:
                    raise ValidationError(_(
                        'Preset "%s" has two choices from the same option "%s". '
                        'Only one choice per option category is allowed.',
                        preset.name, line.option_id.name,
                    ))
                seen_options[line.option_id.id] = True
