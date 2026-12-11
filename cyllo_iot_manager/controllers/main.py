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
from odoo import http
from odoo.http import request

class CylloIotKitchenController(http.Controller):

    def _verify_token(self, token):
        """Verify the authentication token against registered IoT boxes."""
        if not token:
            return False
        box = request.env['iot.box'].sudo().search([('token', '=', token)], limit=1)
        return bool(box)

    @http.route('/iot/kitchen/get_details', type='json', auth='public', csrf=False)
    def kitchen_get_details(self, token, shop_id, **kwargs):
        """Retrieve POS kitchen display details for a given shop."""
        if not self._verify_token(token):
            return {'error': 'Unauthorized'}
        # Call the get_details method on pos.order as sudo
        return request.env['pos.order'].sudo().get_details(shop_id=shop_id)

    @http.route('/iot/kitchen/set_stage', type='json', auth='public', csrf=False)
    def kitchen_set_stage(self, token, order_ids, stage_id, **kwargs):
        """Update the kitchen stage for specific POS orders."""
        if not self._verify_token(token):
            return {'error': 'Unauthorized'}
        return request.env['pos.order'].sudo().browse(order_ids).set_kitchen_stage(stage_id)

    @http.route('/iot/kitchen/order_progress_change', type='json', auth='public', csrf=False)
    def kitchen_order_progress_change(self, token, line_ids, **kwargs):
        """Trigger an order progress update for specific order lines."""
        if not self._verify_token(token):
            return {'error': 'Unauthorized'}
        lines = request.env['pos.order.line'].sudo().browse(line_ids)
        for line in lines:
            line.order_progress_change()
        return True

    @http.route('/iot/kitchen/remove_from_kitchen', type='json', auth='public', csrf=False)
    def kitchen_remove_from_kitchen(self, token, order_ids, **kwargs):
        """Remove specified orders from the kitchen display."""
        if not self._verify_token(token):
            return {'error': 'Unauthorized'}
        request.env['pos.order'].sudo().browse(order_ids).remove_from_kitchen()
        return True

    # ── IoT Box Core Endpoints (Handshake, Heartbeat, Devices) ──

    @http.route('/iot/box/handshake', type='json', auth='public', csrf=False)
    def iot_box_handshake(self, token, version, box_type, **kwargs):
        """Endpoint for the IoT Box to perform its initial handshake."""
        return request.env['iot.box'].sudo().iot_box_handshake(token, version, box_type)

    @http.route('/iot/box/heartbeat', type='json', auth='public', csrf=False)
    def iot_box_heartbeat(self, token, devices=None, **kwargs):
        """Endpoint for the IoT Box to send a heartbeat ping."""
        return request.env['iot.box'].sudo().iot_box_heartbeat(token, devices)

    @http.route('/iot/box/device_change', type='json', auth='public', csrf=False)
    def iot_box_device_change(self, token, change=None, **kwargs):
        """Endpoint for the IoT Box to report device connections/disconnections."""
        return request.env['iot.box'].sudo().iot_box_device_change(token, change)

    @http.route('/iot/box/device_data', type='json', auth='public', csrf=False)
    def iot_box_device_data(self, token, device_identifier, action, data, **kwargs):
        """Endpoint for the IoT Box to send live device data payloads."""
        return request.env['iot.box'].sudo().iot_box_device_data(token, device_identifier, action, data)
