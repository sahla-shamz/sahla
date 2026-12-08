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
from odoo import models

# Context key carrying the page the user should land on once they finish the
# emailed flow. Set it on the recordset before triggering the mail, e.g.
#   users.with_context(**{CYLLO_SIGNUP_REDIRECT: '/apps'}).reset_password(login)
CYLLO_SIGNUP_REDIRECT = "cyllo_signup_redirect"


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _get_signup_url_for_action(self, url=None, **kwargs):
        """Carry a post-reset destination into the emailed signup/reset link.

        The reset flow leaves the browser and returns through an email, so the
        `return_to` held in the form is gone by the time the user clicks the
        link: `_action_reset_password` calls this helper with no `url`, so the
        generated link is only `/web/reset_password?db=...&token=...`.

        Core already supports the destination -- it becomes `query['redirect']`
        -- it simply has no way to reach here. Pass it through the context
        instead of changing signatures, so every caller that eventually renders
        `partner.signup_url` picks it up unchanged.

        Only fills a value when the caller supplied none, so explicit `url`
        arguments (invitations, "share" actions) keep winning.
        """
        if not url:
            url = self.env.context.get(CYLLO_SIGNUP_REDIRECT) or None
        return super()._get_signup_url_for_action(url=url, **kwargs)
