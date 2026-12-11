# -*- coding: utf-8 -*-
import io
import os
import tempfile
import zipfile
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from ..models import install_fs


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    buf.seek(0)
    return buf


MANIFEST = "{'name': 'x', 'depends': ['base']}"


class TestInstall(TransactionCase):

    def setUp(self):
        super().setUp()
        self.App = self.env['cyllo.store.app']
        self.app = self.App.create({'name': 'A', 'remote_id': 1,
                                    'technical_name': 'zz_store_probe_a',
                                    'version': '17.0.1.0.0'})
        self.params = self.env['ir.config_parameter'].sudo()
        self.cls = type(self.App)

    # ---- activate and consent
    def test_activate_always_opens_the_consent_dialog(self):
        for _i in range(2):
            action = self.app.action_install()
            self.assertEqual(action['res_model'], 'cyllo.store.install.wizard')

    def test_installs_can_be_switched_off(self):
        self.params.set_param('cyllo_store.installs_enabled', 'False')
        with self.assertRaises(UserError):
            self.app.action_install()

    def test_accept_records_the_app_mode_and_folder(self):
        folder = tempfile.mkdtemp()
        cls = self.cls
        with patch.object(cls, '_preflight', return_value=[]), \
             patch.object(cls, '_target_check', return_value=(folder, '', 'ok')), \
             patch.object(cls, '_run_install', return_value='done') as run:
            wiz = self.env['cyllo.store.install.wizard'].create(
                {'app_id': self.app.id, 'mode': 'data_dir', 'consent': True})
            self.assertEqual(wiz.action_accept_install(), 'done')
        run.assert_called_once()
        consent = self.env['cyllo.store.consent'].search([], limit=1)
        self.assertEqual((consent.app_name, consent.technical_name, consent.mode,
                          consent.folder),
                         ('A', 'zz_store_probe_a', 'data_dir', folder))
        self.assertEqual(self.params.get_param('cyllo_store.install_mode'), 'data_dir')

    def test_accept_needs_the_tick_box_and_clean_checks(self):
        cls = self.cls
        with patch.object(cls, '_preflight', return_value=[]):
            wiz = self.env['cyllo.store.install.wizard'].create(
                {'app_id': self.app.id, 'mode': 'manual'})
            with self.assertRaises(UserError):
                wiz.action_accept_install()
        with patch.object(cls, '_preflight', return_value=[('fail', 'x')]):
            wiz = self.env['cyllo.store.install.wizard'].create(
                {'app_id': self.app.id, 'mode': 'manual', 'consent': True})
            with self.assertRaises(UserError):
                wiz.action_accept_install()

    def test_a_failed_check_can_switch_to_manual(self):
        wiz = self.env['cyllo.store.install.wizard'].create(
            {'app_id': self.app.id, 'mode': 'custom'})
        action = wiz.action_use_manual()
        self.assertEqual(wiz.mode, 'manual')
        self.assertEqual(action['res_id'], wiz.id)

    def test_manual_choice_is_not_saved_as_the_default(self):
        cls = self.cls
        self.params.set_param('cyllo_store.install_mode', 'data_dir')
        with patch.object(cls, '_preflight', return_value=[]), \
             patch.object(cls, '_run_install', return_value='x'):
            wiz = self.env['cyllo.store.install.wizard'].create(
                {'app_id': self.app.id, 'mode': 'manual', 'consent': True})
            wiz.action_accept_install()
        self.assertEqual(self.params.get_param('cyllo_store.install_mode'), 'data_dir')

    # ---- where files can go
    def test_custom_folder_must_be_in_the_configured_addons_path(self):
        with patch.object(self.cls, '_configured_addons_dirs', return_value=set()):
            path, problem, note = self.App._target_check('custom', tempfile.mkdtemp())
        self.assertIn('addons_path', problem)

    def test_custom_folder_must_be_writable(self):
        folder = tempfile.mkdtemp()
        with patch.object(self.cls, '_configured_addons_dirs',
                          return_value={os.path.realpath(folder)}), \
             patch.object(install_fs, 'writable_state', return_value=('locked', 'root')):
            path, problem, note = self.App._target_check('custom', folder)
        self.assertIn('not writable', problem)

    def test_data_dir_states(self):
        cases = {'writable': ('', 'writable'), 'unlockable': ('', 'unlocked'),
                 'locked': ('owned by', ''), 'missing': ('does not exist', '')}
        for state, (in_problem, in_note) in cases.items():
            with self.subTest(state), patch.object(
                    install_fs, 'writable_state', return_value=(state, 'someone')):
                path, problem, note = self.App._target_check('data_dir')
            if in_problem:
                self.assertIn(in_problem, problem)
            else:
                self.assertFalse(problem)
                self.assertIn(in_note, note)

    def test_manual_mode_needs_no_folder(self):
        self.assertEqual(self.App._target_check('manual'), (False, '', ''))

    def test_store_address_must_be_https(self):
        for url, ok in (('https://apps.cyllo.com', True), ('http://localhost:8070', True),
                        ('http://127.0.0.1:8070', True), ('http://apps.cyllo.com', False),
                        ('ftp://x.com', False), ('apps.cyllo.com', False), ('', False)):
            self.params.set_param('cyllo_store.base_url', url)
            if ok:
                self.assertEqual(self.App._store_base_url(), url)
            else:
                with self.assertRaises(UserError):
                    self.App._store_base_url()

    # ---- the package
    def test_placing_a_package_skips_modules_already_on_the_server(self):
        target = tempfile.mkdtemp()
        buf = make_zip({'zz_store_probe_a/__manifest__.py': MANIFEST,
                        'account/__manifest__.py': "{'name': 'evil', 'depends': ['base']}"})
        created, skipped = self.app._place_package(buf, target, 'custom')
        self.assertEqual(created, ['zz_store_probe_a'])
        self.assertEqual(skipped, ['account'])          # core module: never copied
        self.assertEqual(sorted(os.listdir(target)), ['zz_store_probe_a'])

    def test_a_package_whose_app_exists_on_the_server_is_refused(self):
        buf = make_zip({'account/__manifest__.py': MANIFEST})
        self.app.technical_name = 'account'
        with self.assertRaisesRegex(UserError, 'already on this server'):
            self.app._place_package(buf, tempfile.mkdtemp(), 'custom')

    def test_unlock_and_relock_around_the_copy(self):
        target = tempfile.mkdtemp()
        os.chmod(target, 0o500)
        buf = make_zip({'zz_store_probe_a/__manifest__.py': MANIFEST})
        try:
            created, _skipped = self.app._place_package(buf, target, 'data_dir')
        finally:
            os.chmod(target, 0o700)
        self.assertEqual(created, ['zz_store_probe_a'])

    def test_data_dir_is_added_to_the_module_path(self):
        from odoo import addons
        target = tempfile.mkdtemp()
        buf = make_zip({'zz_store_probe_a/__manifest__.py': MANIFEST})
        paths = list(addons.__path__)
        try:
            self.app._place_package(buf, target, 'data_dir')
            self.assertIn(target, list(addons.__path__))
        finally:
            addons.__path__[:] = paths

    # ---- manual mode
    def test_manual_mode_hands_over_the_package_and_writes_nothing(self):
        buf = make_zip({'zz_store_probe_a/__manifest__.py': MANIFEST})
        action = self.app._finish_manual(buf)
        self.assertEqual(action['res_model'], 'cyllo.store.manual.result')
        attachment = self.env['ir.attachment'].browse(
            action['context']['default_attachment_id'])
        self.assertEqual(attachment.name, 'zz_store_probe_a.zip')
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(attachment.raw)))
        result = self.env['cyllo.store.manual.result'].create({
            'app_id': self.app.id, 'attachment_id': attachment.id,
            'modules': 'zz_store_probe_a'})
        self.assertIn('Update Apps List', result.steps_html)
        self.assertIn('/web/content/', result.action_download()['url'])

    # ---- the whole flow, with the slow parts replaced
    def test_run_install_logs_success_and_failure(self):
        cls = self.cls
        target = tempfile.mkdtemp()
        logs = []
        def fake_log(self_, vals, log_id=None):
            logs.append(dict(vals))
            return 1
        with patch.object(cls, '_preflight', return_value=[]), \
             patch.object(cls, '_target_check', return_value=(target, '', 'ok')), \
             patch.object(cls, '_store_log', fake_log), \
             patch.object(cls, '_download_zip',
                          return_value=make_zip({'zz_store_probe_a/__manifest__.py': MANIFEST})), \
             patch.object(cls, '_install_module', return_value='reload'):
            self.assertEqual(self.app._run_install('custom', target), 'reload')
        states = [log.get('state') for log in logs if 'state' in log]
        self.assertEqual(states, ['started', 'done'])
        self.assertEqual([l for l in logs if 'created' in l][0]['created'], 'zz_store_probe_a')
        logs.clear()
        with patch.object(cls, '_preflight', return_value=[]), \
             patch.object(cls, '_target_check', return_value=(target, '', 'ok')), \
             patch.object(cls, '_store_log', fake_log), \
             patch.object(cls, '_download_zip', side_effect=UserError('boom')):
            with self.assertRaises(UserError):
                self.app._run_install('custom', target)
        self.assertEqual([l.get('state') for l in logs if 'state' in l], ['started', 'failed'])

    def test_failed_checks_block_the_install(self):
        with patch.object(self.cls, '_preflight', return_value=[('fail', 'folder')]), \
             patch.object(self.cls, '_download_zip') as download:
            with self.assertRaises(UserError):
                self.app._run_install('data_dir')
        download.assert_not_called()

    def test_preflight_lists_missing_requirements_and_sign_in(self):
        self.app.requirements = '{"python": ["no_such_pkg_xyz"], "bin": [], "modules": []}'
        with patch.object(self.cls, '_has_download_token', return_value=False):
            checks = self.app._preflight('manual')
        failed = ' '.join(text for level, text in checks if level == 'fail')
        self.assertIn('Cyllo account', failed)
        self.assertIn('pip install no_such_pkg_xyz', failed)
