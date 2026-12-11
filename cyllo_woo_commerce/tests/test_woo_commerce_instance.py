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

from odoo.exceptions import UserError
from odoo.tests import common

MODULE = 'odoo.addons.cyllo_woo_commerce.models.woo_commerce_instance'
STORE_URL = 'https://shop.example.com'


def _fake_api(status_code=200, currency='USD'):
    """Return a WooCommerce API double answering a system status request."""
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = {'settings': {'currency': currency}}

    api = MagicMock()
    api.url = f'{STORE_URL}/index.php/wp-json/wc/v3/system_status?'
    api.get.return_value = response
    return api


class TestWooCommerceInstance(common.TransactionCase):
    """Tests for the WooCommerce instance connection checks."""

    VALUES = {
        'name': 'Cyllo Woo Store',
        'consumer_key': 'ck_test',
        'consumer_secret': 'cs_test',
        'store_url': STORE_URL,
        'api_key': 'api-key',
    }

    def _create_instance(self, api=None, **overrides):
        values = dict(self.VALUES, **overrides)
        api = api or _fake_api()
        with patch(f'{MODULE}.API', return_value=api), \
                patch(f'{MODULE}.requests.get', return_value=MagicMock()):
            return self.env['woo.commerce.instance'].create(values)

    # -------------------------------------------------------------------------
    # Creation / connection validation
    # -------------------------------------------------------------------------
    def test_successful_connection_marks_instance_connected(self):
        """A reachable store with a currency is stored as connected."""
        instance = self._create_instance(api=_fake_api(currency='EUR'))
        self.assertEqual(instance.state, 'connected')
        self.assertEqual(instance.currency, 'EUR')
        self.assertEqual(instance.company_id, self.env.company)

    def test_malformed_url_is_rejected(self):
        """A store URL that is not a URL at all is refused."""
        api = _fake_api()
        api.url = 'not-a-url'
        with self.assertRaises(UserError):
            self._create_instance(api=api)

    def test_unreachable_store_is_rejected(self):
        """A store answering with an error status is refused."""
        with self.assertRaises(UserError):
            self._create_instance(api=_fake_api(status_code=401))

    def test_connection_error_is_reported(self):
        """A network failure is reported as a user error, not a traceback."""
        import requests
        with patch(f'{MODULE}.API', return_value=_fake_api()), \
                patch(f'{MODULE}.requests.get',
                      side_effect=requests.ConnectionError):
            with self.assertRaises(UserError):
                self.env['woo.commerce.instance'].create(dict(self.VALUES))

    # -------------------------------------------------------------------------
    # Credential protection
    # -------------------------------------------------------------------------
    def test_credentials_cannot_be_changed(self):
        """Store URL and API credentials are frozen after creation."""
        instance = self._create_instance()
        for key, value in (('store_url', 'https://other.example.com'),
                           ('consumer_key', 'ck_other'),
                           ('consumer_secret', 'cs_other')):
            with self.assertRaises(UserError):
                instance.write({key: value})

    def test_other_fields_can_still_be_changed(self):
        """Non credential fields remain editable."""
        instance = self._create_instance()
        instance.write({'name': 'Renamed Store'})
        self.assertEqual(instance.name, 'Renamed Store')

    # -------------------------------------------------------------------------
    # Actions and dashboard data
    # -------------------------------------------------------------------------
    def test_get_instance_returns_form_action(self):
        """The instance action opens its own form view."""
        instance = self._create_instance()
        action = instance.get_instance()
        self.assertEqual(action['res_model'], 'woo.commerce.instance')
        self.assertEqual(action['res_id'], instance.id)
        self.assertEqual(action['view_mode'], 'form')

    def test_dashboard_graph_data(self):
        """The dashboard reports one entry per instance with zeroed counters."""
        instance = self._create_instance()
        data = self.env['woo.commerce.instance'].get_instance_graph()
        self.assertIn(instance.name, data['instance_name'])
        position = data['instance_name'].index(instance.name)
        self.assertEqual(data['product_len'][position], 0)
        self.assertEqual(data['customer_len'][position], 0)
        self.assertEqual(data['order_len'][position], 0)

    def test_get_api_uses_the_stored_credentials(self):
        """The API helper is built from the stored store URL and credentials."""
        instance = self._create_instance()
        with patch(f'{MODULE}.API') as api_class:
            instance.get_api()
        api_class.assert_called_once()
        kwargs = api_class.call_args.kwargs
        self.assertEqual(kwargs['consumer_key'], 'ck_test')
        self.assertEqual(kwargs['consumer_secret'], 'cs_test')
        self.assertEqual(kwargs['version'], 'wc/v3')
