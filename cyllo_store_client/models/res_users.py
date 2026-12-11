# -*- coding: utf-8 -*-
from odoo import api, models
import logging
from urllib.parse import urlencode
from odoo.http import request

_logger = logging.getLogger(__name__)

class ResUsers(models.Model):
    _inherit = 'res.users'

    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        """Link an existing user and store the Cyllo download token after login."""
        cyllo = self.env.ref('auth_oauth.provider_openerp', raise_if_not_found=False,)
		if cyllo and provider == cyllo.id:
		    self._cyllo_link_existing_user(provider, validation)
		login = super()._auth_oauth_signin(provider, validation, params)
		raw = validation.get('download_token') if isinstance(validation, dict) else None
		if raw and login and cyllo and provider == cyllo.id:
		    user = self.sudo().search([('login', '=', login)], limit=1)
		    if user:
			self.env['cyllo.store.token']._store(
				user, raw, validation.get('download_expires_in')
			    )
		return login
        
        
        
        
    def _register_hook(self):
        super()._register_hook()
        cls = type(self)
        original = getattr(cls, "_auth_oauth_rpc", None)
        if original is None or getattr(original, "_cyllo_wrapped", False):
            return  # auth_oauth not installed, or already wrapped

        def _auth_oauth_rpc(rec, endpoint, access_token):
            provider = rec.env.ref("auth_oauth.provider_openerp", raise_if_not_found=False)
            if (provider and endpoint and "redirect_uri=" not in endpoint
                    and endpoint == provider.sudo().validation_endpoint):
                try:
                    redirect_uri = request.httprequest.url_root + "auth_oauth/signin"
                except (RuntimeError, AttributeError):
                    redirect_uri = None  # not inside a web request
                if redirect_uri:
                    sep = "&" if "?" in endpoint else "?"
                    endpoint = endpoint + sep + urlencode({"redirect_uri": redirect_uri})
            return original(rec, endpoint, access_token)

        _auth_oauth_rpc._cyllo_wrapped = True
        cls._auth_oauth_rpc = _auth_oauth_rpc
        _logger.info("cyllo_base: auth_oauth validation call wrapped")


    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        cyllo = self.env.ref("auth_oauth.provider_openerp", raise_if_not_found=False)
        if cyllo and provider == cyllo.id:
            self._cyllo_link_existing_user(provider, validation)
        return super()._auth_oauth_signin(provider, validation, params)

    @api.model
    def _cyllo_link_existing_user(self, provider, validation):
        oauth_uid = validation.get("user_id")
        email = (validation.get("email") or "").strip()
        if not oauth_uid or not email:
            return
        users = self.sudo()
        if users.search_count([("oauth_uid", "=", oauth_uid),
                               ("oauth_provider_id", "=", provider)]):
            return   # already linked: normal flow
        candidates = users.search([("login", "in", list({email, email.lower()}))])
        if len(candidates) != 1 or candidates.oauth_uid:
            return   # no match, ambiguous, or linked to another identity
        # if candidates.has_group("base.group_system"):
        #     _logger.warning(
        #         "OAuth: %s exists but is an administrator and is not linked to Cyllo; "
        #         "link it manually (OAuth Provider + OAuth User ID).", email)
        #     return
        candidates.write({"oauth_provider_id": provider, "oauth_uid": oauth_uid})
        _logger.info("OAuth: linked existing user %s to Cyllo id %s", email, oauth_uid)

