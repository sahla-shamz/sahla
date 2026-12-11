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
from odoo import models, fields, _

class ShopifyLog(models.Model):
    _name = 'log.message'
    _description = 'Shopify Log Message'
    _order = 'create_date desc'
    _rec_name = 'operation'


    shopify_instance_id = fields.Many2one(
        'shopify.configuration',
        string='Shopify Instance',
        index=True,
        ondelete='cascade',
    )
    operation = fields.Char(
        string='Operation',
        required=True,
        help='e.g. Import Products, Export Customers, Webhook: order/created',
    )
    state = fields.Selection([
        ('success', 'Success'),
        ('warning', 'Warning'),
        ('error', 'Error'),
    ], string='Status', required=True, default='success', index=True)

    model_name = fields.Char(
        string='Model',
        help='Cyllo model affected, e.g. product.template',
    )
    record_id = fields.Integer(
        string='Record ID',
        help='ID of the Cyllo record that was created/updated.',
    )
    shopify_id = fields.Char(
        string='Shopify ID',
        help='Numeric Shopify ID of the synced record.',
    )
    message = fields.Text(
        string='Message',
        help='Success detail or error traceback.',
    )
    create_date = fields.Datetime(
        string='Date',
        readonly=True,
    )

    def action_open_record(self):
        self.ensure_one()
        if not self.model_name or not self.record_id:
            return False
        if self.model_name not in self.env:
            return False
        record = self.env[self.model_name].browse(self.record_id)
        if not record.exists():
            return False
        return {
            'type': 'ir.actions.act_window',
            'name': record.display_name or _('Related Record'),
            'res_model': self.model_name,
            'res_id': self.record_id,
            'view_mode': 'form',
            'target': 'current',
        }

    @classmethod
    def _log(cls, env, operation, state, instance=None,
             model_name=None, record_id=None, shopify_id=None, message=None):

        env['log.message'].sudo().create({
            'operation': operation,
            'state': state,
            'shopify_instance_id': instance.id if instance else False,
            'model_name': model_name or '',
            'record_id': record_id or 0,
            'shopify_id': shopify_id or '',
            'message': message or '',
        })