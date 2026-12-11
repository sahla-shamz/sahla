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
"""Shared mixins for Shopify queue models."""
import logging
from odoo import models, fields, api, _

from .shopify_queue_utils import _state_selection, _queue_state_selection

_logger = logging.getLogger(__name__)


_QUEUE_MODELS = [
    'shopify.product.queue',
    'shopify.customer.queue',
    'shopify.order.queue',
    'shopify.inventory.queue',
    'shopify.export.product.queue',
    'shopify.export.customer.queue',
    'shopify.export.inventory.queue',
]


class ShopifyQueueMixin(models.AbstractModel):
    """Mixin for Shopify queue headers."""

    _name = 'shopify.queue.mixin'
    _description = 'Shopify Queue Mixin'
    _order = 'create_date desc'

    _sequence_code = False
    _notification_title = 'Queue Processed'


    name = fields.Char(string='Reference', required=True, copy=False,
                       default=lambda self: _('New'), readonly=True)
    shopify_instance_id = fields.Many2one('shopify.configuration',
                                          string='Shopify Instance', required=True)
    state = fields.Selection(_queue_state_selection(), default='draft',
                             tracking=True, string='Status')
    total_count   = fields.Integer(compute='_compute_counts', store=True)
    pending_count = fields.Integer(compute='_compute_counts', store=True)
    done_count    = fields.Integer(compute='_compute_counts', store=True)
    failed_count  = fields.Integer(compute='_compute_counts', store=True)
    processed_date = fields.Datetime(string='Last Processed', readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        """Create new queue records with a sequential name."""
        for val in vals_list:
            if val.get('name', _('New')) == _('New'):
                val['name'] = (self.env['ir.sequence']
                             .next_by_code(self._sequence_code) or _('New'))
        return super().create(vals_list)

    @api.depends('queue_line_ids.state')
    def _compute_counts(self):
        """Compute the total, pending, done, and failed queue line counts."""
        for record in self:
            lines = record.queue_line_ids
            record.total_count   = len(lines)
            record.pending_count = len(lines.filtered(lambda line: line.state == 'draft'))
            record.done_count    = len(lines.filtered(lambda line: line.state == 'done'))
            record.failed_count  = len(lines.filtered(lambda line: line.state == 'failed'))

    def _get_batch_limit(self):
        """Return the batch limit for the queue."""
        raise NotImplementedError

    def action_process_queue(self):
        """Process the pending queue lines up to the batch limit."""
        self.write({'state': 'in_progress'})
        limit = self._get_batch_limit() or 100
        if limit <= 0:
            limit = 100
        pending = self.queue_line_ids.filtered(lambda line: line.state in ('draft', 'failed'))
        for line in pending[:limit]:
            line._process()
        return self._recompute_state()

    def _recompute_state(self):
        """Recompute the queue state based on line counts."""
        self._compute_counts()
        if self.pending_count == 0 and self.failed_count == 0:
            self.state = 'done'
        elif self.pending_count == 0 and self.failed_count > 0 and self.done_count == 0:
            self.state = 'failed'
        elif self.pending_count == 0 and self.failed_count > 0:
            self.state = 'incompleted'
        else:
            self.state = 'in_progress'
        self.processed_date = fields.Datetime.now()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': self._notification_title,
                'message': _('Done: %d  Failed: %d  Pending: %d') % (
                    self.done_count, self.failed_count, self.pending_count),
                'type': 'success' if not self.failed_count else 'warning',
                'sticky': False,
            },
        }

    def action_view_lines(self):
        """Return act_window action to view all queue lines."""
        self.ensure_one()
        line_model = self._fields['queue_line_ids'].comodel_name
        return {
            'name': _('Queue Lines'),
            'type': 'ir.actions.act_window',
            'res_model': line_model,
            'view_mode': 'tree,form',
            'domain': [('queue_id', '=', self.id)],
        }

    def action_view_pending_lines(self):
        """Return act_window action to view pending queue lines."""
        self.ensure_one()
        line_model = self._fields['queue_line_ids'].comodel_name
        return {
            'name': _('Pending Lines'),
            'type': 'ir.actions.act_window',
            'res_model': line_model,
            'view_mode': 'tree,form',
            'domain': [('queue_id', '=', self.id), ('state', '=', 'draft')],
        }

    def action_view_done_lines(self):
        """Return act_window action to view done queue lines."""
        self.ensure_one()
        line_model = self._fields['queue_line_ids'].comodel_name
        return {
            'name': _('Done Lines'),
            'type': 'ir.actions.act_window',
            'res_model': line_model,
            'view_mode': 'tree,form',
            'domain': [('queue_id', '=', self.id), ('state', '=', 'done')],
        }

    def action_view_failed_lines(self):
        """Return act_window action to view failed queue lines."""
        self.ensure_one()
        line_model = self._fields['queue_line_ids'].comodel_name
        return {
            'name': _('Failed Lines'),
            'type': 'ir.actions.act_window',
            'res_model': line_model,
            'view_mode': 'tree,form',
            'domain': [('queue_id', '=', self.id), ('state', '=', 'failed')],
        }

    @api.model
    def process_pending_queues(self):
        """Cron job to process all pending import and export queues."""

        for model_name in _QUEUE_MODELS:
            for queue in self.env[model_name].search(
                    [('state', 'in', ('draft', 'in_progress', 'incompleted'))]):
                retryable = queue.queue_line_ids.filtered(
                    lambda line: line.state == 'draft'
                                 or (
                                    line.state == 'failed' and line.retry_count < line.MAX_RETRIES)
                )
                if retryable:
                    queue.action_process_queue()
                    self.env.cr.commit()

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Queue Processed'),
                'message': _('Done: %d  Failed: %d  Pending: %d') % (
                    self.done_count, self.failed_count, self.pending_count),
                'type': 'success' if not self.failed_count else 'warning',
                'sticky': False,
            },
        }


class ShopifyQueueLineMixin(models.AbstractModel):
    """Mixin for Shopify queue lines."""

    _name = 'shopify.queue.line.mixin'
    _description = 'Shopify Queue Line Mixin'
    _order = 'create_date asc'

    MAX_RETRIES = 3


    shopify_instance_id = fields.Many2one('shopify.configuration',
                                          string='Shopify Instance', required=True)
    retry_count = fields.Integer(string='Retry Count', default=0, readonly=True)
    state = fields.Selection(_state_selection(), default='draft', string='Status')
    log_message = fields.Text(string='Log / Error', readonly=True)
    processed_date = fields.Datetime(string='Processed', readonly=True)