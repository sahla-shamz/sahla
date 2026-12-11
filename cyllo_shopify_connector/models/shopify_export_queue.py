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
"""Shopify export queue models."""

import logging
from odoo import models, fields, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

class ShopifyExportProductQueue(models.Model):
    """Shopify Product Export Queue."""

    _name = 'shopify.export.product.queue'
    _description = 'Shopify Export Product Queue'
    _inherit = ['mail.thread', 'shopify.queue.mixin']

    _sequence_code = 'shopify.export.product.queue'
    _notification_title = _('Export Product Queue Processed')

    queue_line_ids = fields.One2many('shopify.export.product.queue.line', 'queue_id',
                                     string='Lines')

    def _get_batch_limit(self):
        """Return the export product batch limit."""
        return self.shopify_instance_id.export_product_limit


class ShopifyExportProductQueueLine(models.Model):
    """Shopify Product Export Queue Line."""

    _name = 'shopify.export.product.queue.line'
    _description = 'Shopify Export Product Queue Line'
    _inherit = ['shopify.queue.line.mixin']

    queue_id = fields.Many2one('shopify.export.product.queue', required=True,
                               ondelete='cascade', string='Queue')
    product_id  = fields.Many2one('product.template', string='Product', required=True)
    name        = fields.Char(string='Product Name', related='product_id.name', store=True)
    shopify_id  = fields.Char(string='Shopify Product ID', readonly=True)

    MUTATION_CREATE = """
    mutation productCreate($input: ProductInput!) {
      productCreate(input: $input) {
        product {
          id title
          variants(first: 10) { edges { node { id sku price } } }
        }
        userErrors { field message }
      }
    }
    """

    MUTATION_UPDATE = """
    mutation productUpdate($input: ProductInput!) {
      productUpdate(input: $input) {
        product { id title }
        userErrors { field message }
      }
    }
    """

    MUTATION_VARIANT_UPDATE = """
    mutation productVariantUpdate($input: ProductVariantInput!) {
      productVariantUpdate(input: $input) {
        productVariant { id sku price }
        userErrors { field message }
      }
    }
    """

    def _process(self):
        """Process the export product queue line."""
        for line in self:
            instance = line.shopify_instance_id
            product  = line.product_id
            try:
                line.state = 'in_progress'
                tags = []
                category = product.categ_id
                while category:
                    tags.append(category.name)
                    category = category.parent_id if category != category.parent_id else False

                type_mapping = {'consu': 'Consumable', 'service': 'Services', 'product': 'Storable Product'}
                product_type_label = type_mapping.get(getattr(product, 'detailed_type', False) or product.type, 'Storable Product')

                product_input = {
                    'title':           product.name,
                    'descriptionHtml': product.description_sale or product.description or '',
                    'vendor':          product.company_id.name or '',
                    'productType':     product_type_label,
                    'tags':            tags,
                    'status':          'ACTIVE',
                }

                if product.shopify_id and product.shopify_instance_id == instance:
                    CHECK_GQL = """
                    query checkProduct($id: ID!) {
                      product(id: $id) { id }
                    }
                    """
                    graphql_id = f"gid://shopify/Product/{product.shopify_id}"
                    try:
                        check_data = instance._execute_graphql(CHECK_GQL, variables={'id': graphql_id})
                        exists_on_shopify = bool((check_data.get('product') or {}).get('id'))
                    except Exception:
                        exists_on_shopify = False

                    if exists_on_shopify:
                        product_input['id'] = graphql_id
                        data = instance._execute_graphql(self.MUTATION_UPDATE, variables={'input': product_input})
                        result = data.get('productUpdate', {})
                    else:
                        data = instance._execute_graphql(self.MUTATION_CREATE, variables={'input': product_input})
                        result = data.get('productCreate', {})
                        shopify_product = result.get('product') or {}
                        new_shopify_id = shopify_product.get('id', '').split('/')[-1]
                        if new_shopify_id:
                            product.write({'shopify_id': new_shopify_id,
                                           'shopify_instance_id': instance.id})
                else:
                    data = instance._execute_graphql(self.MUTATION_CREATE, variables={'input': product_input})
                    result = data.get('productCreate', {})

                user_errors = result.get('userErrors', [])
                if user_errors:
                    message = '; '.join(error['message'] for error in user_errors)
                    raise Exception(message)

                shopify_product = result.get('product') or {}
                shopify_id = shopify_product.get('id', '').split('/')[-1]
                if shopify_id and not product.shopify_id:
                    product.write({'shopify_id': shopify_id, 'shopify_instance_id': instance.id})

                first_variant = product.product_variant_ids[:1]
                variant_edges = shopify_product.get('variants', {}).get('edges') or []
                if variant_edges:
                    variant_gid = variant_edges[0]['node']['id']
                    variant_input = {'id': variant_gid, 'price': str(product.list_price or 0.0)}
                    if first_variant and first_variant.default_code:
                        variant_input['sku'] = first_variant.default_code
                    try:
                        instance._execute_graphql(self.MUTATION_VARIANT_UPDATE, variables={'input': variant_input})
                    except Exception as variant_error:
                        _logger.warning('Export Product Queue: variant update failed for %s: %s',
                                        product.name, variant_error)

                try:
                    product._sync_publish_status(instance, f"gid://shopify/Product/{shopify_id or product.shopify_id}")
                except Exception as picking_error:
                    _logger.warning('Export Product Queue: publish status sync failed for %s: %s',
                                    product.name, picking_error)

                line.write({
                    'state': 'done',
                    'shopify_id': shopify_id or product.shopify_id,
                    'log_message': 'OK',
                    'processed_date': fields.Datetime.now(),
                })
                self.env['log.message']._log(
                    self.env, 'Export Product (Queue)', 'success',
                    instance=instance,
                    model_name='product.template',
                    record_id=product.id,
                    shopify_id=shopify_id,
                    message=_('Successfully exported product "%s" to Shopify from queue.') % product.name,
                )
            except Exception as exception:
                line.write({'state': 'failed', 'log_message': str(exception),
                            'processed_date': fields.Datetime.now(),
                            'retry_count': line.retry_count + 1})
                self.env['log.message']._log(
                    self.env, 'Export Product (Queue)', 'error',
                    instance=instance,
                    model_name='product.template',
                    record_id=product.id,
                    message=str(exception),
                )
                _logger.exception('ExportProductQueueLine._process error for product %s', product.id)


class ShopifyExportCustomerQueue(models.Model):
    """Shopify Export Customer Queue."""

    _name = 'shopify.export.customer.queue'
    _description = 'Shopify Export Customer Queue'
    _inherit = ['mail.thread', 'shopify.queue.mixin']

    _sequence_code = 'shopify.export.customer.queue'
    _notification_title = _('Export Customer Queue Processed')

    queue_line_ids = fields.One2many('shopify.export.customer.queue.line', 'queue_id',
                                     string='Lines')

    def _get_batch_limit(self):
        """Return the export customer batch limit."""
        return self.shopify_instance_id.export_customer_limit


class ShopifyExportCustomerQueueLine(models.Model):
    """Shopify Export Customer Queue Line."""

    _name = 'shopify.export.customer.queue.line'
    _description = 'Shopify Export Customer Queue Line'
    _inherit = ['shopify.queue.line.mixin']

    queue_id = fields.Many2one('shopify.export.customer.queue', required=True,
                               ondelete='cascade', string='Queue')
    partner_id  = fields.Many2one('res.partner', string='Customer', required=True)
    name        = fields.Char(string='Customer Name', related='partner_id.name', store=True)
    email       = fields.Char(string='Email', related='partner_id.email', store=True)
    shopify_id  = fields.Char(string='Shopify Customer ID', readonly=True)

    MUTATION_CREATE = """
    mutation customerCreate($input: CustomerInput!) {
      customerCreate(input: $input) {
        customer { id email }
        userErrors { field message }
      }
    }
    """

    MUTATION_UPDATE = """
    mutation customerUpdate($input: CustomerInput!) {
      customerUpdate(input: $input) {
        customer { id email }
        userErrors { field message }
      }
    }
    """

    def _process(self):
        """Process the export customer queue line."""
        for line in self:
            instance = line.shopify_instance_id
            partner  = line.partner_id
            try:
                line.state = 'in_progress'
                name_parts = (partner.name or '').split()
                customer_input = {
                    'firstName': name_parts[0] if name_parts else '',
                    'lastName':  ' '.join(name_parts[1:]) if len(name_parts) > 1 else '',
                    'email':     partner.email or '',
                    'phone':     partner.phone or partner.mobile or '',
                }

                if partner.shopify_id and partner.shopify_instance_id == instance:
                    customer_input['id'] = f"gid://shopify/Customer/{partner.shopify_id}"
                    data = instance._execute_graphql(self.MUTATION_UPDATE, variables={'input': customer_input})
                    result = data.get('customerUpdate', {})
                else:
                    data = instance._execute_graphql(self.MUTATION_CREATE, variables={'input': customer_input})
                    result = data.get('customerCreate', {})

                user_errors = result.get('userErrors', [])
                if user_errors:
                    message = '; '.join(error['message'] for error in user_errors)
                    raise Exception(message)

                shopify_id = (result.get('customer') or {}).get('id', '').split('/')[-1]
                if shopify_id and not partner.shopify_id:
                    partner.write({'shopify_id': shopify_id, 'shopify_instance_id': instance.id})

                line.write({
                    'state': 'done',
                    'shopify_id': shopify_id or partner.shopify_id,
                    'log_message': 'OK',
                    'processed_date': fields.Datetime.now(),
                })
                self.env['log.message']._log(
                    self.env, 'Export Customer (Queue)', 'success',
                    instance=instance,
                    model_name='res.partner',
                    record_id=partner.id,
                    shopify_id=shopify_id,
                    message=_('Successfully exported customer "%s" to Shopify from queue.') % partner.name,
                )
            except Exception as exception:
                line.write({'state': 'failed', 'log_message': str(exception),
                            'processed_date': fields.Datetime.now(),
                            'retry_count': line.retry_count + 1})
                self.env['log.message']._log(
                    self.env, 'Export Customer (Queue)', 'error',
                    instance=instance,
                    model_name='res.partner',
                    record_id=partner.id,
                    message=str(exception),
                )
                _logger.exception('ExportCustomerQueueLine._process error for partner %s', partner.id)


class ShopifyExportInventoryQueue(models.Model):
    """Shopify Export Inventory Queue."""

    _name = 'shopify.export.inventory.queue'
    _description = 'Shopify Export Inventory Queue'
    _inherit = ['mail.thread', 'shopify.queue.mixin']

    _sequence_code = 'shopify.export.inventory.queue'
    _notification_title = _('Export Inventory Queue Processed')

    queue_line_ids = fields.One2many('shopify.export.inventory.queue.line', 'queue_id',
                                     string='Lines')

    def _get_batch_limit(self):
        """Return the export inventory batch limit."""
        return self.shopify_instance_id.export_product_limit or 100


class ShopifyExportInventoryQueueLine(models.Model):
    """Shopify Export Inventory Queue Line."""

    _name = 'shopify.export.inventory.queue.line'
    _description = 'Shopify Export Inventory Queue Line'
    _inherit = ['shopify.queue.line.mixin']

    queue_id = fields.Many2one('shopify.export.inventory.queue', required=True,
                               ondelete='cascade', string='Queue')
    product_id  = fields.Many2one('product.product', string='Product Variant', required=True)
    name        = fields.Char(string='Product Name', related='product_id.display_name', store=True)
    shopify_id  = fields.Char(string='Shopify Product ID', readonly=True)
    quantity    = fields.Float(string='Quantity', related='product_id.qty_available', store=True)

    def _process(self):
        """Process the export inventory queue line."""
        for line in self:
            instance = line.shopify_instance_id
            product = line.product_id
            try:
                line.state = 'in_progress'
                template = product.product_tmpl_id
                if not template.shopify_id or template.shopify_instance_id != instance:
                    raise ValidationError(_("Product '%s' is not synchronized with Shopify.") % product.display_name)

                shopify_product_gid = f"gid://shopify/Product/{template.shopify_id}"
                PRODUCT_QUERY = """
                query getProductVariants($id: ID!) {
                  product(id: $id) {
                    variants(first: 100) {
                      edges {
                        node {
                          id
                          sku
                          inventoryItem { id }
                        }
                      }
                    }
                  }
                }
                """
                data = instance._execute_graphql(PRODUCT_QUERY, variables={"id": shopify_product_gid})
                variant_edges = (data.get("product") or {}).get("variants", {}).get("edges") or []

                inventory_item_gid = False
                for edge in variant_edges:
                    node = edge.get("node") or {}
                    node_sku = (node.get("sku") or "").strip()
                    node_gid = node.get("id") or ""
                    node_numeric_id = node_gid.split("/")[-1] if node_gid else ""

                    if product.shopify_variant_id and (product.shopify_variant_id == node_gid or product.shopify_variant_id == node_numeric_id):
                        inventory_item_gid = (node.get("inventoryItem") or {}).get("id")
                        break

                    if product.default_code and node_sku == product.default_code:
                        inventory_item_gid = (node.get("inventoryItem") or {}).get("id")
                        break

                if not inventory_item_gid and len(variant_edges) == 1:
                    inventory_item_gid = (variant_edges[0]["node"].get("inventoryItem") or {}).get("id")

                if not inventory_item_gid:
                    raise ValidationError(_("Could not find matching Shopify inventory item for variant '%s'.") % product.display_name)

                template._push_inventory(instance, {inventory_item_gid: product})

                line.write({
                    'state': 'done',
                    'shopify_id': template.shopify_id,
                    'log_message': 'OK',
                    'processed_date': fields.Datetime.now(),
                })
                self.env['log.message']._log(
                    self.env, 'Export Inventory (Queue)', 'success',
                    instance=instance,
                    model_name='product.product',
                    record_id=product.id,
                    shopify_id=template.shopify_id,
                    message=_('Successfully exported inventory for "%s" to Shopify.') % product.display_name,
                )
            except Exception as exception:
                line.write({
                    'state': 'failed',
                    'log_message': str(exception),
                    'processed_date': fields.Datetime.now(),
                    'retry_count': line.retry_count + 1,
                })
                self.env['log.message']._log(
                    self.env, 'Export Inventory (Queue)', 'error',
                    instance=instance,
                    model_name='product.product',
                    record_id=product.id,
                    message=str(exception),
                )
                _logger.exception('ExportInventoryQueueLine._process error for variant %s', product.id)

