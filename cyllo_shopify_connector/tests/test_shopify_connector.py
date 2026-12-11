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
from odoo.exceptions import ValidationError
from odoo.tests import common

from odoo.addons.cyllo_shopify_connector.models.shopify_tax import (
    get_or_create_tax,
    sum_tax_amount,
)


class TestShopifyConfiguration(common.TransactionCase):
    """Tests for the Shopify instance record."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.instance = cls.env['shopify.configuration'].create({
            'name': 'Test Store',
            'con_endpoint': 'client-id',
            'consumer_key': 'password',
            'consumer_secret': 'api-secret',
            'shop_name': 'cyllo-test.myshopify.com',
            'version': '2024-10',
        })

    def test_instance_defaults(self):
        """A new instance starts disconnected and on the active company."""
        self.assertEqual(self.instance.company_id, self.env.company)
        self.assertEqual(self.instance.state, 'draft')
        self.assertEqual(
            dict(self.instance._fields['state'].selection)['draft'],
            'Not Connected',
        )

    def test_graphql_url_is_built_from_shop_and_version(self):
        """The GraphQL endpoint is derived from the store name and version."""
        self.assertEqual(
            self.instance._graphql_url(),
            'https://cyllo-test.myshopify.com/admin/api/2024-10/graphql.json',
        )

    def test_counts_start_at_zero(self):
        """A fresh instance has nothing synced yet."""
        self.assertEqual(self.instance.customer_count, 0)
        self.assertEqual(self.instance.product_count, 0)
        self.assertEqual(self.instance.order_count, 0)
        self.assertEqual(self.instance.webhook_count, 0)


class TestShopifyWebhook(common.TransactionCase):
    """Tests for the Shopify webhook subscriptions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.instance = cls.env['shopify.configuration'].create({
            'name': 'Webhook Store',
            'con_endpoint': 'client-id',
            'consumer_key': 'password',
            'shop_name': 'hooks.myshopify.com',
            'version': '2024-10',
        })

    def test_callback_url_is_derived_from_topic(self):
        """The callback URL is built from the base URL and the topic."""
        base_url = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url', '').rstrip('/')
        webhook = self.env['shopify.webhook'].create({
            'shopify_instance_id': self.instance.id,
            'topic': 'ORDERS_CREATE',
        })
        self.assertEqual(webhook.callback_url,
                         f'{base_url}/webhooks/orders/create')

    def test_callback_url_handles_multi_word_topics(self):
        """Only the first underscore separates the resource from the action."""
        base_url = self.env['ir.config_parameter'].sudo().get_param(
            'web.base.url', '').rstrip('/')
        webhook = self.env['shopify.webhook'].create({
            'shopify_instance_id': self.instance.id,
            'topic': 'RETURNS_REQUEST',
        })
        self.assertEqual(webhook.callback_url,
                         f'{base_url}/webhooks/returns/request')

    def test_webhook_defaults(self):
        """A webhook starts in draft and active."""
        webhook = self.env['shopify.webhook'].create({
            'shopify_instance_id': self.instance.id,
            'topic': 'PRODUCTS_CREATE',
        })
        self.assertEqual(webhook.state, 'draft')
        self.assertTrue(webhook.active)
        self.assertFalse(webhook.shopify_webhook_gid)

    def test_duplicate_topic_is_rejected(self):
        """The same topic cannot be registered twice on one instance."""
        self.env['shopify.webhook'].create({
            'shopify_instance_id': self.instance.id,
            'topic': 'ORDERS_UPDATED',
        })
        with self.assertRaises(ValidationError):
            self.env['shopify.webhook'].create({
                'shopify_instance_id': self.instance.id,
                'topic': 'ORDERS_UPDATED',
            })

    def test_same_topic_on_another_instance_is_allowed(self):
        """Two instances may each subscribe to the same topic."""
        other = self.env['shopify.configuration'].create({
            'name': 'Second Store',
            'con_endpoint': 'client-id',
            'consumer_key': 'password',
            'shop_name': 'second.myshopify.com',
            'version': '2024-10',
        })
        self.env['shopify.webhook'].create({
            'shopify_instance_id': self.instance.id,
            'topic': 'CUSTOMERS_CREATE',
        })
        webhook = self.env['shopify.webhook'].create({
            'shopify_instance_id': other.id,
            'topic': 'CUSTOMERS_CREATE',
        })
        self.assertTrue(webhook.id)

    def test_instance_lists_its_webhooks(self):
        """Webhooks are reachable from their instance."""
        webhook = self.env['shopify.webhook'].create({
            'shopify_instance_id': self.instance.id,
            'topic': 'ORDERS_FULFILLED',
        })
        self.assertIn(webhook, self.instance.webhook_ids)
        self.instance.invalidate_recordset(['webhook_count'])
        self.assertEqual(self.instance.webhook_count, 1)


class TestShopifyLog(common.TransactionCase):
    """Tests for the Shopify operation log."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.instance = cls.env['shopify.configuration'].create({
            'name': 'Log Store',
            'con_endpoint': 'client-id',
            'consumer_key': 'password',
            'shop_name': 'logs.myshopify.com',
            'version': '2024-10',
        })

    def test_log_helper_creates_an_entry(self):
        """The _log helper records the operation against the instance."""
        partner = self.env['res.partner'].create({'name': 'Shopify Customer'})
        self.env['log.message']._log(
            self.env,
            operation='Import Customers',
            state='success',
            instance=self.instance,
            model_name='res.partner',
            record_id=partner.id,
            shopify_id='123456',
            message='Imported 1 customer',
        )
        log = self.env['log.message'].search([
            ('shopify_instance_id', '=', self.instance.id),
        ])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.operation, 'Import Customers')
        self.assertEqual(log.state, 'success')
        self.assertEqual(log.model_name, 'res.partner')
        self.assertEqual(log.record_id, partner.id)
        self.assertEqual(log.shopify_id, '123456')

    def test_open_record_returns_an_action(self):
        """A log pointing at an existing record opens it."""
        partner = self.env['res.partner'].create({'name': 'Openable Customer'})
        log = self.env['log.message'].create({
            'operation': 'Import Customers',
            'state': 'success',
            'model_name': 'res.partner',
            'record_id': partner.id,
        })
        action = log.action_open_record()
        self.assertEqual(action['res_model'], 'res.partner')
        self.assertEqual(action['res_id'], partner.id)

    def test_open_record_without_target(self):
        """A log without a target record has nothing to open."""
        log = self.env['log.message'].create({
            'operation': 'Import Products',
            'state': 'error',
        })
        self.assertFalse(log.action_open_record())

    def test_open_record_with_deleted_target(self):
        """A log pointing at a deleted record has nothing to open."""
        partner = self.env['res.partner'].create({'name': 'Doomed Customer'})
        log = self.env['log.message'].create({
            'operation': 'Import Customers',
            'state': 'success',
            'model_name': 'res.partner',
            'record_id': partner.id,
        })
        partner.unlink()
        self.assertFalse(log.action_open_record())

    def test_open_record_with_unknown_model(self):
        """A log referencing an unknown model is handled gracefully."""
        log = self.env['log.message'].create({
            'operation': 'Import Something',
            'state': 'warning',
            'model_name': 'not.a.real.model',
            'record_id': 1,
        })
        self.assertFalse(log.action_open_record())


class TestShopifyTax(common.TransactionCase):
    """Tests for the Shopify tax resolution helpers."""

    def test_sum_tax_amount_from_price_set(self):
        """Amounts are read from the Shopify money bag when present."""
        lines = [
            {'priceSet': {'shopMoney': {'amount': '1.50'}}},
            {'priceSet': {'shopMoney': {'amount': '2.25'}}},
        ]
        self.assertAlmostEqual(sum_tax_amount(lines), 3.75, places=2)

    def test_sum_tax_amount_falls_back_to_price(self):
        """A plain price is used when no money bag is provided."""
        self.assertAlmostEqual(sum_tax_amount([{'price': '4.00'}]), 4.0, places=2)

    def test_sum_tax_amount_ignores_bad_values(self):
        """Unparsable amounts do not break the total."""
        lines = [{'price': 'not-a-number'}, {'price': '2.00'}]
        self.assertAlmostEqual(sum_tax_amount(lines), 2.0, places=2)

    def test_sum_tax_amount_of_nothing(self):
        """No tax lines means no tax."""
        self.assertEqual(sum_tax_amount([]), 0.0)
        self.assertEqual(sum_tax_amount(None), 0.0)

    def test_get_or_create_tax_creates_a_sale_tax(self):
        """An unknown Shopify tax is created as a percentage sale tax."""
        taxes = get_or_create_tax(
            self.env, [{'title': 'Cyllo Shopify VAT', 'rate': 0.18}])
        self.assertEqual(len(taxes), 1)
        self.assertAlmostEqual(taxes.amount, 18.0, places=4)
        self.assertEqual(taxes.amount_type, 'percent')
        self.assertEqual(taxes.type_tax_use, 'sale')
        self.assertIn('Cyllo Shopify VAT', taxes.name)

    def test_get_or_create_tax_reuses_an_existing_tax(self):
        """Importing the same tax twice does not duplicate it."""
        first = get_or_create_tax(
            self.env, [{'title': 'Cyllo Reused Tax', 'rate': 0.05}])
        second = get_or_create_tax(
            self.env, [{'title': 'Cyllo Reused Tax', 'rate': 0.05}])
        self.assertEqual(first, second)

    def test_get_or_create_tax_skips_zero_rates(self):
        """Zero rated or unnamed lines are ignored."""
        self.assertFalse(get_or_create_tax(
            self.env, [{'title': 'Zero Tax', 'rate': 0.0}]))
        self.assertFalse(get_or_create_tax(
            self.env, [{'title': '', 'rate': 0.18}]))

    def test_sale_order_line_stores_the_shopify_tax(self):
        """sale.order.line is extended with the Shopify reported tax amount."""
        field = self.env['sale.order.line']._fields.get('shopify_tax_amount')
        self.assertTrue(field)
        self.assertEqual(field.type, 'float')
