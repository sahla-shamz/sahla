# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class CylloStoreToken(models.Model):
    """The Cyllo download token of one user, handed over by the Cyllo login
    (see res_users.py). It is sent as a bearer token when downloading apps.
    It is short lived and can only download apps."""
    _name = 'cyllo.store.token'
    _description = 'Cyllo Store Download Token'

    user_id = fields.Many2one('res.users', required=True, index=True,
                              ondelete='cascade')
    token = fields.Char(groups='base.group_system')
    expires_at = fields.Datetime(required=True)

    _sql_constraints = [
        ('user_unique', 'unique(user_id)', 'One token per user.'),
    ]

    @api.model
    def _store(self, user, raw, ttl=None):
        try:
            ttl = max(60, int(ttl or 3600))
        except (TypeError, ValueError):
            ttl = 3600
        vals = {'token': raw,
                'expires_at': fields.Datetime.now() + timedelta(seconds=ttl)}
        rec = self.sudo().search([('user_id', '=', user.id)], limit=1)
        if rec:
            rec.write(vals)
        else:
            self.sudo().create(dict(vals, user_id=user.id))

    @api.model
    def _valid_token(self, user):
        """The user's token, or False if there is none or it is about to expire."""
        rec = self.sudo().search([('user_id', '=', user.id)], limit=1)
        if not rec:
            return False
        if rec.expires_at <= fields.Datetime.now() + timedelta(seconds=30):
            rec.unlink()
            return False
        return rec.token
