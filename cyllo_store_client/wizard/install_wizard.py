# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import html_escape

from ..models.cyllo_store_app import MODES, NOTICE_VERSION


class CylloStoreInstallWizard(models.TransientModel):
    """Shown on every Activate: choose where the app goes, read the server
    checks and the notice, accept. Accepting records the consent (with the app)
    and runs the install."""
    _name = 'cyllo.store.install.wizard'
    _description = 'Cyllo Store Install Wizard'

    app_id = fields.Many2one('cyllo.store.app', required=True)
    app_name = fields.Char(related='app_id.name')
    mode = fields.Selection(
        MODES, string="Install to", required=True,
        default=lambda self: self.env['cyllo.store.app']._default_mode())
    folder = fields.Selection(
        selection='_selection_folder', string="Folder",
        default=lambda self: self.env['cyllo.store.app']._default_folder(),
        help="Folders of the server's addons_path. The choice is saved and "
             "proposed again next time.")
    consent = fields.Boolean(string="I understand and accept this notice")
    checks_html = fields.Html(compute='_compute_checks', sanitize=False)
    has_blockers = fields.Boolean(compute='_compute_checks')
    notice_html = fields.Html(compute='_compute_notice', sanitize=False)

    @api.model
    def _selection_folder(self):
        return self.env['cyllo.store.app']._folder_choices()

    @api.depends('app_id', 'mode', 'folder')
    def _compute_checks(self):
        icons = {'ok': '&#10004;', 'warn': '&#9888;', 'fail': '&#10008;'}
        for wiz in self:
            checks = wiz.app_id._preflight(wiz.mode, wiz.folder) if wiz.app_id else []
            wiz.has_blockers = any(level == 'fail' for level, text in checks)
            wiz.checks_html = Markup('<ul class="list-unstyled">%s</ul>') % Markup(
                ''.join('<li>%s %s</li>' % (icons[level], html_escape(text))
                        for level, text in checks))

    def _notice_text(self):
        self.ensure_one()
        app = self.app_id
        if self.mode == 'manual':
            return _(
                "%(app)s will be downloaded from %(url)s and checked. Nothing is "
                "written to this server: you get the package and the steps to "
                "install it yourself. Its code runs only once you install it. "
                "Your acceptance and the app are recorded, and every download is "
                "logged. You can switch installs off by setting the system "
                "parameter cyllo_store.installs_enabled to False.",
                app=app.name, url=app._store_base_url())
        path = app._target_check(self.mode, self.folder)[0] or ''
        return _(
            "Installing %(app)s from the Cyllo App Store will download it from "
            "%(url)s, write its files to %(folder)s on this server, and run its "
            "Python code inside Odoo with full access to this database and "
            "server. Install only apps you trust. Your acceptance, the app and "
            "the folder are recorded, and every install is logged. You can "
            "switch installs off by setting the system parameter "
            "cyllo_store.installs_enabled to False.",
            app=app.name, url=app._store_base_url(), folder=path)

    @api.depends('app_id', 'mode', 'folder')
    def _compute_notice(self):
        for wiz in self:
            wiz.notice_html = Markup('<p>%s</p>') % (
                html_escape(wiz._notice_text()) if wiz.app_id else '')

    def action_use_manual(self):
        """Reopen the dialog in manual mode (the way out of a failed check)."""
        self.ensure_one()
        self.mode = 'manual'
        return {'type': 'ir.actions.act_window', 'name': _("Install from the "
                "Cyllo App Store"), 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'target': 'new'}

    def action_accept_install(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Only administrators can install apps."))
        if self.has_blockers:
            raise UserError(_("Fix the failed checks first, or use the manual "
                              "mode."))
        if not self.consent:
            raise UserError(_("Tick the box to accept the notice."))
        app = self.app_id
        path, problem, note = app._target_check(self.mode, self.folder)
        if problem:
            raise UserError(problem)
        self.env['cyllo.store.consent'].sudo().create({
            'user_id': self.env.uid, 'notice_version': NOTICE_VERSION,
            'app_name': app.name, 'technical_name': app.technical_name,
            'app_version': app.version, 'mode': self.mode,
            'folder': path or '', 'notice_text': self._notice_text()})
        # remember the choice: proposed again next time
        ICP = self.env['ir.config_parameter'].sudo()
        if self.mode in ('data_dir', 'custom'):
            ICP.set_param('cyllo_store.install_mode', self.mode)
        if self.mode == 'custom':
            ICP.set_param('cyllo_store.addons_dir', path)
        return app._run_install(self.mode, self.folder)
