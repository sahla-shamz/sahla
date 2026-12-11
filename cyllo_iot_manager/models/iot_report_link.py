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
"""
iot.report.link — links an IoT printer to an ir.actions.report.

When a user prints a linked report from any Cyllo view, iot_report_hook.py
intercepts it, renders the PDF server-side, and sends it to the Pi instead
of returning a browser download.
"""
from odoo import models, fields, _


class IotReportLink(models.Model):
    _name        = "iot.report.link"
    _description = "IoT Printer – Report Link"
    _order       = "report_id"

    device_id = fields.Many2one(
        "iot.device",
        string="Printer",
        required=True,
        ondelete="cascade",
        domain=[("device_type", "=", "printer")],
    )
    report_id = fields.Many2one(
        "ir.actions.report",
        string="Report",
        required=True,
        ondelete="cascade",
        help="When this report is printed from any Cyllo view, it will be "
             "routed to the linked IoT printer automatically.",
    )
    # Convenience
    report_name  = fields.Char(related="report_id.name",  string="Report Name",  readonly=True)
    report_model = fields.Char(related="report_id.model", string="Document Type", readonly=True)
    copies       = fields.Integer("Copies", default=1)

    _sql_constraints = [
        ("unique_device_report",
         "UNIQUE(device_id, report_id)",
         "This report is already linked to this printer."),
    ]
