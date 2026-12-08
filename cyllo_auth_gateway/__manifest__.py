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
{
    "name": "Cyllo Auth Gateway",
    "summary": "Custom Odoo-first authentication gateway for Cyllo websites",
    "description": """
Builds the phase-1 Cyllo authentication gateway:
- branded login/signup/reset pages on Odoo
- signed Odoo-to-Next.js session handoff
- optional Odoo subdomain handoff fallback
- central auth settings and replay protection
    """,
    "version": "1.0",
    "author": "Cyllo",
    "company": "Cyllo",
    "maintainer": "Cyllo",
    "website": "https://www.cyllo.com",
    "category": "Website",
    "depends": [
        "base_setup",
        "auth_signup",
        "portal",
        "website",
        "cyllo_website",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_cron_data.xml",
        "views/res_config_settings_views.xml",
        "views/auth_templates.xml",
        "views/signup_otp_templates.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "/cyllo_auth_gateway/static/src/scss/cyllo_auth_gateway.scss",
        ],
    },
    "license": "LGPL-3",
    "installable": True,
    "application": False,
    "auto_install": False,
}
