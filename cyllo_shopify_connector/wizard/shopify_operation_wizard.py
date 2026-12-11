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
import logging
import base64
import requests
import json as _json
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

class ShopifyOperationWizard(models.TransientModel):
    _name = 'shopify.operation.wizard'
    _description = 'Shopify Operation Wizard'

    shopify_instance_id = fields.Many2one(
        'shopify.configuration',
        string='Shopify Instance',
        required=True,
    )
    operation = fields.Selection(
        selection='_get_operations',
        string='Operation',
        required=True,
    )
    is_import_operation = fields.Boolean(
        compute='_compute_is_import_operation',
    )
    import_based_on = fields.Selection(
        [('create', 'Created Date'), ('update', 'Updated Date')],
        string='Import Based On',
        default='create',
    )
    from_date = fields.Date(string='From Date')
    to_date = fields.Date(string='To Date')
    shopify_product_id = fields.Char(
        string='Shopify Product ID',
        help='Numeric Shopify product ID, e.g. 7821491896406.',
    )
    shopify_customer_id = fields.Char(
        string='Shopify Customer ID',
        help='Numeric Shopify customer ID, e.g. 6743210987654.',
    )
    shopify_order_id = fields.Char(
        string='Shopify Order ID',
        help='Numeric Shopify order ID, e.g. 5234567890123.',
    )

    def _get_operations(self):
        """Return available operations based on configuration settings."""
        import_enabled = self.env['ir.config_parameter'].sudo().get_param(
            'cyllo_shopify_connector.shopify_shopify_to_cyllo') == 'True'
        export_enabled = self.env['ir.config_parameter'].sudo().get_param(
            'cyllo_shopify_connector.shopify_cyllo_to_shopify') == 'True'
        operations = []
        if import_enabled:
            operations.extend([
                ('import_products', 'Import Products'),
                ('import_customers', 'Import Customers'),
                ('import_orders', 'Import Orders'),
                ('import_inventory', 'Import Inventory'),
                ('import_locations', 'Import Locations'),
                ('import_specific_product', 'Specific Product (by ID)'),
                ('import_specific_customer', 'Specific Customer (by ID)'),
                ('import_specific_order', 'Specific Order (by ID)'),
            ])
        if export_enabled:
            operations.extend([
                ('export_products', 'Export Products'),
                ('export_customers', 'Export Customers'),
                ('export_inventory', 'Export Inventory'),
            ])
        return operations

    @api.depends('operation')
    def _compute_is_import_operation(self):
        """Compute whether the selected operation is an import operation."""
        for rec in self:
            rec.is_import_operation = bool(
                rec.operation and rec.operation.startswith('import_'))


    def action_run_operation(self):
        """Execute or queue the selected Shopify sync operation."""
        self.ensure_one()
        instance = self.shopify_instance_id
        if instance.state != 'connected':
            raise ValidationError(
                _("The selected Shopify instance is not connected. "
                  "Please connect it first."))

        operation = self.operation

        queue_operations = {
            'import_products':  self._import_products,
            'import_customers': self._import_customers,
            'import_orders':    self._import_orders,
            'import_inventory': self._import_inventory_queue,
            'export_products':  self._export_products_queue,
            'export_customers': self._export_customers_queue,
            'export_inventory': self._export_inventory_queue,
        }
        if operation in queue_operations:
            queues = queue_operations[operation](instance)
            if not queues:
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': _('Shopify Sync'),
                        'message': _('No records found to process.'),
                        'type': 'warning',
                        'sticky': False,
                        'next': {'type': 'ir.actions.act_window_close'},
                    },
                }
            label = dict(self._get_operations()).get(operation, operation)
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Shopify Sync'),
                    'message': _('Operation "%s" queued successfully – %d queue(s) created.')
                               % (label, len(queues)),
                    'type': 'success',
                    'sticky': False,
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

        handlers = {
            'import_locations':         self._import_locations,
            'import_specific_product':  self._import_specific_product,
            'import_specific_customer': self._import_specific_customer,
            'import_specific_order':    self._import_specific_order,
        }
        handler = handlers.get(operation)
        if not handler:
            raise ValidationError(_("Unknown operation: %s") % operation)

        count, errors = handler(instance)
        label = dict(self._get_operations()).get(operation, operation)
        message = (_('Operation "%s" completed with errors:\n%s') % (label, '\n'.join(errors[:10]))
               if errors else
               _('Operation "%s" completed – %d record(s) processed.') % (label, count))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Shopify Sync'),
                'message': message,
                'type': 'warning' if errors else 'success',
                'sticky': bool(errors),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }


    def _date_filter_str(self):
        """Return a Shopify REST-compatible query string for date filters."""
        parts = []
        field = 'created_at' if self.import_based_on == 'create' else 'updated_at'
        if self.from_date:
            parts.append(f"{field}:>={self.from_date}")
        if self.to_date:
            parts.append(f"{field}:<={self.to_date}")
        return ' '.join(parts) or None

    def _get_graphql_date_filter(self):
        """Return a GraphQL query sub-string for use inside Shopify list calls."""
        return self._date_filter_str() or ""


    def _import_products(self, instance):
        """Fetch products from Shopify and push them into a Product Queue."""

        query_filter = self._get_graphql_date_filter()
        GQL = """
        query fetchProducts($cursor: String, $query: String) {
          products(first: 50, after: $cursor, query: $query) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id title handle vendor productType status
                descriptionHtml
                tags
                images(first: 10) {
                  edges { node { id src altText } }
                }
                variants(first: 50) {
                  edges {
                    node {
                      id sku price barcode
                      inventoryQuantity
                      inventoryPolicy
                      title
                      selectedOptions { name value }
                      image { id src altText }
                    }
                  }
                }
              }
            }
          }
        }
        """
        limit = instance.import_product_limit or 100
        if limit <= 0:
            limit = 100
        queues = self.env['shopify.product.queue']
        current_queue = False
        line_count = 0
        cursor = None
        while True:
            try:
                data = instance._execute_graphql(GQL, variables={'cursor': cursor, 'query': query_filter})
            except Exception as error:
                _logger.error("_import_products GQL error: %s", error)
                break
            for edge in data.get('products', {}).get('edges', []):
                node = edge['node']
                shopify_id = node['id'].split('/')[-1]
                first_variant = (node.get('variants', {}).get('edges') or [{}])[0].get('node', {})
                if not current_queue or line_count >= limit:
                    current_queue = self.env['shopify.product.queue'].create({
                        'shopify_instance_id': instance.id,
                    })
                    queues |= current_queue
                    line_count = 0
                self.env['shopify.product.queue.line'].create({
                    'queue_id': current_queue.id,
                    'shopify_instance_id': instance.id,
                    'shopify_id': shopify_id,
                    'name': node.get('title', ''),
                    'shopify_sku': first_variant.get('sku', ''),
                    'data': _json.dumps(node),
                })
                line_count += 1
            page_info = data.get('products', {}).get('pageInfo', {})
            if not page_info.get('hasNextPage'):
                break
            cursor = page_info.get('endCursor')
        return queues


    def _import_customers(self, instance):
        """Fetch customers from Shopify and push them into a Customer Queue."""

        GQL = """
        query fetchCustomers($cursor: String, $query: String) {
          customers(first: 50, after: $cursor, query: $query) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id firstName lastName email phone
                defaultAddress { id address1 address2 city zip country countryCode provinceCode company }
                addressesV2(first: 20) {
                  edges {
                    node {
                      id address1 address2 city zip country countryCode provinceCode
                      company firstName lastName phone
                    }
                  }
                }
              }
            }
          }
        }
        """
        query_filter = self._get_graphql_date_filter()
        limit = instance.import_customer_limit or 100
        if limit <= 0:
            limit = 100
        queues = self.env['shopify.customer.queue']
        current_queue = False
        line_count = 0
        cursor = None
        while True:
            try:
                data = instance._execute_graphql(GQL, variables={'cursor': cursor, 'query': query_filter})
            except Exception as error:
                _logger.error("_import_customers GQL error: %s", error)
                break
            for edge in data.get('customers', {}).get('edges', []):
                node = edge['node']
                shopify_id = node['id'].split('/')[-1]
                first = node.get('firstName', '')
                last  = node.get('lastName', '')
                if not current_queue or line_count >= limit:
                    current_queue = self.env['shopify.customer.queue'].create({
                        'shopify_instance_id': instance.id,
                    })
                    queues |= current_queue
                    line_count = 0
                self.env['shopify.customer.queue.line'].create({
                    'queue_id': current_queue.id,
                    'shopify_instance_id': instance.id,
                    'shopify_id': shopify_id,
                    'name': f"{first} {last}".strip() or node.get('email', ''),
                    'email': node.get('email', ''),
                    'data': _json.dumps(node),
                })
                line_count += 1
            page_info = data.get('customers', {}).get('pageInfo', {})
            if not page_info.get('hasNextPage'):
                break
            cursor = page_info.get('endCursor')
        return queues


    def _import_orders(self, instance):
        """Fetch orders from Shopify and push them into an Order Queue."""

        GQL = """
        query fetchOrders($cursor: String, $query: String) {
          orders(first: 50, after: $cursor, query: $query) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id name email createdAt
                displayFinancialStatus
                displayFulfillmentStatus
                customer { id email firstName lastName }
                taxLines {
                  title
                  rate
                  priceSet {
                    shopMoney { amount currencyCode }
                  }
                }
                lineItems(first: 50) {
                  edges {
                    node {
                      title quantity
                      variant { id price sku product { id title } }
                      taxLines {
                        title
                        rate
                        priceSet {
                          shopMoney { amount currencyCode }
                        }
                      }
                    }
                  }
                }
                totalDiscountsSet {
                  shopMoney {
                    amount
                  }
                }
                shippingLines(first: 10) {
                  edges {
                    node {
                      title
                      originalPriceSet {
                        shopMoney {
                          amount
                        }
                      }
                    }
                  }
                }
                returns
              }
            }
          }
        }
        """
        query_filter = self._get_graphql_date_filter()
        limit = instance.import_order_limit or 100
        if limit <= 0:
            limit = 100
        queues = self.env['shopify.order.queue']
        current_queue = False
        line_count = 0
        cursor = None
        while True:
            try:
                data = instance._execute_graphql(GQL, variables={'cursor': cursor, 'query': query_filter})
            except Exception as error:
                _logger.error("_import_orders GQL error: %s", error)
                break
            for edge in data.get('orders', {}).get('edges', []):
                node = edge['node']
                shopify_id = node['id'].split('/')[-1]
                if not current_queue or line_count >= limit:
                    current_queue = self.env['shopify.order.queue'].create({
                        'shopify_instance_id': instance.id,
                    })
                    queues |= current_queue
                    line_count = 0
                self.env['shopify.order.queue.line'].create({
                    'queue_id': current_queue.id,
                    'shopify_instance_id': instance.id,
                    'shopify_id': shopify_id,
                    'shopify_order_name': node.get('name', ''),
                    'data': _json.dumps(node),
                })
                line_count += 1
            page_info = data.get('orders', {}).get('pageInfo', {})
            if not page_info.get('hasNextPage'):
                break
            cursor = page_info.get('endCursor')
        return queues

    def _import_locations(self, instance):
        """Fetch every location from Shopify and create/update a matching
        ``shopify.location`` record in Cyllo.
        """
        LOCATIONS_GQL = """
        query fetchLocations($cursor: String) {
          locations(first: 50, after: $cursor, includeLegacy: false) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id
                name
                isActive
              }
            }
          }
        }
        """
        ShopifyLocation = self.env['shopify.location'].sudo()
        count, errors = 0, []
        cursor = None

        while True:
            try:
                data = instance._execute_graphql(
                    LOCATIONS_GQL, variables={'cursor': cursor})
            except Exception as error:
                errors.append(_("Could not fetch Shopify locations: %s") % error)
                break

            edges = data.get("locations", {}).get("edges") or []
            for edge in edges:
                node = edge.get("node") or {}
                gid = node.get("id")
                if not gid:
                    continue

                name = node.get("name") or gid
                numeric_id = gid.split('/')[-1]
                is_active = node.get('isActive', True)

                vals = {
                    'name':                  name,
                    'shopify_location_gid':  gid,
                    'shopify_location_id':   numeric_id,
                    'shopify_instance_id':   instance.id,
                    'active':                is_active,
                }

                try:
                    existing = ShopifyLocation.with_context(active_test=False).search([
                        ('shopify_location_gid', '=', gid),
                        ('shopify_instance_id',  '=', instance.id),
                    ], limit=1)

                    if existing:

                        existing.write({k: v for k, v in vals.items()
                                        if k != 'shopify_instance_id'})
                        _logger.info(
                            "Import Locations: updated shopify.location '%s' "
                            "(id=%s) GID=%s",
                            name, existing.id, gid,
                        )
                    else:
                        new_loc = ShopifyLocation.create(vals)
                        _logger.info(
                            "Import Locations: created shopify.location '%s' "
                            "(id=%s) GID=%s",
                            name, new_loc.id, gid,
                        )

                    count += 1
                except Exception as error:
                    message = f"Location '{name}': {error}"
                    errors.append(message)
                    _logger.warning("Import Locations error — %s", message)

            page_info = data.get("locations", {}).get("pageInfo", {})\
                if data else {}
            if not page_info.get("hasNextPage"):
                break
            cursor = page_info.get("endCursor")

        _logger.info(
            "Import Locations complete: processed=%d errors=%d instance='%s'",
            count, len(errors), instance.name,
        )
        return count, errors


    def _import_specific_product(self, instance):
        """Fetch and import a specific product from Shopify by ID."""
        product_id = (self.shopify_product_id or "").strip()
        if not product_id:
            raise ValidationError(_("Please enter a Shopify Product ID."))


        GQL = """
        query getProduct($id: ID!) {
          product(id: $id) {
            id
            title
            handle
            vendor
            productType
            descriptionHtml
            tags
            status
            images(first: 10) {
              edges { node { id src altText } }
            }
            variants(first: 50) {
              edges {
                node {
                  id sku price barcode
                  inventoryQuantity
                  inventoryPolicy
                  title
                  selectedOptions { name value }
                  image { id src altText }
                }
              }
            }
          }
        }
        """
        graphql_id = f"gid://shopify/Product/{product_id}"
        try:
            data = instance._execute_graphql(GQL, variables={"id": graphql_id})
        except Exception as error:
            return 0, [str(error)]

        node = data.get("product")
        if not node:
            return 0, [_("Product %s not found on Shopify.") % product_id]

        shopify_numeric_id = node["id"].split("/")[-1]


        raw_type = (node.get("productType") or "").strip().lower()
        if "consu" in raw_type:
            product_type = "consu"
        elif "serv" in raw_type:
            product_type = "service"
        else:
            product_type = "product"

        tag_ids = []
        for tag_name in (node.get("tags") or []):
            tag_name = tag_name.strip()
            if not tag_name:
                continue
            tag = self.env['product.tag'].search([('name', '=', tag_name)], limit=1)
            if not tag:
                tag = self.env['product.tag'].create({'name': tag_name})
            tag_ids.append(tag.id)

        tag_field = (
            'product_tag_ids'
            if 'product_tag_ids' in self.env['product.template']._fields
            else 'tag_ids'
        )

        vals = {
            "name":                node.get("title", "Unknown"),
            "shopify_id":          shopify_numeric_id,
            "shopify_instance_id": instance.id,
            "detailed_type":       product_type,
            "type":                product_type,
            "description_sale":    node.get("descriptionHtml", ""),
        }
        if tag_ids:
            vals[tag_field] = [(6, 0, tag_ids)]

        existing = self.env["product.template"].search(
            [("shopify_id", "=", shopify_numeric_id)], limit=1)
        if existing:
            existing.write(vals)
            product_template = existing
        else:
            product_template = self.env["product.template"].create(vals)


        self._import_product_variants(product_template, node)
        self._import_product_images(product_template, node)

        return 1, []


    def _import_product_variants(self, product_template, shopify_node):
        """Sync Shopify variant selectedOptions → Cyllo product.template.attribute.line
        and then update each product.product variant's price / SKU / barcode.
        """
        variant_edges = shopify_node.get("variants", {}).get("edges") or []
        if not variant_edges:
            return

        attr_values_map = {}
        for vedge in variant_edges:
            for option in (vedge.get("node") or {}).get("selectedOptions") or []:
                attr_name = option.get("name", "").strip()
                val_name  = option.get("value", "").strip()
                if not attr_name or not val_name:
                    continue
                if attr_name not in attr_values_map:
                    attr_values_map[attr_name] = []
                if val_name not in attr_values_map[attr_name]:
                    attr_values_map[attr_name].append(val_name)

        if not attr_values_map:

            self._update_single_variant(product_template, variant_edges[0]["node"])
            return


        for attr_name, value_names in attr_values_map.items():
            attribute = self.env['product.attribute'].search(
                [('name', '=', attr_name)], limit=1)
            if not attribute:
                attribute = self.env['product.attribute'].create({'name': attr_name})


            value_ids = []
            for value_name in value_names:
                attribute_value = self.env['product.attribute.value'].search(
                    [('name', '=', value_name), ('attribute_id', '=', attribute.id)], limit=1)
                if not attribute_value:
                    attribute_value = self.env['product.attribute.value'].create({
                        'name': value_name,
                        'attribute_id': attribute.id,
                    })
                value_ids.append(attribute_value.id)


            existing_line = self.env['product.template.attribute.line'].search([
                ('product_tmpl_id', '=', product_template.id),
                ('attribute_id', '=', attribute.id),
            ], limit=1)

            if existing_line:

                current_ids = existing_line.value_ids.ids
                missing = [vid for vid in value_ids if vid not in current_ids]
                if missing:
                    existing_line.write({'value_ids': [(4, vid) for vid in missing]})
            else:
                self.env['product.template.attribute.line'].create({
                    'product_tmpl_id': product_template.id,
                    'attribute_id':    attribute.id,
                    'value_ids':       [(6, 0, value_ids)],
                })


        product_template.invalidate_recordset()


        for variant_edge in variant_edges:
            variant_node = variant_edge.get("node") or {}
            selected = {o["name"].strip(): o["value"].strip()
                        for o in (variant_node.get("selectedOptions") or [])}
            price   = float(variant_node.get("price") or 0.0)
            sku     = (variant_node.get("sku") or "").strip()
            barcode = (variant_node.get("barcode") or "").strip()


            matched_product_product = None
            for product_product in product_template.product_variant_ids:
                product_product_attrs = {
                    product_template_attribute_value.attribute_id.name: product_template_attribute_value.product_attribute_value_id.name
                    for product_template_attribute_value in product_product.product_template_attribute_value_ids
                }
                if product_product_attrs == selected:
                    matched_product_product = product_product
                    break

            if not matched_product_product:
                _logger.warning(
                    "Could not match Shopify variant %s (options=%s) to any "
                    "Cyllo product.product on template %s.",
                    variant_node.get("id"), selected, product_template.id,
                )
                continue

            variant_gid = (variant_node.get("id") or "").strip()
            variant_numeric = variant_gid.split('/')[-1] if variant_gid else ""

            product_variant_vals = {'lst_price': price}
            if sku:
                product_variant_vals['default_code'] = sku
            if barcode:
                product_variant_vals['barcode'] = barcode
            if variant_numeric:
                product_variant_vals['shopify_variant_id'] = variant_numeric
            matched_product_product.write(product_variant_vals)


            variant_image = variant_node.get("image") or {}
            variant_image_source = variant_image.get("src") or variant_image.get("url", "")
            if variant_image_source:
                self._attach_variant_image(product_template, matched_product_product, variant_image_source, variant_image.get("altText") or product_template.name)

    def _update_single_variant(self, product_template, variant_node):
        """Update price/SKU/barcode for a product with only one (default) variant."""
        price   = float(variant_node.get("price") or 0.0)
        sku     = (variant_node.get("sku") or "").strip()
        barcode = (variant_node.get("barcode") or "").strip()
        product_product = product_template.product_variant_ids[:1]
        if product_product:
            product_variant_vals = {'lst_price': price}
            if sku:
                product_variant_vals['default_code'] = sku
            if barcode:
                product_variant_vals['barcode'] = barcode
            product_product.write(product_variant_vals)

    def _attach_variant_image(self, product_template, product_product, src, alt):
        """Download *src* and attach it as the variant-specific image for *pp*.
        """

        try:
            response = requests.get(src, timeout=15)
            if response.status_code != 200:
                _logger.warning("Variant image HTTP %s for %s", response.status_code, src)
                return
            image_data = base64.b64encode(response.content).decode("utf-8")
            if 'image_variant_1920' in self.env['product.product']._fields:
                product_product.write({'image_variant_1920': image_data})
            else:

                product_product.write({'image_1920': image_data})

            product_image_model = self.env['product.image']
            if 'product_variant_ids' in product_image_model._fields:
                existing = product_image_model.search([
                    ('product_tmpl_id', '=', product_template.id),
                    ('product_variant_ids', 'in', product_product.ids),
                ], limit=1)
                if existing:
                    existing.write({'image_1920': image_data, 'name': alt})
                else:
                    product_image_model.create({
                        'product_tmpl_id':     product_template.id,
                        'product_variant_ids': [(4, product_product.id)],
                        'name':                alt,
                        'image_1920':          image_data,
                    })
            else:

                existing = product_image_model.search([
                    ('product_tmpl_id', '=', product_template.id),
                    ('name', '=', alt),
                ], limit=1)
                if existing:
                    existing.write({'image_1920': image_data})
                else:
                    product_image_model.create({
                        'product_tmpl_id': product_template.id,
                        'name':            alt,
                        'image_1920':      image_data,
                    })

        except Exception as error:
            _logger.warning("Could not attach variant image from %s: %s", src, error)



    def _import_product_images(self, product_template, shopify_node):
        """Download images from Shopify and attach them to a product.template."""

        image_edges = shopify_node.get("images", {}).get("edges") or []
        if not image_edges:
            return

        first_done = False
        for image_edge in image_edges:
            image_node = image_edge.get("node", {})
            src = image_node.get("src") or image_node.get("url", "")
            if not src:
                continue
            try:
                response = requests.get(src, timeout=15)
                if response.status_code != 200:
                    _logger.warning("Image download HTTP %s for %s", response.status_code, src)
                    continue
                image_data = base64.b64encode(response.content).decode("utf-8")
                alt = image_node.get("altText") or product_template.name
                if not first_done:
                    product_template.write({'image_1920': image_data})
                    first_done = True
                else:
                    existing_image = self.env['product.image'].search(
                        [('product_tmpl_id', '=', product_template.id),
                         ('name', '=', alt)], limit=1)
                    if existing_image:
                        existing_image.write({'image_1920': image_data})
                    else:
                        self.env['product.image'].create({
                            'product_tmpl_id': product_template.id,
                            'name':            alt,
                            'image_1920':      image_data,
                        })
            except Exception as error:
                _logger.warning("Could not import image from %s: %s", src, error)


    def _import_specific_customer(self, instance):
        """Fetch and import a specific customer from Shopify by ID."""
        customer_id = (self.shopify_customer_id or "").strip()
        if not customer_id:
            raise ValidationError(_("Please enter a Shopify Customer ID."))

        GQL = """
        query getCustomer($id: ID!) {
          customer(id: $id) {
            id
            firstName
            lastName
            email
            phone
            defaultAddress {
              id address1 address2 city zip country countryCode provinceCode company
            }
            addressesV2(first: 20) {
              edges {
                node {
                  id address1 address2 city zip country countryCode provinceCode
                  company firstName lastName phone
                }
              }
            }
          }
        }
        """
        graphql_id = f"gid://shopify/Customer/{customer_id}"
        try:
            data = instance._execute_graphql(GQL, variables={"id": graphql_id})
        except Exception as error:
            return 0, [str(error)]

        node = data.get("customer")
        if not node:
            return 0, [_("Customer %s not found on Shopify.") % customer_id]

        shopify_numeric_id = node["id"].split("/")[-1]
        default_addr = node.get("defaultAddress") or {}
        default_addr_gid = default_addr.get("id")
        name = " ".join(filter(None, [
            node.get("firstName", ""), node.get("lastName", "")])).strip() or "Unknown"


        country = False
        if default_addr.get("countryCode"):
            country = self.env['res.country'].search(
                [('code', '=', default_addr['countryCode'])], limit=1)
        state = False
        if country and default_addr.get("provinceCode"):
            state = self.env['res.country.state'].search(
                [('country_id', '=', country.id),
                 ('code', '=', default_addr['provinceCode'])], limit=1)

        vals = {
            "name":                name,
            "email":               node.get("email", ""),
            "phone":               node.get("phone", ""),
            "street":              default_addr.get("address1", ""),
            "street2":             default_addr.get("address2", ""),
            "city":                default_addr.get("city", ""),
            "zip":                 default_addr.get("zip", ""),
            "country_id":          country.id if country else False,
            "state_id":            state.id if state else False,
            "shopify_id":          shopify_numeric_id,
            "shopify_instance_id": instance.id,
            "shopify_address_id":  default_addr_gid or False,
            "customer_rank":       1,
        }

        partner = self.env["res.partner"].search(
            [("shopify_id", "=", shopify_numeric_id)], limit=1)
        if partner:
            partner.write(vals)
        else:
            partner = self.env["res.partner"].create(vals)

        self._import_customer_addresses(instance, partner, node, default_addr_gid, shopify_numeric_id)

        return 1, []

    def _import_customer_addresses(self, instance, partner, customer_node, default_addr_gid, shopify_customer_numeric_id):
        """Create/update child res.partner delivery contacts under *partner*
        for every NON-DEFAULT Shopify address on *customer_node*.
        """
        address_edges = customer_node.get("addressesV2", {}).get("edges") or []
        partner._sync_shopify_addresses(instance, address_edges, default_addr_gid)

    def _export_products_queue(self, instance):
        """Gather unsynced product.template records and push them into an
        Export Product Queue for deferred, line-by-line processing."""
        domain = [('shopify_instance_id', '=', False)]
        if self.from_date or self.to_date:
            date_field = 'create_date' if self.import_based_on == 'create' else 'write_date'
            if self.from_date:
                domain.append((date_field, '>=', str(self.from_date)))
            if self.to_date:
                domain.append((date_field, '<=', str(self.to_date) + ' 23:59:59'))

        products = self.env['product.template'].search(domain, limit=200)
        limit = instance.export_product_limit or 100
        if limit <= 0:
            limit = 100
        queues = self.env['shopify.export.product.queue']
        current_queue = False
        line_count = 0
        for product in products:
            if not current_queue or line_count >= limit:
                current_queue = self.env['shopify.export.product.queue'].create({
                    'shopify_instance_id': instance.id,
                })
                queues |= current_queue
                line_count = 0
            self.env['shopify.export.product.queue.line'].create({
                'queue_id':            current_queue.id,
                'shopify_instance_id': instance.id,
                'product_id':          product.id,
            })
            line_count += 1
        _logger.info("Export Products Queue: created %d queue(s) for %d products.",
                     len(queues), len(products))
        return queues

    def _export_customers_queue(self, instance):
        """Gather unsynced res.partner (customer) records and push them into an
        Export Customer Queue for deferred, line-by-line processing."""
        domain = [('shopify_instance_id', '=', False), ('customer_rank', '>', 0)]
        customers = self.env['res.partner'].search(domain, limit=200)
        limit = instance.export_customer_limit or 100
        if limit <= 0:
            limit = 100
        queues = self.env['shopify.export.customer.queue']
        current_queue = False
        line_count = 0
        for partner in customers:
            if not current_queue or line_count >= limit:
                current_queue = self.env['shopify.export.customer.queue'].create({
                    'shopify_instance_id': instance.id,
                })
                queues |= current_queue
                line_count = 0
            self.env['shopify.export.customer.queue.line'].create({
                'queue_id':            current_queue.id,
                'shopify_instance_id': instance.id,
                'partner_id':          partner.id,
            })
            line_count += 1
        _logger.info("Export Customers Queue: created %d queue(s) for %d customers.",
                     len(queues), len(customers))
        return queues

    def _import_inventory_queue(self, instance):
        """Fetch inventory levels from Shopify and create import inventory queue records.
        """


        synced_locations = self.env['shopify.location'].sudo().search([
            ('shopify_instance_id', '=', instance.id),
            ('cyllo_location_id', '!=', False),
        ])

        if not synced_locations:
            _logger.warning(
                "Import Inventory Queue: no mapped shopify.location records found for instance %s. "
                "Please run 'Import Locations' and assign a Cyllo stock location "
                "to each row in the Shopify Instance → Locations tab.", instance.name
            )
            return self.env['shopify.inventory.queue']

        location_triples = [
            (
                shop_loc.shopify_location_gid
                or f"gid://shopify/Location/{shop_loc.shopify_location_id}",
                shop_loc.cyllo_location_id,   # stock.location
                shop_loc.name,
                shop_loc,                     # shopify.location record
            )
            for shop_loc in synced_locations
        ]

        INVENTORY_GQL = """
        query fetchInventory($cursor: String, $locationId: ID!) {
          inventoryItems(first: 50, after: $cursor) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id
                sku
                tracked
                updatedAt
                variant { id }
                inventoryLevel(locationId: $locationId) {
                  quantities(names: ["available"]) {
                    name
                    quantity
                  }
                }
              }
            }
          }
        }
        """
        limit = instance.import_product_limit or 100
        if limit <= 0:
            limit = 100

        queues = self.env['shopify.inventory.queue']

        for location_gid, cyllo_location, location_name, shop_loc_record in location_triples:
            _logger.info(
                'Import Inventory Queue: fetching Shopify location "%s" (%s)',
                location_name, location_gid,
            )
            current_queue = False
            line_count = 0
            cursor = None

            while True:
                try:
                    data = instance._execute_graphql(
                        INVENTORY_GQL,
                        variables={
                            'cursor': cursor,
                            'locationId': location_gid,
                        },
                    )
                except Exception as error:
                    _logger.error('_import_inventory_queue GQL error: %s', error)
                    break

                for edge in data.get('inventoryItems', {}).get('edges', []):
                    node = edge.get('node') or {}
                    if self.from_date or self.to_date:
                        updated_at_str = node.get('updatedAt') or ''
                        if updated_at_str:
                            updated_at_date = fields.Date.to_date(updated_at_str[:10])
                            if self.from_date and updated_at_date < self.from_date:
                                continue
                            if self.to_date and updated_at_date > self.to_date:
                                continue
                    sku = (node.get('sku') or '').strip()
                    if not node.get('tracked'):
                        continue

                    inv_level = node.get('inventoryLevel') or {}
                    available_qty = 0
                    for quantity_entry in inv_level.get('quantities') or []:
                        if quantity_entry.get('name') == 'available':
                            available_qty = quantity_entry.get('quantity') or 0
                            break

                    variant_gid = (node.get('variant') or {}).get('id', '')
                    variant_numeric = variant_gid.split('/')[-1] if variant_gid else ''

                    if not sku and not variant_numeric:
                        continue

                    if not current_queue or line_count >= limit:
                        current_queue = self.env['shopify.inventory.queue'].create({
                            'shopify_instance_id': instance.id,
                            'shopify_location_id': shop_loc_record.id,
                        })
                        queues |= current_queue
                        line_count = 0

                    line_vals = {
                        'queue_id':            current_queue.id,
                        'shopify_instance_id': instance.id,
                        'shopify_id':          node.get('id', '').split('/')[-1],
                        'name':                sku or variant_numeric,
                        'shopify_sku':         sku,
                        'shopify_variant_id':  variant_numeric,
                        'quantity':            available_qty,
                        'data':                _json.dumps(node),
                    }
                    if cyllo_location:
                        line_vals['stock_location_id'] = cyllo_location.id

                    self.env['shopify.inventory.queue.line'].create(line_vals)
                    line_count += 1

                page_info = data.get('inventoryItems', {}).get('pageInfo', {})
                if not page_info.get('hasNextPage'):
                    break
                cursor = page_info.get('endCursor')

        _logger.info('Import Inventory Queue: created %d queue(s).', len(queues))
        return queues

    def _export_inventory_queue(self, instance):
        """Create export inventory queue records for synchronized products."""
        domain = [
            ('shopify_id', '!=', False),
            ('shopify_instance_id', '=', instance.id),
            '|', ('company_id', '=', instance.company_id.id), ('company_id', '=', False)
        ]
        if self.from_date or self.to_date:
            date_field = 'create_date' if self.import_based_on == 'create' else 'write_date'
            if self.from_date:
                domain.append((date_field, '>=', str(self.from_date)))
            if self.to_date:
                domain.append((date_field, '<=', str(self.to_date) + ' 23:59:59'))
        templates = self.env['product.template'].sudo().search(domain)
        variants = templates.mapped('product_variant_ids')
        if not variants:
            return self.env['shopify.export.inventory.queue']

        limit = instance.export_product_limit or 100
        if limit <= 0:
            limit = 100
        queues = self.env['shopify.export.inventory.queue']
        current_queue = False
        line_count = 0

        for variant in variants:
            if not current_queue or line_count >= limit:
                current_queue = self.env['shopify.export.inventory.queue'].create({
                    'shopify_instance_id': instance.id,
                })
                queues |= current_queue
                line_count = 0

            self.env['shopify.export.inventory.queue.line'].create({
                'queue_id': current_queue.id,
                'shopify_instance_id': instance.id,
                'product_id': variant.id,
            })
            line_count += 1

        _logger.info("Export Inventory Queue: created %d queue(s) for %d variants.", len(queues), len(variants))
        return queues

    def _import_specific_order(self, instance):
        """Fetch and import a specific order from Shopify by ID."""
        order_id = (self.shopify_order_id or "").strip()
        if not order_id:
            raise ValidationError(_("Please enter a Shopify Order ID."))

        GQL = """
        query getOrder($id: ID!) {
          order(id: $id) {
            id name email createdAt
            displayFinancialStatus
            displayFulfillmentStatus
            customer { id email firstName lastName }
            taxLines {
              title
              rate
              priceSet {
                shopMoney { amount currencyCode }
              }
            }
            lineItems(first: 50) {
              edges {
                node {
                  title quantity
                  variant { id price sku product { id title } }
                  taxLines {
                    title
                    rate
                    priceSet {
                      shopMoney { amount currencyCode }
                    }
                  }
                }
              }
            }
            totalDiscountsSet {
              shopMoney {
                amount
              }
            }
            shippingLines(first: 10) {
              edges {
                node {
                  title
                  originalPriceSet {
                    shopMoney {
                      amount
                    }
                  }
                }
              }
            }
          }
        }
        """
        graphql_id = f"gid://shopify/Order/{order_id}"
        try:
            data = instance._execute_graphql(GQL, variables={"id": graphql_id})
        except Exception as error:
            return 0, [str(error)]

        node = data.get("order")
        if not node:
            return 0, [_("Order %s not found on Shopify.") % order_id]

        try:
            self.env['shopify.order.queue.line']._import_order_from_payload(
                instance,
                node,
                order_id,
                node.get('name', '')
            )
            return 1, []
        except Exception as error:
            return 0, [str(error)]

