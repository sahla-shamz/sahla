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
from odoo.tests import common

IS_VOICE_CHAT = 'cyllo_voice_to_text_chatter.is_voice_chat'
API_KEY = 'cyllo_voice_to_text_chatter.open_ai_api_key'


class TestVoiceToTextChatterSettings(common.TransactionCase):
    """Tests for the voice-in-chatter configuration."""

    def test_fields_are_declared(self):
        """Both configuration fields are available on the settings model."""
        fields = self.env['res.config.settings']._fields
        self.assertIn('is_voice_chat', fields)
        self.assertIn('open_ai_api_key', fields)
        self.assertEqual(fields['is_voice_chat'].type, 'boolean')
        self.assertEqual(fields['open_ai_api_key'].type, 'char')

    def test_enabling_voice_chatter_persists(self):
        """Enabling the option stores the flag as a system parameter."""
        self.env['res.config.settings'].create({
            'is_voice_chat': True,
            'open_ai_api_key': 'sk-cyllo-test',
        }).execute()
        params = self.env['ir.config_parameter'].sudo()
        self.assertEqual(params.get_param(IS_VOICE_CHAT), 'True')
        self.assertEqual(params.get_param(API_KEY), 'sk-cyllo-test')

    def test_disabling_voice_chatter_persists(self):
        """Disabling the option clears the stored flag."""
        self.env['res.config.settings'].create({'is_voice_chat': True}).execute()
        self.env['res.config.settings'].create({'is_voice_chat': False}).execute()
        params = self.env['ir.config_parameter'].sudo()
        self.assertFalse(params.get_param(IS_VOICE_CHAT))

    def test_values_are_reloaded(self):
        """Stored parameters are read back into a fresh settings record."""
        self.env['res.config.settings'].create({
            'is_voice_chat': True,
            'open_ai_api_key': 'sk-reload',
        }).execute()
        settings = self.env['res.config.settings'].create({})
        self.assertTrue(settings.is_voice_chat)
        self.assertEqual(settings.open_ai_api_key, 'sk-reload')
