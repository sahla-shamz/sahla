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
#############################################################################import logging
import requests
from odoo import models, api
import logging
logger = logging.getLogger(__name__)


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _notify_kitchen_display(self):
        """Notify connected IoT Boxes that kitchen orders have changed for this order's POS."""
        try:
            boxes = self.env["iot.box"].search([("state", "=", "connected")])
            if not boxes:
                return
            for order in self:
                if not order.config_id:
                    continue
                for box in boxes:
                    url = f"http://{box.ip_address}:{box.port}/display/push"
                    try:
                        requests.post(
                            url,
                            json={
                                "type": "kitchen_order_update",
                                "data": {"pos_config_id": order.config_id.id},
                            },
                            headers={"X-IoT-Token": box.token or ""},
                            timeout=3,
                        )
                    except Exception as e:
                        logger.warning(f"Failed to push kitchen update to IoT box {box.name}: {e}")
        except Exception as e:
            logger.warning(f"Error notifying kitchen display: {e}")

    @api.model_create_multi
    def create(self, vals_list):
        """Create POS orders and notify kitchen displays for cooking-enabled orders."""
        orders = super().create(vals_list)
        cooking_orders = orders.filtered(lambda o: o.is_cooking)
        if cooking_orders:
            cooking_orders._notify_kitchen_display()
        return orders

    def write(self, vals):
        """Update POS orders and notify kitchen displays when kitchen-related fields change."""
        res = super().write(vals)
        fields_to_check = {"order_status", "kitchen_stage_id", "is_cooking"}
        if fields_to_check.intersection(vals.keys()):
            self._notify_kitchen_display()
        return res

    def action_pos_order_paid(self):
        """Mark orders as paid and refresh connected kitchen displays."""
        res = super().action_pos_order_paid()
        self._notify_kitchen_display()
        return res

    def set_kitchen_stage(self, stage_id):
        """Update the kitchen stage and notify connected kitchen displays."""
        res = super().set_kitchen_stage(stage_id)
        self._notify_kitchen_display()
        return res

    def remove_from_kitchen(self):
        """Remove the order from the kitchen queue and notify connected kitchen displays."""
        res = super().remove_from_kitchen()
        self._notify_kitchen_display()
        return res


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    def write(self, vals):
        """Update POS order lines and refresh kitchen displays when cooking status changes."""
        res = super().write(vals)
        if "order_status" in vals or "is_cooking" in vals:
            orders = self.mapped("order_id")
            if orders:
                orders._notify_kitchen_display()
        return res
