# -*- coding: utf-8 -*-
import os
import zipfile
from io import BytesIO
from urllib.parse import urlparse

from odoo import http
from odoo.http import request


class FileDownloadController(http.Controller):
    """Downloads of app packages and images of Odoo applications."""

    # ------------------------------------------------------------------
    # helpers shared by the browser route and the API route (controllers/api.py)
    # ------------------------------------------------------------------
    @staticmethod
    def _find_app(app_id):
        return request.env['cyllo.apps'].sudo().search(
            [('id', '=', app_id)], limit=1)

    @staticmethod
    def _may_download_in_browser(app, user):
        """Published apps for any signed-in user; unpublished ones only for
        their owner and for administrators (the repository's Download button)."""
        if app.is_published:
            return True
        return user.has_group('base.group_system') or app.apps_id.user_id == user

    @staticmethod
    def _record_download(app):
        """Count one real download (server side, so it can't be inflated by a
        script) and remember who and from where."""
        env = request.env
        env.cr.execute(
            "UPDATE %s SET download_count = COALESCE(download_count, 0) + 1 "
            "WHERE id = %%s" % app._table, (app.id,))
        app.invalidate_recordset(['download_count'])
        env['app.download.count'].sudo().create({
            'user_ip_address': request.httprequest.remote_addr,
            'user_id': env.user.id,
            'app_id': app.id})

    @staticmethod
    def _zip_response(record):
        """A zip of the app plus the modules it depends on that are in the
        store. 404 if the app's files are not on the store server."""
        depends = [str(d) for d in record._literal(record.depends, [])]
        depended_modules = request.env['cyllo.apps'].sudo().search(
            [('technical_name', 'in', depends)])
        file_path = f"{record.apps_path}/{record.technical_name}"
        if not os.path.exists(file_path):
            return request.not_found()
        zip_buffer = BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for foldername, subfolders, filenames in os.walk(file_path):
                for filename in filenames:
                    path = os.path.join(foldername, filename)
                    arcname = os.path.relpath(path, record.apps_path)
                    zipf.write(path, arcname)
            for d in depended_modules:
                depended_path = f"{d.apps_path}/{d.technical_name}"
                for foldername, subfolders, filenames in os.walk(depended_path):
                    for filename in filenames:
                        path = os.path.join(foldername, filename)
                        arcname = os.path.relpath(path, d.apps_path)
                        zipf.write(path, arcname)
        data = zip_buffer.getvalue()
        return request.make_response(data, headers=[
            ('Content-Type', 'application/zip'),
            ('Content-Disposition',
             f'attachment; filename="{record.technical_name}.zip"'),
            ('Content-Length', len(data)),
            ('X-Content-Type-Options', 'nosniff'),
            ('Cache-Control', 'no-store')])

    # ------------------------------------------------------------------
    # browser download (the website's Download buttons): signed-in users only
    # ------------------------------------------------------------------
    @http.route('/web/binary/download_file/<int:file_id>', type='http',
                auth='user')
    def download_file(self, file_id=None, **kwargs):
        """Download an app package. Needs a signed-in user."""
        app = self._find_app(file_id)
        if not app or not self._may_download_in_browser(app, request.env.user):
            return request.not_found()
        response = self._zip_response(app)
        if response.status_code == 200:
            self._record_download(app)
        return response

    @http.route([
        '/<string:filename>/static/description/images/<string:folder>/<string:file>',
        '/<string:filename>/static/description/images/<string:file>',
        '/<string:filename>/static/description/assets/<string:folder>/<string:file>',
        '/<string:filename>/static/description/assets/<string:path>/<string:folder>/<string:file>'],
        type='http', auth="public")
    def index_image(self, filename=None, **kwargs):
        """load images from the index file."""
        app_path = request.env['cyllo.apps'].sudo().search(
            [('technical_name', '=', filename), ('is_published', '=', True)],
            limit=1).apps_path
        parsed_url = urlparse(request.httprequest.url)
        path = parsed_url.path
        image_path = f'{app_path}/{path}'
        try:
            with open(image_path, "rb") as image_file:
                binary_data = image_file.read()
                return binary_data
        except FileNotFoundError:
            return None

    @http.route('/web/dataset/call_kw/get_user_ip', type='json', auth='user')
    def update_download_count(self, app_id=None, **kw):
        """Kept so the old website script keeps working. Downloads are now
        counted by the download routes themselves, and only for signed-in
        users, so this no longer changes anything (it used to be callable by
        anyone, to inflate counts, and asked ipinfo.io for the server's own IP)."""
        return True
