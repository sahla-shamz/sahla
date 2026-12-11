# -*- coding: utf-8 -*-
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
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

WEBHOOK_TOPICS = [
    ('PRODUCTS_CREATE',   'Products – Create'),
    ('PRODUCTS_UPDATE',   'Products – Update'),
    ('PRODUCTS_DELETE',   'Products – Delete'),
    ('CUSTOMERS_CREATE',  'Customers – Create'),
    ('CUSTOMERS_UPDATE',  'Customers – Update'),
    ('CUSTOMERS_DELETE',  'Customers – Delete'),
    ('ORDERS_CREATE',     'Orders – Create'),
    ('ORDERS_EDITED',     'Orders – Edited'),
    ('ORDERS_UPDATED',    'Orders – Updated'),
    ('ORDERS_CANCELLED',  'Orders – Cancelled'),
    ('ORDERS_DELETE',     'Orders – Delete'),
    ('ORDERS_FULFILLED',  'Orders – Fulfilled'),
    ('ORDERS_PAID',       'Orders – Paid'),
    ('REFUNDS_CREATE',    'Refunds – Create'),
    ('RETURNS_APPROVE',   'Returns – Approve'),
    ('RETURNS_CANCEL',    'Returns – Cancel'),
    ('RETURNS_CLOSE',     'Returns – Close'),
    ('RETURNS_DECLINE',   'Returns – Decline'),
    ('RETURNS_PROCESS',   'Returns – Process'),
    ('RETURNS_REOPEN',    'Returns – Reopen'),
    ('RETURNS_REQUEST',   'Returns – Request'),
    ('RETURNS_UPDATE',              'Returns – Update'),
    ('INVENTORY_LEVELS_UPDATE',     'Inventory Levels – Update'),
]


class ShopifyWebhook(models.Model):
    _name = 'shopify.webhook'
    _description = 'Shopify Webhook Subscription'
    _order = 'topic'

    shopify_instance_id = fields.Many2one(
        'shopify.configuration',
        string='Shopify Instance',
        required=True,
        ondelete='cascade',
    )
    topic = fields.Selection(
        WEBHOOK_TOPICS,
        string='Topic',
        required=True,
    )
    shopify_webhook_gid = fields.Char(
        string='Shopify Webhook GID',
        readonly=True,
        copy=False,
    )
    callback_url = fields.Char(
        string='Callback URL',
        compute='_compute_callback_url',
        store=True,
        readonly=True,
    )
    state = fields.Selection(
        [('draft', 'Draft'), ('active', 'Active'), ('failed', 'Failed')],
        string='State',
        default='draft',
        readonly=True,
    )
    last_synced_at = fields.Datetime(
        string='Last Synced At',
        readonly=True,
    )
    last_response = fields.Text(
        string='Last Response',
        readonly=True,
    )
    error_message = fields.Text(
        string='Error Message',
        readonly=True,
    )
    active = fields.Boolean(
        string='Active',
        default=True,
    )

    @api.constrains('shopify_instance_id', 'topic')
    def _check_duplicate_topic(self):
        for rec in self:
            if rec.shopify_instance_id and rec.topic:
                duplicate = self.search([
                    ('shopify_instance_id', '=', rec.shopify_instance_id.id),
                    ('topic', '=', rec.topic),
                    ('id', '!=', rec.id),
                ], limit=1)
                if duplicate:
                    raise ValidationError(_("A webhook with this topic already exists for the selected Shopify instance."))

    @api.onchange('topic', 'shopify_instance_id')
    def _onchange_topic_validation(self):
        if self.shopify_instance_id and self.topic:

            same_topic_webhooks = self.shopify_instance_id.webhook_ids.filtered(lambda w: w.topic == self.topic)
            if len(same_topic_webhooks) > 1:
                raise ValidationError(_("A webhook with this topic already exists for the selected Shopify instance."))


            duplicate = self.search([
                ('shopify_instance_id', '=', self.shopify_instance_id.id),
                ('topic', '=', self.topic),
                ('id', '!=', self._origin.id),
            ], limit=1)
            if duplicate:
                raise ValidationError(_("A webhook with this topic already exists for the selected Shopify instance."))

    @api.depends('topic')
    def _compute_callback_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
        for rec in self:
            if rec.topic:
                parts = rec.topic.lower().split('_', 1)
                resource = parts[0]
                action = parts[1] if len(parts) > 1 else parts[0]
                rec.callback_url = f"{base_url}/webhooks/{resource}/{action}"
            else:
                rec.callback_url = False
