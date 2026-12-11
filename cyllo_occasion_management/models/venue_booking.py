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
from markupsafe import Markup

from odoo import api, fields, models, Command, _
from odoo.exceptions import UserError, ValidationError


class VenueBooking(models.Model):
    """Model for managing the Venue Booking"""
    _name = 'venue.booking'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Venue Booking'

    name = fields.Char(string="Name", help="Name of the venue type", compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', string='Company', required=True,
                                 default=lambda self: self.env.company)
    ref = fields.Char(string='Ref', readonly=True,
                      help="Name of the venue that created as sequencing")
    venue_id = fields.Many2one('venue', string='Venue',
                               help="Venue for the Event", required=True)
    venue_type_id = fields.Many2one('venue.type',
                                    string='Venue Type',
                                    related='venue_id.venue_type_id',
                                    readonly=True,
                                    help='Used to choose the type of the '
                                         'particular venue')
    image = fields.Binary(string="Image", attachment=True,
                          related='venue_type_id.image',
                          help="This field holds the image used as "
                               "image for the event, limited to 1080x720px.")
    partner_id = fields.Many2one('res.partner', string="Customer",
                                 required=True,
                                 help='Used to Choose the Booking Person')
    date = fields.Date(string="Date", default=fields.Date.today, required=True,
                       help='Date field for booking the Venue')
    currency_id = fields.Many2one('res.currency', readonly=True,
                                  string='Currency',
                                  default=lambda self:
                                  self.env.company.currency_id,
                                  help='Currency field for booking Venue')
    start_date = fields.Datetime(string="Start Date",
                                 default=lambda self: fields.datetime.now(),
                                 required=True,
                                 help='Venue Booking Start Date')
    end_date = fields.Datetime(string="End Date", required=True,
                               help='Venue Booking End Date')
    state = fields.Selection([('draft', 'Draft'),
                              ('confirm', 'Confirmed'),
                              ('invoice', 'Invoiced'),
                              ('close', 'Close'), ('cancel', 'Canceled')],
                             string="State", default="draft",
                             help="State of venue booking")
    booking_type = fields.Selection([('day', 'Day'),
                                     ('hour', 'Hours')], string='Booking Type',
                                    default='day',
                                    help='The selection field for Booking Type')
    venue_booking_line_ids = fields.One2many('venue.booking.line',
                                             'venue_booking_id',
                                             string="Venues",
                                             help='Booking Line for the '
                                                  'given venue')
    note = fields.Text(string='Terms and Conditions',
                       help='The note field for Venue Booking')
    pending_invoice = fields.Boolean(string="Invoice Pending",
                                     compute='_compute_pending_invoice',
                                     help='Find out is there any pending '
                                          'invoice')
    total = fields.Monetary(string="Total Amount", store=True,
                            compute='_compute_total_amount',
                            help='Total amount for the Venue Booking',
                            currency_field='currency_id')
    booking_charge_per_day = fields.Monetary(string="Booking Charge Per Day",
                                             related='venue_id.venue_charge_day',
                                             help='Field for adding Booking Charge Per Day',
                                             currency_field='currency_id',
                                             )
    booking_charge_per_hour = fields.Monetary(string="Booking Charge Per Hour",
                                           related='venue_id.venue_charge_hour',
                                           help='Field for adding Booking Charge Per hour',
                                           currency_field='currency_id')
    days_difference = fields.Integer(string='Days Difference',
                                     compute='_compute_days_difference',
                                     help='Number of Days to Booking the venue')
    hours_difference= fields.Integer(string="Hourly Difference",
                                     compute='_compute_hours_difference',
                                     help='Number of Hours to Booking the venue'
                                     )
    invoice_count = fields.Integer(string="Invoice Count",
                                   compute='_compute_invoice_count',
                                   help='Total invoice count')
    is_additional_charge = fields.Boolean(string="Add Extra Charge?",
                                          help='Add additional charge '
                                               'for the booking')
    is_extra_check = fields.Boolean(string="Checks Additional Charges",
                                    help='Checks additional charge '
                                         'is enabled on settings',
                                    default=lambda self: self.env[
                                        'ir.config_parameter'].sudo().get_param(
                                        'cyllo_occasion_management.is_extra'))
    event_id = fields.Many2one('event.event', string="Event", readonly=True,
                               help="Event associated with this venue booking")
    need_catering = fields.Boolean(string="Need Catering",
                                   help="Check if catering is needed for this venue booking")
    guest_count = fields.Integer(string="Number of Guests", default=1)
    catering_count = fields.Integer(string="Catering Count", compute='_compute_catering_count')
    has_cancelled_invoice = fields.Boolean(compute='_compute_has_cancelled_invoice')
    user_id= fields.Many2one("res.users", string="Responsible User", domain="[('share', '=', False)]",
                             default = lambda self:self.env.user.id)

    @api.depends('start_date', 'partner_id')
    def _compute_name(self):
        for rec in self:
            if rec.partner_id and rec.date:
                rec.name = '%s - %s' % (rec.partner_id.name, rec.date)
            else:
                rec.name= False

    @api.depends('venue_booking_line_ids', 'venue_booking_line_ids.state')
    def _compute_pending_invoice(self):
        """Compute function for finding the pending Invoices"""
        for pending in self:
            pending.pending_invoice = any(
                not line.is_invoiced and line.state == "done" for line in
                pending.venue_booking_line_ids)


    @api.depends('venue_booking_line_ids.sub_total', 'booking_charge_per_hour',
                 'booking_charge_per_day', 'start_date', 'end_date', 'booking_type')
    def _compute_total_amount(self):
        """Calculate the grand total including venue charges and amenities"""
        """Compute total amount of bookings with the Charge of the Particular venue"""
        total = sum(item.sub_total for item in self.venue_booking_line_ids.filtered(lambda line: not line.is_included))
        for rec in self:
            if rec.booking_type == 'day':
                total += (rec.booking_charge_per_day * rec.days_difference)
                if rec.venue_id.additional_charge_day != 0.0:
                    total += rec.venue_id.additional_charge_day
            elif rec.booking_type == 'hour':
                total += (rec.booking_charge_per_hour * rec.hours_difference)
                if rec.venue_id.additional_charge_hour != 0.0:
                    total += rec.venue_id.additional_charge_hour
            rec.total = total

    @api.depends('start_date', 'end_date', 'booking_type')
    def _compute_days_difference(self):
        """Compute the difference between start and end dates for Calculating the days"""
        for record in self:
            if record.start_date and record.end_date and record.booking_type == 'day':
                delta = record.end_date - record.start_date
                record.days_difference = delta.days + 1
            else:
                record.days_difference = 0

    @api.depends('start_date', 'end_date', 'booking_type')
    def _compute_hours_difference(self):
        """Compute the difference between start and end datetimes in hours,
        rounded to the nearest whole hour."""
        for record in self:
            if record.start_date and record.end_date and record.booking_type == 'hour':
                delta = record.end_date - record.start_date
                record.hours_difference = round(
                    delta.total_seconds() / 3600
                )
            else:
                record.hours_difference = 0

    def _compute_invoice_count(self):
        """Function to count invoice"""
        for record in self:
            record.invoice_count = self.env['account.move']. \
                search_count([('invoice_origin', '=', self.ref)])


    @api.depends('ref')
    def _compute_has_cancelled_invoice(self):
        """Check if there are any cancelled invoices for this booking."""
        for record in self:
            record.has_cancelled_invoice = self.env['account.move'].search_count(
                [('invoice_origin', '=', record.ref), ('state', '=', 'cancel')]) > 0

    def _compute_catering_count(self):
        """Compute total catering bookings linked to the venue booking."""
        for record in self:
            record.catering_count = self.env['catering.booking'].search_count(
                [('venue_booking_id', '=', record.id)])


    @api.constrains('start_date', 'end_date', 'venue_id')
    def check_date_overlap(self):
        """Check the date overlap between the start and end dates"""
        for booking in self:
            overlapping_bookings = self.env['venue.booking'].search([
                ('venue_id', '=', booking.venue_id.id),
                ('start_date', '<', booking.end_date),
                ('end_date', '>', booking.start_date),
                ('state', 'in', ['confirm', 'invoice']),
                ('id', '!=', booking.id),
            ])
            if overlapping_bookings:
                raise ValidationError(
                    "Booking dates overlap with existing bookings.")

    @api.onchange('start_date', 'end_date')
    def _onchange_booking_dates(self):
        """Checking dates while Booking the Venues based on the changes
        of the Dates"""
        if self.venue_id:
            booking = self.env['venue.booking'].search(
                [('start_date', '<', self.end_date),
                 ('end_date', '>', self.start_date),
                 ('venue_id', '=', self.venue_id.id),
                 ('state', 'in', ['confirm', 'invoice'])
                 ])
            if booking:
                raise ValidationError(
                    "Venue is not available for the selected time range.")

    @api.onchange('venue_id')
    def _onchange_venue_id(self):
        """Load included amenities safely without affecting extra amenities"""
        if self.venue_id:
            self.venue_booking_line_ids = [fields.Command.clear()]
            self.venue_booking_line_ids = [
                    Command.create({
                    'amenity_id': line.amenities_id.id,
                    'quantity': line.quantity,
                    'is_included': True,
                    'venue_booking_id' : self.id
                })
                for line in self.venue_id.venue_line_ids
            ]


    @api.model
    def create(self, values):
        """Create method for sequencing and checking dates while Booking the Venues"""
        if values['end_date'] < values['start_date']:
            raise UserError(_('Start date must be less than End date'))
        if self.env.user.share:
            values['user_id'] = False
        elif not values.get('user_id'):
            values['user_id'] = self.env.user.id
        values['ref'] = self.env['ir.sequence'].sudo().next_by_code(
            'venue.booking.sequence'
        )
        return super().create(values)

    def action_booking_confirm(self):
        """Button action to confirm"""
        for booking in self:
            bookings = self.env['venue.booking'].search([
                ('venue_id', '=', booking.venue_id.id),
                ('start_date', '<', booking.end_date),
                ('end_date', '>', booking.start_date),
                ('state', 'in', ['confirm', 'invoice']),
                ('id', '!=', booking.id),
            ])
            if bookings:
                raise ValidationError(
                    "Booking dates overlap with existing bookings.")
            draft_bookings = self.env['venue.booking'].search([
                ('venue_id', '=', booking.venue_id.id),
                ('start_date', '<', booking.end_date),
                ('end_date', '>', booking.start_date),
                ('state', '=', 'draft'),
                ('id', '!=', booking.id),
            ])
            if draft_bookings:
                for draft in draft_bookings:
                    draft.action_booking_cancel()
            self.state = "confirm"
            if not self.event_id:
                self._create_event()


    def action_reset_to_draft(self):
        """Button action to reset"""
        self.state = "draft"

    def action_send_confirmation_mail(self):
        """Open a window to compose a confirmation email."""
        self.ensure_one()
        template_id = self.env.ref(
            'cyllo_occasion_management.mail_template_notify_venue_booking').id
        compose_form_id = self.env.ref('mail.email_compose_message_wizard_form').id
        ctx = dict(
            default_model='venue.booking',
            default_res_ids=self.ids,
            default_template_id=template_id,
            default_composition_mode='comment',
            mark_so_as_sent=True,
            force_email=True,
        )
        return {
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'res_model': 'mail.compose.message',
            'views': [(compose_form_id, 'form')],
            'view_id': compose_form_id,
            'target': 'new',
            'context': ctx,
        }

    def action_create_catering_booking(self):
        """Open form to create a catering booking linked to the venue booking."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Create Catering Booking'),
            'res_model': 'catering.booking',
            'view_mode': 'form',
            'context': {
                'default_partner_id': self.partner_id.id,
                'default_start_date': self.start_date,
                'default_end_date': self.end_date,
                'default_venue_booking_id': self.id,
                'default_guest_count': self.guest_count,
            },
            'target': 'new',
        }

    def action_view_catering_booking(self):
        """View all catering bookings linked to the current venue booking."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Catering Bookings'),
            'res_model': 'catering.booking',
            'view_mode': 'tree,form',
            'domain': [('venue_booking_id', '=', self.id)],
        }


    def action_booking_invoice_create(self):
        """Generate a draft customer invoice for this booking"""
        """Button action to create related invoice"""
        invoice_id = self.env['account.move'].search(
            [('invoice_origin', '=', self.ref), ('state', '=', 'draft')])
        amenity_lists = []

        def add_charge(name, price_unit, quantity=1):
            amenity_lists.append({
                'name': name,
                'price_unit': price_unit,
                'quantity': quantity,
            })

        if self.booking_type == 'day':
            total = self.booking_charge_per_day + self.venue_id.additional_charge_day
        elif self.booking_type == 'hour':
            total = self.booking_charge_per_hour + self.venue_id.additional_charge_hour
        else:
            total = 0
        add_charge('Booking Charges', total)
        for rec in self.venue_booking_line_ids.filtered(lambda line: not line.is_included):
            add_charge(rec.amenity_id.name, rec.amount, rec.quantity)

        all_catering = self.env['catering.booking'].search([('venue_booking_id', '=', self.id)])
        for catering in all_catering:
            add_charge(_('Catering charge with %s') % catering.platter_type_id.name,
                       catering.total_amount)
        if self.is_additional_charge:
            is_extra = self.env['ir.config_parameter'].sudo(). \
                get_param('cyllo_occasion_management.is_extra')
            if is_extra:
                amount = self.env['ir.config_parameter'].sudo(). \
                    get_param('cyllo_occasion_management.extra_amount')
                amenity_lists.append({
                    'name': 'Extra charges',
                    'price_unit': amount,
                    'quantity': '1',
                })
        invoice_vals = {
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_origin': self.ref,
            'invoice_line_ids': [(0, 0, line) for line in amenity_lists],
        }
        if not invoice_id:
            invoice = self.env['account.move'].create([invoice_vals])
            self.state = "invoice"
            return {
                'name': 'Invoice',
                'view_mode': 'form',
                'res_id': invoice.id,
                'res_model': 'account.move',
                'type': 'ir.actions.act_window',
                'target': 'current',
            }
        else:
            invoice_id.invoice_line_ids.unlink()
            invoice_id.write(
                {'invoice_line_ids': [(0, 0, line) for line in amenity_lists]})
            self.state = "invoice"
            return {
                'name': 'Invoice',
                'view_mode': 'form',
                'res_id': invoice_id.id,
                'res_model': 'account.move',
                'type': 'ir.actions.act_window',
                'target': 'current',
            }

    def action_view_invoice(self):
        """Smart button to view the Corresponding Invoices for the
        Venue Booking"""
        return {
            'type': 'ir.actions.act_window',
            'name': 'Invoice',
            'view_mode': 'tree,form',
            'res_model': 'account.move',
            'target': 'current',
            'domain': [('invoice_origin', '=', self.ref)],
            'context': {"create": False},
        }

    def action_view_event(self):
        """Smart button to view the Corresponding event for the
        Venue Booking"""
        return {
            'type': 'ir.actions.act_window',
            'name': 'Event',
            'view_mode': 'tree,form',
            'res_model': 'event.event',
            'target': 'current',
            'domain': [('id', '=', self.event_id.id)],
        }


    def action_booking_cancel(self):
        """Button action to move the cancel state and send email"""
        template = self.env.ref(
            'cyllo_occasion_management.mail_template_cancel_venue_booking').sudo()
        template.send_mail(self._origin.id, force_send=True,
                           email_values={
                               'email_to': self.partner_id.email})
        for rec in self:
            body = Markup(
                "<p>%(greeting)s<br/><br/>%(content)s<br/><br/>%(conclude)s<p>") % {
                       'greeting': _("Dear %s", rec.partner_id.name),
                       'content': _(
                           "Your booking for the venue %s has been cancelled. Please log in to "
                           "your portal for further details.",
                           rec.venue_id.name),
                       'conclude': _('Thank You'),
                   }
            rec._message_log(body=body)
        self.state = "cancel"

    def action_booking_close(self):
        """Button action to close the records"""
        if any(not line.is_invoiced for line in self.venue_booking_line_ids):
            raise ValidationError(_('You can close The Booking only when all '
                                    'Procedure is Done and Invoiced'))
        else:
            self.state = "close"

    def _create_event(self):
        """Create an event record based on the venue booking"""
        for record in self:
            event_vals = {
                'name': record.name or f"Event for {record.venue_id.name}",
                'date_begin': record.start_date,
                'date_end': record.end_date,
                'organizer_id': record.partner_id.id,
                'venue_id': record.venue_id.id,
                'need_venue': True,
                'venue_booking_id': record.id,
                'stage_id': self.env.ref('event.event_stage_new').id if self.env.ref(
                    'event.event_stage_new', raise_if_not_found=False) else False,
            }
            event = self.env['event.event'].create(event_vals)
            record.event_id = event.id

    @api.model
    def get_total_booking(self):
        """Function to get total booking, distance and invoice amount details"""
        company_id = self.env.company.id
        total_booking = self.env['venue.booking'].search_count([('company_id', '=', company_id)])
        booking_ids = self.env['venue.booking'].search(
            [('state', 'not in', ['draft', 'cancel', 'close']), ('company_id', '=', company_id)])
        invoice_ids = self.env['venue.booking']. \
            search([('state', '=', 'invoice'), ('company_id', '=', company_id)]).mapped('total')
        venue_ids = self.env['venue'].search_count([('company_id', '=', company_id)])
        return {'total_booking': total_booking,
                'total_invoice': sum(invoice_ids),
                'total_amount': sum(booking_ids.mapped('total')),
                'total_venue': venue_ids}

    @api.model
    def get_top_venue(self):
        """Function to return top venue and customer details query to js"""
        company_id = self.env.company.id
        self.env.cr.execute('''select fv.name,count(tb.name) from venue_booking as tb
                            inner join venue as fv on fv.id = tb.venue_id
                            where tb.company_id = %s
                            group by fv.name order by count(tb.name) desc limit 10''' % company_id)
        venue = self.env.cr.dictfetchall()
        self.env.cr.execute('''select pr.name,count(tb.name) from venue_booking as tb
                                   inner join res_partner as pr on pr.id = tb.partner_id
                                   where tb.company_id = %s
                                   group by pr.name order by count(tb.name) desc limit 10''' % company_id)
        customer = self.env.cr.dictfetchall()
        self.env.cr.execute('''select tb.ref, pr.name, tb.date from 
                                    venue_booking as tb
                                    inner join res_partner as pr on pr.id = tb.partner_id
                                    where tb.date >= '%s' and tb.state = 'invoice' and tb.company_id = %s
                                    order by tb.date''' % (fields.date.today(), company_id))
        upcoming = self.env.cr.dictfetchall()
        return {'venue': venue, 'customer': customer, 'upcoming': upcoming}

    @api.model
    def get_booking_analysis(self):
        """Function to return customer details to js for graph view"""
        company_id = self.env.company.id
        self.env.cr.execute('''select pr.name,sum(tb.total) from venue_booking as tb
                                    inner join res_partner as pr on pr.id = tb.partner_id
                                    where tb.company_id = %s
                                    group by pr.name order by sum(tb.total)''' % company_id)
        booking = self.env.cr.dictfetchall()
        count = []
        customer = []
        for record in booking:
            customer.append(record.get('name'))
            count.append(record.get('sum'))
        value = {'name': customer, 'count': count}
        return value

    @api.model
    def get_venue_analysis(self):
        """Function to return truck details to js for graph view"""
        company_id = self.env.company.id
        self.env.cr.execute('''select fv.name,sum(tb.total) from venue_booking as tb
                            inner join venue as fv on fv.id = tb.venue_id
                            where tb.company_id = %s
                            group by fv.name order by sum(tb.total)''' % company_id)
        booking = self.env.cr.dictfetchall()
        count = []
        customer = []
        for record in booking:
            customer.append(record.get('name'))
            count.append(record.get('sum'))
        return {'name': customer, 'count': count}

    @api.model
    def get_select_filter(self, option, start_date=None, end_date=None):
        """Function to filter data on the bases of the year and custom date range"""
        company_id = self.env.company.id
        def get_where(alias, col):
            if start_date and end_date:
                return f"{alias}.{col} between '{start_date}' and '{end_date}'"
            elif option == 'year':
                return f"date_trunc('year', {alias}.{col}) = date_trunc('year', current_date)"
            elif option == 'last_year':
                return f"date_trunc('year', {alias}.{col}) = date_trunc('year', current_date - interval '1 year')"
            elif option == 'month':
                return f"date_trunc('month', {alias}.{col}) = date_trunc('month', current_date)"
            elif option == 'last_month':
                return f"date_trunc('month', {alias}.{col}) = date_trunc('month', current_date - interval '1 month')"
            elif option == 'week':
                return f"date_trunc('week', {alias}.{col}) = date_trunc('week', current_date)"
            elif option == 'day':
                return f"{alias}.{col} = current_date"
            else:
                return '1=1'

        vb_where = get_where('venue_booking', 'date')
        tb_where = get_where('tb', 'date')
        venue_where = get_where('venue', 'create_date')
        self.env.cr.execute(f"select count(*) from venue_booking where company_id = {company_id} and {vb_where}")
        booking = self.env.cr.dictfetchall()
        self.env.cr.execute(f"select sum(total) from venue_booking where company_id = {company_id} and {vb_where}")
        amount = self.env.cr.dictfetchall()
        self.env.cr.execute(f"select sum(total) from venue_booking where state = 'invoice' and company_id = {company_id} and {vb_where}")
        invoice = self.env.cr.dictfetchall()
        self.env.cr.execute(f"select count(*) from venue where company_id = {company_id} and {venue_where}")
        venue_count = self.env.cr.dictfetchall()
        self.env.cr.execute(f'''SELECT fv.name, COUNT(tb.name) AS name_count
                FROM venue_booking AS tb
                INNER JOIN venue AS fv ON fv.id = tb.venue_id
                where tb.company_id = {company_id} and {tb_where}
                GROUP BY fv.name
                ORDER BY name_count DESC
                LIMIT 10''')
        venue = self.env.cr.dictfetchall()
        
        self.env.cr.execute(f'''SELECT pr.name, COUNT(tb.name) AS name_count
                FROM venue_booking AS tb
                INNER JOIN res_partner AS pr ON pr.id = tb.partner_id
                where tb.company_id = {company_id} and {tb_where}
                GROUP BY pr.name
                ORDER BY name_count DESC
                LIMIT 10''')
        customer = self.env.cr.dictfetchall()
        
        self.env.cr.execute(f'''SELECT pr.name, COUNT(pr.name) AS count, SUM(tb.total) AS total_sum
                FROM venue_booking AS tb
                INNER JOIN res_partner AS pr ON pr.id = tb.partner_id
                WHERE tb.company_id = {company_id} and {tb_where}
                GROUP BY pr.name
                ''')
        cust_invoice = self.env.cr.dictfetchall()
        cust_invoice_name = []
        cust_invoice_sum = []
        cust_invoice_count = []
        for record in cust_invoice:
            cust_invoice_name.append(record.get('name'))
            cust_invoice_count.append(record.get('count'))
            cust_invoice_sum.append(record.get('total_sum'))
        self.env.cr.execute(f'''SELECT fv.name, SUM(tb.total) AS total_sum
                FROM venue_booking AS tb
                INNER JOIN venue AS fv ON fv.id = tb.venue_id
                where tb.company_id = {company_id} and {tb_where}
                GROUP BY fv.name;
                ''')
        truck_invoice = self.env.cr.dictfetchall()
        truck_invoice_name = []
        truck_invoice_sum = []
        for record in truck_invoice:
            truck_invoice_name.append(record.get('name'))
            truck_invoice_sum.append(record.get('total_sum'))
        self.env.cr.execute(f'''SELECT state, count(*) as count 
                                FROM venue_booking 
                                WHERE company_id = {company_id} and {vb_where} 
                                GROUP BY state''')
        states_data = self.env.cr.dictfetchall()
        state_names = []
        state_counts = []
        for s in states_data:
            state_names.append(dict(self._fields['state'].selection).get(s['state'], s['state']))
            state_counts.append(s['count'])

        return {'booking': booking, 'amount': amount,
                'invoice': invoice, 'venue': venue, 'venue_count': venue_count,
                'customer': customer,
                'cust_invoice_name': cust_invoice_name,
                'cust_invoice_count': cust_invoice_count, 'cust_invoice_sum':
                    cust_invoice_sum, 'truck_invoice_name': truck_invoice_name,
                'truck_invoice_sum': truck_invoice_sum,
                'state_names': state_names,
                'state_counts': state_counts,
                }
