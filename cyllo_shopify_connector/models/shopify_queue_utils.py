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


def _make_shopify_order_name(shopify_name):
    """Return a normalised Cyllo sale.order name for a Shopify order.
    """
    raw = (shopify_name or '').strip()
    if not raw:
        return ''

    if raw.upper().startswith('SHOPIFY-'):
        raw = raw[8:]

    if not raw.startswith('#'):
        raw = '#' + raw
    return f'SHOPIFY-{raw}'


def _state_selection():
    return [('draft', 'Pending'), ('in_progress', 'Processing'),
            ('done', 'Done'), ('failed', 'Failed')]


def _queue_state_selection():
    return [('draft', 'Draft'), ('in_progress', 'In Progress'),
            ('incompleted', 'Incomplete'), ('done', 'Completed'),
            ('failed', 'Failed')]
