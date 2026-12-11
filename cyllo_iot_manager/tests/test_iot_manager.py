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
from unittest.mock import patch, MagicMock
from odoo.tests.common import TransactionCase

class TestIoTBoxConnection(TransactionCase):
    def setUp(self):
        super(TestIoTBoxConnection, self).setUp()
        self.IoTBox = self.env['iot.box']
        self.box = self.IoTBox.create({
            'name': 'Test IoT Box',
            'ip_address': '192.168.1.100',
            'port': 8069,
        })
        self.env['ir.config_parameter'].sudo().set_param('web.base.url', 'http://localhost:8069')

    @patch('odoo.addons.cyllo_iot_manager.models.iot_box.requests.post')
    @patch('odoo.addons.cyllo_iot_manager.models.iot_box.requests.request')
    def test_action_connect_success(self, mock_req, mock_post):
        # Mock the setup endpoint response
        mock_response = MagicMock()
        mock_response.json.return_value = {'status': 'ok'}
        mock_response.raise_for_status.return_value = None
        mock_post.return_value = mock_response

        # Mock the /hw_drivers/list_devices request inside action_refresh_devices
        mock_req_resp = MagicMock()
        mock_req_resp.json.return_value = {}
        mock_req_resp.raise_for_status.return_value = None
        mock_req.return_value = mock_req_resp
        self.box.action_connect()
        self.assertEqual(self.box.state, 'connected')
        self.assertTrue(self.box.token)

    @patch('odoo.addons.cyllo_iot_manager.models.iot_box.requests.request')
    def test_action_disconnect(self, mock_req):
        self.box.write({'state': 'connected', 'token': 'testtoken'})
        mock_req_resp = MagicMock()
        mock_req_resp.json.return_value = {'status': 'ok'}
        mock_req_resp.raise_for_status.return_value = None
        mock_req.return_value = mock_req_resp
        self.box.action_disconnect()
        self.assertEqual(self.box.state, 'disconnected')

class TestIoTDeviceManagement(TransactionCase):
    def setUp(self):
        super(TestIoTDeviceManagement, self).setUp()
        self.IoTBox = self.env['iot.box']
        self.box = self.IoTBox.create({
            'name': 'Test IoT Box',
            'ip_address': '192.168.1.100',
            'port': 8069,
        })

    def test_sync_devices(self):
        """Provide sample payload from IoT box"""
        payload = {
            "printer_1": {
                "identifier": "printer_1",
                "name": "Epson Printer",
                "type": "printer",
                "connected": True
            },
            "scale_1": {
                "identifier": "scale_1",
                "name": "Dibal Scale",
                "type": "scale",
                "connected": True
            }
        }
        self.box._sync_devices(payload)
        self.assertEqual(len(self.box.device_ids), 2)
        devices = self.box.device_ids
        printer = devices.filtered(lambda d: d.identifier == "printer_1")
        self.assertTrue(printer)
        self.assertEqual(printer.name, "Epson Printer")
        self.assertEqual(printer.device_type, "printer")
        self.assertEqual(printer.state, "connected")

        # Now disconnect printer in sync
        payload_2 = {
            "scale_1": {
                "identifier": "scale_1",
                "name": "Dibal Scale",
                "type": "scale",
                "connected": True
            },
            "printer_1": {
                "identifier": "printer_1",
                "name": "Epson Printer",
                "type": "printer",
                "connected": False
            }
        }
        self.box._sync_devices(payload_2)
        # Printer should be set to disconnected
        self.assertEqual(printer.state, "disconnected")

class TestIoTMfgIntegration(TransactionCase):
    def setUp(self):
        super(TestIoTMfgIntegration, self).setUp()
        # Set up a dummy work order if mrp is installed.
        if 'mrp.workcenter' not in self.env:
            self.skipTest("mrp module not installed")
        
        self.env = self.env(context=dict(self.env.context, tracking_disable=True))
        self.workcenter = self.env['mrp.workcenter'].create({
            'name': 'Test Workcenter',
        })
        self.product = self.env['product.product'].create({
            'name': 'Test Product',
            'type': 'product',
        })
        self.bom = self.env['mrp.bom'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'product_qty': 1,
            'type': 'normal',
        })
        self.env['mrp.bom.line'].create({
            'bom_id': self.bom.id,
            'product_id': self.product.id,
            'product_qty': 1,
        })
        self.routing_workcenter = self.env['mrp.routing.workcenter'].create({
            'name': 'Test Operation',
            'workcenter_id': self.workcenter.id,
            'bom_id': self.bom.id,
            'time_cycle': 10,
        })
        self.production = self.env['mrp.production'].create({
            'product_id': self.product.id,
            'bom_id': self.bom.id,
            'product_qty': 1,
            'product_uom_id': self.product.uom_id.id,
        })
        self.production.action_confirm()

    @patch('odoo.addons.cyllo_iot_manager.models.iot_mrp.requests.post')
    def test_mrp_auto_push(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)
        
        self.box = self.env['iot.box'].create({
            'name': 'Test Box',
            'ip_address': '192.168.1.10',
            'state': 'connected',
            'port': 8069,
        })
        self.env['ir.config_parameter'].sudo().set_param('iot.shopfloor_wc_id', str(self.workcenter.id))
        workorder = self.production.workorder_ids[0]
        workorder.button_start()
        self.assertTrue(mock_post.called)
