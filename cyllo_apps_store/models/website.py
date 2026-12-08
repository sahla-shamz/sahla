# -*- coding: utf-8 -*-
import base64
from odoo import fields, models, tools


class Website(models.Model):
    """Extends the website model to set up icon and favicon for the Cyllo website."""
    _inherit = "website"

    def _default_cyllo_icon(self):
        """Set default favicon image for the Cyllo website."""
        with tools.file_open('/cyllo_apps_store/static/src/img/cyllo_logo.png', 'rb') as f:
            return base64.b64encode(f.read())

    cyllo_favicon = fields.Binary(default=_default_cyllo_icon, help="This field holds the image used to display a"
                                                                    "favicon on the cyllo website.")
