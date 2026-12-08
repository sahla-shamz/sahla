# -*- coding: utf-8 -*-
{
    "name": "Cyllo OAuth Provider",
    "summary": "Provider side of 'Log in with Cyllo.com' for Odoo's auth_oauth (any customer domain)",
    "description": """
Provider side of the auth_oauth implicit flow (Odoo 17):
- /oauth2/auth       authorize endpoint. Known (trusted) addresses are passed straight through,
                     unknown addresses get a confirmation screen first.
- /oauth2/tokeninfo  validation endpoint. The token is bound to the address it was issued for.
- No per-customer client ids: client_id is accepted as-is and only logged.
    """,
    "version": "17.0.2.0.0",
    "author": "Cyllo",
    "category": "Hidden/Tools",
    "depends": ["web"],
    "data": [
        "security/ir.model.access.csv",
        "views/oauth_views.xml",
        "views/download_token_views.xml",
        "data/trusted_uri_data.xml",
        "data/ir_cron_data.xml",
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": False,
}
