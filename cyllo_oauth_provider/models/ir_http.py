# -*- coding: utf-8 -*-
import werkzeug.exceptions

from odoo import models
from odoo.http import request


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @classmethod
    def _auth_method_cyllo_download(cls):
        """auth='cyllo_download': like auth='user', for callers without a
        browser session. Needs `Authorization: Bearer <download token>`; the
        token's owner becomes the request user. Anything else is a 401."""
        header = request.httprequest.headers.get("Authorization", "")
        scheme, _sep, raw = header.partition(" ")
        user = None
        if scheme.lower() == "bearer" and raw.strip():
            user = request.env["cyllo.oauth.download.token"].sudo()._check(raw.strip())
        if not user:
            raise werkzeug.exceptions.Unauthorized("invalid_token")
        request.update_env(user=user.id)
