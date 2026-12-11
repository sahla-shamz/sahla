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
import logging
from odoo import api, fields, models
_logger = logging.getLogger(__name__)


class JobCron(models.Model):
    """ Class for recording jobs to be done to sync woo commerce and odoo.
        Methods:
            _do_job(self):cron function to perform job created in specific
            interval.
    """
    _name = 'job.cron'
    _description = 'Cron Job '
    _rec_name = "model_id"

    model_id = fields.Many2one('ir.model', string='Model',
                               help="Model where the function written")
    instance_id = fields.Many2one('woo.commerce.instance',
                                  help="Instance Id on which have to "
                                       "sync the record", string='Instance',)
    function = fields.Char(string="Function", help="Function to be performed")
    data = fields.Json(string="Data", help="Data, arguments for the function")
    wizard = fields.Integer(string="Wizard Id", help="Current Wizards Id")
    state = fields.Selection([('pending', 'Pending'), ('done', 'Done'),
                              ('failed', 'Failed')], help="Status of record",
                             string='State', default='pending', readonly=True)

    @api.model
    def _do_job(self):
        """Method to do cron jobs for exporting and importing data."""
        job_functions = (
            'product_create', 'product_data_post', 'customer_data_post',
            'customer_data_woo_update', 'customer_create',
            'product_data_woo_update', 'order_data_woo_update',
            'create_order', 'order_data_post', 'write_customer',
            'write_product_data', 'write_order_data')
        exchange_rates = {}
        jobs = self.env['job.cron'].sudo().search(
            [('state', '=', 'pending')], order='id asc')
        for rec in jobs:
            if rec.function not in job_functions:
                continue
            try:
                with self.env.cr.savepoint():
                    operation = rec._get_operation()
                    operation.prepare_job_environment(
                        rec.instance_id or operation._get_instance(),
                        exchange_rates)
                    getattr(operation, rec.function)(rec.data, rec.instance_id)
                rec.state = "done"
            except Exception as error:
                _logger.exception('Some error has been occurred in the '
                                  'processing of function:%s', rec.function)
                rec.state = "failed"
                self.env['woo.logs'].sudo().create({
                    'status': 'failed',
                    'description': "Job %s (%s) failed. Error: %s" % (
                        rec.id, rec.function, error),
                    'trigger': 'queue',
                })

    def _get_operation(self):
        """Return the operation wizard that belongs to the instance of the
            job. A new one is created when the old wizards were already
            cleaned up by the transient model vacuum.
            :return: Record set of woo.operation."""
        self.ensure_one()
        operation_model = self.env[self.model_id.model].sudo()
        instance = self.instance_id
        if not instance:
            return operation_model.search([], order='id desc', limit=1)
        operation = operation_model.search(
            [('store_url', '=', instance.store_url)], order='id desc',
            limit=1)
        if not operation:
            operation = operation_model.create({
                'name': instance.name,
                'consumer_key': instance.consumer_key,
                'consumer_secret': instance.consumer_secret,
                'store_url': instance.store_url,
                'api_key': instance.api_key,
                'currency': instance.currency,
            })
        return operation
