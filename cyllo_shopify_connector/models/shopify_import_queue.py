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

import json
import logging
import base64
import requests
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

from .shopify_queue_utils import _make_shopify_order_name

_logger = logging.getLogger(__name__)


class ShopifyProductQueue(models.Model):
    """Shopify Product Import Queue."""

    _name = 'shopify.product.queue'
    _description = 'Shopify Product Queue'
    _inherit = ['mail.thread', 'shopify.queue.mixin']

    _sequence_code = 'shopify.product.queue'
    _notification_title = _('Product Queue Processed')

    queue_line_ids = fields.One2many('shopify.product.queue.line', 'queue_id',
                                     string='Lines')

    def _get_batch_limit(self):
        """Return the import product batch limit."""
        return self.shopify_instance_id.import_product_limit


class ShopifyProductQueueLine(models.Model):
    """Shopify Product Import Queue Line."""

    _name = 'shopify.product.queue.line'
    _description = 'Shopify Product Queue Line'
    _inherit = ['shopify.queue.line.mixin']

    queue_id = fields.Many2one('shopify.product.queue', required=True,
                               ondelete='cascade', string='Queue')
    shopify_id  = fields.Char(string='Shopify Product ID', required=True)
    name        = fields.Char(string='Product Name')
    shopify_sku = fields.Char(string='SKU')
    data        = fields.Text(string='Raw JSON')
    product_id  = fields.Many2one('product.template', string='Cyllo Product', readonly=True)

    def _process(self):
        """Process the import product queue line."""
        for line in self:
            shopify_id = line.shopify_id
            try:
                line.state = 'in_progress'
                payload = json.loads(line.data or '{}')

                product = self.env['product.template'].search(
                    [('shopify_id', '=', shopify_id),
                     ('shopify_instance_id', '=', line.shopify_instance_id.id)], limit=1)

                if not product and line.shopify_sku:
                    product_variant = self.env['product.product'].search(
                        [('default_code', '=', line.shopify_sku)], limit=1)
                    if product_variant:
                        product = product_variant.product_tmpl_id

                raw_type = (payload.get('productType') or '').strip().lower()
                if 'consu' in raw_type:
                    product_type = 'consu'
                elif 'serv' in raw_type:
                    product_type = 'service'
                else:
                    product_type = 'product'

                vals = {
                    'name':                payload.get('title') or line.name or 'Unknown',
                    'shopify_id':          shopify_id,
                    'shopify_instance_id': line.shopify_instance_id.id,
                    'detailed_type':       product_type,
                    'type':                product_type,
                    'description_sale':    payload.get('descriptionHtml') or '',
                }

                if product:
                    product.write(vals)
                else:
                    product = self.env['product.template'].create(vals)

                self.env['shopify.operation.wizard']._import_product_variants(product, payload)
                self._import_product_images(product, payload)

                line.write({'state': 'done', 'product_id': product.id,
                            'log_message': 'OK',
                            'processed_date': fields.Datetime.now()})
                self.env['log.message']._log(
                    self.env, 'Import Product (Queue)', 'success',
                    instance=line.shopify_instance_id,
                    model_name='product.template',
                    record_id=product.id,
                    shopify_id=shopify_id,
                    message=_('Successfully imported product "%s" from queue line.') % product.name
                )
            except Exception as exception:
                line.write({'state': 'failed',
                            'log_message': str(exception),
                            'processed_date': fields.Datetime.now(),
                            'retry_count': line.retry_count + 1,})
                self.env['log.message']._log(
                    self.env, 'Import Product (Queue)', 'error',
                    instance=line.shopify_instance_id,
                    model_name='product.template',
                    shopify_id=shopify_id,
                    message=str(exception)
                )
                _logger.exception("ProductQueueLine._process error: %s", line.shopify_id)

    def _import_product_images(self, product_template, shopify_payload):
        """Download and attach images to the product template."""
        image_edges = shopify_payload.get('images', {}).get('edges') or []
        if not image_edges:
            return

        first_done = False
        for image_edge in image_edges:
            image_node = image_edge.get('node', {})
            src = image_node.get('src') or image_node.get('url', '')
            if not src:
                continue
            try:
                response = requests.get(src, timeout=15)
                if response.status_code != 200:
                    _logger.warning("Image download HTTP %s for %s", response.status_code, src)
                    continue
                image_data = base64.b64encode(response.content).decode('utf-8')
                alt_text = image_node.get('altText') or product_template.name

                if not first_done:
                    product_template.write({'image_1920': image_data})
                    first_done = True
                else:
                    existing_image = self.env['product.image'].search(
                        [('product_tmpl_id', '=', product_template.id),
                         ('name', '=', alt_text)], limit=1)
                    if existing_image:
                        existing_image.write({'image_1920': image_data})
                    else:
                        self.env['product.image'].create({
                            'product_tmpl_id': product_template.id,
                            'name': alt_text,
                            'image_1920': image_data,
                        })
            except Exception as error:
                _logger.warning("Could not import image from %s: %s", src, error)


class ShopifyCustomerQueue(models.Model):
    """Shopify Customer Import Queue."""

    _name = 'shopify.customer.queue'
    _description = 'Shopify Customer Queue'
    _inherit = ['mail.thread', 'shopify.queue.mixin']

    _sequence_code = 'shopify.customer.queue'
    _notification_title = _('Customer Queue Processed')

    queue_line_ids = fields.One2many('shopify.customer.queue.line', 'queue_id',
                                     string='Lines')

    def _get_batch_limit(self):
        """Return the import customer batch limit."""
        return self.shopify_instance_id.import_customer_limit


class ShopifyCustomerQueueLine(models.Model):
    """Shopify Customer Import Queue Line."""

    _name = 'shopify.customer.queue.line'
    _description = 'Shopify Customer Queue Line'
    _inherit = ['shopify.queue.line.mixin']

    queue_id = fields.Many2one('shopify.customer.queue', required=True,
                               ondelete='cascade', string='Queue')
    shopify_id = fields.Char(string='Shopify Customer ID', required=True)
    name       = fields.Char(string='Customer Name')
    email      = fields.Char(string='Email')
    data       = fields.Text(string='Raw JSON')
    partner_id = fields.Many2one('res.partner', string='Cyllo Customer', readonly=True)

    def _process(self):
        """Process the import customer queue line."""
        for line in self:
            try:
                line.state = 'in_progress'
                payload = json.loads(line.data or '{}')
                shopify_id = line.shopify_id

                partner = self.env['res.partner'].search(
                    [('shopify_id', '=', shopify_id),
                     ('shopify_instance_id', '=', line.shopify_instance_id.id)], limit=1)

                if not partner and (line.email or payload.get('email')):
                    email = line.email or payload.get('email')
                    partner = self.env['res.partner'].search(
                        [('email', '=', email)], limit=1)

                default_address = payload.get('defaultAddress') or {}
                first_name = payload.get('firstName', '')
                last_name  = payload.get('lastName', '')
                customer_name = f"{first_name} {last_name}".strip() or payload.get('email', 'Unknown')
                country = self.env['res.country'].search(
                    [('code', '=', default_address.get('countryCode', ''))], limit=1)

                default_address_raw = default_address.get('id')
                default_address_id = False
                if default_address_raw:
                    default_address_str = str(default_address_raw).strip()
                    if default_address_str.startswith("gid://shopify/MailingAddress/"):
                        default_address_id = default_address_str
                    else:
                        numeric_id = default_address_str.split("/")[-1]
                        if numeric_id.isdigit():
                            default_address_id = f"gid://shopify/MailingAddress/{numeric_id}"
                        else:
                            default_address_id = default_address_str

                vals = {
                    'name': customer_name,
                    'email': payload.get('email', ''),
                    'phone': payload.get('phone', ''),
                    'street': default_address.get('address1', ''),
                    'street2': default_address.get('address2', ''),
                    'city': default_address.get('city', ''),
                    'zip': default_address.get('zip', ''),
                    'country_id': country.id if country else False,
                    'shopify_id': shopify_id,
                    'shopify_instance_id': line.shopify_instance_id.id,
                    'shopify_address_id': default_address_id or False,
                    'customer_rank': 1,
                }
                if partner:
                    partner.write(vals)
                else:
                    partner = self.env['res.partner'].create(vals)

                address_list = payload.get('addresses') or payload.get('addressesV2', {}).get('edges') or []
                partner._sync_shopify_addresses(line.shopify_instance_id, address_list, default_address_id)

                line.write({'state': 'done', 'partner_id': partner.id,
                            'log_message': 'OK', 'processed_date': fields.Datetime.now()})
                self.env['log.message']._log(
                    self.env, 'Import Customer (Queue)', 'success',
                    instance=line.shopify_instance_id,
                    model_name='res.partner',
                    record_id=partner.id,
                    shopify_id=shopify_id,
                    message=_('Successfully imported customer "%s" from queue line.') % partner.name
                )
            except Exception as exception:
                line.write({'state': 'failed',
                            'log_message': str(exception),
                            'processed_date': fields.Datetime.now(),
                            'retry_count': line.retry_count + 1,
                            })
                self.env['log.message']._log(
                    self.env, 'Import Customer (Queue)', 'error',
                    instance=line.shopify_instance_id,
                    model_name='res.partner',
                    shopify_id=shopify_id,
                    message=str(exception)
                )
                _logger.exception("CustomerQueueLine._process error: %s", line.shopify_id)


class ShopifyOrderQueue(models.Model):
    """Shopify Order Import Queue."""

    _name = 'shopify.order.queue'
    _description = 'Shopify Order Queue'
    _inherit = ['mail.thread', 'shopify.queue.mixin']

    _sequence_code = 'shopify.order.queue'
    _notification_title = _('Order Queue Processed')

    queue_line_ids = fields.One2many('shopify.order.queue.line', 'queue_id',
                                     string='Lines')

    def _get_batch_limit(self):
        """Return the import order batch limit."""
        return self.shopify_instance_id.import_order_limit


class ShopifyOrderQueueLine(models.Model):
    """Shopify Order Import Queue Line."""

    _name = 'shopify.order.queue.line'
    _description = 'Shopify Order Queue Line'
    _inherit = ['shopify.tax.mixin', 'shopify.queue.line.mixin']

    queue_id = fields.Many2one('shopify.order.queue', required=True,
                               ondelete='cascade', string='Queue')
    shopify_id         = fields.Char(string='Shopify Order ID', required=True)
    shopify_order_name = fields.Char(string='Shopify Order Ref')
    data               = fields.Text(string='Raw JSON')
    order_id           = fields.Many2one('sale.order', string='Cyllo Order', readonly=True)

    @api.model
    def _import_order_from_payload(self, instance, payload, shopify_id, raw_shopify_name):
        """Import and create/update sale order from the Shopify payload."""
        cyllo_order_name = _make_shopify_order_name(raw_shopify_name)

        order = self.env['sale.order'].search(
            [('shopify_id', '=', shopify_id),
             ('shopify_instance_id', '=', instance.id)], limit=1)

        if not order and cyllo_order_name:
            order = self.env['sale.order'].search(
                [('name', '=', cyllo_order_name)], limit=1)

        if not order and raw_shopify_name:
            order = self.env['sale.order'].search(
                [('name', '=', raw_shopify_name)], limit=1)

        if order:
            if order.state == 'cancel':
                self.env['log.message']._log(
                    self.env, 'Import Order', 'success',
                    instance=instance,
                    model_name='sale.order',
                    record_id=order.id,
                    shopify_id=shopify_id,
                    message=_('Order "%s" is already cancelled in Cyllo – skipped re-import.') % order.name
                )
                return order

            status_vals = order._map_shopify_statuses(
                payload.get('displayFinancialStatus', '_UNSET_'),
                payload.get('displayFulfillmentStatus', '_UNSET_')
            )
            write_vals = {
                'shopify_id': shopify_id,
                'shopify_instance_id': instance.id,
            }
            write_vals.update(status_vals)
            order.write(write_vals)
            order.action_shopify_post_sync_process(
                financial_status=payload.get('displayFinancialStatus', '_UNSET_'),
                fulfillment_status=payload.get('displayFulfillmentStatus', '_UNSET_')
            )
            self.env['log.message']._log(
                self.env, 'Import Order', 'success',
                instance=instance,
                model_name='sale.order',
                record_id=order.id,
                shopify_id=shopify_id,
                message=_('Successfully updated existing order "%s" (direct import).') % order.name
            )
            return order

        customer_data = payload.get('customer') or {}
        partner = False
        if customer_data.get('id'):
            customer_id = str(customer_data['id']).split('/')[-1]
            partner = self.env['res.partner'].search(
                [('shopify_id', '=', customer_id)], limit=1)
            if not partner and customer_data.get('email'):
                partner = self.env['res.partner'].search(
                    [('email', '=', customer_data['email'])], limit=1)
            if not partner:
                first_name = customer_data.get('firstName', '')
                last_name  = customer_data.get('lastName', '')
                customer_name = f"{first_name} {last_name}".strip() or customer_data.get('email', 'Unknown')
                partner = self.env['res.partner'].create({
                    'name': customer_name, 'email': customer_data.get('email', ''),
                    'shopify_id': customer_id,
                    'shopify_instance_id': instance.id,
                    'customer_rank': 1,
                })

        public_partner = self.env.ref('base.public_partner', raise_if_not_found=False)
        order_create_vals = {
            'partner_id': partner.id if partner else (public_partner.id if public_partner else 1),
            'shopify_id': shopify_id,
            'shopify_instance_id': instance.id,
            'company_id': instance.company_id.id,
        }
        if cyllo_order_name:
            order_create_vals['name'] = cyllo_order_name
        status_vals = self.env['sale.order']._map_shopify_statuses(
            payload.get('displayFinancialStatus', '_UNSET_'),
            payload.get('displayFulfillmentStatus', '_UNSET_')
        )
        order_create_vals.update(status_vals)
        order = self.env['sale.order'].create(order_create_vals)
        for edge in payload.get('lineItems', {}).get('edges', []):
            node = edge.get('node', {})
            variant = node.get('variant') or {}
            prod_node = variant.get('product') or {}
            product = False
            product_shopify_id = False
            if prod_node.get('id'):
                product_shopify_id = prod_node['id'].split('/')[-1]
                product_template = self.env['product.template'].search(
                    [('shopify_id', '=', product_shopify_id)], limit=1)
                if product_template and product_template.product_variant_id:
                    product = product_template.product_variant_id

            sku = variant.get('sku')
            if not product and sku:
                product = self.env['product.product'].search(
                    [('default_code', '=', sku)], limit=1)

            if not product:
                raise ValidationError(
                    _("Product not found in Cyllo (Shopify Product ID: %s, SKU: %s). "
                      "Please import products first.") % (product_shopify_id or 'None', sku or 'None')
                )

            line_tax_lines = node.get('taxLines') or []

            if not line_tax_lines:
                line_tax_lines = payload.get('taxLines') or []
            cyllo_taxes = self._get_or_create_tax(line_tax_lines)

            shopify_tax_amount = sum(
                float(
                    tax_line.get('priceSet', {}).get('shopMoney', {}).get('amount') or
                    tax_line.get('price') or 0.0
                )
                for tax_line in line_tax_lines
            )

            sale_order_line_vals = {
                'order_id': order.id,
                'name': node.get('title', ''),
                'product_uom_qty': node.get('quantity', 1),
                'price_unit': float(variant.get('price') or 0),
                'product_id': product.id,
                'product_uom': product.uom_id.id,
                'shopify_tax_amount': shopify_tax_amount,
            }
            if cyllo_taxes:
                sale_order_line_vals['tax_id'] = [(6, 0, cyllo_taxes.ids)]
            self.env['sale.order.line'].create(sale_order_line_vals)

        shipping_product = instance.shipping_product_id
        if shipping_product:
            shipping_edges = payload.get('shippingLines', {}).get('edges', []) if isinstance(payload.get('shippingLines'), dict) else []
            for shipping_edge in shipping_edges:
                shipping_node = shipping_edge.get('node', {})
                shipping_price = float(
                    shipping_node.get('priceSet', {}).get('shopMoney', {}).get('amount') or
                    shipping_node.get('originalPriceSet', {}).get('shopMoney', {}).get('amount') or
                    0.0
                )
                if shipping_price > 0:
                    self.env['sale.order.line'].create({
                        'order_id': order.id,
                        'name': shipping_node.get('title') or 'Shipping',
                        'product_uom_qty': 1.0,
                        'price_unit': shipping_price,
                        'product_id': shipping_product.id,
                        'product_uom': shipping_product.uom_id.id,
                    })

            shipping_lines = payload.get('shipping_lines', []) if isinstance(payload.get('shipping_lines'), list) else []
            for shipping_line in shipping_lines:
                shipping_price = float(shipping_line.get('price') or 0.0)
                if shipping_price > 0:
                    self.env['sale.order.line'].create({
                        'order_id': order.id,
                        'name': shipping_line.get('title') or 'Shipping',
                        'product_uom_qty': 1.0,
                        'price_unit': shipping_price,
                        'product_id': shipping_product.id,
                        'product_uom': shipping_product.uom_id.id,
                    })

        discount_product = instance.discount_product_id
        if discount_product:
            discount_amount = 0.0

            if 'totalDiscountsSet' in payload:
                discount_amount = float(payload.get('totalDiscountsSet', {}).get('shopMoney', {}).get('amount') or 0.0)

            elif 'total_discounts' in payload:
                discount_amount = float(payload.get('total_discounts') or 0.0)

            if discount_amount > 0:
                self.env['sale.order.line'].create({
                    'order_id': order.id,
                    'name': 'Discount',
                    'product_uom_qty': 1.0,
                    'price_unit': -discount_amount,
                    'product_id': discount_product.id,
                    'product_uom': discount_product.uom_id.id,
                })

        order.action_shopify_post_sync_process(
            financial_status=payload.get('displayFinancialStatus', '_UNSET_'),
            fulfillment_status=payload.get('displayFulfillmentStatus', '_UNSET_')
        )

        self.env['log.message']._log(
            self.env, 'Import Order', 'success',
            instance=instance,
            model_name='sale.order',
            record_id=order.id,
            shopify_id=shopify_id,
            message=_('Successfully created order "%s" (direct import).') % order.name
        )
        return order

    def _process(self):
        """Process the import order queue line."""
        for line in self:
            try:
                line.state = 'in_progress'
                payload = json.loads(line.data or '{}')
                shopify_id = line.shopify_id
                raw_shopify_name = line.shopify_order_name or payload.get('name', '')

                order = self._import_order_from_payload(
                    line.shopify_instance_id,
                    payload,
                    shopify_id,
                    raw_shopify_name
                )

                line.write({
                    'state': 'done',
                    'order_id': order.id,
                    'log_message': 'OK',
                    'processed_date': fields.Datetime.now()
                })
                self.env['log.message']._log(
                    self.env, 'Import Order (Queue)', 'success',
                    instance=line.shopify_instance_id,
                    model_name='sale.order',
                    record_id=order.id,
                    shopify_id=shopify_id,
                    message=_('Successfully processed order "%s" from queue line.') % order.name
                )
            except Exception as exception:
                line.write({
                    'state': 'failed',
                    'log_message': str(exception),
                    'processed_date': fields.Datetime.now(),
                    'retry_count': line.retry_count + 1,
                })
                self.env['log.message']._log(
                    self.env, 'Import Order (Queue)', 'error',
                    instance=line.shopify_instance_id,
                    model_name='sale.order',
                    shopify_id=line.shopify_id,
                    message=str(exception)
                )
                _logger.exception("OrderQueueLine._process error: %s", line.shopify_id)


class ShopifyInventoryQueue(models.Model):
    """Shopify Inventory Import Queue."""

    _name = 'shopify.inventory.queue'
    _description = 'Shopify Inventory Queue'
    _inherit = ['mail.thread', 'shopify.queue.mixin']

    _sequence_code = 'shopify.inventory.queue'
    _notification_title = _('Inventory Queue Processed')

    queue_line_ids = fields.One2many('shopify.inventory.queue.line', 'queue_id',
                                     string='Lines')
    shopify_location_id = fields.Many2one(
        'shopify.location',
        string='Shopify Location',
        readonly=True,
        help='The Shopify location this inventory batch was fetched for.',
    )

    def _get_batch_limit(self):
        """Return the import inventory batch limit."""
        return self.shopify_instance_id.import_product_limit or 100


class ShopifyInventoryQueueLine(models.Model):
    """Shopify Inventory Import Queue Line."""

    _name = 'shopify.inventory.queue.line'
    _description = 'Shopify Inventory Queue Line'
    _inherit = ['shopify.queue.line.mixin']

    queue_id = fields.Many2one('shopify.inventory.queue', required=True,
                               ondelete='cascade', string='Queue')
    shopify_id       = fields.Char(string='Shopify Inventory Item ID')
    name             = fields.Char(string='SKU / Name')
    shopify_sku      = fields.Char(string='SKU')
    shopify_variant_id = fields.Char(
        string='Shopify Variant ID',
        index=True,
        help='Numeric Shopify variant ID; used to map directly to product.product.',
    )
    quantity         = fields.Float(string='Quantity')
    data             = fields.Text(string='Raw JSON')
    product_id       = fields.Many2one('product.product', string='Cyllo Variant', readonly=True)
    stock_location_id = fields.Many2one(
        'stock.location',
        string='Target Stock Location',
        help='Cyllo stock location derived from the Shopify location mapping.',
    )

    def _process(self):
        """Process the import inventory queue line."""
        for line in self:
            instance = line.shopify_instance_id
            sku = (line.shopify_sku or line.name or "").strip()
            variant_id = (line.shopify_variant_id or "").strip()

            if not variant_id and line.data:
                try:
                    payload = json.loads(line.data)
                    variant_gid = (payload.get('variant') or {}).get('id') or ''
                    variant_id = variant_gid.split('/')[-1] if variant_gid else ''
                except Exception:
                    pass

            line.state = 'in_progress'
            try:
                product = line.product_id
                if not product and variant_id:
                    product = self.env['product.product'].sudo().search(
                        [('shopify_variant_id', '=', variant_id), ('active', '=', True),
                         '|', ('company_id', '=', instance.company_id.id), ('company_id', '=', False)],
                        limit=1)
                if not product and sku:
                    product = self.env['product.product'].sudo().search(
                        [('default_code', '=', sku), ('active', '=', True),
                         '|', ('company_id', '=', instance.company_id.id), ('company_id', '=', False)],
                        limit=1)
                    if product and variant_id and not product.shopify_variant_id:
                        product.sudo().write({'shopify_variant_id': variant_id})

                if not product:
                    raise ValidationError(
                        _("Product variant not found for Shopify Variant ID '%s' / SKU '%s'. "
                          "Please import products from Shopify first.") % (variant_id or 'N/A', sku or 'N/A')
                    )


                cyllo_location = line.stock_location_id
                if not cyllo_location and line.data:
                    try:
                        payload = json.loads(line.data)
                        location_gid = (
                            payload.get('location_gid')
                            or payload.get('locationId')
                            or payload.get('location_id')
                        )
                        if location_gid:
                            location_gid_str = str(location_gid)
                            numeric_location_id = location_gid_str.split('/')[-1]
                            shopify_location = self.env['shopify.location'].sudo().search([
                                ('shopify_instance_id', '=', instance.id),
                                '|',
                                ('shopify_location_gid', '=', location_gid_str),
                                ('shopify_location_id', '=', numeric_location_id),
                            ], limit=1)
                            cyllo_location = shopify_location.cyllo_location_id if shopify_location else False
                    except Exception:
                        pass

                if not cyllo_location:
                    raise ValidationError(
                        _("No Cyllo stock location mapped for this inventory item. "
                          "Please assign a Cyllo location to each Shopify location "
                          "in the Shopify Instance form → Locations tab.")
                    )

                quant_model = self.env['stock.quant'].sudo()
                current_qty = quant_model._get_available_quantity(
                    product, cyllo_location, strict=True
                )
                diff = line.quantity - current_qty
                if diff:
                    quant_model._update_available_quantity(product, cyllo_location, diff)


                line.write({
                    'state': 'done',
                    'product_id': product.id,
                    'log_message': 'OK',
                    'processed_date': fields.Datetime.now(),
                })
                self.env['log.message']._log(
                    self.env, 'Import Inventory (Queue)', 'success',
                    instance=line.shopify_instance_id,
                    model_name='product.product',
                    record_id=product.id,
                    shopify_id=line.shopify_id or variant_id or sku,
                    message=_('Successfully processed inventory for "%s" at location "%s" (Qty: %s).') % (
                        product.display_name, cyllo_location.display_name, line.quantity)
                )
            except Exception as exception:
                line.write({
                    'state': 'failed',
                    'log_message': str(exception),
                    'processed_date': fields.Datetime.now(),
                    'retry_count': line.retry_count + 1,
                })
                self.env['log.message']._log(
                    self.env, 'Import Inventory (Queue)', 'error',
                    instance=line.shopify_instance_id,
                    model_name='product.product',
                    shopify_id=line.shopify_id or variant_id or sku,
                    message=str(exception)
                )
                _logger.exception("InventoryQueueLine._process error for line %s: %s", line.id, exception)





