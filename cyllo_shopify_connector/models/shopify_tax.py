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
from odoo import models, fields

_logger = logging.getLogger(__name__)


def get_or_create_tax(env, tax_lines):
    """Resolve a list of Shopify ``taxLine`` dicts into Cyllo account.tax records."""

    AccountTax = env['account.tax'].sudo()
    AccountTaxGroup = env['account.tax.group'].sudo()
    taxes = AccountTax.browse()

    for taxline in (tax_lines or []):
        try:
            title = (taxline.get('title') or '').strip()
            raw_rate = taxline.get('rate') or 0.0
            tax_rate = round(float(raw_rate) * 100, 4)   # 0.18 → 18.0
            if not title or tax_rate <= 0:
                continue

            tax = AccountTax.search([
                ('amount', '=', tax_rate),
                ('type_tax_use', '=', 'sale'),
                ('name', 'ilike', title),
            ], limit=1)

            if not tax:
                tax_group = AccountTaxGroup.search(
                    [('name', 'ilike', title)], limit=1)
                if not tax_group:
                    tax_group = AccountTaxGroup.create({'name': title})

                tax_name = (
                    f"{title} {int(tax_rate)}%"
                    if tax_rate == int(tax_rate)
                    else f"{title} {tax_rate}%"
                )
                tax = AccountTax.create({
                    'name': tax_name,
                    'amount': tax_rate,
                    'amount_type': 'percent',
                    'type_tax_use': 'sale',
                    'tax_group_id': tax_group.id,
                })
                _logger.info(
                    "Shopify tax: created account.tax '%s' (%.4f%%)",
                    tax.name, tax_rate)
            else:
                _logger.debug(
                    "Shopify tax: reusing account.tax '%s' (%.4f%%)",
                    tax.name, tax_rate)
            taxes |= tax

        except Exception as exception:
            _logger.warning(
                "Shopify tax: could not resolve tax line %s - %s", taxline, exception)

    return taxes


def sum_tax_amount(tax_lines):
    """Return the total Shopify-reported tax amount for a list of tax line dicts.
    """
    total = 0.0
    for taxline in (tax_lines or []):
        try:
            total += float(
                taxline.get('priceSet', {}).get('shopMoney', {}).get('amount') or
                taxline.get('price') or
                0.0
            )
        except (TypeError, ValueError):
            pass
    return total


class ShopifyTaxMixin(models.AbstractModel):
    """Mixin that provides a reusable ``_get_or_create_tax`` helper for any
    Cyllo ORM model involved in Shopify order import."""

    _name = 'shopify.tax.mixin'
    _description = 'Shopify Tax Helper Mixin'

    def _get_or_create_tax(self, tax_lines):
        """Delegate to the module-level :func:`get_or_create_tax` function."""
        return get_or_create_tax(self.env, tax_lines)


class SaleOrderLineShopify(models.Model):
    """Extend sale.order.line with a field to store the Shopify tax amount."""
    _name = 'sale.order.line'
    _inherit = 'sale.order.line'

    shopify_tax_amount = fields.Float(
        string='Shopify Tax Amount',
        default=0.0,
        help='Total tax amount for this line as reported by Shopify.',
    )
