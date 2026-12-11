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
import base64
import io
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase
from PIL import Image


class TestVisitingCardDigitization(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.lead = cls.env['crm.lead'].create({
            'name': 'Test Lead',
        })
        cls.attachment = cls.env['ir.attachment'].create({
            'name': 'test_card.jpg',
            'datas': 'c29tZSBkYXRh',
            'type': 'binary',
        })

    def test_crm_lead_action_upload_visiting_card(self):
        """Test action to open upload wizard"""
        action = self.lead.action_upload_visiting_card()
        self.assertEqual(action.get('res_model'), 'visiting.card.upload.wizard')
        self.assertEqual(action.get('view_mode'), 'form')
        self.assertEqual(action.get('target'), 'new')

    def test_res_partner_automatic_lead_creation(self):
        """Test partner creation from visiting card automatically creates lead"""
        partner = self.env['res.partner'].create({
            'name': 'Card Partner',
            'is_from_visiting_card': True,
        })
        lead = self.env['crm.lead'].search([('partner_id', '=', partner.id)])
        self.assertTrue(lead)
        self.assertEqual(lead.name, "Card Partner's Opportunity")

    @patch('odoo.addons.cyllo_visiting_card_digitization.models.cyllo_visiting_card.pytesseract.image_to_string')
    def test_visiting_card_manual_ocr(self, mock_image_to_string):
        """Test manual OCR processing"""
        mock_image_to_string.return_value = "John Doe\nCEO\nAcme Corp\njohn@acme.com\n+1234567890\nwww.acme.com\n123 Street"
        
        # Create a real valid tiny image to bypass PIL MagicMock issues
        img = Image.new('RGB', (10, 10), color='white')
        img_byte_arr = io.BytesIO()
        img.save(img_byte_arr, format='JPEG')
        valid_b64_image = base64.b64encode(img_byte_arr.getvalue()).decode('utf-8')
        
        card = self.env['cyllo.visiting.card'].create({
            'visiting_card_file': valid_b64_image,
            'visiting_card_filename': 'test.jpg',
            'type_of_digitization': 'manually'
        })
        
        self.assertEqual(card.state, 'done')
        self.assertTrue(card.extracted_text)
        extracted_data = eval(card.extracted_text)
        self.assertEqual(extracted_data['name'], 'John Doe')
        self.assertEqual(extracted_data['designation'], 'CEO')
        self.assertEqual(extracted_data['company'], 'Acme Corp')
        self.assertEqual(extracted_data['email'], 'john@acme.com')

    @patch('odoo.addons.cyllo_visiting_card_digitization.models.cyllo_visiting_card.CylloVisitingCard._process_with_ai')
    def test_visiting_card_ai_extraction(self, mock_process):
        """Test AI processing"""
        mock_process.return_value = {'name': 'AI User', 'email': 'ai@test.com'}
        card = self.env['cyllo.visiting.card'].create({
            'visiting_card_file': 'c29tZSBkYXRh',
            'visiting_card_filename': 'test.jpg',
            'type_of_digitization': 'use_ai'
        })
            
        self.assertEqual(card.state, 'done')
        extracted_data = eval(card.extracted_text)
        self.assertEqual(extracted_data['name'], 'AI User')

    def test_wizard_action_upload_no_attachment(self):
        """Test wizard raises error when no attachments provided"""
        wizard = self.env['visiting.card.upload.wizard'].create({
            'type_of_digitization': 'manually'
        })
        with self.assertRaises(UserError):
            wizard.action_upload()

    @patch('odoo.addons.cyllo_visiting_card_digitization.models.cyllo_visiting_card.CylloVisitingCard._perform_image_ocr')
    def test_wizard_action_upload_success(self, mock_ocr):
        """Test wizard processing successfully creates partners"""
        mock_ocr.return_value = {
            'name': 'Wizard User', 
            'phones': ['1234'], 
            'email': 'wiz@test.com'
        }
        wizard = self.env['visiting.card.upload.wizard'].create({
            'attachment_ids': [(4, self.attachment.id)],
            'type_of_digitization': 'manually'
        })
        action = wizard.action_upload()
        self.assertEqual(action.get('res_model'), 'res.partner')
        self.assertEqual(action.get('view_mode'), 'form')
        partner = self.env['res.partner'].browse(action.get('res_id'))
        self.assertEqual(partner.name, 'Wizard User')
