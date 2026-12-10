# -*- coding: utf-8 -*-
import io
import json
import logging
import os
import re
import shutil
import tempfile
import time
import zipfile
from datetime import timedelta
from urllib.parse import urlparse

import requests

from odoo import SUPERUSER_ID, _, addons, api, fields, models, release
from odoo.exceptions import AccessError, UserError
from odoo.modules.module import get_module_path
from odoo.tools import config
from odoo.tools.safe_eval import safe_eval

from . import deps, install_fs, ziputil

_logger = logging.getLogger(__name__)

PAGE_SIZE = 200
MAX_PAGES = 50
HTTP_TIMEOUT = 20
MAX_ZIP_BYTES = 100 * 1024 * 1024
MIN_FREE_BYTES = 300 * 1024 * 1024
MODULE_RE = re.compile(r'^[a-z0-9_]+$')
DEFAULT_ICON = '/base/static/description/icon.png'
NOTICE_VERSION = '2'
MANUAL_TAG = 'cyllo_store_manual_package'
LOCAL_HOSTS = ('localhost', '127.0.0.1', '::1')
MODES = [
    ('data_dir', 'Data directory (default)'),
    ('custom', 'Another folder from addons_path'),
    ('manual', 'Manual: download it and install it myself'),
]
_STORE_CHECK_CACHE = {}   # store address -> (time, (level, text)), 30 s


class CylloStoreApp(models.Model):
    """Local cache of the apps published on apps.cyllo.com.

    Rows are refreshed every time the "Cyllo App Store" menu is opened and
    are shown in a kanban that looks like the standard Apps one. Installing
    (consent dialog, pre-flight checks, signed download, folder handling, the
    manual fallback and the audit log) lives in the second half of this file.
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
    def _param(self, key, default=''):
        return self.env['ir.config_parameter'].sudo().get_param(key, default)

    @api.model
    def _store_base_url(self):
        """The store address. https only (http is allowed for localhost, for
        development), so downloaded code can't be swapped on the way."""
        url = (self._param('cyllo_store.base_url', 'https://apps.cyllo.com')
               or '').strip().rstrip('/')
        parts = urlparse(url)
        if parts.hostname and (parts.scheme == 'https' or (
                parts.scheme == 'http' and parts.hostname in LOCAL_HOSTS)):
            return url
        raise UserError(_("The store address must start with https:// (http:// "
                          "is accepted only for localhost). Check the system "
                          "parameter cyllo_store.base_url."))

    @api.model
    def _fetch_remote_apps(self):
        """Fetch all published applications from the remote Cyllo App Store."""
        base = self._store_base_url()
        apps, offset = [], 0
        for _page in range(MAX_PAGES):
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
        raise UserError(_("The store returned more pages than expected."))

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

    # ------------------------------------------------------------------
    # where files can go
    # ------------------------------------------------------------------
    @api.model
    def _module_path(self, name):
        """Folder of a module on this server, or None."""
        try:
            return get_module_path(name, display_warning=False) or None
        except TypeError:   # older signature without display_warning
            return get_module_path(name) or None

    @api.model
    def _configured_addons_dirs(self):
        """Folders of the addons_path in the configuration file."""
        raw = config['addons_path'] or []
        if isinstance(raw, str):
            raw = raw.split(',')
        return {os.path.realpath(p.strip()) for p in raw if p.strip()}

    @api.model
    def _core_addons_dirs(self):
        """Odoo's own addons folders: never a target for store apps."""
        dirs = set()
        for module in ('base', 'web'):
            path = self._module_path(module)
            if path:
                dirs.add(os.path.realpath(os.path.dirname(path)))
        return dirs

    @api.model
    def _folder_choices(self):
        """(path, label) for the custom-folder dropdown: the folders of the
        configured addons_path, minus Odoo's own, plus the saved folder."""
        configured = self._configured_addons_dirs()
        dirs = sorted(configured - self._core_addons_dirs())
        saved = self._param('cyllo_store.addons_dir')
        if saved and os.path.realpath(saved) not in dirs:
            dirs.append(os.path.realpath(saved))
        choices = []
        for path in dirs:
            label = path
            if not os.path.isdir(path):
                label += _("  (does not exist)")
            elif path not in configured:
                label += _("  (not in addons_path)")
            choices.append((path, label))
        return choices

    @api.model
    def _default_folder(self):
        values = [value for value, label in self._folder_choices()]
        saved = os.path.realpath(self._param('cyllo_store.addons_dir') or '/')
        if saved in values:
            return saved
        return values[0] if values else False

    @api.model
    def _default_mode(self):
        mode = self._param('cyllo_store.install_mode', 'data_dir')
        return mode if mode in dict(MODES) else 'data_dir'

    @api.model
    def _installs_enabled(self):
        return self._param('cyllo_store.installs_enabled', 'True') not in (
            'False', 'false', '0')

    @api.model
    def _target_check(self, mode, folder=None):
        """(path, problem, note) for an install mode. `problem` is '' when the
        folder is usable. In data_dir mode the folder is the one Odoo adds to
        its module path at every start, so apps there are found after a restart
        with no change to the configuration."""
        me = install_fs.account_name()
        if mode == 'manual':
            return False, '', ''
        if mode == 'data_dir':
            path = os.path.realpath(config.addons_data_dir)
            state, owner = install_fs.writable_state(path)
            if state == 'missing':
                return path, _("%s does not exist and could not be created.",
                               path), ''
            if state == 'locked':
                return path, _(
                    "%s is owned by '%s', not by the user running Odoo ('%s'), "
                    "so Odoo cannot unlock it. Use another folder or the "
                    "manual mode.", path, owner, me), ''
            if state == 'unlockable':
                return path, '', _(
                    "%s is read-only (Odoo creates it that way). It will be "
                    "unlocked for the install and locked again afterwards.", path)
            return path, '', _("%s is writable.", path)
        # custom folder
        path = os.path.realpath(folder or self._param('cyllo_store.addons_dir')
                                or '')
        if not folder and not self._param('cyllo_store.addons_dir'):
            return False, _("Choose the folder."), ''
        if path not in self._configured_addons_dirs():
            return path, _(
                "'%s' is not in the addons_path of the Odoo configuration file. "
                "Add it to addons_path in odoo.conf and restart Odoo, or use "
                "the data directory.", path), ''
        state, owner = install_fs.writable_state(path)
        if state == 'missing':
            return path, _("The folder '%s' does not exist.", path), ''
        if state != 'writable':
            return path, _(
                "%s is not writable by the user running Odoo ('%s'); its owner "
                "is '%s'. Make it writable for that user, use the data "
                "directory, or use the manual mode.", path, me, owner), ''
        return path, '', _("%s is in addons_path and writable.", path)

    # ------------------------------------------------------------------
    # pre-flight
    # ------------------------------------------------------------------
    def _store_reachable_check(self):
        try:
            base = self._store_base_url()
        except UserError as exc:
            return ('fail', str(exc))
        cached = _STORE_CHECK_CACHE.get(base)
        if cached and time.time() - cached[0] < 30:
            return cached[1]
        try:
            requests.get(base + '/cyllo_store/api/apps',
                         params={'limit': 1, 'series': release.series},
                         timeout=8, allow_redirects=False).raise_for_status()
            result = ('ok', _("Store %s is reachable.", base))
        except requests.RequestException as exc:
            result = ('fail', _("Cannot reach the store %s: %s", base, exc))
        _STORE_CHECK_CACHE[base] = (time.time(), result)
        return result

    def _preflight(self, mode=None, folder=None):
        """List of (level, text); level is 'ok', 'warn' or 'fail'."""
        self.ensure_one()
        mode = mode if mode in dict(MODES) else self._default_mode()
        checks = []
        if self._has_download_token():
            checks.append(('ok', _("Signed in with your Cyllo account.")))
        else:
            checks.append(('fail', _(self.SIGN_IN_MESSAGE)))
        free_paths = [config['data_dir']]     # the package is unpacked here first
        if mode == 'manual':
            checks.append(('ok', _("Manual mode: nothing is written to the "
                                   "server. You get the checked package and "
                                   "the steps to install it.")))
        else:
            path, problem, note = self._target_check(mode, folder)
            if problem:
                checks.append(('fail', problem))
                if mode != 'manual':
                    checks.append(('warn', _("If the folder cannot be used, "
                                             "choose the manual mode.")))
            else:
                checks.append(('ok', note))
                free_paths.append(path)
        for path in free_paths:
            try:
                free = shutil.disk_usage(path).free
            except OSError:
                continue
            if free < MIN_FREE_BYTES:
                checks.append(('fail', _("Only %s MB free in %s.",
                                         free // 1024 // 1024, path)))
        required = self._requirements_dict()
        missing = self._missing_requirements()
        if missing['modules']:
            checks.append(('fail', _("Odoo modules not found on this server: "
                                     "%s.", ', '.join(missing['modules']))))
        if missing['python']:
            checks.append(('fail', _(
                "Python packages missing: %s. Install them into the Python "
                "environment Odoo runs in (for example: pip install %s) and "
                "restart Odoo.", ', '.join(missing['python']),
                ' '.join(missing['python']))))
        if missing['bin']:
            checks.append(('fail', _(
                "Programs missing: %s. Install them on the server (for "
                "example with apt).", ', '.join(missing['bin']))))
        present = required['python'] + required['bin']
        if present and not (missing['python'] or missing['bin']):
            checks.append(('ok', _("External requirements are present: %s.",
                                   ', '.join(present))))
        checks.append(self._store_reachable_check())
        if config['workers'] and mode != 'manual':
            checks.append(('warn', _(
                "Odoo runs with %s workers. On a multi-server setup the folder "
                "must be shared storage.", config['workers'])))
        return checks

    # ------------------------------------------------------------------
    # audit log (own cursor: a failed install is still recorded)
    # ------------------------------------------------------------------
    def _store_log(self, vals, log_id=None):
        with self.pool.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            Log = env['cyllo.store.install.log']
            if log_id:
                Log.browse(log_id).write(vals)
                return log_id
            return Log.create(vals).id

    def _log_vals(self, mode, folder, state='started'):
        return {'technical_name': self.technical_name, 'app_name': self.name,
                'version': self.version, 'remote_id': self.remote_id,
                'user_id': self.env.uid, 'mode': mode, 'folder': folder or '',
                'state': state,
                'source_url': '%s/cyllo_store/api/download/%s' % (
                    self._store_base_url(), self.remote_id)}

    # ------------------------------------------------------------------
    # unpack and check the package (nothing reaches an addons folder here)
    # ------------------------------------------------------------------
    def _prepare_package(self, buf):
        """Check the archive, unpack it into a staging folder in the data
        directory (always writable by Odoo) and check what it needs.
        Returns (stage, module_folders); the caller removes the stage."""
        try:
            zf = zipfile.ZipFile(buf)
        except zipfile.BadZipFile:
            raise UserError(_("The downloaded file is not a valid zip."))
        with zf:
            problems = ziputil.check_archive(zf.infolist())
            if problems:
                raise UserError(_("The downloaded archive was refused:\n- %s",
                                  '\n- '.join(problems)))
            stage = tempfile.mkdtemp(prefix='cyllo_store_', dir=config['data_dir'])
            try:
                root = os.path.realpath(stage)
                for member in zf.infolist():
                    dest = os.path.realpath(os.path.join(stage, member.filename))
                    if dest != root and not dest.startswith(root + os.sep):
                        raise UserError(_("Unsafe path in the downloaded "
                                          "archive."))
                zf.extractall(stage)
                self._check_bundle_dependencies(stage)   # before anything moves
            except Exception:
                shutil.rmtree(stage, ignore_errors=True)
                raise
        return stage, deps.module_folders(stage)

    def _plan_package(self, names):
        to_copy, skipped, problems = install_fs.plan_modules(
            names, self.technical_name, self._module_path)
        if problems:
            raise UserError(_("Nothing was installed:\n- %s",
                              '\n- '.join(problems)))
        return to_copy, skipped

    def _place_package(self, buf, target, mode):
        """Unpack, check, then move the new module folders into `target`.
        Returns (created, skipped). Modules already on the server are skipped,
        never copied, so a package can't shadow a core module."""
        stage, names = self._prepare_package(buf)
        try:
            to_copy, skipped = self._plan_package(names)
            restore_mode = None
            if mode == 'data_dir':
                try:
                    restore_mode = install_fs.unlock(target)
                except install_fs.InstallFsError as exc:
                    raise UserError(str(exc))
            try:
                created = install_fs.place_modules(stage, target, to_copy)
            except OSError as exc:
                raise UserError(_("Could not write to %s: %s", target,
                                  exc.strerror or exc))
            finally:
                install_fs.restore(target, restore_mode)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        if mode == 'data_dir':
            # Odoo adds this folder itself at every start; do it now as well
            install_fs.ensure_on_path(addons.__path__, target)
        return created, skipped

    # ------------------------------------------------------------------
    # manual fallback: the checked package as a download, plus the steps
    # ------------------------------------------------------------------
    def _finish_manual(self, buf):
        stage, names = self._prepare_package(buf)
        try:
            to_copy, skipped = self._plan_package(names)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        attachment = self.env['ir.attachment'].create({
            'name': '%s.zip' % self.technical_name, 'type': 'binary',
            'raw': buf.getvalue(), 'mimetype': 'application/zip',
            'res_model': self._name, 'res_id': self.id,
            'description': MANUAL_TAG})
        return {
            'type': 'ir.actions.act_window',
            'name': _("Install %s manually", self.name),
            'res_model': 'cyllo.store.manual.result',
            'view_mode': 'form', 'target': 'new',
            'context': {'default_app_id': self.id,
                        'default_attachment_id': attachment.id,
                        'default_modules': ', '.join(to_copy),
                        'default_skipped': ', '.join(skipped)},
        }

    @api.model
    def _cron_clean_manual_packages(self):
        cutoff = fields.Datetime.now() - timedelta(days=1)
        self.env['ir.attachment'].sudo().search([
            ('description', '=', MANUAL_TAG), ('create_date', '<', cutoff)]).unlink()

    # ------------------------------------------------------------------
    # Activate
    # ------------------------------------------------------------------
    def action_install(self):
        """Always starts with the consent dialog (mode, folder, checks and
        notice). The install itself runs when it is accepted."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Only administrators can install apps."))
        if not self._installs_enabled():
            raise UserError(_("Installs from the Cyllo App Store are switched "
                              "off on this server (cyllo_store.installs_enabled)."))
        if self.is_installed:
            raise UserError(_("%s is already installed.", self.name))
        return {
            'type': 'ir.actions.act_window',
            'name': _("Install from the Cyllo App Store"),
            'res_model': 'cyllo.store.install.wizard',
            'view_mode': 'form', 'target': 'new',
            'context': {'default_app_id': self.id},
        }

    def _install_module(self):
        """The files are in place: refresh the module list and install."""
        Module = self.env['ir.module.module']
        Module.update_list()
        module = Module.search([('name', '=', self.technical_name)], limit=1)
        if not module:
            raise UserError(_("%s was downloaded but Odoo does not list it as "
                              "a module. Check the server log.", self.name))
        return module.button_immediate_install()

    def _run_install(self, mode, folder=None):
        """Called once the consent dialog is accepted."""
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Only administrators can install apps."))
        failures = [t for level, t in self._preflight(mode, folder) if level == 'fail']
        if failures:
            raise UserError(_("Cannot install %s:\n- %s", self.name,
                              '\n- '.join(failures)))
        target = self._target_check(mode, folder)[0] if mode != 'manual' else False
        log_id = self._store_log(self._log_vals(mode, target))
        try:
            buf = self._download_zip()
            if mode == 'manual':
                result = self._finish_manual(buf)
                self._store_log({'state': 'manual'}, log_id)
                return result
            created, skipped = self._place_package(buf, target, mode)
            self._store_log({'created': ', '.join(created),
                             'skipped': ', '.join(skipped)}, log_id)
            result = self._install_module()
        except Exception as exc:
            self._store_log({'state': 'failed', 'message': str(exc)}, log_id)
            raise
        self._store_log({'state': 'done'}, log_id)
        return result
