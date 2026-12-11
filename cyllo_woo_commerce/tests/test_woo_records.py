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
from odoo.tests import common


class TestWooLogs(common.TransactionCase):
    """Tests for the WooCommerce synchronisation log."""

    def test_log_entry_is_stored(self):
        """A log entry records the trigger, the status and the description."""
        log = self.env['woo.logs'].create({
            'status': 'success',
            'trigger': 'import',
            'description': 'Imported 12 products',
        })
        self.assertEqual(log.status, 'success')
        self.assertEqual(log.trigger, 'import')
        self.assertEqual(log.description, 'Imported 12 products')

    def test_failed_log_entry(self):
        """Failures are recorded with their description."""
        log = self.env['woo.logs'].create({
            'status': 'failed',
            'trigger': 'export',
            'description': 'Authentication failure',
        })
        self.assertEqual(log.status, 'failed')
        self.assertIn('Authentication', log.description)

    def test_logs_can_be_filtered_by_trigger(self):
        """Logs are searchable per trigger."""
        queue_log = self.env['woo.logs'].create({
            'status': 'success',
            'trigger': 'queue',
        })
        found = self.env['woo.logs'].search([('trigger', '=', 'queue')])
        self.assertIn(queue_log, found)


class TestWooMapping(common.TransactionCase):
    """Tests for the WooCommerce identifiers added on the Cyllo records."""

    def test_partner_has_woo_fields(self):
        """Customers carry their WooCommerce id and instance."""
        fields = self.env['res.partner']._fields
        self.assertIn('woo_id', fields)
        self.assertIn('instance_id', fields)
        self.assertEqual(fields['instance_id'].comodel_name,
                         'woo.commerce.instance')

    def test_product_template_has_woo_fields(self):
        """Products carry their WooCommerce id and instance."""
        fields = self.env['product.template']._fields
        self.assertIn('woo_id', fields)
        self.assertIn('instance_id', fields)

    def test_sale_order_has_woo_fields(self):
        """Orders carry their WooCommerce id and instance."""
        fields = self.env['sale.order']._fields
        self.assertIn('woo_id', fields)
        self.assertIn('instance_id', fields)

    def test_category_graph_without_woo_categories(self):
        """The category dashboard is empty when nothing was imported."""
        data = self.env['product.category'].get_product_category_graph()
        self.assertEqual(data['categories_name'], [])
        self.assertEqual(data['products_count'], [])

    def test_category_graph_counts_imported_categories(self):
        """An imported category is reported with its product count."""
        category = self.env['product.category'].create({
            'name': 'Woo Imported Category',
        })
        category.sudo().write({'woo_id': '42'})
        self.env['product.template'].create({
            'name': 'Woo Product',
            'categ_id': category.id,
        })
        data = self.env['product.category'].get_product_category_graph()
        self.assertIn('Woo Imported Category', data['categories_name'])
        position = data['categories_name'].index('Woo Imported Category')
        self.assertEqual(data['products_count'][position], 1)
