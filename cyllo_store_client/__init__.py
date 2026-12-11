# -*- coding: utf-8 -*-
from . import models
from . import wizard


def post_init_hook(*args):
    """Make the settings visible in System Parameters, without touching one
    that already exists (the keys are unique)."""
    from odoo import SUPERUSER_ID, api
    env = args[0] if len(args) == 1 else api.Environment(args[0], SUPERUSER_ID, {})
    params = env['ir.config_parameter'].sudo()
    for key, value in (('cyllo_store.installs_enabled', 'True'),
                       ('cyllo_store.install_mode', 'data_dir')):
        if not params.search([('key', '=', key)], limit=1):
            params.set_param(key, value)
