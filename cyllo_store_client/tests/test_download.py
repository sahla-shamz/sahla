# -*- coding: utf-8 -*-
import io
import zipfile
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

REQUESTS_GET = 'odoo.addons.cyllo_store_client.models.cyllo_store_app.requests.get'


def make_zip(entries=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for name, data in (entries or {'mod_a/__manifest__.py': '{}'}).items():
            zf.writestr(name, data)
    return buf.getvalue()


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b''):
        self.status_code, self.headers, self.body = status, headers or {}, body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i:i + size]

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError('error')


ZIP = {'Content-Type': 'application/zip',
       'Content-Disposition': 'attachment; filename="mod_a.zip"'}


class TestSignedDownload(TransactionCase):

    def setUp(self):
        super().setUp()
        self.App = self.env['cyllo.store.app']
        self.app = self.App.create({'name': 'A', 'remote_id': 7,
                                    'technical_name': 'mod_a'})
        self.env['cyllo.store.token']._store(self.env.user, 'tok-123', 3600)

    def _download(self, response):
        with patch(REQUESTS_GET, return_value=response) as get:
            return self.app._download_zip(), get

    def test_sends_the_bearer_token_and_the_series(self):
        _buf, get = self._download(FakeResponse(200, ZIP, make_zip()))
        kwargs = get.call_args.kwargs
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer tok-123')
        self.assertIn('series', kwargs['params'])
        self.assertFalse(kwargs['allow_redirects'])

    def test_no_token_sends_nothing(self):
        self.env['cyllo.store.token'].search([]).unlink()
        with patch(REQUESTS_GET) as get, self.assertRaisesRegex(UserError, 'Cyllo'):
            self.app._download_zip()
        get.assert_not_called()

    def test_expired_token_is_dropped(self):
        self.env['cyllo.store.token'].search([]).write(
            {'expires_at': fields.Datetime.now() - timedelta(seconds=1)})
        self.assertFalse(self.env['cyllo.store.token']._valid_token(self.env.user))
        self.assertFalse(self.env['cyllo.store.token'].search([]))

    def test_refused_answers(self):
        cases = {
            'login page (200, text/html)': FakeResponse(
                200, {'Content-Type': 'text/html'}, b'<html>login</html>'),
            'html labelled zip': FakeResponse(200, ZIP, b'<html>login</html>'),
            'not a .zip name': FakeResponse(200, {
                'Content-Type': 'application/zip',
                'Content-Disposition': 'attachment; filename="x.exe"'}, make_zip()),
            'empty body': FakeResponse(200, ZIP, b''),
            '401': FakeResponse(401),
            'redirect': FakeResponse(302, {'Location': '/web/login'}),
            '404': FakeResponse(404),
            '500': FakeResponse(500),
        }
        for label, response in cases.items():
            with self.subTest(label), patch(REQUESTS_GET, return_value=response):
                with self.assertRaises(UserError):
                    self.app._download_zip()

    def test_a_real_zip_is_accepted(self):
        buf, _get = self._download(FakeResponse(200, ZIP, make_zip()))
        self.assertTrue(zipfile.is_zipfile(buf))

    def test_archive_with_a_symlink_is_refused_before_extracting(self):
        import stat
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('mod_a/__manifest__.py', "{'depends': ['base']}")
            info = zipfile.ZipInfo('mod_a/link')
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, '/etc/passwd')
        buf.seek(0)
        with self.assertRaisesRegex(UserError, 'symbolic link'):
            self.App._prepare_package(buf)

    def test_cyllo_login_stores_the_download_token(self):
        provider = self.env.ref('auth_oauth.provider_openerp')
        self.env['cyllo.store.token'].search([]).unlink()
        parent = 'odoo.addons.auth_oauth.models.res_users.ResUsers._auth_oauth_signin'
        validation = {'download_token': 'new-token', 'download_expires_in': 120}
        with patch(parent, return_value=self.env.user.login):
            self.env['res.users']._auth_oauth_signin(provider.id, dict(validation), {})
            self.assertEqual(
                self.env['cyllo.store.token']._valid_token(self.env.user), 'new-token')
            # another provider's login must not store anything
            self.env['cyllo.store.token'].search([]).unlink()
            self.env['res.users']._auth_oauth_signin(0, dict(validation), {})
            self.assertFalse(self.env['cyllo.store.token'].search([]))
