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
import requests
import logging
from odoo import models, fields, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


ALL_WEBHOOK_TOPICS = [
    'PRODUCTS_CREATE',
    'PRODUCTS_UPDATE',
    'PRODUCTS_DELETE',
    'CUSTOMERS_CREATE',
    'CUSTOMERS_UPDATE',
    'CUSTOMERS_DELETE',
    'ORDERS_CREATE',
    'ORDERS_EDITED',
    'ORDERS_UPDATED',
    'ORDERS_CANCELLED',
    'ORDERS_DELETE',
    'ORDERS_FULFILLED',
    'ORDERS_PAID',
    'REFUNDS_CREATE',
    'RETURNS_APPROVE',
    'RETURNS_CANCEL',
    'RETURNS_CLOSE',
    'RETURNS_DECLINE',
    'RETURNS_PROCESS',
    'RETURNS_REOPEN',
    'RETURNS_REQUEST',
    'RETURNS_UPDATE',
    'INVENTORY_LEVELS_UPDATE',
]


_TOPIC_TO_GQL = {
    'PRODUCTS_CREATE':  'PRODUCTS_CREATE',
    'PRODUCTS_UPDATE':  'PRODUCTS_UPDATE',
    'PRODUCTS_DELETE':  'PRODUCTS_DELETE',
    'CUSTOMERS_CREATE': 'CUSTOMERS_CREATE',
    'CUSTOMERS_UPDATE': 'CUSTOMERS_UPDATE',
    'CUSTOMERS_DELETE': 'CUSTOMERS_DELETE',
    'ORDERS_CREATE':    'ORDERS_CREATE',
    'ORDERS_EDITED':    'ORDERS_EDITED',
    'ORDERS_UPDATED':   'ORDERS_UPDATED',
    'ORDERS_CANCELLED': 'ORDERS_CANCELLED',
    'ORDERS_DELETE':    'ORDERS_DELETE',
    'ORDERS_FULFILLED': 'ORDERS_FULFILLED',
    'ORDERS_PAID':      'ORDERS_PAID',
    'REFUNDS_CREATE':    'REFUNDS_CREATE',
    'RETURNS_APPROVE':   'RETURNS_APPROVE',
    'RETURNS_CANCEL':    'RETURNS_CANCEL',
    'RETURNS_CLOSE':     'RETURNS_CLOSE',
    'RETURNS_DECLINE':   'RETURNS_DECLINE',
    'RETURNS_PROCESS':   'RETURNS_PROCESS',
    'RETURNS_REOPEN':    'RETURNS_REOPEN',
    'RETURNS_REQUEST':   'RETURNS_REQUEST',
    'RETURNS_UPDATE':              'RETURNS_UPDATE',
    'INVENTORY_LEVELS_UPDATE':     'INVENTORY_LEVELS_UPDATE',
}


class ShopifyConfiguration(models.Model):
    _name = 'shopify.configuration'
    _description = 'Shopify Instance'

    name = fields.Char(string='Instance Name', required=True)
    con_endpoint = fields.Char(string='Client ID', required=True)
    consumer_key = fields.Char(string='Password', required=True)
    consumer_secret = fields.Char(string='API Secret')
    shop_name = fields.Char(
        string='Store Name', required=True,
        help='e.g. mystore.myshopify.com',
    )
    version = fields.Char(string='Shopify API Version', required=True)
    state = fields.Selection(
        [('draft', 'Not Connected'), ('connected', 'Connected')],
        string='Status', default='draft', readonly=True,
    )
    company_id = fields.Many2one(
        'res.company', string='Company',
        default=lambda self: self.env.company, required=True,
    )
    warehouse_id=fields.Many2one(
        'stock.warehouse', string='Warehouse',
    )
    shipping_product_id = fields.Many2one(
        'product.product', string='Shipping Product',
        domain=[('type', '=', 'service')],
        help='Used for shipping charges received from Shopify.',
    )
    discount_product_id = fields.Many2one(
        'product.product', string='Discount Product',
        domain=[('type', '=', 'service')],
        help='Used for order-level discounts received from Shopify.',
    )

    import_product_limit = fields.Integer(
        string='Import Product Queue Limit',
        default=100,
        help='Maximum number of records per Import Product Queue batch.',
    )
    import_customer_limit = fields.Integer(
        string='Import Customer Queue Limit',
        default=100,
        help='Maximum number of records per Import Customer Queue batch.',
    )
    import_order_limit = fields.Integer(
        string='Import Order Queue Limit',
        default=100,
        help='Maximum number of records per Import Order Queue batch.',
    )
    export_product_limit = fields.Integer(
        string='Export Product Queue Limit',
        default=100,
        help='Maximum number of records per Export Product Queue batch.',
    )
    export_customer_limit = fields.Integer(
        string='Export Customer Queue Limit',
        default=100,
        help='Maximum number of records per Export Customer Queue batch.',
    )
    export_order_limit = fields.Integer(
        string='Export Order Queue Limit',
        default=100,
        help='Maximum number of records per Export Order Queue batch.',
    )
    customer_count = fields.Integer(compute='_compute_counts')
    product_count = fields.Integer(compute='_compute_counts')
    order_count = fields.Integer(compute='_compute_counts')
    webhook_count = fields.Integer(compute='_compute_counts')
    webhook_ids = fields.One2many(
        'shopify.webhook', 'shopify_instance_id', string='Webhooks',
    )
    shopify_location_ids = fields.One2many(
        'shopify.location',
        'shopify_instance_id',
        string='Shopify Locations',
        help='Shopify locations imported via "Import Locations". '
             'Assign a Cyllo stock location to each row so inventory '
             'quantities are directed to the correct warehouse location.',
    )


    def _compute_counts(self):
        for record in self:
            record.customer_count = self.env['res.partner'].search_count(
                [('shopify_instance_id', '=', record.id)])
            record.product_count = self.env['product.template'].search_count(
                [('shopify_instance_id', '=', record.id)])
            record.order_count = self.env['sale.order'].search_count(
                [('shopify_instance_id', '=', record.id)])
            record.webhook_count = self.env['shopify.webhook'].search_count(
                [('shopify_instance_id', '=', record.id)])



    def _graphql_url(self):
        return f"https://{self.shop_name}/admin/api/{self.version}/graphql.json"

    def _graphql_headers(self):
        return {
            "Content-Type": "application/json",
            "X-Shopify-Access-Token": self.consumer_key,
        }

    def _execute_graphql(self, query, variables=None):
        """Execute a GraphQL query/mutation and return the parsed JSON body."""
        payload = {"query": query}
        if variables:
            payload["variables"] = variables
        response = requests.post(
            self._graphql_url(),
            headers=self._graphql_headers(),
            json=payload,
            timeout=30,
        )
        if response.status_code != 200:
            raise ValidationError(
                _("Shopify API HTTP %s: %s") % (response.status_code, response.text[:500])
            )
        body = response.json()
        if body.get("errors"):
            raise ValidationError(
                _("Shopify GraphQL error: %s") % body["errors"]
            )
        return body.get("data", {})

    def _get_online_store_publication_id(self):
        """Find the publication ID of the Shopify Online Store channel.
        This is done by querying publications and finding the one whose catalog app handle is 'online_store',
        or fallback to the name 'Online Store' or similar.
        """
        query = """
        query {
          publications(first: 50) {
            nodes {
              id
              name
              catalog {
                ... on AppCatalog {
                  apps(first: 1) {
                    nodes {
                      handle
                    }
                  }
                }
              }
            }
          }
        }
        """
        try:
            data = self._execute_graphql(query)
            nodes = data.get("publications", {}).get("nodes", [])
            for node in nodes:
                publication_id = node.get("id")
                name = node.get("name") or ""
                catalog = node.get("catalog") or {}
                apps = catalog.get("apps", {}).get("nodes", [])
                if apps and apps[0].get("handle") == "online_store":
                    return publication_id
                if name.strip().lower() in ("online store", "online_store"):
                    return publication_id
        except Exception as error:
            _logger.warning("Failed to fetch Shopify publications: %s", error)
        return None


    def action_connect(self):
        self.ensure_one()
        try:
            self._execute_graphql("query { shop { name id } }")
        except ValidationError:
            raise
        except Exception as error:
            raise ValidationError(_("Could not connect to Shopify: %s") % error)

        self.state = 'connected'
        _logger.info("Shopify instance '%s' connected successfully.", self.name)

        try:
            self.env['shopify.operation.wizard']._import_locations(self)
            _logger.info(
                "Locations auto-synced for instance '%s'.", self.name)
        except Exception as exc:
            _logger.warning(
                "Could not auto-sync locations for '%s': %s", self.name, exc)

        try:
            self.action_register_webhooks()
            _logger.info(
                "Webhooks auto-registered for instance '%s'.", self.name)
        except Exception as exception:
            _logger.warning(
                "Could not auto-register webhooks for '%s': %s", self.name, exception)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Connected'),
                'message': _('Successfully connected to %s') % self.shop_name,
                'type': 'success',
                'sticky': False,
            },
        }


    def action_register_webhooks(self):
        """Register (or re-register) all webhook topics on Shopify and store
        the returned GIDs in shopify.webhook records.
        """
        self.ensure_one()
        if self.state != 'connected':
            raise ValidationError(
                _("Please connect the Shopify instance before registering webhooks.")
            )
        registered = 0
        errors = []

        if not self.webhook_ids:
            raise ValidationError(
                _("No webhooks configured. Please add at least one webhook topic under the Webhooks tab before registering.")
            )

        DELETE_MUTATION = """
        mutation webhookSubscriptionDelete($id: ID!) {
          webhookSubscriptionDelete(id: $id) {
            deletedWebhookSubscriptionId
            userErrors { field message }
          }
        }
        """

        MUTATION = """
        mutation webhookSubscriptionCreate(
            $topic: WebhookSubscriptionTopic!,
            $webhookSubscription: WebhookSubscriptionInput!
        ) {
          webhookSubscriptionCreate(
              topic: $topic,
              webhookSubscription: $webhookSubscription
          ) {
            webhookSubscription {
              id
              topic
              uri
            }
            userErrors {
              field
              message
            }
          }
        }
        """

        for webhook in self.webhook_ids:
            if webhook.shopify_webhook_gid:
                try:
                    self._execute_graphql(DELETE_MUTATION, variables={"id": webhook.shopify_webhook_gid})
                    _logger.info("Deleted old webhook GID %s for topic %s",
                                 webhook.shopify_webhook_gid, webhook.topic)
                except Exception as exception:
                    _logger.warning("Could not delete old webhook GID %s: %s",
                                    webhook.shopify_webhook_gid, exception)
                webhook.write({'shopify_webhook_gid': False})

            if not webhook.active:
                webhook.write({
                    'state': 'draft',
                    'error_message': False,
                    'last_synced_at': fields.Datetime.now(),
                    'last_response': 'Deactivated - Removed from Shopify',
                })
                continue

            graphql_topic = _TOPIC_TO_GQL.get(webhook.topic, webhook.topic)
            callback_url = webhook.callback_url or ''
            try:
                data = self._execute_graphql(MUTATION, variables={
                    "topic": graphql_topic,
                    "webhookSubscription": {
                        "uri": callback_url,
                        "format": "JSON",
                    },
                })
                result = data.get("webhookSubscriptionCreate", {})
                user_errors = result.get("userErrors", [])
                if user_errors:
                    message = "; ".join(e.get("message", "") for e in user_errors)
                    errors.append(f"{webhook.topic}: {message}")
                    _logger.warning("Webhook %s registration error: %s", webhook.topic, message)
                    webhook.write({
                        'state': 'failed',
                        'error_message': message,
                        'last_synced_at': fields.Datetime.now(),
                        'last_response': str(data),
                    })
                    continue

                subscription = result.get("webhookSubscription") or {}
                webhook_gid = subscription.get("id", "")
                webhook.write({
                    'shopify_webhook_gid': webhook_gid,
                    'state': 'active',
                    'error_message': False,
                    'last_synced_at': fields.Datetime.now(),
                    'last_response': str(result),
                })
                registered += 1
                _logger.info("Registered webhook %s → %s", webhook.topic, webhook_gid)

            except Exception as exception:
                error_message = str(exception)
                errors.append(f"{webhook.topic}: {error_message}")
                webhook.write({
                    'state': 'failed',
                    'error_message': error_message,
                    'last_synced_at': fields.Datetime.now(),
                    'last_response': error_message,
                })

        summary = _("Registered %d webhook(s).") % registered
        if errors:
            summary += "\n" + _("Errors:") + " " + "; ".join(errors)

        notification_type = 'success' if not errors else ('warning' if registered else 'danger')
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Webhooks'),
                'message': summary,
                'type': notification_type,
                'sticky': bool(errors),
            },
        }



    def shopify_customers(self):
        return {
            'name': _('Shopify Customers'),
            'type': 'ir.actions.act_window',
            'res_model': 'res.partner',
            'view_mode': 'tree,form',
            'domain': [('shopify_instance_id', '=', self.id)],
            'context': dict(self._context, create=False),
        }

    def shopify_products(self):
        return {
            'name': _('Shopify Products'),
            'type': 'ir.actions.act_window',
            'res_model': 'product.template',
            'view_mode': 'tree,form',
            'domain': [('shopify_instance_id', '=', self.id)],
            'context': dict(self._context, create=False),
        }

    def shopify_orders(self):
        return {
            'name': _('Shopify Orders'),
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'view_mode': 'tree,form',
            'domain': [('shopify_instance_id', '=', self.id)],
            'context': dict(self._context, create=False),
        }

    def shopify_webhooks(self):
        return {
            'name': _('Webhooks'),
            'type': 'ir.actions.act_window',
            'res_model': 'shopify.webhook',
            'view_mode': 'tree,form',
            'domain': [('shopify_instance_id', '=', self.id)],
            'context': dict(self._context),
        }

    def shopify_locations(self):
        return {
            'name': _('Shopify Locations'),
            'type': 'ir.actions.act_window',
            'res_model': 'shopify.location',
            'view_mode': 'tree,form',
            'domain': [('shopify_instance_id', '=', self.id)],
            'context': dict(self._context, create=False),
        }

    def action_import_export(self):
        self.ensure_one()
        shopify_instance_param = self.env[
            'ir.config_parameter'].sudo().get_param(
            'cyllo_shopify_connector.shopify_instance_id'
        )
        instance_exists = (
                shopify_instance_param
                and self.env['shopify.configuration'].sudo().browse(
            int(shopify_instance_param)
        ).exists()
        )
        if not instance_exists:
            raise ValidationError(
                _(
                    "No Shopify instance is configured in Settings."
                )
            )
        return {
            'name': _('Shopify Operations'),
            'type': 'ir.actions.act_window',
            'res_model': 'shopify.operation.wizard',
            'view_mode': 'form',
            'view_id': self.env.ref(
                'cyllo_shopify_connector.view_shopify_operation_wizard_form'
            ).id,
            'target': 'new',
            'context': {
                'default_shopify_instance_id': self.id,
            },
        }
