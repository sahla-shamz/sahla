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
IoT Display integration for Manufacturing (mrp).

Adds "Push to Display" on mrp.production and mrp.workorder.
Also auto-pushes when work order state changes (start/pause/done).

Progress calculation:
  - MO overall: based on done work orders / total work orders
    (if no work orders: falls back to qty_producing / product_qty)
  - Work order: duration / duration_expected (time-based %)
    (if not started: 0%; if done: 100%)

Work order timing:
  - date_start (Cyllo field): when operator pressed Start on the WO
  - duration (Cyllo field): actual minutes elapsed so far (updated live by Cyllo)
  - duration_expected: planned minutes
  - We send date_start as ISO so the display can show a live elapsed timer
"""
import logging
import requests
from odoo import models, _
from odoo.exceptions import UserError

logger = logging.getLogger(__name__)


def _get_box(env):
    """Retrieve the connected IoT box from the environment."""
    box = env["iot.box"].search([("state", "=", "connected")], limit=1)
    if not box:
        raise UserError(_(
            "No connected IoT box found.\n"
            "Go to IoT → IoT Boxes and connect your box first."))
    return box


def _push_to_display(box, data):
    """Push data to the IoT box display and raise an error if it fails."""
    url = f"http://{box.ip_address}:{box.port}/display/push"
    try:
        response = requests.post(url, json={
            "type": "display_manufacturing",
            "data": data,
        }, headers={"X-IoT-Token": box.token or ""}, timeout=8)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        raise UserError(_("Could not reach IoT box: %s") % e)


def _push_silent(box, data):
    """Push without raising — used in automated triggers."""
    url = f"http://{box.ip_address}:{box.port}/display/push"
    try:
        requests.post(url, json={
            "type": "display_manufacturing",
            "data": data,
        }, headers={"X-IoT-Token": box.token or ""}, timeout=5)
    except Exception as e:
        logger.warning(f"IoT display auto-push failed: {e}")


def _safe(obj, *attrs, default="—"):
    """Safely read a chain of attributes."""
    try:
        val = obj
        for attribute_name in attrs:
            val = getattr(val, attribute_name)
        if val is False or val is None:
            return default
        return val
    except Exception:
        return default


def _safe_employees(wo):
    """Get employee names from work order."""
    try:
        if hasattr(wo, 'employee_ids') and wo.employee_ids:
            return ", ".join(wo.employee_ids.mapped("name"))
    except Exception:
        pass
    try:
        if hasattr(wo, 'employee_id') and wo.employee_id:
            return wo.employee_id.name
    except Exception:
        pass
    return "Unassigned"


def _safe_date_iso(dt_field):
    """Convert an datetime field to ISO string with UTC timezone."""
    if not dt_field:
        return None
    try:
        if hasattr(dt_field, 'isoformat'):
            # datetimes are naive UTC — add Z suffix so JS parses correctly
            return dt_field.isoformat() + "Z"
        return str(dt_field)
    except Exception:
        return None


def _mo_progress(mo):
    """
    Calculate overall MO progress as a percentage.

    Priority:
    1. If work orders exist: done WOs / total WOs * 100
    2. If currently in progress WO exists: weight it partially
    3. Fallback: qty_producing / product_qty (only valid while operator is typing)
    """
    try:
        wos = mo.workorder_ids
        if wos:
            total = len(wos)
            done  = len(wos.filtered(lambda w: w.state == 'done'))
            in_progress = wos.filtered(lambda w: w.state == 'progress')
            # Give partial credit for in-progress work orders
            partial = 0.0
            for wo in in_progress:
                exp = float(wo.duration_expected or 60)
                act = float(wo.duration or 0)
                partial += min(act / exp, 0.99) if exp else 0.5
            pct = ((done + partial) / total) * 100
            return min(round(pct), 99 if (done < total) else 100)
    except Exception:
        pass
    # Fallback to qty
    try:
        qty      = float(mo.product_qty or 1)
        qty_done = float(mo.qty_producing or 0)
        # Also check move_finished_ids for actual done quantity
        try:
            done_qty = sum(
                m.quantity for m in mo.move_finished_ids
                if m.state == 'done' and m.product_id == mo.product_id
            )
            if done_qty:
                return min(round((done_qty / qty) * 100), 100)
        except Exception:
            pass
        return min(round((qty_done / qty) * 100), 100) if qty else 0
    except Exception:
        return 0


def _wo_progress(wo):
    """
    Work order progress based on actual vs expected duration.
    Returns 0-100 integer.
    """
    if wo.state == 'done':
        return 100
    if wo.state not in ('progress', 'ready'):
        return 0
    try:
        exp = float(wo.duration_expected or 0)
        act = float(wo.duration or 0)
        if exp <= 0:
            return 50 if wo.state == 'progress' else 0
        return min(round((act / exp) * 100), 99)  # cap at 99 until done
    except Exception:
        return 0


def _wo_display_data(wo, mo=None):
    """Build display data dict for a specific work order."""
    if mo is None:
        mo = wo.production_id

    qty      = float(_safe(mo, 'product_qty', default=1) or 1)
    progress = _mo_progress(mo)

    # Work order timing
    # date_start: set by Cyllo when operator clicks Start (state → progress)
    # duration: actual minutes elapsed (Cyllo updates this live while WO runs)
    # duration_expected: planned minutes from the operation
    date_start       = _safe_date_iso(getattr(wo, 'date_start', None))
    date_finished    = _safe_date_iso(getattr(wo, 'date_finished', None))
    duration         = float(getattr(wo, 'duration', None) or 0)         # actual minutes
    duration_exp     = float(getattr(wo, 'duration_expected', None) or 0) # planned minutes
    wo_progress      = _wo_progress(wo)

    components = []
    try:
        for move in mo.move_raw_ids:
            if move.state in ('cancel',):
                continue
            components.append({
                "name":      _safe(move, 'product_id', 'display_name'),
                "required":  round(float(move.product_uom_qty or 0), 3),
                "available": round(float(_safe(move, 'reserved_availability',
                                               default=_safe(move, 'product_id', 'qty_available', default=0))), 3),
                "uom":       _safe(move, 'product_uom', 'name', default=""),
                "done":      move.state == 'done',
            })
    except Exception as e:
        logger.warning(f"IoT display: error reading components: {e}")

    return {
        "product":           _safe(mo, 'product_id', 'display_name'),
        "ref":               mo.name or "—",
        "qty":               str(round(qty, 2)),
        "qty_done":          str(round(float(mo.qty_producing or 0), 2)),
        "progress":          progress,          # overall MO % (work order count based)
        "wo_progress":       wo_progress,       # this work order's % (time based)
        "state":             mo.state or "confirmed",
        "operation":         wo.name or "—",
        "wo_state":          wo.state or "pending",
        "workcenter":        _safe(wo, 'workcenter_id', 'name'),
        "workcenter_note":   _safe(wo, 'workcenter_id', 'note', default=""),
        "operator":          _safe_employees(wo),
        "started_at":        date_start,         # ISO UTC — JS makes live elapsed timer
        "finished_at":       date_finished,
        "duration_minutes":  round(duration, 1),          # actual elapsed minutes
        "duration_expected": round(duration_exp, 1),      # planned minutes
        "components":        components,
    }


# ── mrp.production extension ──────────────────────────────────────────────────

class MrpProductionIot(models.Model):
    _inherit = "mrp.production"

    def _iot_display_data(self):
        """Generate display data for the manufacturing order."""
        self.ensure_one()
        # Use the active/first work order for details, or show MO-level data
        active_wo = None
        try:
            active_wo = (
                self.workorder_ids.filtered(lambda w: w.state == 'progress')[:1]
                or self.workorder_ids.filtered(lambda w: w.state == 'ready')[:1]
                or self.workorder_ids[:1]
            ) or None
            if active_wo and not active_wo.id:
                active_wo = None
        except Exception:
            pass

        if active_wo:
            return _wo_display_data(active_wo, self)

        # No work orders — MO-level display
        qty      = float(self.product_qty or 1)
        progress = _mo_progress(self)

        components = []
        try:
            for move in self.move_raw_ids:
                if move.state in ('cancel',):
                    continue
                components.append({
                    "name":      _safe(move, 'product_id', 'display_name'),
                    "required":  round(float(move.product_uom_qty or 0), 3),
                    "available": round(float(_safe(move, 'product_id', 'qty_available', default=0)), 3),
                    "uom":       _safe(move, 'product_uom', 'name', default=""),
                    "done":      move.state == 'done',
                })
        except Exception as e:
            logger.warning(f"IoT display: error reading components: {e}")

        return {
            "product":           _safe(self, 'product_id', 'display_name'),
            "ref":               self.name or "—",
            "qty":               str(round(qty, 2)),
            "qty_done":          str(round(float(self.qty_producing or 0), 2)),
            "progress":          progress,
            "wo_progress":       progress,
            "state":             self.state or "confirmed",
            "operation":         "—",
            "wo_state":          self.state or "confirmed",
            "workcenter":        "—",
            "workcenter_note":   "",
            "operator":          "—",
            "started_at":        _safe_date_iso(getattr(self, 'date_start', None)),
            "finished_at":       None,
            "duration_minutes":  0,
            "duration_expected": 0,
            "components":        components,
        }

    def action_push_to_iot_display(self):
        """Manually push the manufacturing order details to the IoT display."""
        self.ensure_one()
        box  = _get_box(self.env)
        data = self._iot_display_data()
        _push_to_display(box, data)
        return {
            "type":   "ir.actions.client",
            "tag":    "display_notification",
            "params": {
                "title":   _("Sent to Display"),
                "message": _("%s pushed to IoT display") % self.name,
                "type":    "success",
            },
        }


# ── mrp.workorder extension ───────────────────────────────────────────────────

class MrpWorkorderIot(models.Model):
    _inherit = "mrp.workorder"

    def action_push_to_iot_display(self):
        """Manual push from work order form/list."""
        self.ensure_one()
        box  = _get_box(self.env)
        data = _wo_display_data(self)
        _push_to_display(box, data)
        return {
            "type":   "ir.actions.client",
            "tag":    "display_notification",
            "params": {
                "title":   _("Sent to Display"),
                "message": _("Work order '%s' pushed to IoT display") % self.name,
                "type":    "success",
            },
        }

    def _auto_push_display(self):
        """Auto-push to display when WO state changes — silent, no error raised."""
        try:
            box = self.env["iot.box"].search([("state", "=", "connected")], limit=1)
            if not box:
                return
            data = _wo_display_data(self)
            _push_silent(box, data)
        except Exception as e:
            logger.warning(f"Auto-push display on WO change: {e}")

    # ── Hook into state changes ───────────────────────────────────────────────

    def button_start(self):
        """Operator clicks Start on work order."""
        res = super().button_start()
        for wo in self:
            if wo.state == 'progress':
                wo._auto_push_display()
        return res

    def button_pending(self):
        """Operator pauses work order."""
        res = super().button_pending()
        for wo in self:
            wo._auto_push_display()
        return res

    def button_finish(self):
        """Operator finishes work order."""
        res = super().button_finish()
        for wo in self:
            wo._auto_push_display()
        return res

    def do_finish(self):
        """Alternative finish method in some Cyllo versions."""
        res = super().do_finish() if hasattr(super(), 'do_finish') else None
        for wo in self:
            wo._auto_push_display()
        return res
