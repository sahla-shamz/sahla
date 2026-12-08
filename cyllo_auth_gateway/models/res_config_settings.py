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
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    cyllo_auth_nextjs_callback_url = fields.Char(
        string="Next.js Callback URL",
        config_parameter="cyllo_auth_gateway.nextjs_callback_url",
    )
    cyllo_auth_handoff_issuer = fields.Char(
        string="Handoff Issuer",
        config_parameter="cyllo_auth_gateway.handoff_issuer",
    )
    cyllo_auth_token_secret = fields.Char(
        string="Token Secret",
        config_parameter="cyllo_auth_gateway.token_secret",
    )
    cyllo_auth_token_lifetime_seconds = fields.Integer(
        string="Token Lifetime (seconds)",
        config_parameter="cyllo_auth_gateway.token_lifetime_seconds",
        default=90,
    )
    cyllo_auth_allowed_redirect_hosts = fields.Char(
        string="Allowed Redirect Hosts",
        config_parameter="cyllo_auth_gateway.allowed_redirect_hosts",
        default="cyllo.com,login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
    )
    cyllo_auth_odoo_hosts = fields.Char(
        string="Odoo Auth Hosts",
        config_parameter="cyllo_auth_gateway.odoo_hosts",
        default="login.cyllo.com,apps.cyllo.com,forum.cyllo.com",
    )
    cyllo_signup_otp_ttl_seconds = fields.Integer(
        string="Signup Code TTL (seconds)",
        config_parameter="cyllo_auth_gateway.signup_otp_ttl_seconds",
        default=600,
    )
    cyllo_signup_otp_max_attempts = fields.Integer(
        string="Signup Code Max Attempts",
        config_parameter="cyllo_auth_gateway.signup_otp_max_attempts",
        default=5,
    )
    cyllo_signup_otp_resend_cooldown = fields.Integer(
        string="Signup Code Resend Cooldown (seconds)",
        config_parameter="cyllo_auth_gateway.signup_otp_resend_cooldown",
        default=60,
    )
    cyllo_signup_otp_max_per_email_hour = fields.Integer(
        string="Signup Codes per Email / hour",
        config_parameter="cyllo_auth_gateway.signup_otp_max_per_email_hour",
        default=3,
    )
    cyllo_signup_otp_max_per_ip_hour = fields.Integer(
        string="Signup Codes per IP / hour",
        config_parameter="cyllo_auth_gateway.signup_otp_max_per_ip_hour",
        default=10,
    )
