# -*- coding: utf-8 -*-
from odoo import _, api, models, SUPERUSER_ID


class IrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    @api.model
    def search_panel_select_range(self, field_name, **kwargs):
        res = super().search_panel_select_range(field_name, **kwargs)
        if field_name == 'module_type':
            values = res.get('values')
            if values is not None:
                entry = {'id': 'cyllo_store',
                         'display_name': _('Cyllo App Store')}
                # keep the same shape as the existing entries
                if values and '__count' in values[0]:
                    entry['__count'] = 0
                values.append(entry)
        return res
        
        
    
    def _button_immediate_function(self, function):
        res = super()._button_immediate_function(function)
        if self.env.context.get('install_mode'):
            return res
        with self.env.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            provider = env.ref('auth_oauth.provider_openerp', raise_if_not_found=False)
            if provider and provider.name == 'Odoo.com Accounts' :
                params = env['ir.config_parameter'].sudo()
                base = params.get_param(
                    'cyllo_base.oauth_base_url',
                    'https://accounts.cyllo.com').rstrip('/')
                provider.write({
                    'name': 'Cyllo.com Accounts',
                    'client_id': params.get_param('database.uuid'),
                    'auth_endpoint': base + '/oauth2/auth',
                    'validation_endpoint': base + '/oauth2/tokeninfo',
                    'scope': 'userinfo',
                    'body': 'Log in with Cyllo.com',
                    'css_class': 'o_cyllo_oauth_icon',
                })
            cr.commit()
        return res

