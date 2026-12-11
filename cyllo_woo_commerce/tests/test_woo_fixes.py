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
from unittest.mock import MagicMock, patch

from odoo.tests import common

OPERATION = 'odoo.addons.cyllo_woo_commerce.wizard.woo_operation'
INSTANCE = 'odoo.addons.cyllo_woo_commerce.models.woo_commerce_instance'


class TestWooFixes(common.TransactionCase):
    """Tests for the behaviour fixes of the WooCommerce connector."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with patch(f'{INSTANCE}.API') as api, \
                patch(f'{INSTANCE}.requests.get'):
            api.return_value.url = 'https://shop.example.com/index.php/'
            api.return_value.get.return_value.status_code = 200
            api.return_value.get.return_value.json.return_value = {
                'settings': {'currency': 'USD'}}
            cls.instance = cls.env['woo.commerce.instance'].create({
                'name': 'Test Store', 'consumer_key': 'ck',
                'consumer_secret': 'cs', 'api_key': 'key',
                'store_url': 'https://shop.example.com'})
        cls.model = cls.env['ir.model']._get('woo.operation')
        # Only the jobs created by the tests must be processed.
        cls.env['job.cron'].search([('state', '=', 'pending')]).write(
            {'state': 'done'})

    def _job(self, function, data=None, instance=None):
        return self.env['job.cron'].create({
            'model_id': self.model.id, 'function': function,
            'data': data or [], 'instance_id': (instance or self.instance).id})

    # ------------------------------------------------------------------
    # Normal orders must not be touched by the WooCommerce status logic
    # ------------------------------------------------------------------
    def test_normal_order_invoiced_quantity_is_kept(self):
        """Reading the WooCommerce fields keeps qty_invoiced of normal
        orders."""
        partner = self.env['res.partner'].create({'name': 'Plain Customer'})
        product = self.env['product.product'].create(
            {'name': 'Plain Product', 'type': 'service'})
        order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {'product_id': product.id,
                                   'product_uom_qty': 2})]})
        order.order_line.qty_invoiced = 2
        order.invalidate_recordset(['state_check'])
        self.assertTrue(order.state_check)
        self.assertEqual(order.order_line.qty_invoiced, 2)

    def test_woo_order_state_check_works_for_many_orders(self):
        """The compute method does not fail for several orders."""
        partner = self.env['res.partner'].create({'name': 'Many Orders'})
        orders = self.env['sale.order']
        for index in range(2):
            orders |= self.env['sale.order'].create({
                'partner_id': partner.id,
                'woo_id': str(900 + index), 'instance_id': self.instance.id})
        self.assertEqual(orders.mapped('state_check'), [True, True])

    def test_status_change_is_sent_for_every_order(self):
        """Changing the status of many orders updates each one in WooCommerce
        and ignores orders that are not from WooCommerce."""
        self.instance.stage_change_orders = True
        partner = self.env['res.partner'].create({'name': 'Status Customer'})
        woo_orders = self.env['sale.order'].create([
            {'partner_id': partner.id, 'woo_id': '11',
             'instance_id': self.instance.id},
            {'partner_id': partner.id, 'woo_id': '12',
             'instance_id': self.instance.id}])
        plain = self.env['sale.order'].create({'partner_id': partner.id})
        api = MagicMock()
        with patch.object(type(self.instance), 'get_api', return_value=api):
            (woo_orders | plain).write({'woo_order_status': 'on_hold'})
            plain.write({'note': 'no status change'})
        calls = [call.args for call in api.put.call_args_list]
        self.assertEqual(calls, [('orders/11', {'status': 'on-hold'}),
                                 ('orders/12', {'status': 'on-hold'})])

    def test_blocked_delete_does_not_touch_woocommerce(self):
        """A product that Cyllo refuses to delete stays in WooCommerce."""
        self.instance.product_delete = True
        product = self.env['product.template'].create({
            'name': 'Stocked', 'detailed_type': 'product',
            'woo_id': '555', 'instance_id': self.instance.id})
        api = MagicMock()
        with patch.object(type(self.instance), 'get_api', return_value=api):
            with patch.object(type(self.env['product.template']),
                              '_unlink_except_active_pos_session',
                              create=True), \
                    patch('odoo.addons.product.models.product_template.'
                          'ProductTemplate.unlink',
                          side_effect=Exception('blocked')):
                with self.assertRaises(Exception):
                    product.unlink()
        api.delete.assert_not_called()

    def test_delete_is_sent_after_deleting_in_cyllo(self):
        """Deleting a product also deletes it in WooCommerce."""
        self.instance.product_delete = True
        product = self.env['product.template'].create({
            'name': 'Service', 'detailed_type': 'service',
            'woo_id': '556', 'instance_id': self.instance.id})
        api = MagicMock()
        with patch.object(type(self.instance), 'get_api', return_value=api):
            product.unlink()
        api.delete.assert_called_once_with('products/556',
                                           params={'force': True})

    # ------------------------------------------------------------------
    # Job queue
    # ------------------------------------------------------------------
    def test_job_is_done_and_uses_its_own_instance(self):
        """A job is processed with the wizard of its own store."""
        job = self._job('customer_create', [{'id': 1}])
        with patch(f'{OPERATION}.WooOperation.customer_create') as method, \
                patch(f'{OPERATION}.requests.get'):
            self.env['job.cron']._do_job()
        self.assertEqual(job.state, 'done')
        method.assert_called_once()
        self.assertEqual(method.call_args.args[1], self.instance)

    def test_failed_job_is_logged_with_the_reason(self):
        """A failing job is marked as failed and the reason is logged."""
        job = self._job('customer_create', [{'id': 1}])
        with patch(f'{OPERATION}.WooOperation.customer_create',
                   side_effect=KeyError('description')), \
                patch(f'{OPERATION}.requests.get'):
            self.env['job.cron']._do_job()
        self.assertEqual(job.state, 'failed')
        log = self.env['woo.logs'].search([('status', '=', 'failed')],
                                          order='id desc', limit=1)
        self.assertIn('customer_create', log.description)
        self.assertIn('description', log.description)

    def test_wizard_is_created_when_it_was_cleaned_up(self):
        """Jobs still work after the transient wizards were removed."""
        self.env['woo.operation'].search([]).unlink()
        job = self._job('customer_create', [{'id': 1}])
        with patch(f'{OPERATION}.WooOperation.customer_create'), \
                patch(f'{OPERATION}.requests.get'):
            self.env['job.cron']._do_job()
        self.assertEqual(job.state, 'done')
        self.assertEqual(
            self.env['woo.operation'].search([]).mapped('store_url'),
            [self.instance.store_url])

    # ------------------------------------------------------------------
    # Product import helpers
    # ------------------------------------------------------------------
    def test_image_without_url_is_ignored(self):
        """A product or variant without an image does not fail."""
        operation = self.env['woo.operation']
        self.assertFalse(operation.get_image_data(''))
        self.assertFalse(operation.get_image_data(None))
        self.assertEqual(
            operation.get_product_image(
                {'name': 'No image', 'images': [{'id': 0, 'src': ''}]}),
            {'main_image': {'image_1920': False},
             'product_template_image_ids': []})

    def test_variant_attribute_lines_use_the_option(self):
        """Global attributes of variations create the attribute lines."""
        attribute = self.env['product.attribute'].create({
            'name': 'Color', 'woo_id': '90021',
            'value_ids': [(0, 0, {'name': 'Red'}), (0, 0, {'name': 'Blue'})]})
        variations = [
            {'attributes': [{'id': 90021, 'name': 'Color', 'option': 'Red'}]},
            {'attributes': [{'id': 90021, 'name': 'Color', 'option': 'Blue'}]}]
        lines = self.env['woo.operation'].get_attribute_line_vals(variations)
        self.assertEqual(len(lines), 1)
        values = lines[0][2]
        self.assertEqual(values['attribute_id'], attribute.id)
        self.assertCountEqual(values['value_ids'][0][2],
                              attribute.value_ids.ids)

    def test_variant_price_is_imported(self):
        """The WooCommerce price of a variant is kept."""
        variants = self.env['woo.operation'].update_variants([{
            'id': 202, 'description': '', 'sku': 'SKU', 'weight': '1',
            'dimensions': {'length': '', 'width': '', 'height': ''},
            'attributes': [], 'price': '62', 'image': {'id': 0, 'src': ''}}])
        self.assertEqual(variants[0]['woo_price'], 62.0)
        self.assertFalse(variants[0]['image_variant_1920'])

    def test_variant_stock_is_replaced_not_added(self):
        """Updating variant stock again does not add the quantity twice."""
        template = self.env['product.template'].create({
            'name': 'Shoes', 'detailed_type': 'product'})
        variant = template.product_variant_id
        variant.woo_var_id = '201'
        operation = self.env['woo.operation']
        operation.create_stock_variants({201: 10}, template)
        operation.create_stock_variants({201: 10}, template)
        self.assertEqual(variant.qty_available, 10)
