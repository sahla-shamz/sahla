# -*- coding: utf-8 -*-
import io
import json
import logging
import os
import re
import shutil
import tempfile
import zipfile

import requests

from odoo import _, addons, api, fields, models, release
from odoo.exceptions import AccessError, UserError
from odoo.modules.module import get_module_path
from odoo.tools import config
from odoo.tools.safe_eval import safe_eval

from . import deps, ziputil

_logger = logging.getLogger(__name__)

PAGE_SIZE = 200
HTTP_TIMEOUT = 20
MAX_ZIP_BYTES = 100 * 1024 * 1024
MODULE_RE = re.compile(r'^[a-z0-9_]+$')
DEFAULT_ICON = '/base/static/description/icon.png'


class CylloStoreApp(models.Model):
    """Local cache of the apps published on apps.cyllo.com.

    Rows are refreshed every time the "Cyllo App Store" menu is opened and
    are shown in a kanban that looks like the standard Apps one.
    """
    _name = 'cyllo.store.app'
    _description = 'Cyllo Store App'
    _order = 'top_apps desc, download_count desc, name'

    PANEL_TYPES = [('official', 'Official Apps'),
                   ('industries', 'Industries'),
                   ('cyllo_store', 'Cyllo App Store')]

    name = fields.Char(required=True, readonly=True)
    remote_id = fields.Integer(required=True, readonly=True, index=True)
    technical_name = fields.Char(readonly=True, index=True)
    summary = fields.Text(readonly=True)
    version = fields.Char(readonly=True)
    author = fields.Char(readonly=True)
    category = fields.Char(readonly=True)
    category_id = fields.Many2one('cyllo.store.category', readonly=True)
    panel_type = fields.Selection(PANEL_TYPES, default='cyllo_store',
                                  required=True, readonly=True)
    license = fields.Char(readonly=True)
    website = fields.Char(readonly=True)
    live_test_url = fields.Char(readonly=True)
    depends = fields.Char(readonly=True)
    requirements = fields.Text(
        readonly=True,
        help="JSON sent by the store: what the app and its bundled modules "
             "need from this server (modules, python packages, programs).")
    external_status = fields.Char(compute='_compute_external_status')
    deps_missing = fields.Boolean(compute='_compute_external_status')
    icon_url = fields.Char(readonly=True)
    top_apps = fields.Boolean(readonly=True)
    verified = fields.Boolean(readonly=True)
    download_count = fields.Integer(readonly=True)
    is_installed = fields.Boolean(compute='_compute_is_installed',
                                  search='_search_is_installed')

    _sql_constraints = [
        ('remote_id_uniq', 'unique(remote_id)',
         'This store app is already cached.'),
    ]

    # ------------------------------------------------------------------
    # installed state
    # ------------------------------------------------------------------
    def _installed_names(self):
        """Return the technical names of installed or pending modules."""
        return set(self.env['ir.module.module'].sudo().search(
            [('state', 'in', ('installed', 'to install', 'to upgrade'))]
        ).mapped('name'))

    @api.depends('technical_name')
    def _compute_is_installed(self):
        """Compute whether each App Store application is installed locally."""
        installed = self._installed_names()
        for app in self:
            app.is_installed = app.technical_name in installed

    def _search_is_installed(self, operator, value):
        """Build a search domain for the application installation status."""
        if operator not in ('=', '!='):
            raise UserError(_('Unsupported operator.'))
        positive = (operator == '=') == bool(value)
        return [('technical_name', 'in' if positive else 'not in',
                 list(self._installed_names()))]

    # ------------------------------------------------------------------
    # configuration
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # requirements (modules, python packages, programs)
    # ------------------------------------------------------------------
    @api.model
    def _module_exists(self, name):
        """True if a module with this name is on the server's addons path."""
        try:
            return bool(get_module_path(name, display_warning=False))
        except TypeError:   # older signature without display_warning
            return bool(get_module_path(name))

    def _requirements_dict(self):
        self.ensure_one()
        try:
            data = json.loads(self.requirements or '{}')
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        return {key: deps.clean_names(data.get(key))
                for key in ('modules', 'python', 'bin')}

    def _missing_requirements(self):
        """{'modules': [...], 'python': [...], 'bin': [...]} not on this server."""
        self.ensure_one()
        return deps.missing_requirements(self._requirements_dict(),
                                         self._module_exists)

    @api.depends('requirements')
    def _compute_external_status(self):
        for app in self:
            required = app._requirements_dict()
            missing = app._missing_requirements()
            parts = ['%s %s' % (dep, '\u2718' if dep in missing['python']
                                else '\u2714') for dep in required['python']]
            parts += ['%s %s' % (dep, '\u2718' if dep in missing['bin']
                                 else '\u2714') for dep in required['bin']]
            parts += ['%s \u2718' % dep for dep in missing['modules']]
            app.external_status = ('Needs: ' + ', '.join(parts)) if parts else False
            app.deps_missing = any(missing.values())

    @api.model
    def _format_dependency_problems(self, problems):
        def fmt(found):
            return ', '.join('%s (needed by %s)' % (dep, ', '.join(by))
                             for dep, by in sorted(found.items()))
        lines = [_("Nothing was installed. This app needs more than this "
                   "server has:")]
        if problems['manifest']:
            lines.append(_("- No valid __manifest__.py in: %s",
                           ', '.join(problems['manifest'])))
        if problems['modules']:
            lines.append(_("- Odoo modules not found on this server: %s",
                           fmt(problems['modules'])))
        if problems['python']:
            lines.append(_("- Python packages missing: %s. Install them into "
                           "the Python environment Odoo runs in (for example: "
                           "pip install %s) and restart Odoo.",
                           fmt(problems['python']),
                           ' '.join(sorted(problems['python']))))
        if problems['bin']:
            lines.append(_("- Programs missing: %s. Install them on the "
                           "server (for example with apt).",
                           fmt(problems['bin'])))
        return '\n'.join(lines)

    @api.model
    def _check_bundle_dependencies(self, folder):
        """Run on the unpacked archive, before anything is copied."""
        skip = {name for name in deps.module_folders(folder)
                if self._module_exists(name)}
        problems = deps.check_bundle(folder, self._module_exists, skip=skip)
        if any(problems.values()):
            raise UserError(self._format_dependency_problems(problems))

    @api.model
    def _store_base_url(self):
        """Return the configured Cyllo App Store base URL."""
        url = self.env['ir.config_parameter'].sudo().get_param(
            'cyllo_store.base_url', 'https://apps.cyllo.com')
        return (url or '').rstrip('/')

    @api.model
    def _target_dir(self):
        """Use Odoo's registered data-directory addon path for Store apps.

        Odoo creates this directory as a read-only placeholder. The installing
        administrator has already approved the install, so add owner-write
        permission here before extracting the downloaded modules.
        """
        path = os.path.realpath(config.addons_data_dir)
        try:
            os.makedirs(path, exist_ok=True)
            mode = os.stat(path).st_mode
            os.chmod(path, mode | 0o200)
        except OSError as exc:
            raise UserError(_(
                "Could not prepare Odoo's data-directory addon folder "
                "%s for writing: %s. Check its owner and permissions.",
                path, exc))

        if not os.access(path, os.W_OK):
            raise UserError(_(
                "Odoo's data-directory addon folder is not writable: %s. "
                "The Odoo service user must own this folder or have permission "
                "to change it.", path))

        known = {os.path.realpath(p) for p in addons.__path__}
        if path not in known:
            addons.__path__.append(path)
            _logger.warning(
                "Cyllo Store: %s is not in Odoo's configured addons_path. "
                "It was added to the current process only; configure it "
                "for discovery after restart.", path)
        _logger.info("Cyllo Store: using Odoo data-directory addons path %s",
                     path)
        return path

    # ------------------------------------------------------------------
    # sync
    # ------------------------------------------------------------------
    @api.model
    def _fetch_remote_apps(self):
        """Fetch all published applications from the remote Cyllo App Store."""
        base = self._store_base_url()
        apps, offset = [], 0
        while True:
            try:
                resp = requests.get(
                    base + '/cyllo_store/api/apps',
                    params={'limit': PAGE_SIZE, 'offset': offset,
                            'series': release.series},
                    timeout=HTTP_TIMEOUT)
                resp.raise_for_status()
                data = resp.json()
            except (requests.RequestException, ValueError) as exc:
                raise UserError(_("Could not reach the Cyllo App Store "
                                  "(%s): %s", base, exc))
            batch = data.get('apps') or []
            apps.extend(batch)
            offset += len(batch)
            if not batch or offset >= data.get('total', 0):
                return apps

    @api.model
    def _sync_from_store(self):
        base = self._store_base_url()
        remote = self._fetch_remote_apps()
        existing = {a.remote_id: a for a in self.sudo().search([])}
        Category = self.env['cyllo.store.category'].sudo()
        categories = {c.name: c for c in Category.search([])}
        seen = set()
        for item in remote:
            tech = item.get('technical_name') or ''
            if not MODULE_RE.match(tech):
                continue  # never trust a name that ends up in a file path
            icon = item.get('icon_url')
            cat_name = (item.get('category') or '').split('/', 1)[-1].strip()
            if cat_name and cat_name not in categories:
                categories[cat_name] = Category.create({'name': cat_name})
            vals = {
                'category_id': categories[cat_name].id if cat_name else False,
                'name': item.get('name') or tech,
                'remote_id': item['id'],
                'technical_name': tech,
                'summary': item.get('summary'),
                'version': item.get('version'),
                'author': item.get('author'),
                'category': item.get('category'),
                'license': item.get('license'),
                'website': item.get('website'),
                'live_test_url': item.get('live_test_url'),
                'depends': ', '.join(item.get('depends') or []),
                'requirements': json.dumps({
                    key: deps.clean_names((item.get('requirements') or {}).get(key))
                    for key in ('modules', 'python', 'bin')}),
                'top_apps': item.get('top_apps'),
                'verified': bool(item.get('verified')),
                'download_count': item.get('download_count'),
                'icon_url': (base + icon) if icon else DEFAULT_ICON,
            }
            seen.add(item['id'])
            if item['id'] in existing:
                existing[item['id']].write(vals)
            else:
                self.sudo().create(vals)
        # unpublished on the store -> gone here too
        stale = [a.id for rid, a in existing.items() if rid not in seen]
        if stale:
            self.sudo().browse(stale).unlink()

    @api.model
    def search_panel_select_range(self, field_name, **kwargs):
        res = super().search_panel_select_range(field_name, **kwargs)
        if field_name == 'panel_type':  # always list the 3 entries
            res['values'] = [{'id': key, 'display_name': label}
                             for key, label in self.PANEL_TYPES]
        return res

    @api.model
    def action_open_apps(self, module_type=False):
        """Back to the standard Apps kanban, optionally on the Official Apps
        or Industries entry of its left panel."""
        try:
            action = self.env['ir.actions.act_window']._for_xml_id(
                'base.open_module_tree')
        except ValueError:
            action = {'type': 'ir.actions.act_window', 'name': _('Apps'),
                      'res_model': 'ir.module.module',
                      'views': [(False, 'kanban'), (False, 'tree'),
                                (False, 'form')]}
        context = action.get('context') or {}
        if isinstance(context, str):
            try:
                context = safe_eval(context)
            except Exception:
                context = {}
        context = dict(context)
        if module_type:
            context['searchpanel_default_module_type'] = module_type
        action['context'] = context
        return action

    @api.model
    def action_open_store(self):
        """Refresh the cache, then open the kanban. If the store is
        unreachable the last cached list is shown instead of an error."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Only administrators can use the Cyllo "
                                "App Store."))
        try:
            self._sync_from_store()
        except UserError:
            if not self.sudo().search_count([]):
                raise
            _logger.warning("Cyllo App Store unreachable, showing cached list",
                            exc_info=True)
        return self.env['ir.actions.act_window']._for_xml_id(
            'cyllo_store_client.action_cyllo_store_app')

    # ------------------------------------------------------------------
    # buttons
    # ------------------------------------------------------------------
    def action_learn_more(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_url', 'target': 'new',
                'url': '%s/apps/%s' % (self._store_base_url(),
                                       self.technical_name)}

    SIGN_IN_MESSAGE = (
        "Sign in with your Cyllo account to download apps: log out, then use "
        "'Log in with Cyllo.com' on the login page. The sign-in is valid for "
        "about an hour of downloads.")

    def _has_download_token(self):
        return bool(self.env['cyllo.store.token']._valid_token(self.env.user))

    def _download_headers(self):
        token = self.env['cyllo.store.token']._valid_token(self.env.user)
        if not token:
            raise UserError(_(self.SIGN_IN_MESSAGE))
        return {'Authorization': 'Bearer ' + token,
                'Accept': 'application/zip'}

    def _download_zip(self):
        """Download the app as a ZIP, signed in with the user's Cyllo token.
        Anything that is not a plain ZIP answer is refused."""
        url = '%s/cyllo_store/api/download/%s' % (self._store_base_url(),
                                                  self.remote_id)
        headers = self._download_headers()
        try:
            with requests.get(url, params={'series': release.series},
                              headers=headers, stream=True,
                              timeout=HTTP_TIMEOUT,
                              allow_redirects=False) as resp:
                if resp.status_code in (401, 403) or 300 <= resp.status_code < 400:
                    raise UserError(_(self.SIGN_IN_MESSAGE))
                if resp.status_code == 404:
                    raise UserError(_("This app is not available in the store "
                                      "for this Odoo version."))
                resp.raise_for_status()
                if not ziputil.content_type_ok(resp.headers.get('Content-Type')):
                    raise UserError(_("The store did not answer with a ZIP file "
                                      "(%s).", resp.headers.get('Content-Type')))
                if not ziputil.filename_ok(resp.headers.get('Content-Disposition')):
                    raise UserError(_("The store offered a file that is not a "
                                      ".zip."))
                buf, size, head = io.BytesIO(), 0, b''
                for chunk in resp.iter_content(1024 * 256):
                    if len(head) < 4:
                        head += chunk[:4 - len(head)]
                        if len(head) >= 4 and not ziputil.looks_like_zip(head):
                            raise UserError(_("The downloaded file is not a "
                                              "ZIP archive."))
                    size += len(chunk)
                    if size > MAX_ZIP_BYTES:
                        raise UserError(_("The download is too large."))
                    buf.write(chunk)
                if not ziputil.looks_like_zip(head):
                    raise UserError(_("The downloaded file is not a ZIP "
                                      "archive."))
        except requests.RequestException as exc:
            raise UserError(_("Download failed (%s).",
                              type(exc).__name__))
        buf.seek(0)
        return buf

    @api.model
    def _extract_zip(self, buf, target):
        """Extract the top-level module folders of `buf` into `target`.
        Existing folders are never overwritten. Returns the new folders."""
        try:
            zf = zipfile.ZipFile(buf)
        except zipfile.BadZipFile:
            raise UserError(_("The downloaded file is not a valid zip."))
        problems = ziputil.check_archive(zf.infolist())
        if problems:
            zf.close()
            raise UserError(_("The downloaded archive was refused:\n- %s",
                              '\n- '.join(problems)))
        created = []
        tmp = tempfile.mkdtemp(dir=target, prefix='.cyllo_store_')
        try:
            root = os.path.realpath(tmp)
            with zf:
                for member in zf.infolist():  # zip-slip guard
                    dest = os.path.realpath(os.path.join(tmp, member.filename))
                    if dest != root and not dest.startswith(root + os.sep):
                        raise UserError(_("Unsafe path in the downloaded "
                                          "archive."))
                zf.extractall(tmp)
            self._check_bundle_dependencies(tmp)   # before anything is moved
            for entry in sorted(os.listdir(tmp)):
                src = os.path.join(tmp, entry)
                dst = os.path.join(target, entry)
                if (not os.path.isdir(src) or not MODULE_RE.match(entry)
                        or os.path.exists(dst)):
                    continue
                shutil.move(src, dst)
                created.append(entry)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return created

    def _prepare_install(self):
        """Download and place the app files, without loading the new module."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Only administrators can install apps."))
        if self.is_installed:
            raise UserError(_("%s is already installed.", self.name))
        target = self._target_dir()
        created = self._extract_zip(self._download_zip(), target)
        _logger.info("Cyllo store: extracted %s into %s", created, target)
        return created

    def _install_prepared_module(self):
        """Refresh Odoo's module list and install the already-prepared app."""
        self.ensure_one()
        Module = self.env['ir.module.module']
        Module.update_list()
        module = Module.search([('name', '=', self.technical_name)], limit=1)
        if not module:
            raise UserError(_("%s was downloaded but Odoo does not list it as "
                              "a module. Check the server log.", self.name))
        return module.button_immediate_install()

    def action_install(self):
        """Prepare files, then refresh the module list and install."""
        self.ensure_one()
        self._prepare_install()
        return self._install_prepared_module()
