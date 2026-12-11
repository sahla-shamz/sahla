# -*- coding: utf-8 -*-
import os

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.tools import config, html_escape


class CylloStoreManualResult(models.TransientModel):
    """Shown after a manual download: the checked package and the steps."""
    _name = 'cyllo.store.manual.result'
    _description = 'Cyllo Store Manual Install'

    app_id = fields.Many2one('cyllo.store.app', required=True)
    attachment_id = fields.Many2one('ir.attachment', required=True)
    modules = fields.Char(help="Folders that are in the package and not yet on the server.")
    skipped = fields.Char(help="Folders already on the server: they will not be needed.")
    steps_html = fields.Html(compute='_compute_steps', sanitize=False)

    @api.depends('app_id', 'attachment_id', 'modules', 'skipped')
    def _compute_steps(self):
        for wiz in self:
            app = wiz.app_id
            if not app:
                wiz.steps_html = False
                continue
            name = html_escape(wiz.attachment_id.name or app.technical_name + '.zip')
            data_dir = html_escape(os.path.realpath(config.addons_data_dir))
            others = ''.join(
                '<li><code>%s</code></li>' % html_escape(path)
                for path, label in app._folder_choices())
            requirements = app._requirements_dict()
            needs = requirements['python'] + requirements['bin']
            parts = [
                '<ol>',
                '<li>%s</li>' % html_escape(_(
                    "Click Download package and save the file.")),
                '<li>%s<br/><code>unzip %s -d &lt;folder&gt;</code><br/>%s'
                '<ul><li><code>%s</code> (Odoo loads it at every start; it is '
                'read-only by default: run <code>chmod u+w</code> on it as the '
                'account that runs Odoo first)</li>%s</ul></li>' % (
                    html_escape(_("Unpack it into a folder that Odoo loads:")),
                    name, html_escape(_("For example:")), data_dir, others),
                '<li>%s</li>' % html_escape(_(
                    "If you used a folder that was not on the module path when "
                    "Odoo started, restart Odoo.")),
                '<li>%s</li>' % html_escape(_(
                    "In Odoo open Apps, click Update Apps List, search for "
                    "'%s' and activate it.", app.name)),
                '</ol>',
            ]
            if wiz.modules:
                parts.append('<p>%s <code>%s</code></p>' % (
                    html_escape(_("The package adds:")), html_escape(wiz.modules)))
            if wiz.skipped:
                parts.append('<p>%s <code>%s</code></p>' % (
                    html_escape(_("Already on this server, so not needed:")),
                    html_escape(wiz.skipped)))
            if needs:
                parts.append('<p>%s <code>%s</code></p>' % (
                    html_escape(_("It also needs these on the server:")),
                    html_escape(', '.join(needs))))
            wiz.steps_html = Markup(''.join(parts))

    def action_download(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'target': 'self',
                'url': '/web/content/%s?download=true' % self.attachment_id.id}
