# -*- coding: utf-8 -*-
import json
import os
import tempfile

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


def make_module(root, name, manifest):
    os.makedirs(os.path.join(root, name))
    with open(os.path.join(root, name, '__manifest__.py'), 'w') as handle:
        handle.write(manifest)


class TestDependencyCheck(TransactionCase):

    def setUp(self):
        super().setUp()
        self.App = self.env['cyllo.store.app']
        self.root = tempfile.mkdtemp()

    def test_missing_python_package_blocks_before_copy(self):
        make_module(self.root, 'app_a', "{'depends': ['base'], "
                    "'external_dependencies': {'python': ['no_such_pkg_xyz']}}")
        with self.assertRaisesRegex(UserError, 'no_such_pkg_xyz'):
            self.App._check_bundle_dependencies(self.root)

    def test_missing_program_and_module_are_reported(self):
        make_module(self.root, 'app_a', "{'depends': ['base', 'no_such_module'], "
                    "'external_dependencies': {'bin': ['no_such_prog_xyz']}}")
        with self.assertRaises(UserError) as ctx:
            self.App._check_bundle_dependencies(self.root)
        text = str(ctx.exception)
        self.assertIn('no_such_prog_xyz', text)
        self.assertIn('no_such_module', text)

    def test_module_provided_by_the_bundle_is_fine(self):
        make_module(self.root, 'app_a', "{'depends': ['base', 'app_b']}")
        make_module(self.root, 'app_b', "{'depends': ['base']}")
        self.App._check_bundle_dependencies(self.root)   # no error

    def test_manifest_is_never_executed(self):
        marker = os.path.join(self.root, 'PWNED')
        make_module(self.root, 'app_a', "__import__('os').system('touch %s')\n{}" % marker)
        with self.assertRaises(UserError):
            self.App._check_bundle_dependencies(self.root)
        self.assertFalse(os.path.exists(marker))

    def test_a_package_with_missing_requirements_leaves_nothing_behind(self):
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('app_a/__manifest__.py', "{'depends': ['base'], "
                        "'external_dependencies': {'python': ['no_such_pkg_xyz']}}")
        buf.seek(0)
        from odoo.tools import config
        before = set(os.listdir(config['data_dir']))
        with self.assertRaises(UserError):
            self.App._prepare_package(buf)
        self.assertEqual(set(os.listdir(config['data_dir'])), before)  # stage removed

    def test_status_text_on_the_card(self):
        app = self.App.create({
            'name': 'A', 'remote_id': 1, 'technical_name': 'mod_a',
            'requirements': json.dumps({'python': ['no_such_pkg_xyz'],
                                        'bin': [], 'modules': []})})
        self.assertTrue(app.deps_missing)
        self.assertIn('no_such_pkg_xyz', app.external_status)
        ok = self.App.create({'name': 'B', 'remote_id': 2, 'technical_name': 'mod_b'})
        self.assertFalse(ok.deps_missing)
        self.assertFalse(ok.external_status)
