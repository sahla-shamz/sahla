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
import json
from odoo import fields, http, Command
from odoo.http import content_disposition, request
from odoo.http import serialize_exception as _serialize_exception
from odoo.tools import html_escape


class XLSXReportController(http.Controller):
    """Controller Class for xlsx report"""

    @http.route('/venue_xlsx_reports', type='http', auth='user', methods=['POST'])
    def get_report_xlsx(self, model, options, output_format, report_name):
        """Method for passing data to xlsx report"""
        uid = request.session.uid
        report_obj = request.env[model].with_user(uid)
        options = json.loads(options)
        try:
            if output_format == 'xlsx':
                response = request.make_response(
                    None,
                    headers=[('Content-Type', 'application/vnd.ms-excel'), (
                        'Content-Disposition',
                        content_disposition(report_name + '.xlsx'))])
                report_obj.get_xlsx_report(options, response)
            return response
        except Exception as err:
            exception = _serialize_exception(err)
            error = {
                'code': 200,
                'message': 'Odoo Server Error',
                'data': exception
            }
            return request.make_response(html_escape(json.dumps(error)))


class VenueBookingController(http.Controller):
    """Class to add Venue booking menu in website"""

    @http.route('/venues', type='http', auth='public', website=True)
    def venues_list(self, **post):
        """Function to render all venues to XML"""
        venues = request.env['venue'].sudo().search([])
        return request.render(
            'cyllo_occasion_management.venues_list_page',
            {'venues': venues})

    @http.route('/venues/<model("venue"):venue>', type='http', auth='public', website=True)
    def venue_detail(self, venue, **post):
        """Function to render a single venue detail page"""
        return request.render(
            'cyllo_occasion_management.venue_detail_page',
            {'venue': venue})

    @http.route('/venue/booking', type='http', auth='public', website=True)
    def venue_booking(self, venue_id=None, **post):
        """Function to render venue booking values to XML"""
        venue_ids = request.env['venue'].sudo().search([])
        state_ids = request.env['res.country.state'].sudo().search([])
        country_ids = request.env['res.country'].sudo().search([])
        selected_venue_id = None
        selected_venue = None
        if venue_id:
            try:
                selected_venue_id = int(venue_id)
                selected_venue = request.env['venue'].sudo().browse(selected_venue_id)
                if not selected_venue.exists():
                    selected_venue = None
            except ValueError:
                pass
        return http.request.render(
            'cyllo_occasion_management.venue_booking_page',
            {'venue_ids': venue_ids,
             'state_ids': state_ids,
             'country_ids': country_ids,
             'selected_venue_id': selected_venue_id,
             'selected_venue': selected_venue})

    @http.route('/booking/submit', type='http', auth='public', website=True, csrf=False)
    def booking_success_page(self, **post):
        """Function to create booking and return to success page"""
        partner_id = request.env.user.partner_id
        venue_id = request.env['venue'].browse(int(post.get('venue_type')))
        values = {
            'partner_id': partner_id.id,
            'venue_id': venue_id.id,
            'start_date': post.get('from_date').replace('T', ' ') + ':00',
            'end_date': post.get('to_date').replace('T', ' ') + ':00',
            'booking_type': post.get('booking_type'),
            'date': fields.Date.today(),
            'venue_booking_line_ids': [
                Command.create({
                    'amenity_id': line.amenities_id.id,
                    'quantity': line.quantity,
                    'is_included': True,
                }) for line in venue_id.venue_line_ids
            ]
        }
        booking_id = request.env['venue.booking'].sudo().create(values)
        return request.render(
            'cyllo_occasion_management.venue_booking_success_page',
            {'partner_id': partner_id,
             'booking_id': booking_id})
