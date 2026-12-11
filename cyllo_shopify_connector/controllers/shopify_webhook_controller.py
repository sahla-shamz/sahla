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

import base64
import hashlib
import hmac
import json
import logging
import requests

from odoo import http, _
from odoo.http import request
from psycopg2 import OperationalError
from odoo.addons.cyllo_shopify_connector.models.shopify_tax import (get_or_create_tax, sum_tax_amount,)

_logger = logging.getLogger(__name__)


def _make_shopify_order_name(shopify_name):
    """Normalize Shopify order name to Cyllo format."""
    raw = (shopify_name or '').strip()
    if not raw:
        return ''
    if raw.upper().startswith('SHOPIFY-'):
        raw = raw[8:]
    if not raw.startswith('#'):
        raw = '#' + raw
    return f'SHOPIFY-{raw}'


def _normalize_shopify_id(value):
    """Normalize a Shopify ID or GID to a numeric string representation."""
    if not value:
        return ''
    value_string = str(value).strip()
    if '/' in value_string:
        return value_string.split('/')[-1]
    return value_string


def _get_return_order_and_id(env, instance, payload):
    """Extract return_id, order_id, and locate sale.order for return webhooks."""
    return_id = _normalize_shopify_id(payload.get('id'))
    order_data = payload.get('order')
    if isinstance(order_data, dict):
        order_id = _normalize_shopify_id(order_data.get('id') or order_data.get('admin_graphql_api_id'))
    else:
        order_id = _normalize_shopify_id(payload.get('order_id'))
    order = False
    if order_id:
        order = env['sale.order'].sudo().search([
            ('shopify_id', '=', order_id),
            ('shopify_instance_id', '=', instance.id)
        ], limit=1)
    return return_id, order_id, order

_VALID_TOPICS = {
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
}


class ShopifyWebhookController(http.Controller):
    """Shopify webhook controller."""
    @http.route(
        '/webhooks/<string:resource>/<string:action>',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
    )

    def handle_webhook(self, resource, action, **kwargs):
        """Handle incoming Shopify webhook request."""
        request.update_env(su=True)
        try:
            raw_body = request.httprequest.get_data()
            payload = json.loads(raw_body or b'{}')
        except (json.JSONDecodeError, ValueError):
            _logger.warning(
                "Shopify webhook: invalid JSON body for %s/%s", resource, action)
            return request.make_response('Bad Request', status=400)
        topic_key = f"{resource}_{action}".upper()
        if topic_key not in _VALID_TOPICS:
            _logger.warning(
                "Shopify webhook: unknown topic derived from %s/%s → '%s'",
                resource, action, topic_key)
            return request.make_response('Not Found', status=404)
        shop_domain = request.httprequest.headers.get(
            'X-Shopify-Shop-Domain', '').strip().lower()
        env = request.env
        instance = False

        if shop_domain:
            instance = env['shopify.configuration'].sudo().search(
                [('shop_name', 'ilike', shop_domain)], limit=1)


        if not instance:
            hmac_header = request.httprequest.headers.get(
                'X-Shopify-Hmac-Sha256', '')
            if hmac_header:
                all_instances = env['shopify.configuration'].sudo().search(
                    [('state', '=', 'connected')])
                for instance in all_instances:
                    if instance.consumer_secret and _verify_hmac(
                            raw_body, instance.consumer_secret, hmac_header):
                        instance = instance
                        break

        if not instance:
            _logger.warning(
                "Shopify webhook: could not resolve instance "
                "(shop_domain=%r topic=%s)", shop_domain, topic_key)
            return request.make_response('OK', status=200)

        shopify_id = str(payload.get('id', '') or '')
        _logger.info(
            "Shopify webhook received: instance=%s topic=%s shopify_id=%s",
            instance.name, topic_key, shopify_id)

        try:
            env.cr.execute('SAVEPOINT shopify_webhook_process')
            _dispatch(env, instance, topic_key, payload)
            env.cr.execute('RELEASE SAVEPOINT shopify_webhook_process')
        except OperationalError:
            raise
        except Exception:
            try:
                env.cr.execute('ROLLBACK TO SAVEPOINT shopify_webhook_process')
            except Exception:
                pass
            _logger.exception(
                "Shopify webhook: failed to process instance=%s topic=%s",
                instance.name, topic_key)

        return request.make_response('OK', status=200)

def _verify_hmac(raw_body: bytes, secret: str, shopify_hmac: str) -> bool:
    """Verify Shopify HMAC signature validity."""
    try:
        mac = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256)
        computed = base64.b64encode(mac.digest()).decode('utf-8')
        return hmac.compare_digest(computed, shopify_hmac.strip())
    except Exception:
        return False

def _dispatch(env, instance, topic_key, payload):
    """Route a validated webhook payload to the correct handler."""
    handlers = {
        'PRODUCTS_CREATE':  _on_product_create,
        'PRODUCTS_UPDATE':  _on_product_update,
        'PRODUCTS_DELETE':  _on_product_delete,
        'CUSTOMERS_CREATE': _on_customer_create,
        'CUSTOMERS_UPDATE': _on_customer_update,
        'CUSTOMERS_DELETE': _on_customer_delete,
        'ORDERS_CREATE':    _on_order_create,
        'ORDERS_EDITED':    _on_order_edited,
        'ORDERS_UPDATED':   _on_order_update,
        'ORDERS_CANCELLED': _on_order_cancel,
        'ORDERS_DELETE':    _on_order_delete,
        'ORDERS_FULFILLED': _on_order_fulfilled,
        'ORDERS_PAID':      _on_order_paid,
        'REFUNDS_CREATE':    _on_refund_create,
        'RETURNS_APPROVE':   _on_return_approve,
        'RETURNS_CANCEL':    _on_return_cancel,
        'RETURNS_CLOSE':     _on_return_close,
        'RETURNS_DECLINE':   _on_return_decline,
        'RETURNS_PROCESS':   _on_return_process,
        'RETURNS_REOPEN':    _on_return_reopen,
        'RETURNS_REQUEST':   _on_return_request,
        'RETURNS_UPDATE':         _on_return_update,
        'INVENTORY_LEVELS_UPDATE': _on_inventory_level_update,
    }
    handler = handlers.get(topic_key)
    if handler:
        handler(env, instance, payload)
    else:
        _logger.debug("Shopify webhook: no handler for topic '%s'", topic_key)


def _log(env, operation, state, instance, model_name='',
         record_id=0, shopify_id='', message=''):
    """Thin wrapper around log.message._log to keep handlers concise."""
    env['log.message'].sudo()._log(
        env, operation, state,
        instance=instance,
        model_name=model_name,
        record_id=record_id,
        shopify_id=shopify_id,
        message=message,
    )

def _sync_product_images(env, product_template, payload):
    """Download and set images from the webhook payload."""
    images = payload.get('images', [])
    if not images:
        return
    try:
        images = sorted(images, key=lambda x: x.get('position') or 999)
    except Exception:
        pass

    first_done = False
    for image in images:
        image_url = image.get('src')
        if not image_url:
            continue
        try:
            response = requests.get(image_url, timeout=15)
            if response.status_code != 200:
                _logger.warning("Image download HTTP %s for %s", response.status_code, image_url)
                continue
            image_data = base64.b64encode(response.content).decode("utf-8")
            alt_text = image.get('alt') or product_template.name or 'Image'
            if not first_done:
                product_template.sudo().write({'image_1920': image_data})
                first_done = True
            else:
                existing_image = env['product.image'].sudo().search(
                    [('product_tmpl_id', '=', product_template.id),
                     ('name', '=', alt_text)], limit=1)
                if existing_image:
                    existing_image.sudo().write({'image_1920': image_data})
                else:
                    env['product.image'].sudo().create({
                        'product_tmpl_id': product_template.id,
                        'name':            alt_text,
                        'image_1920':      image_data,
                    })
        except Exception as error:
            _logger.warning("Could not import webhook image from %s: %s", image_url, error)


def _sync_variant_images(env, template, payload, variant_map):
    """Download and assign per-variant images to matching Cyllo product variants."""
    images = payload.get('images') or []
    if not images:
        return

    image_url_by_id = {
        str(image.get('id')): image.get('src')
        for image in images
        if image.get('id') and image.get('src')
    }
    if not image_url_by_id:
        return

    for variant_payload in payload.get('variants') or []:
        raw_image_id = variant_payload.get('image_id')
        if not raw_image_id:
            continue
        image_url = image_url_by_id.get(str(raw_image_id))
        if not image_url:
            continue

        shopify_variant_id = str(variant_payload.get('id') or '')
        matching_variant = variant_map.get(shopify_variant_id)
        if not matching_variant:
            continue

        try:
            response = requests.get(image_url, timeout=15)
            if response.status_code != 200:
                _logger.warning(
                    "Variant image download HTTP %s for %s",
                    response.status_code, image_url)
                continue
            image_data = base64.b64encode(response.content).decode("utf-8")
            matching_variant.sudo().write({'image_variant_1920': image_data})
        except Exception as error:
            _logger.warning(
                "Could not download variant image from %s: %s", image_url, error)




def _get_or_create_partner(env, vendor_name):
    """Find or create a res.partner to use as the product's Vendor."""
    vendor_name = (vendor_name or '').strip()
    if not vendor_name:
        return False
    partner = env['res.partner'].sudo().search(
        [('name', '=', vendor_name)], limit=1)
    if not partner:
        partner = env['res.partner'].sudo().create({
            'name': vendor_name,
            'company_type': 'company',
            'supplier_rank': 1,
        })
    return partner


def _get_or_create_tags(env, tags_str):
    """Find or create product.tag records from Shopify's comma-separated tags string."""
    tag_ids = []
    for tag_name in (tags_str or '').split(','):
        tag_name = tag_name.strip()
        if not tag_name:
            continue
        tag = env['product.tag'].sudo().search([('name', '=', tag_name)], limit=1)
        if not tag:
            tag = env['product.tag'].sudo().create({'name': tag_name})
        tag_ids.append(tag.id)
    return tag_ids


def _set_product_vendor(product_template, partner):
    """Set the supplier info for a product template."""
    if not partner:
        return
    existing_supplier = product_template.seller_ids.filtered(
        lambda s: s.partner_id.id == partner.id)[:1]
    if not existing_supplier:
        product_template.sudo().write({
            'seller_ids': [(0, 0, {'partner_id': partner.id})],
        })




def _set_variant_price(template, variant, price):
    """Set variant price via price_extra on attribute values, keeping template list_price as the base."""
    if price is None:
        return
    extra = price - template.list_price
    ptavs = variant.product_template_attribute_value_ids
    if not ptavs:
        template.sudo().write({'list_price': price})
        return
    if len(ptavs) == 1:
        ptavs.sudo().write({'price_extra': extra})
    else:
        share = extra / len(ptavs)
        for ptav in ptavs:
            ptav.sudo().write({'price_extra': share})


def _sync_product_attributes_and_variants(env, instance, template, payload):
    """Sync attributes, variants, prices, SKUs, and barcodes from a Shopify webhook payload."""
    options = payload.get('options', [])
    variants = payload.get('variants', [])
    variant_map = {}

    if not options or (len(options) == 1 and options[0].get('name') == 'Title'):
        if variants:
            variant_payload = variants[0]
            shopify_variant_id = str(variant_payload.get('id') or '')
            variant = env['product.product']
            if shopify_variant_id:
                variant = env['product.product'].sudo().search(
                    [('product_tmpl_id', '=', template.id),
                     ('shopify_variant_id', '=', shopify_variant_id)], limit=1)
            if not variant:
                variant = template.product_variant_ids[:1]
            if variant:
                variant_values = {}
                if shopify_variant_id:
                    variant_values['shopify_variant_id'] = shopify_variant_id
                if variant_payload.get('sku'):
                    variant_values['default_code'] = variant_payload['sku']
                if variant_payload.get('barcode'):
                    variant_values['barcode'] = variant_payload['barcode']
                if variant_values:
                    variant.sudo().write(variant_values)
                _set_variant_price(template, variant, float(variant_payload.get('price') or 0))
                if shopify_variant_id:
                    variant_map[shopify_variant_id] = variant
        return variant_map

    attribute_line_commands = []
    value_lookup = {}

    for option_index, option in enumerate(options):
        attribute_name = option.get('name')
        if not attribute_name:
            continue

        attribute = env['product.attribute'].sudo().search(
            [('name', '=', attribute_name)], limit=1)
        if not attribute:
            attribute = env['product.attribute'].sudo().create({
                'name': attribute_name,
                'create_variant': 'always',
            })

        value_ids = []
        for value_name in option.get('values', []):
            attribute_value = env['product.attribute.value'].sudo().search(
                [('name', '=', value_name),
                 ('attribute_id', '=', attribute.id)], limit=1)
            if not attribute_value:
                attribute_value = env['product.attribute.value'].sudo().create({
                    'name': value_name,
                    'attribute_id': attribute.id,
                })
            value_ids.append(attribute_value.id)
            value_lookup[(option_index, value_name)] = attribute_value

        existing_line = template.attribute_line_ids.filtered(
            lambda line: line.attribute_id.id == attribute.id)
        if existing_line:
            existing_line.sudo().write({'value_ids': [(6, 0, value_ids)]})
        else:
            attribute_line_commands.append((0, 0, {
                'attribute_id': attribute.id,
                'value_ids': [(6, 0, value_ids)],
            }))

    if attribute_line_commands:
        template.sudo().write({'attribute_line_ids': attribute_line_commands})

    priced_variants = [v for v in variants if v.get('price') is not None]
    if priced_variants:
        cheapest_price = min(float(v['price']) for v in priced_variants)
        if template.list_price != cheapest_price:
            template.sudo().write({'list_price': cheapest_price})

    for variant_payload in variants:
        shopify_variant_id = str(variant_payload.get('id') or '')

        matching_variant = env['product.product']
        sku = (variant_payload.get('sku') or '').strip()
        if shopify_variant_id:
            matching_variant = env['product.product'].sudo().search(
                [('product_tmpl_id', '=', template.id),
                 ('shopify_variant_id', '=', shopify_variant_id)], limit=1)

        if not matching_variant and sku:
            matching_variant = env['product.product'].sudo().search(
                [('product_tmpl_id', '=', template.id),
                 ('default_code', '=', sku)], limit=1)

        if not matching_variant:
            option_values = []
            for option_index, option_key in enumerate(('option1', 'option2', 'option3')):
                value_name = variant_payload.get(option_key)
                if value_name and (option_index, value_name) in value_lookup:
                    option_values.append(value_lookup[(option_index, value_name)])

            if option_values:
                matching_variant = template.product_variant_ids.filtered(
                    lambda product_variant: set(
                        product_variant.product_template_attribute_value_ids.mapped(
                            'product_attribute_value_id')
                    ) == set(option_values)
                )[:1]

        if not matching_variant:
            matching_variant = template.product_variant_ids[:1]

        if matching_variant:
            variant_values = {}
            if shopify_variant_id:
                variant_values['shopify_variant_id'] = shopify_variant_id
            if variant_payload.get('sku'):
                variant_values['default_code'] = variant_payload['sku']
            if variant_payload.get('barcode'):
                variant_values['barcode'] = variant_payload['barcode']
            if variant_values:
                matching_variant.sudo().write(variant_values)
            _set_variant_price(template, matching_variant, float(variant_payload.get('price') or 0))
            if shopify_variant_id:
                variant_map[shopify_variant_id] = matching_variant

    return variant_map


def _on_product_create(env, instance, payload, create_if_not_found=True):
    """Create or update a product template from Shopify payload."""
    shopify_id = str(payload.get('id', '') or '')
    if not shopify_id:
        _logger.warning("Webhook PRODUCTS_CREATE/UPDATE: payload missing 'id'")
        return

    existing_template = env['product.template'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)

    if not existing_template and not create_if_not_found:
        _logger.info("Webhook PRODUCTS_UPDATE: product %s not found – skipping.", shopify_id)
        return

    vendor_name = payload.get('vendor', '')
    vendor_partner = _get_or_create_partner(env, vendor_name)

    product_type = (payload.get('product_type') or '').lower()
    _PRODUCT_TYPE_MAP = {
        'service': 'service',
        'combo': 'combo',
        'consumable': 'consu',
        'storable': 'product',
    }
    cyllo_type = next(
        (cyllo_type for keyword, cyllo_type in _PRODUCT_TYPE_MAP.items() if keyword in product_type),
        'product',
    )

    category = False
    shopify_category = (payload.get('category') or {}).get('name', '')
    if shopify_category:
        category = env['product.category'].sudo().search(
            [('name', '=', shopify_category)], limit=1)
        if not category:
            category = env['product.category'].sudo().create({'name': shopify_category})

    tag_ids = _get_or_create_tags(env, payload.get('tags', ''))

    template_values = {
        'name':                payload.get('title') or 'Shopify Product',
        'shopify_id':          shopify_id,
        'shopify_instance_id': instance.id,
        'description_sale':    payload.get('body_html', ''),
        'type':                cyllo_type,
    }

    if category:
        template_values['categ_id'] = category.id
    if tag_ids:
        template_values['product_tag_ids'] = [(6, 0, tag_ids)]

    if existing_template:
        existing_template.sudo().write(template_values)
        record_id = existing_template.id
        _set_product_vendor(existing_template, vendor_partner)
        variant_map = _sync_product_attributes_and_variants(env, instance, existing_template, payload)
        _sync_product_images(env, existing_template, payload)
        _sync_variant_images(env, existing_template, payload, variant_map)
        _logger.info("Webhook: updated product shopify_id=%s", shopify_id)
        _log(env, 'Webhook: product/update', 'success', instance,
             'product.template', record_id, shopify_id,
             f'Updated product "{existing_template.name}" from Shopify webhook.')
    else:
        new_product_template  = env['product.template'].sudo().create(template_values)
        record_id = new_product_template.id
        _set_product_vendor(new_product_template, vendor_partner)
        variant_map = _sync_product_attributes_and_variants(env, instance, new_product_template, payload)
        _sync_product_images(env, new_product_template, payload)
        _sync_variant_images(env, new_product_template, payload, variant_map)
        _logger.info("Webhook: created product shopify_id=%s", shopify_id)
        _log(env, 'Webhook: product/create', 'success', instance,
             'product.template', record_id, shopify_id,
             f'Created product "{new_product_template.name}" from Shopify webhook.')


def _on_product_update(env, instance, payload):
    """Update a product template from Shopify payload."""
    _on_product_create(env, instance, payload, create_if_not_found=False)


def _on_product_delete(env, instance, payload):
    """Delete Shopify mapping for a product template."""
    shopify_id = str(payload.get('id', '') or '')
    if not shopify_id:
        _logger.warning("Webhook PRODUCTS_DELETE: payload missing 'id'")
        return
    product = env['product.template'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not product:
        _logger.info(
            "Webhook PRODUCTS_DELETE: product %s not found – skipping.",
            shopify_id)
        return
    product.sudo().write({'shopify_id': False, 'shopify_instance_id': False})
    _logger.info("Webhook: cleared Shopify mapping for product %s", shopify_id)
    _log(env, 'Webhook: product/delete', 'success', instance,
         'product.template', product.id, shopify_id,
         f'Cleared Shopify mapping for deleted product (ID {shopify_id}).')


def _resolve_country(env, code):
    """Resolve country from code."""
    if not code:
        return False
    return env['res.country'].sudo().search([('code', '=', code)], limit=1)


def _build_customer_vals(env, payload, shopify_id, instance):
    """Build partner values from customer payload."""
    first_name = payload.get('first_name') or ''
    last_name = payload.get('last_name') or ''
    name = f"{first_name} {last_name}".strip() or payload.get('email') or 'Unknown'
    address_payload  = payload.get('default_address') or (payload.get('addresses') or [{}])[0]
    country = _resolve_country(env, address_payload.get('country_code', ''))

    default_address_id = address_payload.get('id')
    shopify_address_id = False
    if default_address_id:
        default_address_string = str(default_address_id).strip()
        if default_address_string.startswith("gid://shopify/MailingAddress/"):
            shopify_address_id = default_address_string
        else:
            numeric_id = default_address_string.split("/")[-1]
            if numeric_id.isdigit():
                shopify_address_id = f"gid://shopify/MailingAddress/{numeric_id}"
            else:
                shopify_address_id = default_address_string

    return {
        'name':                name,
        'email':               payload.get('email', ''),
        'phone':               payload.get('phone', ''),
        'street':              address_payload.get('address1', ''),
        'street2':             address_payload.get('address2', ''),
        'city':                address_payload.get('city', ''),
        'zip':                 address_payload.get('zip', ''),
        'country_id':          country.id if country else False,
        'comment':             payload.get('note') or '',
        'shopify_id':          shopify_id,
        'shopify_instance_id': instance.id,
        'shopify_address_id':  shopify_address_id or False,
        'customer_rank':       1,
    }


def _on_customer_create(env, instance, payload, create_if_not_found=True):
    """Create or update a customer from Shopify payload."""
    shopify_id = str(payload.get('id', '') or '')
    if not shopify_id:
        _logger.warning("Webhook CUSTOMERS_CREATE/UPDATE: payload missing 'id'")
        return
    existing_partner = env['res.partner'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)

    if not existing_partner and not create_if_not_found:
        _logger.info("Webhook CUSTOMERS_UPDATE: customer %s not found – skipping.", shopify_id)
        return

    customer_values = _build_customer_vals(env, payload, shopify_id, instance)
    if existing_partner:
        existing_partner.sudo().write(customer_values)
        partner = existing_partner
        _logger.info("Webhook: updated customer shopify_id=%s", shopify_id)
        _log(env, 'Webhook: customer/update', 'success', instance,
             'res.partner', existing_partner.id, shopify_id,
             f'Updated customer "{existing_partner.name}" from Shopify webhook.')
    else:
        partner = env['res.partner'].sudo().create(customer_values)
        _logger.info("Webhook: created customer shopify_id=%s", shopify_id)
        _log(env, 'Webhook: customer/create', 'success', instance,
             'res.partner', partner.id, shopify_id,
             f'Created customer "{partner.name}" from Shopify webhook.')

    address_list = payload.get('addresses') or []
    default_address_id = (payload.get('default_address') or {}).get('id')
    partner._sync_shopify_addresses(instance, address_list, default_address_id)

def _on_customer_update(env, instance, payload):
    """Update a customer from Shopify payload."""
    _on_customer_create(env, instance, payload, create_if_not_found=False)

def _on_customer_delete(env, instance, payload):
    """Delete Shopify mapping for a customer."""
    shopify_id = str(payload.get('id', '') or '')
    if not shopify_id:
        _logger.warning("Webhook CUSTOMERS_DELETE: payload missing 'id'")
        return
    partner = env['res.partner'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not partner:
        _logger.info(
            "Webhook CUSTOMERS_DELETE: customer %s not found – skipping.",
            shopify_id)
        return
    partner.sudo().write({'shopify_id': False, 'shopify_instance_id': False})
    _logger.info("Webhook: cleared Shopify mapping for customer %s", shopify_id)
    _log(env, 'Webhook: customer/delete', 'success', instance,
         'res.partner', partner.id, shopify_id,
         f'Cleared Shopify mapping for deleted customer (ID {shopify_id}).')

def _resolve_or_create_partner(env, customer_payload, instance):
    """Resolve or create a partner from customer payload."""
    if not customer_payload or not customer_payload.get('id'):
        return False
    customer_shopify_id = str(customer_payload['id'])
    partner = env['res.partner'].sudo().search(
        [('shopify_id', '=', customer_shopify_id)], limit=1)
    if partner:
        return partner
    first_name = customer_payload.get('first_name') or ''
    last_name = customer_payload.get('last_name') or ''
    name = f"{first_name} {last_name}".strip() or customer_payload.get('email') or 'Unknown'
    return env['res.partner'].sudo().create({
        'name':                name,
        'email':               customer_payload.get('email', ''),
        'shopify_id':          customer_shopify_id,
        'shopify_instance_id': instance.id,
        'customer_rank':       1,
    })


def _create_order_lines(env, order, payload):
    """Create sale order lines from Shopify payload."""

    taxes_included = bool(payload.get('taxes_included', False))

    order_tax_lines = payload.get('tax_lines') or []
    line_items = payload.get('line_items', [])
    for line_item in line_items:
        product = False
        product_shopify_id = str(line_item.get('product_id', '') or '')
        if product_shopify_id:
            product_template = env['product.template'].sudo().search(
                [('shopify_id', '=', product_shopify_id)], limit=1)
            if product_template and product_template.product_variant_id:
                product = product_template.product_variant_id
        if not product and line_item.get('sku'):
            product = env['product.product'].sudo().search(
                [('default_code', '=', line_item['sku'])], limit=1)
        is_taxable = line_item.get('taxable', True)

        cyllo_taxes = env['account.tax']
        shopify_tax_amount = 0.0
        effective_tax_lines = []

        if is_taxable:
            line_tax_lines = line_item.get('tax_lines') or []
            effective_tax_lines = line_tax_lines if line_tax_lines else order_tax_lines
            cyllo_taxes = get_or_create_tax(env, effective_tax_lines)
            shopify_tax_amount = sum_tax_amount(effective_tax_lines)

        shopify_price = float(line_item.get('price', 0.0))
        if taxes_included and is_taxable and shopify_tax_amount > 0:
            shopify_price = shopify_price - shopify_tax_amount

        line_vals = {
            'order_id':          order.id,
            'name':              line_item.get('title', line_item.get('name', '')),
            'product_uom_qty':   line_item.get('quantity', 1),
            'price_unit':        shopify_price,
            'shopify_tax_amount': shopify_tax_amount,
            'shopify_line_item_id': str(line_item.get('id', '')),
            'tax_id': [(6, 0, cyllo_taxes.ids)],
        }
        if product:
            line_vals['product_id']  = product.id
            line_vals['product_uom'] = product.uom_id.id
        env['sale.order.line'].sudo().create(line_vals)

    shipping_product = order.shopify_instance_id.shipping_product_id
    if shipping_product:
        shipping_lines = payload.get('shipping_lines', []) if isinstance(payload.get('shipping_lines'), list) else []
        for shipping_line in shipping_lines:
            shipping_price = float(shipping_line.get('price') or 0.0)
            if shipping_price > 0:
                env['sale.order.line'].sudo().create({
                    'order_id': order.id,
                    'name': shipping_line.get('title') or 'Shipping',
                    'product_uom_qty': 1.0,
                    'price_unit': shipping_price,
                    'product_id': shipping_product.id,
                    'product_uom': shipping_product.uom_id.id,
                })

    discount_product = order.shopify_instance_id.discount_product_id
    if discount_product:
        discount_amount = float(payload.get('total_discounts') or 0.0)
        if discount_amount > 0:
            env['sale.order.line'].sudo().create({
                'order_id': order.id,
                'name': 'Discount',
                'product_uom_qty': 1.0,
                'price_unit': -discount_amount,
                'product_id': discount_product.id,
                'product_uom': discount_product.uom_id.id,
            })

def _sync_order_lines_on_edit(env, order, payload):
    """Reconcile order lines with Shopify payload for confirmed orders."""
    shopify_line_items = payload.get('line_items', [])
    shopify_lines_by_id = {
        str(li.get('id')): li for li in shopify_line_items if li.get('id')
    }

    lines_needing_review = env['sale.order.line']

    for line in order.order_line:
        if not line.shopify_line_item_id:
            continue
        shopify_line = shopify_lines_by_id.get(line.shopify_line_item_id)
        if not shopify_line:
            continue

        current_qty = shopify_line.get(
            'current_quantity', shopify_line.get('quantity', 0))

        if current_qty == 0:
            if line.qty_delivered > 0 or line.qty_invoiced > 0:
                lines_needing_review |= line
            else:
                _logger.info(
                    "Removing line %s from order %s (current_quantity=0 "
                    "on Shopify).", line.name, order.name)
                line.sudo().unlink()
        elif current_qty != line.product_uom_qty:
            if line.qty_delivered > current_qty or line.qty_invoiced > current_qty:
                lines_needing_review |= line
            else:
                line.sudo().write({'product_uom_qty': current_qty})
                _logger.info(
                    "Updated quantity for line %s on order %s to %s.",
                    line.name, order.name, current_qty)

    if lines_needing_review:
        order.message_post(body=_(
            "Shopify changed %d line item(s) that already have delivery "
            "or invoice activity: %s. Manual review required.") % (
                len(lines_needing_review),
                ', '.join(lines_needing_review.mapped('name'))))
        _logger.warning(
            "Order %s: %d line(s) changed on Shopify but skipped auto-sync "
            "due to existing delivery/invoice activity.",
            order.name, len(lines_needing_review))


def _update_order_record(env, order, payload, instance):
    """Update fields and lines on an existing sale order."""
    if order.state == 'cancel':
        _logger.info(
            "Webhook: order %s is already cancelled – skipping update.",
            order.name)
        return
    order_values = {}
    if 'note' in payload:
        order_values['note'] = payload.get('note') or ''
    customer_payload = payload.get('customer')
    if customer_payload and customer_payload.get('id'):
        partner = _resolve_or_create_partner(env, customer_payload, instance)
        if partner:
            order_values['partner_id'] = partner.id

    status_vals = order._map_shopify_statuses(
        payload.get('financial_status', '_UNSET_'),
        payload.get('fulfillment_status', '_UNSET_')
    )
    order_values.update(status_vals)

    if order_values:
        order.sudo().write(order_values)

    if order.state == 'draft':
        order.order_line.sudo().unlink()
        _create_order_lines(env, order, payload)
    elif order.state == 'sale':
        _sync_order_lines_on_edit(env, order, payload)

    order.sudo().action_shopify_post_sync_process(
        financial_status=payload.get('financial_status', '_UNSET_'),
        fulfillment_status=payload.get('fulfillment_status', '_UNSET_')
    )


def _on_order_create(env, instance, payload):
    """Create a sale order from Shopify payload."""
    _logger.info("ORDERS_CREATE payload:\n%s", json.dumps(payload, indent=2))
    shopify_id = _normalize_shopify_id(payload.get('id'))
    if not shopify_id:
        _logger.warning("Webhook ORDERS_CREATE: payload missing 'id'")
        return

    raw_shopify_name = str(payload.get('name') or payload.get('order_number') or '')
    cyllo_order_name = _make_shopify_order_name(raw_shopify_name)

    existing = env['sale.order'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not existing and cyllo_order_name:
        existing = env['sale.order'].sudo().search(
            [('name', '=', cyllo_order_name),
             ('shopify_instance_id', '=', instance.id)], limit=1)
    if not existing and cyllo_order_name:
        existing = env['sale.order'].sudo().search(
            [('name', '=', cyllo_order_name)], limit=1)
    if existing:
        _logger.info(
            "Webhook ORDERS_CREATE: order %s already exists – updating instead.",
            shopify_id)
        if not existing.shopify_id:
            existing.sudo().write({
                'shopify_id': shopify_id,
                'shopify_instance_id': instance.id,
            })
        _update_order_record(env, existing, payload, instance)
        return

    partner = _resolve_or_create_partner(
        env, payload.get('customer'), instance)
    public_partner = env.ref('base.public_partner', raise_if_not_found=False)
    order_create_vals = {
        'partner_id':          partner.id if partner else (
                                   public_partner.id if public_partner else 1),
        'shopify_id':          shopify_id,
        'shopify_instance_id': instance.id,
        'company_id':          instance.company_id.id,
        'note':                payload.get('note', ''),
    }
    if cyllo_order_name:
        order_create_vals['name'] = cyllo_order_name
    status_vals = env['sale.order']._map_shopify_statuses(
        payload.get('financial_status', '_UNSET_'),
        payload.get('fulfillment_status', '_UNSET_')
    )
    order_create_vals.update(status_vals)
    order = env['sale.order'].sudo().create(order_create_vals)
    _create_order_lines(env, order, payload)

    order.sudo().action_shopify_post_sync_process(
        financial_status=payload.get('financial_status', '_UNSET_'),
        fulfillment_status=payload.get('fulfillment_status', '_UNSET_')
    )

    _logger.info(
        "Webhook: created sale.order %s (Shopify #%s)", order.name, shopify_id)
    _log(env, 'Webhook: order/create', 'success', instance,
         'sale.order', order.id, shopify_id,
         f'Created order {order.name} from Shopify webhook.')


def _on_order_edited(env, instance, payload):
    """Update an existing draft order when edited on Shopify."""
    shopify_id = _normalize_shopify_id(payload.get('id'))
    if not shopify_id:
        _logger.warning("Webhook ORDERS_EDITED: payload missing 'id'")
        return
    order = env['sale.order'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not order:
        _logger.info(
            "Webhook ORDERS_EDITED: order %s not found – skipping.", shopify_id)
        return
    _update_order_record(env, order, payload, instance)
    _logger.info("Webhook: order %s edited", order.name)
    _log(env, 'Webhook: order/edited', 'success', instance,
         'sale.order', order.id, shopify_id,
         f'Received ORDERS_EDITED for order {order.name}.')


def _on_order_update(env, instance, payload):
    """Update an existing sale order from Shopify payload."""
    shopify_id = _normalize_shopify_id(payload.get('id'))
    if not shopify_id:
        _logger.warning("Webhook ORDERS_UPDATED: payload missing 'id'")
        return
    order = env['sale.order'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not order:
        _logger.info(
            "Webhook ORDERS_UPDATED: order %s not found – skipping.", shopify_id)
        return
    _update_order_record(env, order, payload, instance)
    _logger.info("Webhook: order %s updated", order.name)
    _log(env, 'Webhook: order/updated', 'success', instance,
         'sale.order', order.id, shopify_id,
         f'Received ORDERS_UPDATED for order {order.name}.')



def _on_order_cancel(env, instance, payload):
    """Cancel a sale order from Shopify payload."""
    shopify_id = _normalize_shopify_id(payload.get('id'))
    if not shopify_id:
        _logger.warning("Webhook ORDERS_CANCELLED: payload missing 'id'")
        return
    order = env['sale.order'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not order:
        _logger.info(
            "Webhook ORDERS_CANCELLED: order %s not found – skipping.", shopify_id)
        return
    if order.state == 'cancel':
        _logger.info(
            "Webhook ORDERS_CANCELLED: order %s already '%s' – skipping.",
            order.name, order.state)
        return
    try:
        order.sudo().action_shopify_cancel()
        _logger.info("Webhook: cancelled order %s", order.name)
        _log(env, 'Webhook: order/cancel', 'success', instance,
             'sale.order', order.id, shopify_id,
             f'Cancelled order {order.name} via Shopify webhook.')
    except Exception as exception:
        _logger.warning("Webhook: could not cancel order %s – %s",
                        order.name, exception)
        _log(env, 'Webhook: order/cancel', 'error', instance,
             'sale.order', order.id, shopify_id,
             f'Failed to cancel order {order.name}: {exception}')


def _on_order_delete(env, instance, payload):
    """Delete Shopify mapping for a sale order."""
    shopify_id = str(payload.get('id', '') or '')
    if not shopify_id:
        _logger.warning("Webhook ORDERS_DELETE: payload missing 'id'")
        return
    order = env['sale.order'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not order:
        _logger.info(
            "Webhook ORDERS_DELETE: order %s not found – skipping.", shopify_id)
        return
    order.sudo().write({'shopify_id': False, 'shopify_instance_id': False})
    _logger.info("Webhook: cleared mapping for deleted order %s", shopify_id)
    _log(env, 'Webhook: order/delete', 'success', instance,
         'sale.order', order.id, shopify_id,
         f'Cleared Shopify mapping for deleted order (ID {shopify_id}).')


def _on_order_fulfilled(env, instance, payload):
    """Mark sale order as fulfilled from Shopify payload."""
    shopify_id = str(payload.get('id', '') or '')
    if not shopify_id:
        _logger.warning("Webhook ORDERS_FULFILLED: payload missing 'id'")
        return
    order = env['sale.order'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not order:
        _logger.info(
            "Webhook ORDERS_FULFILLED: order %s not found – skipping.", shopify_id)
        return
    status_vals = order._map_shopify_statuses(
        payload.get('financial_status', '_UNSET_'),
        payload.get('fulfillment_status', '_UNSET_') if payload.get('fulfillment_status') is not None else 'fulfilled'
    )
    if status_vals:
        order.sudo().write(status_vals)
    order.sudo().action_shopify_post_sync_process(
        financial_status=payload.get('financial_status', '_UNSET_'),
        fulfillment_status=payload.get('fulfillment_status', '_UNSET_') if payload.get('fulfillment_status') is not None else 'fulfilled'
    )
    _logger.info("ORDERS_FULFILLED PAYLOAD: %s", payload)
    _log(env, 'Webhook: order/fulfilled', 'success', instance,
         'sale.order', order.id, shopify_id,
         f'Processed Shopify fulfilment for order {order.name}.')


def _on_order_paid(env, instance, payload):
    """Mark sale order as paid from Shopify payload."""
    shopify_id = str(payload.get('id', '') or '')
    if not shopify_id:
        _logger.warning("Webhook ORDERS_PAID: payload missing 'id'")
        return
    order = env['sale.order'].sudo().search(
        [('shopify_id', '=', shopify_id),
         ('shopify_instance_id', '=', instance.id)], limit=1)
    if not order:
        _logger.info(
            "Webhook ORDERS_PAID: order %s not found – creating.", shopify_id)
        raw_shopify_name = str(payload.get('name') or payload.get('order_number') or '')
        cyllo_order_name = _make_shopify_order_name(raw_shopify_name)
        if cyllo_order_name:
            order = env['sale.order'].sudo().search(
                [('name', '=', cyllo_order_name),
                 ('shopify_instance_id', '=', instance.id)], limit=1)
        if not order and cyllo_order_name:
            order = env['sale.order'].sudo().search(
                [('name', '=', cyllo_order_name)], limit=1)
        if order:
            if not order.shopify_id:
                order.sudo().write({
                    'shopify_id': shopify_id,
                    'shopify_instance_id': instance.id,
                })
        else:
            _on_order_create(env, instance, payload)
            return
    else:
        status_vals = order._map_shopify_statuses(
            payload.get('financial_status', '_UNSET_') if payload.get('financial_status') is not None else 'paid',
            payload.get('fulfillment_status', '_UNSET_')
        )
        if status_vals:
            order.sudo().write(status_vals)

    order.sudo().action_shopify_post_sync_process(
        financial_status=payload.get('financial_status', '_UNSET_') if payload.get('financial_status') is not None else 'paid',
        fulfillment_status=payload.get('fulfillment_status', '_UNSET_')
    )
    _log(env, 'Webhook: order/paid', 'success', instance,
         'sale.order', order.id, shopify_id,
         f'Processed payment webhook for order {order.name}.')


def _on_refund_create(env, instance, payload):
    """Create a refund from Shopify payload."""
    refund_id = str(payload.get('id', '') or '')
    order_id = str(payload.get('order_id', '') or '')
    if not refund_id:
        _logger.warning("Webhook REFUNDS_CREATE: payload missing 'id'")
        return

    order = False
    if order_id:
        order = env['sale.order'].sudo().search([
            ('shopify_id', '=', order_id),
            ('shopify_instance_id', '=', instance.id)
        ], limit=1)

    if order:
        order.action_shopify_refund_create(payload)

    _logger.info("Webhook REFUNDS_CREATE received: refund_id=%s, order_id=%s", refund_id, order_id)
    _logger.info("Webhook REFUNDS_CREATE payload: %s", payload)
    _log(env, 'Webhook: refunds/create', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, refund_id,
         f'Received REFUNDS_CREATE for Shopify order {order_id} (refund ID {refund_id}).')


def _on_return_approve(env, instance, payload):
    """Handle Shopify return approval webhook and create a stock return picking."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_APPROVE', payload)
    _log(env, 'Webhook: returns/approve', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_APPROVE for Shopify order {order_id} (return ID {return_id}).')


def _on_return_cancel(env, instance, payload):
    """Handle Shopify return cancellation webhook."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_CANCEL', payload)
    _log(env, 'Webhook: returns/cancel', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_CANCEL for Shopify order {order_id} (return ID {return_id}).')


def _on_return_close(env, instance, payload):
    """Handle Shopify return closure webhook."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_CLOSE', payload)
    _log(env, 'Webhook: returns/close', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_CLOSE for Shopify order {order_id} (return ID {return_id}).')


def _on_return_decline(env, instance, payload):
    """Handle Shopify return decline webhook."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_DECLINE', payload)
    _log(env, 'Webhook: returns/decline', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_DECLINE for Shopify order {order_id} (return ID {return_id}).')


def _on_return_process(env, instance, payload):
    """Handle Shopify return processing webhook."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_PROCESS', payload)
    _log(env, 'Webhook: returns/process', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_PROCESS for Shopify order {order_id} (return ID {return_id}).')
    _logger.info("RETURNS_PROCESS raw payload: %s", payload)


def _on_return_reopen(env, instance, payload):
    """Handle Shopify return reopening webhook."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_REOPEN', payload)
    _log(env, 'Webhook: returns/reopen', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_REOPEN for Shopify order {order_id} (return ID {return_id}).')


def _on_return_request(env, instance, payload):
    """Handle Shopify return request webhook."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_REQUEST', payload)
    _log(env, 'Webhook: returns/request', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_REQUEST for Shopify order {order_id} (return ID {return_id}).')


def _on_return_update(env, instance, payload):
    """Handle Shopify return update webhook."""
    return_id, order_id, order = _get_return_order_and_id(env, instance, payload)
    if order:
        order.action_shopify_return_event('RETURNS_UPDATE', payload)
    _log(env, 'Webhook: returns/update', 'success', instance,
         'sale.order' if order else '', order.id if order else 0, return_id,
         f'Received RETURNS_UPDATE for Shopify order {order_id} (return ID {return_id}).')


def _on_inventory_level_update(env, instance, payload):
    """Handle Shopify inventory_levels/update webhook.
    """

    inventory_item_id = str(payload.get('inventory_item_id') or '').strip()
    location_id       = str(payload.get('location_id') or '').strip()
    available         = payload.get('available')

    if not inventory_item_id or not location_id or available is None:
        _logger.warning(
            "Webhook INVENTORY_LEVELS_UPDATE: missing required fields "
            "(inventory_item_id=%r, location_id=%r, available=%r) – skipping.",
            inventory_item_id, location_id, available,
        )
        return

    location_gid = f'gid://shopify/Location/{location_id}'
    shopify_loc = env['shopify.location'].sudo().search(
        [
            '|',
            ('shopify_location_id', '=', location_id),
            ('shopify_location_gid', '=', location_gid),
            ('shopify_instance_id', '=', instance.id),
        ],
        limit=1,
    )

    if not shopify_loc:
        _logger.info(
            "Webhook INVENTORY_LEVELS_UPDATE: no shopify.location found for "
            "location_id=%s (instance %s) – skipping.",
            location_id, instance.name,
        )
        return

    if not shopify_loc.cyllo_location_id:
        _logger.info(
            "Webhook INVENTORY_LEVELS_UPDATE: shopify.location '%s' has no "
            "Cyllo location mapping – skipping.",
            shopify_loc.name,
        )
        return

    cyllo_location = shopify_loc.cyllo_location_id

    INVENTORY_ITEM_GQL = """
    query getInventoryItem($id: ID!) {
      inventoryItem(id: $id) {
        variant {
          id
          sku
        }
      }
    }
    """
    inventory_item_gid = f'gid://shopify/InventoryItem/{inventory_item_id}'
    product = env['product.product']
    variant_numeric_id = ''
    sku = ''

    try:
        data = instance._execute_graphql(
            INVENTORY_ITEM_GQL,
            variables={'id': inventory_item_gid},
        )
        variant_node = ((data or {}).get('inventoryItem') or {}).get('variant') or {}
        variant_gid  = variant_node.get('id') or ''
        sku          = (variant_node.get('sku') or '').strip()
        variant_numeric_id = variant_gid.split('/')[-1] if variant_gid else ''
    except Exception as gql_err:
        _logger.warning(
            "Webhook INVENTORY_LEVELS_UPDATE: GraphQL lookup failed for "
            "inventory_item_id=%s: %s",
            inventory_item_id, gql_err,
        )

    if variant_numeric_id:
        product = env['product.product'].sudo().search(
            [('shopify_variant_id', '=', variant_numeric_id)], limit=1)

    if not product and sku:
        product = env['product.product'].sudo().search(
            [('default_code', '=', sku)], limit=1)

    if not product:
        _logger.info(
            "Webhook INVENTORY_LEVELS_UPDATE: product variant not found "
            "(inventory_item_id=%s, variant_id=%s, sku=%r) – skipping.",
            inventory_item_id, variant_numeric_id, sku,
        )
        return

    available_qty = float(available)

    Quant = env['stock.quant'].sudo()
    current_qty = Quant._get_available_quantity(product, cyllo_location, strict=True)
    diff = available_qty - current_qty
    if diff:
        Quant._update_available_quantity(product, cyllo_location, diff)

    _log(
        env, 'Webhook: inventory_levels/update', 'success', instance,
        'product.product', product.id, inventory_item_id,
        f'Updated on-hand qty to {available_qty} for "{product.display_name}" '
        f'at "{cyllo_location.display_name}" via inventory_levels/update webhook.',
    )
